"""소음 노출 도시미터 (CLAUDE.md 4절). 기준은 전략 객체(ExposureCriterion)로 분리한다.

허용 시간  T(L) = T_c / 2^((L - L_c)/q)          (q: 교환율)
노출량     D = 100 % · Σ Δt / T(L)   (L ≥ 문턱값인 시간만)
TWA        L_c + (q / log10 2) · log10(D / 100 %)
  - NIOSH REL (1998 Criteria): L_c 85 dBA, 8 h, q 3 dB, 문턱 80 dBA → TWA = 85 + 10·log10(D/100)
  - OSHA PEL (29 CFR 1910.95 부록 A): L_c 90 dBA, 8 h, q 5 dB, 문턱 90 dBA
    → TWA = 90 + 16.61·log10(D/100)
두 기준 모두 A 가중·Slow 응답 레벨을 쓰므로, 측정 화면의 가중치·응답 설정과 무관하게
도시미터는 내부에서 A/Slow를 따로 계산한다. 법적 효력이 있는 측정이 아니다.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from dbmeter.core.types import (
    POWER_FLOOR,
    AudioBlock,
    DoseReading,
    DoseResult,
    DoseStandard,
    Response,
    Weighting,
)
from dbmeter.dsp.time_weighting import ExponentialTimeWeighting
from dbmeter.dsp.weighting import WeightingFilter

Array = npt.NDArray[np.float64]

HOUR_S = 3600.0
REFERENCE_DURATION_S = 8 * HOUR_S


@dataclass(frozen=True, slots=True)
class ExposureCriterion:
    standard: DoseStandard
    criterion_db: float
    criterion_time_s: float
    exchange_rate_db: float
    threshold_db: float

    def allowed_time_s(self, level_db: float) -> float:
        """레벨 L에서 100 % 노출에 이르는 시간."""
        exponent = (level_db - self.criterion_db) / self.exchange_rate_db
        return float(self.criterion_time_s / 2.0**exponent)

    def dose_rates(self, level_db: Array) -> Array:
        """샘플별 노출 속도 (1/s). 문턱 미만은 0."""
        rate = (
            2.0 ** ((level_db - self.criterion_db) / self.exchange_rate_db) / self.criterion_time_s
        )
        return np.where(level_db >= self.threshold_db, rate, 0.0)

    def twa_db(self, dose_pct: float) -> float:
        if dose_pct <= 0:
            return math.nan
        return self.criterion_db + self.exchange_rate_db / math.log10(2.0) * math.log10(
            dose_pct / 100.0
        )


NIOSH = ExposureCriterion(DoseStandard.NIOSH, 85.0, REFERENCE_DURATION_S, 3.0, 80.0)
OSHA = ExposureCriterion(DoseStandard.OSHA, 90.0, REFERENCE_DURATION_S, 5.0, 90.0)
CRITERIA: dict[DoseStandard, ExposureCriterion] = {c.standard: c for c in (NIOSH, OSHA)}


def summarize(criterion: ExposureCriterion, dose_pct: float, elapsed_s: float) -> DoseResult:
    if elapsed_s > 0 and dose_pct > 0:
        projected = dose_pct * REFERENCE_DURATION_S / elapsed_s
        remaining = 0.0 if dose_pct >= 100.0 else elapsed_s * (100.0 - dose_pct) / dose_pct
    else:
        projected = 0.0
        remaining = math.inf
    return DoseResult(
        standard=criterion.standard,
        dose_pct=dose_pct,
        twa_db=criterion.twa_db(dose_pct),
        projected_pct=projected,
        remaining_s=remaining,
    )


class NoiseDosimeter:
    """블록을 받아 report_interval_s마다 DoseReading을 만든다 (A 가중·Slow 고정)."""

    def __init__(
        self,
        sample_rate: int,
        *,
        offset_db: float = 0.0,
        criteria: Sequence[ExposureCriterion] = (NIOSH, OSHA),
        report_interval_s: float = 1.0,
    ) -> None:
        self.sample_rate = sample_rate
        self.offset_db = offset_db
        self.criteria = tuple(criteria)
        self._weighting = WeightingFilter(Weighting.A, sample_rate)
        self._slow = ExponentialTimeWeighting(Response.SLOW, sample_rate)
        self._interval = max(1, round(report_interval_s * sample_rate))
        self.reset()

    def reset(self) -> None:
        self._weighting.reset()
        self._slow.reset()
        self._dose = np.zeros(len(self.criteria), dtype=np.float64)  # 비율 (1.0 = 100 %)
        self._sum_sq = 0.0
        self._n_total = 0
        self._next_at = self._interval

    def process(self, block: AudioBlock) -> list[DoseReading]:
        a = self._weighting.process(block).samples.astype(np.float64)
        n = len(a)
        if n == 0:
            return []
        sq = a * a
        ms = self._slow.process(sq)
        level = 10.0 * np.log10(np.maximum(ms, POWER_FLOOR)) + self.offset_db
        dt = 1.0 / self.sample_rate
        cum = (
            np.cumsum(np.stack([c.dose_rates(level) for c in self.criteria]) * dt, axis=1)
            + self._dose[:, None]
        )
        cum_sq = np.cumsum(sq) + self._sum_sq

        start = self._n_total
        counts = np.arange(self._next_at, start + n + 1, self._interval, dtype=np.int64)
        out: list[DoseReading] = []
        for c in counts:
            i = int(c - start - 1)
            elapsed = c / self.sample_rate
            out.append(
                DoseReading(
                    t=block.t0 + (i + 1) * dt,
                    elapsed_s=elapsed,
                    las_db=float(level[i]),
                    laeq_db=10.0 * math.log10(max(cum_sq[i] / c, POWER_FLOOR)) + self.offset_db,
                    results=tuple(
                        summarize(crit, float(cum[k, i]) * 100.0, elapsed)
                        for k, crit in enumerate(self.criteria)
                    ),
                )
            )
        if len(counts):
            self._next_at = int(counts[-1]) + self._interval
        self._dose = cum[:, -1].copy()
        self._sum_sq = float(cum_sq[-1])
        self._n_total = start + n
        return out
