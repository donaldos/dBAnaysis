"""레벨 미터: 94 dB 기준 정확도, 지표 정의, 블록 크기 독립성."""

from __future__ import annotations

import math

import numpy as np
import pytest

from dbmeter.capture.synthetic_source import SyntheticSource, pink_noise, sine, tone_burst
from dbmeter.core.types import AudioBlock, LevelReading, Response, Weighting
from dbmeter.dsp.metrics import LevelMeter
from tests.conftest import REF_LEVEL_DB, TEST_OFFSET_DB


def _run(
    signal: np.ndarray,
    fs: int,
    weighting: Weighting = Weighting.A,
    response: Response = Response.FAST,
    block_size: int = 1024,
) -> list[LevelReading]:
    meter = LevelMeter(weighting, response, fs, offset_db=TEST_OFFSET_DB)
    out: list[LevelReading] = []
    for block in SyntheticSource(signal, fs, block_size).blocks():
        out.extend(meter.process(block))
    return out


@pytest.mark.parametrize("weighting", list(Weighting))
@pytest.mark.parametrize("response", [Response.FAST, Response.SLOW])
def test_1khz_94db_reference(weighting: Weighting, response: Response, sample_rate: int) -> None:
    """CLAUDE.md 9절: 1 kHz 사인 94 dB에서 ±0.1 dB."""
    readings = _run(sine(1000.0, REF_LEVEL_DB, 8.0, sample_rate), sample_rate, weighting, response)
    last = readings[-1]
    assert last.spl == pytest.approx(94.0, abs=0.1)
    assert last.leq == pytest.approx(94.0, abs=0.1)
    assert last.lmax == pytest.approx(94.0, abs=0.1)
    assert last.lmin == pytest.approx(94.0, abs=0.1)
    # 사인파 피크 = RMS + 3.01 dB (Z 가중)
    assert last.peak == pytest.approx(94.0 + 20 * math.log10(math.sqrt(2)), abs=0.05)


def test_a_weighting_attenuates_100hz() -> None:
    fs = 48_000
    last = _run(sine(100.0, REF_LEVEL_DB, 3.0, fs), fs, Weighting.A)[-1]
    assert last.leq == pytest.approx(94.0 - 19.1, abs=0.2)
    # Peak는 가중치와 무관
    assert last.peak == pytest.approx(94.0 + 3.01, abs=0.05)


def test_reading_interval_and_timestamps() -> None:
    fs = 48_000
    readings = _run(sine(1000.0, REF_LEVEL_DB, 1.0, fs), fs, block_size=1000)
    assert len(readings) == 10
    np.testing.assert_allclose([r.elapsed_s for r in readings], np.arange(1, 11) * 0.1)
    np.testing.assert_allclose([r.t for r in readings], np.arange(1, 11) * 0.1)


def test_leq_of_two_equal_halves() -> None:
    """60 dB 1초 + 80 dB 1초 → Leq = 10·log10((10^6 + 10^8)/2) ≈ 77.03 dB."""
    fs = 48_000
    x = np.concatenate(
        [sine(1000.0, 60.0 - TEST_OFFSET_DB, 1.0, fs), sine(1000.0, 80.0 - TEST_OFFSET_DB, 1.0, fs)]
    )
    last = _run(x, fs, Weighting.Z)[-1]
    expected = 10 * math.log10((1e6 + 1e8) / 2)
    assert last.leq == pytest.approx(expected, abs=0.05)
    assert last.lmax == pytest.approx(80.0, abs=0.1)
    assert last.lmin == pytest.approx(60.0, abs=0.1)


def test_fast_burst_decay() -> None:
    """톤 버스트 종료 후 Fast 응답 감쇠율 34.7 dB/s."""
    fs = 48_000
    x = tone_burst(1000.0, REF_LEVEL_DB, on_s=2.0, off_s=1.0, sample_rate=fs)
    readings = _run(x, fs, Weighting.Z, Response.FAST)
    by_t = {round(r.elapsed_s, 1): r.spl for r in readings}
    slope = (by_t[2.1] - by_t[2.5]) / 0.4
    assert slope == pytest.approx(34.7, abs=0.5)
    # Lmax는 감쇠 후에도 유지
    assert readings[-1].lmax == pytest.approx(94.0, abs=0.1)


def test_lmin_nan_during_warmup() -> None:
    fs = 48_000
    readings = _run(sine(1000.0, REF_LEVEL_DB, 1.0, fs), fs, response=Response.SLOW)
    assert all(math.isnan(r.lmin) for r in readings)  # Slow 워밍업 5 s


def test_silence_floors_without_error() -> None:
    fs = 48_000
    last = _run(np.zeros(fs, dtype=np.float32), fs)[-1]
    assert math.isfinite(last.spl)
    assert last.spl < 0


@pytest.mark.parametrize("block_size", [256, 1000, 4096, 8192])
def test_block_size_independent(block_size: int) -> None:
    fs = 48_000
    x = pink_noise(-30.0, 3.0, fs, seed=7)
    ref = _run(x, fs, block_size=512)
    got = _run(x, fs, block_size=block_size)
    assert len(got) == len(ref)
    for a, b in zip(got, ref, strict=True):
        assert a.elapsed_s == b.elapsed_s
        for field in (
            "spl",
            "leq",
            "lmax",
            "lmin",
            "peak",
            "interval_leq",
            "interval_lmax",
            "interval_lmin",
            "interval_peak",
        ):
            va, vb = getattr(a, field), getattr(b, field)
            if math.isnan(vb):
                assert math.isnan(va)
            else:
                assert va == pytest.approx(vb, abs=1e-6), field


def test_interval_statistics_track_each_reading_interval() -> None:
    """구간 통계는 누적값과 달리 직전 판독 이후 구간만 반영한다."""
    fs = 48_000
    x = tone_burst(1000.0, 90.0 - TEST_OFFSET_DB, on_s=1.0, off_s=2.0, sample_rate=fs, lead_s=1.0)
    readings = _run(x, fs, Weighting.Z, Response.FAST)
    by_t = {round(r.elapsed_s, 1): r for r in readings}
    loud, after = by_t[1.5], by_t[3.0]
    assert loud.interval_lmax == pytest.approx(90.0, abs=0.1)
    assert loud.interval_peak == pytest.approx(93.01, abs=0.05)
    # 버스트가 끝나고 1초 뒤: 누적 최대는 유지, 구간 최대는 감쇠한 값
    assert after.lmax == pytest.approx(90.0, abs=0.1)
    assert after.interval_lmax < 60.0
    assert after.interval_peak < 0.0  # 무음 구간 (바닥값)
    assert after.peak == pytest.approx(93.01, abs=0.05)
    # 구간 최소 ≤ 구간 최대, 구간 최대 ≤ 누적 최대
    for r in readings:
        assert r.interval_lmax <= r.lmax + 1e-9
        if not math.isnan(r.interval_lmin):
            assert r.interval_lmin <= r.interval_lmax + 1e-9


def test_interval_max_matches_cumulative_max_when_rising() -> None:
    fs = 48_000
    x = np.linspace(0.0, 0.5, fs * 2, dtype=np.float32) * sine(1000.0, 0.0, 2.0, fs)
    readings = _run(x, fs, Weighting.Z, Response.FAST)
    # 신호가 단조 증가하면 각 구간의 최대 = 누적 최대
    for r in readings[1:]:
        assert r.interval_lmax == pytest.approx(r.lmax, abs=1e-9)
        assert r.interval_peak == pytest.approx(r.peak, abs=1e-6)


def test_reset_clears_statistics() -> None:
    fs = 48_000
    meter = LevelMeter(Weighting.Z, Response.FAST, fs, offset_db=TEST_OFFSET_DB)
    loud = sine(1000.0, 90.0 - TEST_OFFSET_DB, 1.0, fs)
    quiet = sine(1000.0, 50.0 - TEST_OFFSET_DB, 3.0, fs)
    meter.process(AudioBlock(loud, fs, 0.0))
    meter.reset()
    last = meter.process(AudioBlock(quiet, fs, 1.0))[-1]
    assert last.lmax == pytest.approx(50.0, abs=0.1)
    assert last.leq == pytest.approx(50.0, abs=0.1)
    assert last.elapsed_s == pytest.approx(3.0)


def test_offset_change_shifts_levels_without_reset() -> None:
    fs = 48_000
    meter = LevelMeter(Weighting.Z, Response.FAST, fs, offset_db=TEST_OFFSET_DB)
    x = sine(1000.0, REF_LEVEL_DB, 1.0, fs)
    before = meter.process(AudioBlock(x, fs, 0.0))[-1]
    meter.offset_db = TEST_OFFSET_DB + 3.0
    after = meter.process(AudioBlock(x, fs, 1.0))[-1]
    assert after.leq - before.leq == pytest.approx(3.0, abs=0.01)
