"""임계치 알림 (CLAUDE.md 6절): 순간 레벨이 임계치를 유지 시간 이상 넘으면 알린다.

같은 소리가 임계치 근처에서 오르내릴 때 알림이 깜빡이지 않도록 해제는 임계치 - 히스테리시스
아래로 내려갈 때 한다. 시각·소리 표시는 UI가 맡는다.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from dbmeter.core.types import LevelReading

ALERT_HYSTERESIS_DB = 1.0


@dataclass(frozen=True, slots=True)
class AlertConfig:
    enabled: bool = False
    threshold_db: float = 85.0
    hold_s: float = 1.0  # 이 시간 이상 넘어야 알림 (0이면 즉시)
    hysteresis_db: float = ALERT_HYSTERESIS_DB


@dataclass(frozen=True, slots=True)
class AlertEvent:
    active: bool  # True: 시작, False: 해제
    t: float
    elapsed_s: float
    level_db: float  # 시작: 그 순간 레벨, 해제: 알림 동안 최대 레벨
    threshold_db: float
    duration_s: float = 0.0  # 해제 이벤트에서 알림 지속 시간


class LevelAlertMonitor:
    """Sink. 상태가 바뀔 때만 on_event를 호출한다."""

    def __init__(self, config: AlertConfig, on_event: Callable[[AlertEvent], None]) -> None:
        self._config = config
        self._on_event = on_event
        self._above_since: float | None = None
        self._active_since: float | None = None
        self._max_db = -math.inf

    @property
    def config(self) -> AlertConfig:
        return self._config

    @property
    def active(self) -> bool:
        return self._active_since is not None

    @property
    def max_db(self) -> float:
        """진행 중인 알림의 최대 레벨 (알림이 없으면 -inf)."""
        return self._max_db

    def update_config(self, config: AlertConfig, reading: LevelReading | None = None) -> None:
        """설정 변경. 꺼지면 진행 중인 알림을 해제한다."""
        self._config = config
        self._above_since = None
        if not config.enabled and self.active:
            self._end(reading)

    def reset(self) -> None:
        """측정 리셋·재시작: 상태를 지운다 (해제 이벤트 없이)."""
        self._above_since = None
        self._active_since = None
        self._max_db = -math.inf

    def on_reading(self, reading: LevelReading) -> None:
        cfg = self._config
        level = reading.spl
        if not cfg.enabled or math.isnan(level):
            return
        if self._active_since is not None:
            self._max_db = max(self._max_db, level)
            if level < cfg.threshold_db - cfg.hysteresis_db:
                self._end(reading)
            return
        if level < cfg.threshold_db:
            self._above_since = None
            return
        t = reading.elapsed_s
        if self._above_since is None or t < self._above_since:
            self._above_since = t
        if t - self._above_since >= cfg.hold_s - 1e-9:
            self._active_since = t
            self._max_db = level
            self._on_event(AlertEvent(True, reading.t, t, level, cfg.threshold_db))

    def _end(self, reading: LevelReading | None) -> None:
        since = self._active_since if self._active_since is not None else 0.0
        t = reading.elapsed_s if reading is not None else since
        event = AlertEvent(
            False,
            reading.t if reading is not None else math.nan,
            t,
            self._max_db,
            self._config.threshold_db,
            duration_s=max(0.0, t - since),
        )
        self._active_since = None
        self._above_since = None
        self._max_db = -math.inf
        self._on_event(event)
