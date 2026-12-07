"""합성 신호원 → 파이프라인 → Sink 통합 테스트."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
import soundfile as sf

from dbmeter.app.config import MeterSettings
from dbmeter.app.pipeline import create_pipeline
from dbmeter.capture.synthetic_source import SyntheticSource, sine
from dbmeter.core.types import LevelReading, Response, Weighting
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


def test_stop_from_other_thread() -> None:
    fs = 48_000
    src = SyntheticSource(sine(1000.0, REF_LEVEL_DB, 1.0, fs), fs, 1024, realtime=True, loop=True)
    pipe = create_pipeline(_settings(), source=src)
    t = threading.Thread(target=pipe.run)
    t.start()
    threading.Timer(0.3, pipe.stop).start()
    t.join(timeout=3.0)
    assert not t.is_alive()
