"""시간 가중치: 감쇠율(IEC 61672-1:2013 5.7.2)과 블록 연속성."""

from __future__ import annotations

import numpy as np
import pytest

from dbmeter.core.types import Response
from dbmeter.dsp.time_weighting import ExponentialTimeWeighting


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


def test_impulse_not_yet_supported() -> None:
    with pytest.raises(NotImplementedError):
        ExponentialTimeWeighting(Response.IMPULSE, 48_000)
