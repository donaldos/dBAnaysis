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
    # 통계 레벨: 측정 시작 후 완료된 1초 Leq 기준 (1초 전에는 NaN)
    l10: float = math.nan
    l50: float = math.nan
    l90: float = math.nan


FloatArray = npt.NDArray[np.float64]


@dataclass(frozen=True, slots=True, eq=False)
class SpectrumFrame:
    """주파수 분석 결과 (모두 dB SPL, 주파수 가중치는 weighting).

    배열은 프레임마다 새로 만들며 받은 쪽에서 바꾸지 않는다. 주파수 축 배열은 프레임 간 공유한다.
    """

    t: float
    elapsed_s: float
    weighting: Weighting
    # FFT (Hann 창, 진폭 기준 정규화: 빈 중심 사인파의 레벨이 그대로 나온다)
    freqs_hz: FloatArray
    fft_db: FloatArray  # 순간
    fft_avg_db: FloatArray  # 지수 평균 (시간 가중치와 같은 τ)
    # 스펙트로그램용: 순간 스펙트럼을 로그 주파수 격자로 모은 값
    log_freqs_hz: FloatArray
    log_db: FloatArray
    # IEC 61260-1 옥타브 밴드 (공칭 중심 주파수)
    third_nominal_hz: tuple[float, ...]
    third_db: FloatArray  # 시간가중 순간값
    third_leq_db: FloatArray  # 측정 시작 이후 Leq
    octave_nominal_hz: tuple[float, ...]
    octave_db: FloatArray
    octave_leq_db: FloatArray
    dominant_hz: float  # 평균 스펙트럼의 최대 성분 (보간), 없으면 NaN
    dominant_db: float


class DoseStandard(StrEnum):
    """소음 노출 기준 (CLAUDE.md 4절)."""

    NIOSH = "niosh"
    OSHA = "osha"


@dataclass(frozen=True, slots=True)
class DoseResult:
    standard: DoseStandard
    dose_pct: float  # 누적 노출량 (기준 시간 노출 = 100 %)
    twa_db: float  # 8시간 시간가중평균 레벨 (지금까지 노출 기준)
    projected_pct: float  # 지금까지의 평균 속도로 8시간 노출 시
    remaining_s: float  # 100 % 도달까지 남은 시간 (현재 평균 속도), 도달하지 않으면 inf


@dataclass(frozen=True, slots=True)
class DoseReading:
    """소음 노출(도시미터) 값. A 가중·Slow 고정."""

    t: float
    elapsed_s: float
    las_db: float  # 현재 LAS
    laeq_db: float  # 측정 시작 이후 LAeq
    results: tuple[DoseResult, ...]

    def result(self, standard: DoseStandard) -> DoseResult:
        return next(r for r in self.results if r.standard is standard)
