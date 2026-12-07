"""레벨 미터: 주파수 가중 → 시간 가중 → 보정 오프셋 → SPL·Leq·Lmax·Lmin·Peak.

모든 누적값은 선형(디지털 단위의 제곱)으로 보관하고, 출력할 때만 dB로 바꾼 뒤
보정 오프셋(offset_db)을 더한다. 따라서 오프셋을 바꿔도 누적 상태를 리셋할 필요가 없다.

판독값(LevelReading)은 블록 크기와 무관하게 reading_interval_s마다 샘플 경계에서 발행한다.
"""

from __future__ import annotations

import math

import numpy as np
import numpy.typing as npt

from dbmeter.core.types import POWER_FLOOR, AudioBlock, LevelReading, Response, Weighting
from dbmeter.dsp.time_weighting import ExponentialTimeWeighting
from dbmeter.dsp.weighting import WeightingFilter

# Lmin 워밍업: 지수 평균이 0에서 출발하므로 5τ 이전 값은 Lmin에서 제외한다
# (5τ 후 정상 상태 대비 오차 10·log10(1-e^-5) ≈ -0.03 dB). [가정]
WARMUP_TAUS = 5.0


def power_db(ms: float, offset_db: float) -> float:
    """mean-square(디지털 단위) → dB (+ 보정 오프셋)."""
    return 10.0 * math.log10(max(ms, POWER_FLOOR)) + offset_db


class LevelMeter:
    """한 가지 가중치·응답 조합으로 레벨 지표를 계산한다."""

    def __init__(
        self,
        weighting: Weighting,
        response: Response,
        sample_rate: int,
        *,
        offset_db: float = 0.0,
        reading_interval_s: float = 0.1,
    ) -> None:
        if reading_interval_s <= 0:
            raise ValueError("reading_interval_s는 양수여야 한다")
        self.weighting = weighting
        self.response = response
        self.sample_rate = sample_rate
        self.offset_db = offset_db
        self.reading_interval_s = reading_interval_s
        self._weighting_filter = WeightingFilter(weighting, sample_rate)
        self._time_weighting = ExponentialTimeWeighting(response, sample_rate)
        self._interval_samples = max(1, round(reading_interval_s * sample_rate))
        self._warmup_samples = round(WARMUP_TAUS * self._time_weighting.tau_s * sample_rate)
        self.reset()

    def reset(self) -> None:
        """필터 상태와 누적 통계를 모두 초기화한다."""
        self._weighting_filter.reset()
        self._time_weighting.reset()
        self._n_total = 0
        self._sum_sq = 0.0
        self._max_ms = 0.0
        self._min_ms = math.inf
        self._max_abs = 0.0
        self._last_ms = 0.0
        self._next_reading_at = self._interval_samples  # 전역 샘플 수 기준

    @property
    def elapsed_s(self) -> float:
        return self._n_total / self.sample_rate

    @property
    def leq_db(self) -> float:
        if self._n_total == 0:
            return math.nan
        return power_db(self._sum_sq / self._n_total, self.offset_db)

    def process(self, block: AudioBlock) -> list[LevelReading]:
        """블록을 처리하고, 이 블록 안에서 경계를 넘은 판독값을 반환한다."""
        n = len(block.samples)
        if n == 0:
            return []
        raw = block.samples.astype(np.float64)
        weighted = self._weighting_filter.process(block).samples.astype(np.float64)
        squared = weighted * weighted
        ms = self._time_weighting.process(squared)

        start = self._n_total
        end = start + n
        global_idx = np.arange(start, end, dtype=np.int64)

        # 샘플별 누적 통계 (이전 블록 값과 결합)
        cum_sum_sq = np.cumsum(squared) + self._sum_sq
        run_max = np.maximum(np.maximum.accumulate(ms), self._max_ms)
        ms_for_min = np.where(global_idx >= self._warmup_samples, ms, math.inf)
        run_min = np.minimum(np.minimum.accumulate(ms_for_min), self._min_ms)
        run_abs = np.maximum(np.maximum.accumulate(np.abs(raw)), self._max_abs)

        readings = self._emit(block, start, end, ms, cum_sum_sq, run_max, run_min, run_abs)

        self._n_total = end
        self._sum_sq = float(cum_sum_sq[-1])
        self._max_ms = float(run_max[-1])
        self._min_ms = float(run_min[-1])
        self._max_abs = float(run_abs[-1])
        self._last_ms = float(ms[-1])
        return readings

    def _emit(
        self,
        block: AudioBlock,
        start: int,
        end: int,
        ms: npt.NDArray[np.float64],
        cum_sum_sq: npt.NDArray[np.float64],
        run_max: npt.NDArray[np.float64],
        run_min: npt.NDArray[np.float64],
        run_abs: npt.NDArray[np.float64],
    ) -> list[LevelReading]:
        readings: list[LevelReading] = []
        off = self.offset_db
        while self._next_reading_at <= end:
            count = self._next_reading_at  # 경계까지의 전역 샘플 수
            i = count - start - 1  # 블록 내 마지막 샘플 인덱스
            min_ms = float(run_min[i])
            peak_sq = float(run_abs[i]) ** 2
            readings.append(
                LevelReading(
                    t=block.t0 + (i + 1) / block.sample_rate,
                    spl=power_db(float(ms[i]), off),
                    leq=power_db(float(cum_sum_sq[i]) / count, off),
                    lmax=power_db(float(run_max[i]), off),
                    lmin=power_db(min_ms, off) if math.isfinite(min_ms) else math.nan,
                    peak=power_db(peak_sq, off),
                    weighting=self.weighting,
                    response=self.response,
                    elapsed_s=count / self.sample_rate,
                )
            )
            self._next_reading_at += self._interval_samples
        return readings
