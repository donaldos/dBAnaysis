"""자동 보정 실행: 별도 측정 세션(Z 가중·Fast)으로 교정기 신호를 측정한다.

보정 측정은 세션 기록 대상이 아니며, 끝나면 스스로 세션을 멈춘다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from dbmeter.app.services import MeasurementSetup
from dbmeter.app.session import MeasurementSession
from dbmeter.calibration.calibrator import (
    DEFAULT_DURATION_S,
    AutoCalibrationResult,
    AutoCalibrator,
)
from dbmeter.core.types import LevelReading, Response, Weighting

logger = logging.getLogger(__name__)


class _StopWhenDone:
    """Sink: calibrator에 판독값을 넘기고, 끝나면 세션 정지를 요청한다."""

    def __init__(self, calibrator: AutoCalibrator, session: MeasurementSession) -> None:
        self._cal = calibrator
        self._session = session

    def on_reading(self, reading: LevelReading) -> None:
        self._cal.on_reading(reading)
        if self._cal.result is not None:
            self._session.request_stop()


class CalibrationRun:
    def __init__(self, session: MeasurementSession | None = None) -> None:
        self._session = session if session is not None else MeasurementSession()
        self.calibrator: AutoCalibrator | None = None

    @property
    def running(self) -> bool:
        return self._session.running

    def start(
        self,
        setup: MeasurementSetup,
        reference_db: float,
        duration_s: float = DEFAULT_DURATION_S,
        on_finished: Callable[[AutoCalibrationResult], None] | None = None,
    ) -> AutoCalibrator:
        """보정 측정을 시작한다. on_finished는 처리 스레드에서 한 번 호출된다."""
        settings = setup.settings.model_copy(
            update={"weighting": Weighting.Z, "response": Response.FAST}
        )
        cal = AutoCalibrator(reference_db, settings.offset_db, duration_s=duration_s)
        self.calibrator = cal

        def on_error(exc: BaseException) -> None:
            cal.fail(f"측정 오류: {exc}")

        def finished() -> None:
            if cal.result is None:
                cal.fail("보정 측정이 중단되었다")
            result = cal.result
            if on_finished is not None and result is not None:
                on_finished(result)

        self._session.start(
            settings, [_StopWhenDone(cal, self._session)], on_error=on_error, on_finished=finished
        )
        return cal

    def cancel(self) -> None:
        if self.calibrator is not None:
            self.calibrator.fail("취소됨")
        self._session.stop()

    def wait(self, timeout_s: float | None = None) -> AutoCalibrationResult | None:
        if self.calibrator is None:
            return None
        self.calibrator.wait(timeout_s)
        self._session.wait(timeout_s)
        return self.calibrator.result
