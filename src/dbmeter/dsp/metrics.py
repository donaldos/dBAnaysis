"""레벨 미터: 주파수 가중 → 시간 가중(Fast/Slow/Impulse) → 보정 오프셋 →
SPL·Leq·Lmax·Lmin·Peak·L10/L50/L90.

모든 누적값은 선형(디지털 단위의 제곱)으로 보관하고, 출력할 때만 dB로 바꾼 뒤
보정 오프셋(offset_db)을 더한다. 따라서 오프셋을 바꿔도 누적 상태를 리셋할 필요가 없다.
LN은 측정 시작 후 완료된 1초 Leq(dBFS) 히스토그램에서 구하고 출력할 때 오프셋을 더한다.

판독값(LevelReading)은 블록 크기와 무관하게 reading_interval_s마다 샘플 경계에서 발행한다.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
import numpy.typing as npt

from dbmeter.core.types import POWER_FLOOR, AudioBlock, LevelReading, Response, Weighting
from dbmeter.dsp.statistics import StatisticalLevels
from dbmeter.dsp.time_weighting import create_time_weighting
from dbmeter.dsp.weighting import WeightingFilter

# Lmin 워밍업: 지수 평균이 0에서 출발하므로 5τ 이전 값은 Lmin에서 제외한다
# (5τ 후 정상 상태 대비 오차 10·log10(1-e^-5) ≈ -0.03 dB). [가정]
WARMUP_TAUS = 5.0

Array = npt.NDArray[np.float64]


def power_db(ms: float, offset_db: float) -> float:
    """mean-square(디지털 단위) → dB (+ 보정 오프셋)."""
    return 10.0 * math.log10(max(ms, POWER_FLOOR)) + offset_db


def _segment_reduce(
    values: Array,
    ends: list[int],
    carry: float,
    reduce: Callable[[Array], float],
    combine: Callable[[float, float], float],
    identity: float,
) -> tuple[list[float], float]:
    """values를 ends(포함 인덱스)로 나눈 구간별 집계값과, 마지막 경계 이후 남은 집계값."""
    out: list[float] = []
    pos = 0
    for end in ends:
        seg = values[pos : end + 1]
        out.append(combine(carry, reduce(seg)) if len(seg) else carry)
        carry = identity
        pos = end + 1
    rest = values[pos:]
    if len(rest):
        carry = combine(carry, reduce(rest))
    return out, carry


def _seg_max(a: Array) -> float:
    return float(np.max(a))


def _seg_min(a: Array) -> float:
    return float(np.min(a))


def _seg_sum(a: Array) -> float:
    return float(np.sum(a))


def _add(a: float, b: float) -> float:
    return a + b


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
        self._time_weighting = create_time_weighting(response, sample_rate)
        self._stats = StatisticalLevels(sample_rate)
        self._interval_samples = max(1, round(reading_interval_s * sample_rate))
        self._warmup_samples = round(WARMUP_TAUS * self._time_weighting.tau_s * sample_rate)
        self.reset()

    def reset(self) -> None:
        """필터 상태와 누적 통계를 모두 초기화한다."""
        self._weighting_filter.reset()
        self._time_weighting.reset()
        self._stats.reset()
        self._n_total = 0
        self._sum_sq = 0.0
        self._max_ms = 0.0
        self._min_ms = math.inf
        self._max_abs = 0.0
        # 현재 판독 구간(직전 판독 이후)의 집계값
        self._iv_sum_sq = 0.0
        self._iv_max_ms = 0.0
        self._iv_min_ms = math.inf
        self._iv_max_abs = 0.0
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
        abs_raw = np.abs(block.samples.astype(np.float64))
        weighted = self._weighting_filter.process(block).samples.astype(np.float64)
        squared = weighted * weighted
        ms = self._time_weighting.process(squared)

        start = self._n_total
        end = start + n
        global_idx = np.arange(start, end, dtype=np.int64)
        ms_for_min = np.where(global_idx >= self._warmup_samples, ms, math.inf)

        # 샘플별 누적 통계 (이전 블록 값과 결합)
        cum_sum_sq = np.cumsum(squared) + self._sum_sq
        run_max = np.maximum(np.maximum.accumulate(ms), self._max_ms)
        run_min = np.minimum(np.minimum.accumulate(ms_for_min), self._min_ms)
        run_abs = np.maximum(np.maximum.accumulate(abs_raw), self._max_abs)

        # 이 블록 안의 판독 경계 (블록 내 포함 인덱스)
        counts = list(range(self._next_reading_at, end + 1, self._interval_samples))
        ends = [c - start - 1 for c in counts]

        # 판독 구간별 통계 (구간 에너지는 누적값 차분이 아니라 직접 합산: 소거 오차 없음)
        iv_sum, self._iv_sum_sq = _segment_reduce(
            squared, ends, self._iv_sum_sq, _seg_sum, _add, 0.0
        )
        iv_max, self._iv_max_ms = _segment_reduce(ms, ends, self._iv_max_ms, _seg_max, max, 0.0)
        iv_min, self._iv_min_ms = _segment_reduce(
            ms_for_min, ends, self._iv_min_ms, _seg_min, min, math.inf
        )
        iv_abs, self._iv_max_abs = _segment_reduce(
            abs_raw, ends, self._iv_max_abs, _seg_max, max, 0.0
        )

        # 1초 레벨: 판독 시점까지 끝난 1초 구간만 통계에 넣는다 (블록 크기와 무관)
        sec_levels, sec_ends = self._stats.split(squared)
        sec_done = 0

        off = self.offset_db
        readings: list[LevelReading] = []
        for k, (count, i) in enumerate(zip(counts, ends, strict=True)):
            upto = int(np.searchsorted(sec_ends, i, side="right"))
            if upto > sec_done:
                self._stats.add(sec_levels[sec_done:upto])
                sec_done = upto
            l10, l50, l90 = self._stats.levels(off)
            min_ms = float(run_min[i])
            readings.append(
                LevelReading(
                    t=block.t0 + (i + 1) / block.sample_rate,
                    spl=power_db(float(ms[i]), off),
                    leq=power_db(float(cum_sum_sq[i]) / count, off),
                    lmax=power_db(float(run_max[i]), off),
                    lmin=power_db(min_ms, off) if math.isfinite(min_ms) else math.nan,
                    peak=power_db(float(run_abs[i]) ** 2, off),
                    weighting=self.weighting,
                    response=self.response,
                    elapsed_s=count / self.sample_rate,
                    interval_leq=power_db(iv_sum[k] / self._interval_samples, off),
                    interval_lmax=power_db(iv_max[k], off),
                    interval_lmin=power_db(iv_min[k], off)
                    if math.isfinite(iv_min[k])
                    else math.nan,
                    interval_peak=power_db(iv_abs[k] ** 2, off),
                    l10=l10,
                    l50=l50,
                    l90=l90,
                )
            )
        self._stats.add(sec_levels[sec_done:])
        if counts:
            self._next_reading_at = counts[-1] + self._interval_samples

        self._n_total = end
        self._sum_sq = float(cum_sum_sq[-1])
        self._max_ms = float(run_max[-1])
        self._min_ms = float(run_min[-1])
        self._max_abs = float(run_abs[-1])
        return readings
