"""메인 계기판 ViewModel.

판독값은 측정 주기(기본 10 Hz)로 들어오지만 화면 변경 알림(changed)은 UI 갱신 주기
타이머에서만 발생한다(CLAUDE.md 3.4: UI 갱신 주기와 측정 주기 분리).
"""

from __future__ import annotations

import math
from collections import deque
from enum import StrEnum
from typing import Protocol

import numpy as np
import numpy.typing as npt
from PySide6.QtCore import QObject, QTimer, Signal, Slot

from dbmeter.app.config import MeterSettings
from dbmeter.core.types import LevelReading, Response, Weighting

CHART_WINDOWS_S: tuple[int, ...] = (30, 60, 300)


class Zone(StrEnum):
    SAFE = "safe"
    WARN = "warn"
    DANGER = "danger"


class MeasurementController(Protocol):
    """ViewModel이 측정을 제어하는 인터페이스 (구현: SessionController)."""

    def start(self, weighting: Weighting, response: Response) -> None: ...

    def stop(self) -> None: ...

    def reset(self) -> None: ...

    def reconfigure(self, weighting: Weighting, response: Response) -> None: ...


class MeterViewModel(QObject):
    changed = Signal()
    error_occurred = Signal(str)

    def __init__(
        self,
        controller: MeasurementController,
        settings: MeterSettings,
        parent: QObject | None = None,
        *,
        auto_refresh: bool = True,
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._settings = settings
        self._weighting = settings.weighting
        self._response = settings.response
        self._running = False
        self._peak_hold = False
        self._chart_window_s = CHART_WINDOWS_S[0]
        self._latest: LevelReading | None = None
        self._held_db = math.nan
        self._error = ""
        self._dirty = False
        maxlen = math.ceil(settings.history_s / settings.reading_interval_s) + 1
        self._hist_t: deque[float] = deque(maxlen=maxlen)
        self._hist_db: deque[float] = deque(maxlen=maxlen)

        self._timer = QTimer(self)
        self._timer.setInterval(round(1000.0 / settings.ui_refresh_hz))
        self._timer.timeout.connect(self.flush)
        if auto_refresh:
            self._timer.start()

    # ------------------------------------------------------------ 입력 (메인 스레드)
    @Slot(object)
    def on_reading(self, reading: LevelReading) -> None:
        # 재설정 직후 처리 스레드에 남아 있던 이전 설정의 판독값은 버린다
        if reading.weighting is not self._weighting or reading.response is not self._response:
            return
        self._latest = reading
        self._hist_t.append(reading.t)
        self._hist_db.append(reading.spl)
        if self._peak_hold and (math.isnan(self._held_db) or reading.spl > self._held_db):
            self._held_db = reading.spl
        self._dirty = True

    @Slot(str)
    def on_error(self, message: str) -> None:
        self._error = message
        self._running = False
        self.error_occurred.emit(message)
        self._notify()

    @Slot()
    def on_finished(self) -> None:
        """처리 스레드가 끝남(파일 끝, 오류)."""
        if self._running:
            self._running = False
            self._notify()

    @Slot()
    def flush(self) -> None:
        """UI 갱신 주기마다 호출: 변경이 있으면 changed를 발생시킨다."""
        if self._dirty:
            self._dirty = False
            self.changed.emit()

    # ------------------------------------------------------------ 명령
    def start(self) -> None:
        if self._running:
            return
        self._clear()
        self._error = ""
        self._running = True
        self._controller.start(self._weighting, self._response)
        self._notify()

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self._controller.stop()
        self._notify()

    def toggle_running(self) -> None:
        if self._running:
            self.stop()
        else:
            self.start()

    def reset(self) -> None:
        self._clear()
        if self._running:
            self._controller.reset()
        self._notify()

    def set_weighting(self, weighting: Weighting) -> None:
        if weighting is self._weighting:
            return
        self._weighting = weighting
        self._reconfigure()

    def set_response(self, response: Response) -> None:
        if response is self._response:
            return
        self._response = response
        self._reconfigure()

    def set_peak_hold(self, enabled: bool) -> None:
        self._peak_hold = enabled
        self._held_db = self._latest.spl if (enabled and self._latest is not None) else math.nan
        self._notify()

    def set_chart_window_s(self, window_s: int) -> None:
        if window_s not in CHART_WINDOWS_S:
            raise ValueError(f"차트 구간은 {CHART_WINDOWS_S} 중 하나")
        self._chart_window_s = window_s
        self._notify()

    # ------------------------------------------------------------ 표시 속성
    @property
    def settings(self) -> MeterSettings:
        return self._settings

    @property
    def running(self) -> bool:
        return self._running

    @property
    def weighting(self) -> Weighting:
        return self._weighting

    @property
    def response(self) -> Response:
        return self._response

    @property
    def peak_hold(self) -> bool:
        return self._peak_hold

    @property
    def chart_window_s(self) -> int:
        return self._chart_window_s

    @property
    def error(self) -> str:
        return self._error

    @property
    def unit_label(self) -> str:
        return f"dB({self._weighting.value})"

    @property
    def spl(self) -> float:
        return self._display(self._latest.spl if self._latest else math.nan)

    @property
    def leq(self) -> float:
        return self._display(self._latest.leq if self._latest else math.nan)

    @property
    def lmax(self) -> float:
        return self._display(self._latest.lmax if self._latest else math.nan)

    @property
    def lmin(self) -> float:
        return self._display(self._latest.lmin if self._latest else math.nan)

    @property
    def peak(self) -> float:
        return self._display(self._latest.peak if self._latest else math.nan)

    @property
    def held(self) -> float:
        return self._display(self._held_db) if self._peak_hold else math.nan

    @property
    def elapsed_s(self) -> float:
        return self._latest.elapsed_s if self._latest else 0.0

    @property
    def zone(self) -> Zone:
        return self.zone_of(self.spl)

    def zone_of(self, level_db: float) -> Zone:
        if not math.isnan(level_db):
            if level_db >= self._settings.zone_danger_db:
                return Zone.DANGER
            if level_db >= self._settings.zone_warn_db:
                return Zone.WARN
        return Zone.SAFE

    def chart_data(self) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        """차트 구간 안의 (상대 시각 s ≤ 0, 레벨 dB)."""
        if not self._hist_t:
            empty = np.empty(0, dtype=np.float64)
            return empty, empty
        t = np.fromiter(self._hist_t, dtype=np.float64, count=len(self._hist_t))
        y = np.fromiter(self._hist_db, dtype=np.float64, count=len(self._hist_db))
        x = t - t[-1]
        mask = x >= -self._chart_window_s
        return x[mask], np.maximum(y[mask], self._settings.display_floor_db)

    @staticmethod
    def format_db(value: float) -> str:
        return "--.-" if math.isnan(value) else f"{value:.1f}"

    # ------------------------------------------------------------ 내부
    def _display(self, value: float) -> float:
        return value if math.isnan(value) else max(value, self._settings.display_floor_db)

    def _clear(self) -> None:
        self._latest = None
        self._held_db = math.nan
        self._hist_t.clear()
        self._hist_db.clear()

    def _reconfigure(self) -> None:
        self._clear()
        if self._running:
            self._controller.reconfigure(self._weighting, self._response)
        self._notify()

    def _notify(self) -> None:
        """명령·오류 등 사용자 동작 결과는 타이머를 기다리지 않고 즉시 알린다."""
        self._dirty = False
        self.changed.emit()
