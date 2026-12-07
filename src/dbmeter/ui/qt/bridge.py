"""처리 스레드 ↔ Qt 메인 스레드 경계.

ReadingBridge.on_reading은 처리 스레드에서 호출되며 Signal을 emit만 한다.
수신 객체가 메인 스레드에 있으므로 Qt가 큐 연결로 메인 스레드에 전달한다.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from dbmeter.app.config import MeterSettings
from dbmeter.app.session import MeasurementSession
from dbmeter.core.types import LevelReading, Response, Weighting


class ReadingBridge(QObject):
    """Sink 구현: 판독값·오류·종료를 Qt Signal로 넘긴다."""

    reading = Signal(object)
    error = Signal(str)
    finished = Signal()

    def on_reading(self, reading: LevelReading) -> None:
        self.reading.emit(reading)

    def emit_error(self, exc: BaseException) -> None:
        self.error.emit(str(exc) or type(exc).__name__)

    def emit_finished(self) -> None:
        self.finished.emit()


class SessionController:
    """MeasurementController 구현: MeasurementSession을 GUI 명령에 연결한다."""

    def __init__(
        self, session: MeasurementSession, settings: MeterSettings, bridge: ReadingBridge
    ) -> None:
        self._session = session
        self._settings = settings
        self._bridge = bridge

    def start(self, weighting: Weighting, response: Response) -> None:
        settings = self._settings.model_copy(update={"weighting": weighting, "response": response})
        try:
            self._session.start(
                settings,
                [self._bridge],
                on_error=self._bridge.emit_error,
                on_finished=self._bridge.emit_finished,
            )
        except Exception as exc:  # 장치 생성 실패 등 시작 단계 오류
            self._bridge.emit_error(exc)

    def stop(self) -> None:
        self._session.stop()

    def reset(self) -> None:
        self._session.reset()

    def reconfigure(self, weighting: Weighting, response: Response) -> None:
        self._session.reconfigure(weighting, response)
