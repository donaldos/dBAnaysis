"""SessionRecorder: 판독값을 1초 요약으로 모아 저장소에 기록하는 Sink.

- 1초 Leq는 판독 구간 Leq(interval_leq)의 시간 가중 에너지 평균이다. 누적 Leq의 차분으로
  계산하면 긴 세션 뒤의 조용한 구간에서 소거 오차가 생기므로 쓰지 않는다.
- Lmax/Lmin/Peak는 판독값의 구간 통계(interval_*)를 1초 단위로 다시 집계한다.
- 가중치·응답이 바뀌거나 미터가 리셋되면(경과 시간 감소) 현재 세션을 마감하고 새 세션을 연다.
- 저장소 쓰기는 flush_every_s마다 모아서 한다. 저장 오류가 나도 측정은 계속한다.

on_reading/close는 처리 스레드에서 호출된다.
"""

from __future__ import annotations

import dataclasses
import logging
import math
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from dbmeter.core.types import LevelReading
from dbmeter.storage.models import SecondSummary, SessionMeta, SessionStats
from dbmeter.storage.repository import SessionRepository

logger = logging.getLogger(__name__)

_EPS_S = 1e-6


class _SecondAggregator:
    """판독값을 1초 구간 요약으로 모은다."""

    def __init__(self) -> None:
        self._prev_elapsed = 0.0  # 직전 마감 시점
        self._last_elapsed = 0.0  # 직전 판독 시점
        self._energy_time = 0.0  # Σ 10^(interval_leq/10)·구간 길이 (현재 초)
        self._second = 0
        self._lmax = -math.inf
        self._lmin = math.inf
        self._peak = -math.inf
        self._last: LevelReading | None = None

    def add(self, r: LevelReading) -> SecondSummary | None:
        self._last = r
        dur = r.elapsed_s - self._last_elapsed
        self._last_elapsed = r.elapsed_s
        if dur > 0 and not math.isnan(r.interval_leq):
            self._energy_time += 10.0 ** (r.interval_leq / 10.0) * dur
        self._lmax = max(self._lmax, r.interval_lmax)
        if not math.isnan(r.interval_lmin):
            self._lmin = min(self._lmin, r.interval_lmin)
        self._peak = max(self._peak, r.interval_peak)
        if r.elapsed_s + _EPS_S >= self._second + 1:
            return self._close(r)
        return None

    def flush_partial(self) -> SecondSummary | None:
        """마지막 불완전한 초를 마감한다 (세션 종료 시)."""
        r = self._last
        if r is None or r.elapsed_s <= self._prev_elapsed + _EPS_S:
            return None
        return self._close(r)

    def _close(self, r: LevelReading) -> SecondSummary:
        span = r.elapsed_s - self._prev_elapsed
        energy = self._energy_time
        leq = 10.0 * math.log10(energy / span) if energy > 0 and span > 0 else math.nan
        summary = SecondSummary(
            second=self._second,
            leq=leq,
            lmax=self._lmax if math.isfinite(self._lmax) else math.nan,
            lmin=self._lmin if math.isfinite(self._lmin) else math.nan,
            peak=self._peak if math.isfinite(self._peak) else math.nan,
        )
        self._prev_elapsed = r.elapsed_s
        self._energy_time = 0.0
        self._second += 1
        self._lmax, self._lmin, self._peak = -math.inf, math.inf, -math.inf
        return summary


class SessionRecorder:
    """Sink + close(). 세션 하나 또는 (재설정 시) 여러 개를 기록한다."""

    def __init__(
        self,
        repository: SessionRepository,
        base_meta: SessionMeta,
        *,
        flush_every_s: int = 5,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        on_session_finished: Callable[[int], None] | None = None,
    ) -> None:
        self._repo = repository
        self._base_meta = base_meta
        self._flush_every = max(1, flush_every_s)
        self._clock = clock
        self._on_finished = on_session_finished
        self._session_id: int | None = None
        self._agg = _SecondAggregator()
        self._pending: list[SecondSummary] = []
        self._last: LevelReading | None = None
        self._failed = False
        self.session_ids: list[int] = []

    @property
    def current_session_id(self) -> int | None:
        return self._session_id

    def on_reading(self, reading: LevelReading) -> None:
        if self._failed:
            return
        try:
            last = self._last
            if last is not None and (
                reading.weighting is not last.weighting
                or reading.response is not last.response
                or reading.elapsed_s < last.elapsed_s
            ):
                self._finish()
            if self._session_id is None:
                self._start(reading)
            self._last = reading
            summary = self._agg.add(reading)
            if summary is not None:
                self._pending.append(summary)
                if len(self._pending) >= self._flush_every:
                    self._flush()
        except Exception:
            logger.exception("세션 기록 실패: 이후 기록을 중단하고 측정은 계속한다")
            self._failed = True

    def close(self) -> None:
        if self._failed:
            return
        try:
            self._finish()
        except Exception:
            logger.exception("세션 마감 실패")
            self._failed = True

    # ------------------------------------------------------------ 내부
    def _start(self, reading: LevelReading) -> None:
        started = self._clock() - timedelta(seconds=reading.elapsed_s)
        meta = dataclasses.replace(
            self._base_meta,
            started_at=started,
            weighting=reading.weighting,
            response=reading.response,
        )
        self._session_id = self._repo.create_session(meta)
        self.session_ids.append(self._session_id)
        self._agg = _SecondAggregator()

    def _flush(self) -> None:
        if self._session_id is not None and self._pending:
            self._repo.add_summaries(self._session_id, self._pending)
            self._pending = []

    def _finish(self) -> None:
        if self._session_id is None:
            return
        partial = self._agg.flush_partial()
        if partial is not None:
            self._pending.append(partial)
        self._flush()
        last = self._last
        if last is not None:
            stats = SessionStats(
                duration_s=last.elapsed_s,
                leq=last.leq,
                lmax=last.lmax,
                lmin=last.lmin,
                peak=last.peak,
            )
        else:
            stats = SessionStats(0.0, math.nan, math.nan, math.nan, math.nan)
        sid = self._session_id
        self._repo.finish_session(sid, self._clock(), stats)
        self._session_id = None
        self._last = None
        if self._on_finished is not None:
            self._on_finished(sid)
