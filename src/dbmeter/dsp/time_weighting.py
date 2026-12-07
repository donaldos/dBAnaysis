"""시간 가중치: 제곱 신호의 지수 평균 (IEC 61672-1:2013 5.7).

연속 시간 식  L(t) = 10·log10[(1/τ)∫ p²(ξ)·e^{-(t-ξ)/τ} dξ / p0²]  을
1차 IIR  y[n] = a·y[n-1] + (1-a)·x²[n],  a = exp(-1/(τ·fs))  로 이산화한다.
감쇠율은 10·log10(e)/τ dB/s → Fast 34.7 dB/s, Slow 4.3 dB/s (5.7.2).
"""

from __future__ import annotations

import math

import numpy as np
import numpy.typing as npt
from scipy import signal

from dbmeter.core.types import Response

# IEC 61672-1:2013 5.7.1 시간 상수
TAU_S: dict[Response, float] = {
    Response.FAST: 0.125,
    Response.SLOW: 1.0,
}


class ExponentialTimeWeighting:
    """제곱 신호(mean-square)에 지수 평균을 적용한다. 블록 간 상태를 보존한다.

    Impulse(상승·하강 시간 상수가 다른 비선형 검출기)는 Phase 3에서 구현한다.
    """

    def __init__(self, response: Response, sample_rate: int) -> None:
        if response not in TAU_S:
            raise NotImplementedError(f"{response} 응답은 아직 지원하지 않는다 (Phase 3)")
        self.response = response
        self.sample_rate = sample_rate
        self.tau_s = TAU_S[response]
        a = math.exp(-1.0 / (self.tau_s * sample_rate))
        self._b = np.array([1.0 - a], dtype=np.float64)
        self._a = np.array([1.0, -a], dtype=np.float64)
        self._zi = np.zeros(1, dtype=np.float64)

    def reset(self) -> None:
        self._zi = np.zeros(1, dtype=np.float64)

    def process(self, squared: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
        """제곱 신호 블록 → 샘플별 시간가중 mean-square."""
        y, self._zi = signal.lfilter(self._b, self._a, squared, zi=self._zi)
        return np.asarray(y, dtype=np.float64)
