"""시간 가중치: 감쇠율(IEC 61672-1:2013 5.7.2)과 블록 연속성."""

from __future__ import annotations

import numpy as np
import pytest

from dbmeter.core.types import Response
from dbmeter.dsp.time_weighting import ExponentialTimeWeighting, create_time_weighting


@pytest.mark.parametrize(
    ("response", "rate_db_per_s"), [(Response.FAST, 34.7), (Response.SLOW, 4.3)]
)
def test_decay_rate(response: Response, rate_db_per_s: float, sample_rate: int) -> None:
    tw = ExponentialTimeWeighting(response, sample_rate)
    tw.process(np.ones(sample_rate * 10, dtype=np.float64))  # 정상 상태로 충전
    decay = tw.process(np.zeros(sample_rate, dtype=np.float64))
    level = 10 * np.log10(decay)
    # 0.1~0.5 s 구간 기울기 (dB/s)
    i0, i1 = int(0.1 * sample_rate), int(0.5 * sample_rate)
    slope = (level[i0] - level[i1]) / ((i1 - i0) / sample_rate)
    # 표준 허용오차: 감쇠율 Fast 34.7 dB/s(+3.8/-3.7), Slow 4.3 dB/s(+0.7/-0.8). 이상적 필터는 ±0.1
    assert slope == pytest.approx(rate_db_per_s, abs=0.1)


@pytest.mark.parametrize("response", [Response.FAST, Response.SLOW])
def test_steady_state_equals_mean_square(response: Response) -> None:
    fs = 48_000
    tw = ExponentialTimeWeighting(response, fs)
    out = tw.process(np.full(fs * 20, 0.25, dtype=np.float64))  # 20τ 이상 (Slow 잔차 e^-20)
    assert out[-1] == pytest.approx(0.25, rel=1e-6)


@pytest.mark.parametrize("block_size", [256, 777, 8192])
def test_block_size_independent(block_size: int) -> None:
    fs = 48_000
    x = np.random.default_rng(1).random(fs * 2)
    whole = ExponentialTimeWeighting(Response.FAST, fs).process(x)
    tw = ExponentialTimeWeighting(Response.FAST, fs)
    parts = [tw.process(x[i : i + block_size]) for i in range(0, len(x), block_size)]
    np.testing.assert_allclose(np.concatenate(parts), whole, rtol=1e-12)


def test_exponential_rejects_impulse() -> None:
    with pytest.raises(ValueError, match="create_time_weighting"):
        ExponentialTimeWeighting(Response.IMPULSE, 48_000)


# ------------------------------------------------------------------ Impulse (IEC 60651)
def _burst_response_db(duration_s: float, fs: int) -> float:
    """정상 상태(1.0) 대비 단발 버스트(제곱 신호 1.0, duration_s) 최대 지시값."""
    tw = create_time_weighting(Response.IMPULSE, fs)
    n = round(duration_s * fs)
    x = np.concatenate([np.ones(n), np.zeros(fs)])
    return float(10 * np.log10(np.max(tw.process(x))))


@pytest.mark.parametrize(("duration_ms", "expected_db"), [(20, -3.6), (5, -8.8), (2, -12.6)])
def test_impulse_tone_burst(duration_ms: int, expected_db: float, sample_rate: int) -> None:
    """IEC 60651 표 V 단발 버스트 응답 (허용오차는 Type 1 ±1~2 dB, 이상적 구현은 ±0.1)."""
    assert _burst_response_db(duration_ms / 1000, sample_rate) == pytest.approx(
        expected_db, abs=0.1
    )


def test_impulse_decay_rate(sample_rate: int) -> None:
    """하강은 1.5 s 시간 상수: 10·log10(e)/1.5 = 2.9 dB/s."""
    tw = create_time_weighting(Response.IMPULSE, sample_rate)
    tw.process(np.ones(sample_rate, dtype=np.float64))
    level = 10 * np.log10(tw.process(np.zeros(sample_rate * 3, dtype=np.float64)))
    i0, i1 = int(0.5 * sample_rate), int(2.5 * sample_rate)
    slope = (level[i0] - level[i1]) / ((i1 - i0) / sample_rate)
    assert slope == pytest.approx(10 * np.log10(np.e) / 1.5, abs=0.02)
    assert slope == pytest.approx(2.9, abs=0.05)


def test_impulse_steady_sine_matches_fast() -> None:
    """정상 상태 사인파에서는 Fast와 같은 레벨 (검출기 맥동 오차 < 0.05 dB @ 1 kHz)."""
    fs = 48_000
    t = np.arange(fs * 2) / fs
    sq = (np.sqrt(2) * 0.1 * np.sin(2 * np.pi * 1000 * t)) ** 2
    imp = create_time_weighting(Response.IMPULSE, fs).process(sq)[-fs // 2 :]
    fast = create_time_weighting(Response.FAST, fs).process(sq)[-fs // 2 :]
    assert 10 * np.log10(imp.mean() / fast.mean()) == pytest.approx(0.0, abs=0.05)


@pytest.mark.parametrize("block_size", [256, 1000, 8192])
def test_impulse_block_size_independent(block_size: int) -> None:
    fs = 48_000
    rng = np.random.default_rng(2)
    x = rng.random(fs * 3) * (rng.random(fs * 3) > 0.995)  # 드문 충격
    whole = create_time_weighting(Response.IMPULSE, fs).process(x)
    tw = create_time_weighting(Response.IMPULSE, fs)
    parts = [tw.process(x[i : i + block_size]) for i in range(0, len(x), block_size)]
    np.testing.assert_allclose(np.concatenate(parts), whole, rtol=1e-9)


def test_impulse_long_block_chunking() -> None:
    """청크 경계(65536)를 넘는 긴 블록도 샘플 단위 정의와 같다."""
    fs = 44_100
    rng = np.random.default_rng(3)
    x = rng.random(70_000) ** 8
    y = create_time_weighting(Response.IMPULSE, fs).process(x)
    # 기준: 정의대로 계산 (테스트에서만 샘플 루프)
    from dbmeter.dsp.time_weighting import _OnePole

    u = _OnePole(0.035, fs).process(x)
    d = np.exp(-1 / (1.5 * fs))
    ref = np.empty_like(u)
    prev = 0.0
    for i, v in enumerate(u):
        prev = max(v, d * prev)
        ref[i] = prev
    np.testing.assert_allclose(y, ref, rtol=1e-9)
