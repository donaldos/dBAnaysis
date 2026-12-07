"""보정 화면 ViewModel."""

from __future__ import annotations

import math
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError
from PySide6.QtCore import QObject, QTimer, Signal, Slot

from dbmeter.app.services import MeasurementSetup
from dbmeter.calibration.calibrator import (
    CALIBRATOR_LEVELS_DB,
    DEFAULT_DURATION_S,
    AutoCalibrationResult,
    AutoCalibrator,
)
from dbmeter.calibration.profile import CalibrationProfile, CalibrationReference, ReferenceKind
from dbmeter.core.errors import DbMeterError
from dbmeter.ui.i18n import tr

DURATIONS_S: tuple[float, ...] = (3.0, 5.0, 10.0)


class CalibrationController(Protocol):
    @property
    def setup(self) -> MeasurementSetup | None: ...

    def refresh_setup(self) -> MeasurementSetup | None: ...

    def start_calibration(
        self, reference_db: float, duration_s: float
    ) -> AutoCalibrator | None: ...

    def cancel_calibration(self) -> None: ...

    def end_calibration(self) -> None: ...

    def save_calibration(
        self, offset_db: float, reference: CalibrationReference
    ) -> CalibrationProfile: ...

    def apply_manual_calibration(
        self, measured_db: float, reference: CalibrationReference
    ) -> CalibrationProfile: ...

    def reset_calibration(self) -> bool: ...

    def export_calibration(self, path: Path) -> None: ...

    def import_calibration(self, path: Path) -> CalibrationProfile: ...


class AutoState(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    DONE = "done"  # 결과 확인 대기 (성공이면 저장/취소 선택)


class CalibrationViewModel(QObject):
    changed = Signal()
    message = Signal(str)
    error = Signal(str)

    def __init__(
        self,
        controller: CalibrationController,
        current_leq: Callable[[], float],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._current_leq = current_leq
        self._setup: MeasurementSetup | None = controller.setup
        self._state = AutoState.IDLE
        self._calibrator: AutoCalibrator | None = None
        self._result: AutoCalibrationResult | None = None
        self._progress = 0.0
        self.reference_db = CALIBRATOR_LEVELS_DB[0]
        self.duration_s = DEFAULT_DURATION_S
        self.auto_description = ""
        self.manual_measured_db = math.nan
        self.manual_reference_db = math.nan
        self.manual_description = ""
        self._poll = QTimer(self)
        self._poll.setInterval(100)
        self._poll.timeout.connect(self._update_progress)

    # ------------------------------------------------------------ 표시 속성
    @property
    def setup(self) -> MeasurementSetup | None:
        return self._setup

    @property
    def can_calibrate(self) -> bool:
        return self._setup is not None and self._setup.is_device

    @property
    def profile(self) -> CalibrationProfile | None:
        return self._setup.profile if self._setup is not None else None

    @property
    def state(self) -> AutoState:
        return self._state

    @property
    def progress(self) -> float:
        return self._progress

    @property
    def result(self) -> AutoCalibrationResult | None:
        return self._result

    def status_text(self) -> str:
        s = self._setup
        if s is None or not s.is_device:
            return tr("cal.not_device")
        p = s.profile
        if p is None:
            return tr("cal.none", offset=s.settings.offset_db)
        return tr(
            "cal.profile",
            offset=p.offset_db,
            kind=tr(f"cal.kind.{p.reference.kind.value}"),
            level=p.reference.level_db,
            date=p.created_at.astimezone().strftime("%Y-%m-%d %H:%M"),
        )

    def result_text(self) -> str:
        r = self._result
        if r is None:
            return ""
        if not r.succeeded:
            return tr("cal.auto.failed", msg=r.message)
        return tr(
            "cal.auto.result",
            measured=r.measured_db,
            stddev=r.stddev_db,
            correction=r.correction_db,
            offset=r.new_offset_db,
        )

    # ------------------------------------------------------------ 입력
    @Slot(object)
    def on_setup(self, setup: MeasurementSetup | None) -> None:
        self._setup = setup
        self.changed.emit()

    @Slot(object)
    def on_calibration_finished(self, result: AutoCalibrationResult) -> None:
        self._poll.stop()
        self._calibrator = None
        self._result = result
        self._progress = 1.0 if result.succeeded else self._progress
        self._state = AutoState.DONE
        if not result.succeeded:
            self._controller.end_calibration()  # 실패: 바로 이전 측정 상태로 복귀
        self.changed.emit()

    # ------------------------------------------------------------ 자동 보정
    def start_auto(self) -> None:
        if self._state is AutoState.RUNNING:
            return
        cal = self._controller.start_calibration(self.reference_db, self.duration_s)
        if cal is None:
            self.error.emit(tr("cal.not_device"))
            return
        self._calibrator = cal
        self._result = None
        self._progress = 0.0
        self._state = AutoState.RUNNING
        self._poll.start()
        self.changed.emit()

    def cancel_auto(self) -> None:
        if self._state is AutoState.RUNNING:
            self._controller.cancel_calibration()

    def save_auto(self) -> None:
        r = self._result
        if r is None or not r.succeeded:
            return
        ref = CalibrationReference(
            kind=ReferenceKind.CALIBRATOR,
            level_db=r.reference_db,
            description=self.auto_description,
        )
        try:
            profile = self._controller.save_calibration(r.new_offset_db, ref)
        except (DbMeterError, ValidationError) as exc:
            self.error.emit(str(exc))
            return
        finally:
            self._finish_auto()
        self.message.emit(tr("cal.saved", offset=profile.offset_db))

    def discard_auto(self) -> None:
        if self._state is AutoState.DONE and self._result is not None and self._result.succeeded:
            self._finish_auto()

    def _finish_auto(self) -> None:
        self._controller.end_calibration()
        self._state = AutoState.IDLE
        self._result = None
        self._progress = 0.0
        self.changed.emit()

    def _update_progress(self) -> None:
        if self._calibrator is not None:
            self._progress = self._calibrator.progress
            self.changed.emit()

    # ------------------------------------------------------------ 수동 보정
    def fill_current_leq(self) -> None:
        self.manual_measured_db = self._current_leq()
        self.changed.emit()

    def apply_manual(self) -> None:
        if math.isnan(self.manual_measured_db) or math.isnan(self.manual_reference_db):
            self.error.emit(tr("cal.manual.help"))
            return
        ref = CalibrationReference(
            kind=ReferenceKind.REFERENCE_METER,
            level_db=self.manual_reference_db,
            description=self.manual_description,
        )
        try:
            profile = self._controller.apply_manual_calibration(self.manual_measured_db, ref)
        except (DbMeterError, ValidationError) as exc:
            self.error.emit(str(exc))
            return
        self.manual_measured_db = math.nan
        self.manual_reference_db = math.nan
        self.message.emit(tr("cal.saved", offset=profile.offset_db))
        self.changed.emit()

    # ------------------------------------------------------------ 프로필
    def reset_profile(self) -> None:
        try:
            self._controller.reset_calibration()
        except DbMeterError as exc:
            self.error.emit(str(exc))
            return
        self.message.emit(tr("cal.reset_done"))

    def export_profile(self, path: Path) -> None:
        try:
            self._controller.export_calibration(path)
        except (DbMeterError, OSError) as exc:
            self.error.emit(str(exc))
            return
        self.message.emit(tr("cal.exported", path=path))

    def import_profile(self, path: Path) -> None:
        try:
            profile = self._controller.import_calibration(path)
        except (DbMeterError, ValidationError, ValueError, OSError) as exc:
            self.error.emit(str(exc))
            return
        self.message.emit(tr("cal.imported", offset=profile.offset_db))
