"""주파수 가중치: IEC 61672-1:2013 표 3 공칭값·허용오차와 비교."""

from __future__ import annotations

import math

import numpy as np
import pytest

from dbmeter.capture.synthetic_source import SyntheticSource, sine, white_noise
from dbmeter.core.types import AudioBlock, Weighting
from dbmeter.dsp.weighting import WeightingFilter, frequency_response_db

# 정확 주파수 f = 1000·10^(n/10), n = -20..13 (10 Hz ~ 20 kHz)
EXACT_FREQS_HZ = 1000.0 * 10.0 ** (np.arange(-20, 14) / 10.0)

# IEC 61672-1:2013 표 3 공칭 가중치(dB)
NOMINAL_A_DB = [
    -70.4, -63.4, -56.7, -50.5, -44.7, -39.4, -34.6, -30.2, -26.2, -22.5,
    -19.1, -16.1, -13.4, -10.9, -8.6, -6.6, -4.8, -3.2, -1.9, -0.8,
    0.0, 0.6, 1.0, 1.2, 1.3, 1.2, 1.0, 0.5, -0.1, -1.1,
    -2.5, -4.3, -6.6, -9.3,
]  # fmt: skip
NOMINAL_C_DB = [
    -14.3, -11.2, -8.5, -6.2, -4.4, -3.0, -2.0, -1.3, -0.8, -0.5,
    -0.3, -0.2, -0.1, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
    0.0, 0.0, -0.1, -0.2, -0.3, -0.5, -0.8, -1.3, -2.0, -3.0,
    -4.4, -6.2, -8.5, -11.2,
]  # fmt: skip

# Class 1 허용오차 (+상한, -하한). -inf는 하한 없음.
# 출처: IEC 61672-1:2013 표 3. 원문과 대조해 갱신할 것.
INF = math.inf
CLASS1_TOL_DB = [
    (3.5, INF), (3.0, INF), (2.5, 4.5), (2.5, 2.5), (2.5, 2.0), (2.0, 2.0),
    (1.5, 1.5), (1.5, 1.5), (1.5, 1.5), (1.5, 1.5), (1.5, 1.5), (1.5, 1.5),
    (1.5, 1.5), (1.5, 1.5), (1.4, 1.4), (1.4, 1.4), (1.4, 1.4), (1.4, 1.4),
    (1.4, 1.4), (1.4, 1.4), (1.1, 1.1), (1.4, 1.4), (1.6, 1.6), (1.6, 1.6),
    (1.6, 1.6), (1.6, 1.6), (1.6, 1.6), (2.1, 2.1), (2.1, 2.6), (2.1, 3.1),
    (2.6, 3.6), (3.0, 6.0), (3.5, 17.0), (4.0, INF),
]  # fmt: skip


def _analog_a_db(f: np.ndarray) -> np.ndarray:
    """IEC 61672-1 부속서 E 식 (E.6)의 A 가중 해석식."""
    f1, f2, f3, f4 = 20.598997, 107.65265, 737.86223, 12194.217

    def ra(x: np.ndarray) -> np.ndarray:
        x2 = x * x
        return (f4**2 * x2**2) / (
            (x2 + f1**2) * np.sqrt((x2 + f2**2) * (x2 + f3**2)) * (x2 + f4**2)
        )

    return np.asarray(20.0 * np.log10(ra(f) / ra(np.array(1000.0))))


@pytest.mark.parametrize(
    ("weighting", "nominal"), [(Weighting.A, NOMINAL_A_DB), (Weighting.C, NOMINAL_C_DB)]
)
def test_response_within_class1_tolerance(
    weighting: Weighting, nominal: list[float], sample_rate: int
) -> None:
    resp = frequency_response_db(weighting, EXACT_FREQS_HZ, sample_rate)
    for f, got, nom, (tol_up, tol_dn) in zip(
        EXACT_FREQS_HZ, resp, nominal, CLASS1_TOL_DB, strict=True
    ):
        dev = got - nom
        assert -tol_dn <= dev <= tol_up, f"{f:.0f} Hz: {got:.2f} dB (공칭 {nom}, 편차 {dev:+.2f})"


@pytest.mark.parametrize("weighting", [Weighting.A, Weighting.C])
def test_normalized_to_0db_at_1khz(weighting: Weighting, sample_rate: int) -> None:
    assert frequency_response_db(weighting, [1000.0], sample_rate)[0] == pytest.approx(
        0.0, abs=1e-9
    )


@pytest.mark.parametrize(("f_max_hz", "atol_db"), [(4100.0, 0.1), (5100.0, 0.15)])
def test_a_weighting_matches_analog(sample_rate: int, f_max_hz: float, atol_db: float) -> None:
    """설계 목표: 쌍선형 변환 오차 4 kHz 이하 0.1 dB, 5 kHz 이하 0.15 dB.

    그보다 높은 대역은 쌍선형 변환의 주파수 압축으로 처지며(48 kHz에서 10 kHz -1.2 dB)
    Class 1 허용오차 안에 있다. 고역 보정은 후속 과제.
    """
    freqs = EXACT_FREQS_HZ
    f = freqs[freqs <= f_max_hz]
    digital = frequency_response_db(Weighting.A, f, sample_rate)
    np.testing.assert_allclose(digital, _analog_a_db(f), atol=atol_db)


def test_z_weighting_is_passthrough(sample_rate: int) -> None:
    x = white_noise(-20.0, 0.1, sample_rate)
    out = WeightingFilter(Weighting.Z, sample_rate).process(AudioBlock(x, sample_rate, 0.0))
    np.testing.assert_array_equal(out.samples, x)


@pytest.mark.parametrize("weighting", [Weighting.A, Weighting.C])
def test_time_domain_sine_matches_response(weighting: Weighting) -> None:
    fs = 48_000
    for freq in (100.0, 1000.0, 4000.0):
        x = sine(freq, -20.0, 2.0, fs)
        y = WeightingFilter(weighting, fs).process(AudioBlock(x, fs, 0.0)).samples
        steady = y[fs:].astype(np.float64)  # 과도 응답 제거
        got_db = 10 * np.log10(np.mean(steady**2)) - (-20.0)
        expected = frequency_response_db(weighting, [freq], fs)[0]
        assert got_db == pytest.approx(expected, abs=0.02), f"{freq} Hz"


@pytest.mark.parametrize("block_size", [256, 1000, 4096, 8192])
@pytest.mark.parametrize("weighting", [Weighting.A, Weighting.C])
def test_block_size_independent(weighting: Weighting, block_size: int) -> None:
    fs = 48_000
    x = white_noise(-20.0, 1.0, fs, seed=3)
    whole = WeightingFilter(weighting, fs).process(AudioBlock(x, fs, 0.0)).samples
    filt = WeightingFilter(weighting, fs)
    parts = [filt.process(b).samples for b in SyntheticSource(x, fs, block_size).blocks()]
    np.testing.assert_allclose(np.concatenate(parts), whole, atol=1e-6)


def test_rejects_sample_rate_mismatch() -> None:
    filt = WeightingFilter(Weighting.A, 48_000)
    with pytest.raises(ValueError, match="샘플레이트"):
        filt.process(AudioBlock(np.zeros(10, dtype=np.float32), 44_100, 0.0))
