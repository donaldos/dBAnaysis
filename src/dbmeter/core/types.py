"""도메인 값 객체와 열거형."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import numpy.typing as npt

# 기준 음압 p0 = 20 µPa (IEC 61672-1)
P0_PA = 20e-6

# dB 계산 시 log10(0) 방지용 하한 (CLAUDE.md 4절)
POWER_FLOOR = 1e-20

SUPPORTED_SAMPLE_RATES_HZ: tuple[int, ...] = (48_000, 44_100)


class Weighting(StrEnum):
    """주파수 가중치 (IEC 61672-1 5.5)."""

    A = "A"
    C = "C"
    Z = "Z"


class Response(StrEnum):
    """시간 가중치 (IEC 61672-1 5.7)."""

    FAST = "fast"
    SLOW = "slow"
    IMPULSE = "impulse"


@dataclass(frozen=True, slots=True)
class AudioBlock:
    """모노 오디오 블록.

    samples는 디지털 단위(풀스케일 ±1.0)이며 보정 오프셋은 미터에서 dB로 더한다.
    """

    samples: npt.NDArray[np.float32]
    sample_rate: int
    t0: float  # 블록 시작 시각 (monotonic, s)

    @property
    def duration_s(self) -> float:
        return len(self.samples) / self.sample_rate


@dataclass(frozen=True, slots=True)
class LevelReading:
    """측정 주기마다 발행되는 레벨 값 (모두 dB SPL)."""

    t: float  # 측정 시각 (monotonic, s)
    spl: float  # 시간가중 순간값
    leq: float
    lmax: float
    lmin: float  # 워밍업(5τ) 전에는 NaN
    peak: float  # 비가중(Z) 순시 절대 최대
    weighting: Weighting
    response: Response
    elapsed_s: float  # 측정(마지막 리셋) 시작 후 경과 시간
    # 직전 판독 이후 구간 통계 (1초 요약 등 구간 집계용). 샘플 단위로 계산한다.
    interval_leq: float = math.nan
    interval_lmax: float = math.nan
    interval_lmin: float = math.nan  # 워밍업 구간이면 NaN
    interval_peak: float = math.nan
