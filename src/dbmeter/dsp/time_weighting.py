"""시간 가중치: 제곱 신호의 지수 평균 (IEC 61672-1:2013 5.7).

연속 시간 식  L(t) = 10·log10[(1/τ)∫ p²(ξ)·e^{-(t-ξ)/τ} dξ / p0²]  을
1차 IIR  y[n] = a·y[n-1] + (1-a)·x²[n],  a = exp(-1/(τ·fs))  로 이산화한다.
감쇠율은 10·log10(e)/τ dB/s → Fast 34.7 dB/s, Slow 4.3 dB/s (5.7.2).

Impulse(I)는 IEC 61672-1:2013의 필수 항목이 아니며 IEC 60651:1979의 정의를 따른다:
τ = 35 ms 지수 평균 뒤에 하강 시간 상수 1.5 s(감쇠 2.9 dB/s)의 피크 검출기를 둔다.
단발 톤 버스트 응답(정상 상태 대비)은 10·log10(1 - e^{-T/35 ms}):
20 ms -3.6 dB, 5 ms -8.8 dB, 2 ms -12.6 dB (IEC 60651 표 V).
"""

from __future__ import annotations

import math
from typing import Protocol

import numpy as np
import numpy.typing as npt
from scipy import signal

from dbmeter.core.types import Response

Array = npt.NDArray[np.float64]

# IEC 61672-1:2013 5.7.1 시간 상수
TAU_S: dict[Response, float] = {
    Response.FAST: 0.125,
    Response.SLOW: 1.0,
}
# IEC 60651:1979 Impulse 검출기
IMPULSE_RISE_TAU_S = 0.035
IMPULSE_DECAY_TAU_S = 1.5

# 피크 검출기 벡터화에서 d^{-n}이 커지지 않도록 나눠 처리하는 길이 (e^{65536/(1.5·44100)} ≈ 2.7)
_PEAK_CHUNK = 1 << 16


class TimeWeighting(Protocol):
    """제곱 신호 → 샘플별 시간가중 mean-square. 블록 간 상태를 보존한다."""

    @property
    def tau_s(self) -> float:
        """상승 시간 상수 (워밍업 길이 계산용)."""
        ...

    def process(self, squared: Array) -> Array: ...

    def reset(self) -> None: ...


class _OnePole:
    """1차 지수 평균. x가 2차원이면 마지막 축을 따라 행마다 독립적으로 적용한다."""

    def __init__(self, tau_s: float, sample_rate: int, channels: int | None = None) -> None:
        a = math.exp(-1.0 / (tau_s * sample_rate))
        self._b = np.array([1.0 - a], dtype=np.float64)
        self._a = np.array([1.0, -a], dtype=np.float64)
        self._shape = (1,) if channels is None else (channels, 1)
        self.reset()

    def reset(self) -> None:
        self._zi = np.zeros(self._shape, dtype=np.float64)

    def process(self, x: Array) -> Array:
        y, self._zi = signal.lfilter(self._b, self._a, x, axis=-1, zi=self._zi)
        return np.asarray(y, dtype=np.float64)


class ExponentialTimeWeighting:
    """Fast·Slow: 제곱 신호(mean-square)에 지수 평균을 적용한다."""

    def __init__(self, response: Response, sample_rate: int) -> None:
        if response not in TAU_S:
            raise ValueError(f"{response}는 지수 시간 가중치가 아니다 (create_time_weighting 사용)")
        self.response = response
        self.sample_rate = sample_rate
        self._tau_s = TAU_S[response]
        self._avg = _OnePole(self._tau_s, sample_rate)

    @property
    def tau_s(self) -> float:
        return self._tau_s

    def reset(self) -> None:
        self._avg.reset()

    def process(self, squared: Array) -> Array:
        return self._avg.process(squared)


class ImpulseTimeWeighting:
    """Impulse: 35 ms 지수 평균 → 1.5 s 하강 피크 검출기 (IEC 60651)."""

    response = Response.IMPULSE

    def __init__(self, sample_rate: int) -> None:
        self.sample_rate = sample_rate
        self._rise = _OnePole(IMPULSE_RISE_TAU_S, sample_rate)
        self._decay = math.exp(-1.0 / (IMPULSE_DECAY_TAU_S * sample_rate))
        self._held = 0.0

    @property
    def tau_s(self) -> float:
        return IMPULSE_RISE_TAU_S

    def reset(self) -> None:
        self._rise.reset()
        self._held = 0.0

    def process(self, squared: Array) -> Array:
        u = self._rise.process(squared)
        out = np.empty_like(u)
        for start in range(0, len(u), _PEAK_CHUNK):
            out[start : start + _PEAK_CHUNK] = self._peak(u[start : start + _PEAK_CHUNK])
        return out

    def _peak(self, u: Array) -> Array:
        """y[i] = max(u[i], d·y[i-1])  (샘플 루프 없이).

        y[i] = d^{i+1} · max(y_prev, max_{k≤i} u[k]·d^{-(k+1)}) 이므로 누적 최댓값으로 구한다.
        """
        g = self._decay ** np.arange(1, len(u) + 1, dtype=np.float64)
        z = np.maximum(np.maximum.accumulate(u / g), self._held)
        y = z * g
        if len(y):
            self._held = float(y[-1])
        return y


def create_time_weighting(response: Response, sample_rate: int) -> TimeWeighting:
    if response is Response.IMPULSE:
        return ImpulseTimeWeighting(sample_rate)
    return ExponentialTimeWeighting(response, sample_rate)
