"""통계 레벨 L10·L50·L90 (CLAUDE.md 4절: 1초 단위 값 기반).

LN은 측정 시간의 N %를 초과한 레벨이다. 1초 Leq(주파수 가중, 측정 시작 기준 1초 구간)를
모아 (100-N) 백분위수를 최근순위(nearest-rank) 방식으로 구한다.

긴 측정에서도 메모리가 늘지 않도록 0.1 dB 간격 히스토그램에 누적한다(양자화 ±0.05 dB).
값은 디지털 단위(dBFS)로 보관하고 출력할 때 보정 오프셋을 더한다.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
import numpy.typing as npt

from dbmeter.core.types import POWER_FLOOR

Array = npt.NDArray[np.float64]

EXCEEDANCE_PERCENTS: tuple[int, ...] = (10, 50, 90)
STATS_PERIOD_S = 1.0
RESOLUTION_DB = 0.1
# dBFS 범위: 하한은 POWER_FLOOR(-200 dBFS), 상한은 풀스케일 위 여유
_MIN_DBFS = -200.0
_MAX_DBFS = 20.0


def percentile_level(levels_db: Sequence[float] | Array, exceeded_percent: float) -> float:
    """레벨 목록에서 LN (N = exceeded_percent). 값이 없으면 NaN."""
    arr = np.asarray(levels_db, dtype=np.float64)
    arr = np.sort(arr[np.isfinite(arr)])
    if arr.size == 0:
        return math.nan
    rank = max(1, math.ceil((100.0 - exceeded_percent) / 100.0 * arr.size))
    return float(arr[rank - 1])


class StatisticalLevels:
    """1초 레벨 히스토그램.

    블록을 1초 경계로 나누는 일과 누적을 분리해 판독 시점을 정확히 맞춘다.
    """

    def __init__(self, sample_rate: int, period_s: float = STATS_PERIOD_S) -> None:
        self.period_samples = max(1, round(period_s * sample_rate))
        self._bins = round((_MAX_DBFS - _MIN_DBFS) / RESOLUTION_DB) + 1
        self.reset()

    def reset(self) -> None:
        self._hist = np.zeros(self._bins, dtype=np.int64)
        self._count = 0
        self._acc_sum = 0.0
        self._acc_n = 0
        self._cache: tuple[int, tuple[float, ...]] | None = None

    @property
    def count(self) -> int:
        """누적된 1초 값 개수."""
        return self._count

    def split(self, squared: Array) -> tuple[Array, npt.NDArray[np.int64]]:
        """블록(가중 신호의 제곱)을 1초 경계로 나눈다.

        반환: (완료된 1초 레벨 dBFS, 블록 내 끝 인덱스).

        미완성 구간은 다음 블록으로 이월한다. 반환값은 add()로 누적한다.
        """
        p = self.period_samples
        n = len(squared)
        need = p - self._acc_n
        if n < need:
            self._acc_sum += float(np.sum(squared))
            self._acc_n += n
            return np.empty(0, dtype=np.float64), np.empty(0, dtype=np.int64)
        first = self._acc_sum + float(np.sum(squared[:need]))
        rest = squared[need:]
        full = len(rest) // p
        sums = np.concatenate(([first], rest[: full * p].reshape(full, p).sum(axis=1)))
        tail = rest[full * p :]
        self._acc_sum = float(np.sum(tail))
        self._acc_n = len(tail)
        ends = need - 1 + p * np.arange(full + 1, dtype=np.int64)
        levels = 10.0 * np.log10(np.maximum(sums / p, POWER_FLOOR))
        return levels, ends

    def add(self, levels_dbfs: Array) -> None:
        if levels_dbfs.size == 0:
            return
        idx = np.clip(
            np.rint((levels_dbfs - _MIN_DBFS) / RESOLUTION_DB).astype(np.int64), 0, self._bins - 1
        )
        self._hist += np.bincount(idx, minlength=self._bins)
        self._count += int(levels_dbfs.size)

    def levels(self, offset_db: float) -> tuple[float, ...]:
        """(L10, L50, L90) dB. 1초 값이 없으면 NaN."""
        if self._count == 0:
            return tuple(math.nan for _ in EXCEEDANCE_PERCENTS)
        if self._cache is None or self._cache[0] != self._count:
            cdf = np.cumsum(self._hist)
            out: list[float] = []
            for n in EXCEEDANCE_PERCENTS:
                rank = max(1, math.ceil((100.0 - n) / 100.0 * self._count))
                b = int(np.searchsorted(cdf, rank))
                out.append(_MIN_DBFS + b * RESOLUTION_DB)
            self._cache = (self._count, tuple(out))
        return tuple(v + offset_db for v in self._cache[1])
