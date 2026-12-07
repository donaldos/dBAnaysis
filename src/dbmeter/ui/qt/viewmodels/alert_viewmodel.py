"""임계치 알림 ViewModel: 설정 편집, 알림 상태, 이번 실행의 알림 기록.

판단은 도메인 객체(LevelAlertMonitor)가 메인 스레드에서 한다. 판독값이 10 Hz로만 들어오므로
부하가 없고, 설정을 바꾸면 측정을 다시 시작하지 않고 바로 적용된다.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import QObject, Signal, Slot

from dbmeter.app.alerts import AlertConfig, AlertEvent, LevelAlertMonitor
from dbmeter.core.types import LevelReading
from dbmeter.ui.qt.viewmodels.preferences import PreferenceStore

MAX_LOG = 200


@dataclass(frozen=True, slots=True)
class AlertLogEntry:
    started_at: datetime
    start_db: float
    max_db: float = float("nan")
    duration_s: float = float("nan")  # 진행 중이면 NaN


class AlertViewModel(QObject):
    changed = Signal()
    alert_started = Signal(object)  # AlertEvent (소리·상태 표시줄)

    def __init__(self, prefs: PreferenceStore, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._prefs = prefs
        s = prefs.settings
        self._sound = s.alert_sound
        self._monitor = LevelAlertMonitor(
            AlertConfig(s.alert_enabled, s.alert_threshold_db, s.alert_hold_s), self._on_event
        )
        self._log: deque[AlertLogEntry] = deque(maxlen=MAX_LOG)
        self._last: LevelReading | None = None

    # ------------------------------------------------------------ 입력
    @Slot(object)
    def on_reading(self, reading: LevelReading) -> None:
        self._last = reading
        self._monitor.on_reading(reading)

    @Slot(bool)
    def on_running_changed(self, running: bool) -> None:
        if running or self._monitor.active:
            self._close_active()
            self._monitor.reset()
            self.changed.emit()

    @Slot()
    def on_reset(self) -> None:
        self._close_active()
        self._monitor.reset()
        self.changed.emit()

    # ------------------------------------------------------------ 명령
    def set_enabled(self, enabled: bool) -> None:
        self._update(enabled=enabled)

    def set_threshold_db(self, value: float) -> None:
        self._update(threshold_db=value)

    def set_hold_s(self, value: float) -> None:
        self._update(hold_s=value)

    def set_sound(self, enabled: bool) -> None:
        self._sound = enabled
        self._prefs.set_preferences(alert_sound=enabled)
        self.changed.emit()

    def clear_log(self) -> None:
        active = self._log[-1] if self._monitor.active and self._log else None
        self._log.clear()
        if active is not None:
            self._log.append(active)
        self.changed.emit()

    # ------------------------------------------------------------ 표시 속성
    @property
    def config(self) -> AlertConfig:
        return self._monitor.config

    @property
    def sound(self) -> bool:
        return self._sound

    @property
    def active(self) -> bool:
        return self._monitor.active

    @property
    def log(self) -> list[AlertLogEntry]:
        """최근 것부터."""
        return list(reversed(self._log))

    # ------------------------------------------------------------ 내부
    def _update(self, **changes: float | bool) -> None:
        c = self._monitor.config
        new = AlertConfig(
            enabled=bool(changes.get("enabled", c.enabled)),
            threshold_db=float(changes.get("threshold_db", c.threshold_db)),
            hold_s=float(changes.get("hold_s", c.hold_s)),
            hysteresis_db=c.hysteresis_db,
        )
        if new == c:
            return
        self._monitor.update_config(new, self._last)
        self._prefs.set_preferences(
            alert_enabled=new.enabled,
            alert_threshold_db=new.threshold_db,
            alert_hold_s=new.hold_s,
        )
        self.changed.emit()

    def _on_event(self, event: AlertEvent) -> None:
        if event.active:
            self._log.append(AlertLogEntry(datetime.now().astimezone(), event.level_db))
            self.alert_started.emit(event)
        elif self._log:
            last = self._log.pop()
            self._log.append(
                AlertLogEntry(last.started_at, last.start_db, event.level_db, event.duration_s)
            )
        self.changed.emit()

    def _close_active(self) -> None:
        """측정이 멈추거나 다시 시작하면 진행 중이던 기록을 그 시점까지로 마감한다."""
        if self._monitor.active and self._log:
            last = self._log.pop()
            duration = (datetime.now().astimezone() - last.started_at).total_seconds()
            self._log.append(
                AlertLogEntry(last.started_at, last.start_db, self._monitor.max_db, duration)
            )
