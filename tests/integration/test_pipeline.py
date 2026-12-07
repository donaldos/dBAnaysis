"""합성 신호원 → 파이프라인 → Sink 통합 테스트."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
import soundfile as sf

from dbmeter.app.config import MeterSettings
from dbmeter.app.pipeline import create_pipeline
from dbmeter.capture.synthetic_source import SyntheticSource, sine
from dbmeter.core.types import DoseReading, LevelReading, Response, SpectrumFrame, Weighting
from tests.conftest import REF_LEVEL_DB, TEST_OFFSET_DB


class CollectSink:
    def __init__(self) -> None:
        self.readings: list[LevelReading] = []

    def on_reading(self, reading: LevelReading) -> None:
        self.readings.append(reading)


def _settings(**kw: object) -> MeterSettings:
    return MeterSettings(offset_db=TEST_OFFSET_DB, **kw)  # type: ignore[arg-type]


def test_synthetic_end_to_end() -> None:
    fs = 48_000
    src = SyntheticSource(sine(1000.0, REF_LEVEL_DB, 3.0, fs), fs, 1024)
    pipe = create_pipeline(_settings(), source=src)
    sink = CollectSink()
    pipe.add_sink(sink)
    pipe.run()
    assert len(sink.readings) == 30
    assert sink.readings[-1].spl == pytest.approx(94.0, abs=0.1)


def test_file_source_end_to_end(tmp_path: Path) -> None:
    fs = 44_100
    path = tmp_path / "ref.wav"
    sf.write(path, sine(1000.0, REF_LEVEL_DB, 2.0, fs), fs, subtype="PCM_24")
    pipe = create_pipeline(_settings(source="file", input_file=path))
    sink = CollectSink()
    pipe.add_sink(sink)
    pipe.run()
    assert sink.readings[-1].leq == pytest.approx(94.0, abs=0.1)


def test_reconfigure_and_reset_apply_at_block_boundary() -> None:
    fs = 48_000
    src = SyntheticSource(sine(1000.0, REF_LEVEL_DB, 1.0, fs), fs, 4800)
    pipe = create_pipeline(_settings(), source=src)
    sink = CollectSink()
    pipe.add_sink(sink)
    pipe.request_reconfigure(Weighting.C, Response.SLOW)
    pipe.run()
    assert sink.readings[0].weighting is Weighting.C
    assert sink.readings[0].response is Response.SLOW


class AnalysisSink(CollectSink):
    def __init__(self) -> None:
        super().__init__()
        self.frames: list[SpectrumFrame] = []
        self.doses: list[DoseReading] = []

    def on_spectrum(self, frame: SpectrumFrame) -> None:
        self.frames.append(frame)

    def on_dose(self, reading: DoseReading) -> None:
        self.doses.append(reading)


def test_analysis_only_when_enabled() -> None:
    fs = 48_000
    x = sine(1000.0, REF_LEVEL_DB, 3.0, fs)
    plain = create_pipeline(_settings(), source=SyntheticSource(x, fs, 1024))
    assert plain.spectrum is None
    assert plain.dosimeter is None

    pipe = create_pipeline(
        _settings(analysis_enabled=True, band_corrections={"1000": 1.5}),
        source=SyntheticSource(x, fs, 1024),
    )
    sink = AnalysisSink()
    pipe.add_sink(sink)
    pipe.request_reconfigure(Weighting.A, Response.FAST)
    pipe.run()
    assert len(sink.frames) == 30  # 판독 주기와 같은 0.1 s
    assert len(sink.doses) == 3  # 1 s 주기
    last = sink.frames[-1]
    assert last.weighting is Weighting.A
    k = last.third_nominal_hz.index(1000.0)
    assert last.third_db[k] == pytest.approx(94.0 + 1.5, abs=0.2)  # 밴드 보정 적용
    # 도시미터는 A·Slow 고정, 밴드 보정 없이 전체 레벨
    assert sink.doses[-1].laeq_db == pytest.approx(94.0, abs=0.3)


def test_stop_from_other_thread() -> None:
    fs = 48_000
    src = SyntheticSource(sine(1000.0, REF_LEVEL_DB, 1.0, fs), fs, 1024, realtime=True, loop=True)
    pipe = create_pipeline(_settings(), source=src)
    t = threading.Thread(target=pipe.run)
    t.start()
    threading.Timer(0.3, pipe.stop).start()
    t.join(timeout=3.0)
    assert not t.is_alive()
