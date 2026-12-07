"""GUI 애플리케이션 컨트롤러: 처리 스레드 ↔ Qt 메인 스레드 경계.

- 측정·보정 세션을 시작·정지하고, 처리 스레드의 판독값·오류·종료를 Qt Signal로 넘긴다.
  (수신 ViewModel이 메인 스레드에 있으므로 Qt가 큐 연결로 전달한다)
- 보정 측정 중에는 일반 측정을 멈추고, 보정이 끝나면 이전 상태로 되돌린다.
- 측정에 영향을 주는 설정(장치·샘플레이트·단독 모드·기록)이 바뀌면 측정을 다시 시작한다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from dbmeter.app.calibration_run import CalibrationRun
from dbmeter.app.config import MeterSettings
from dbmeter.app.pipeline import MeasurementPipeline, create_pipeline
from dbmeter.app.services import AppServices, MeasurementSetup
from dbmeter.app.session import MeasurementSession
from dbmeter.calibration.calibrator import AutoCalibrationResult, AutoCalibrator, compute_offset
from dbmeter.calibration.profile import (
    CalibrationProfile,
    CalibrationReference,
    read_profile,
    write_profile,
)
from dbmeter.capture.devices import InputDeviceInfo
from dbmeter.core.errors import DbMeterError
from dbmeter.core.types import DoseReading, LevelReading, Response, SpectrumFrame, Weighting

logger = logging.getLogger(__name__)

PipelineFactory = Callable[[MeterSettings], MeasurementPipeline]
DeviceLister = Callable[[], list[InputDeviceInfo]]

# 바뀌면 측정을 다시 시작해야 하는 설정
_RESTART_FIELDS = ("source", "device", "sample_rate", "wasapi_exclusive", "record_sessions")


def _list_devices() -> list[InputDeviceInfo]:
    from dbmeter.capture.sounddevice_source import list_input_devices

    return list_input_devices()


class AppController(QObject):
    reading = Signal(object)  # LevelReading
    error = Signal(str)
    running_changed = Signal(bool)
    setup_changed = Signal(object)  # MeasurementSetup | None
    new_device = Signal(object)  # MeasurementSetup
    session_saved = Signal(int)
    calibration_finished = Signal(object)  # AutoCalibrationResult
    settings_changed = Signal(object)  # MeterSettings
    input_silent = Signal(bool)  # 마이크 입력이 완전히 0 (권한 차단 등)
    spectrum = Signal(object)  # SpectrumFrame
    dose = Signal(object)  # DoseReading
    measurement_reset = Signal()  # 사용자가 리셋함 (측정 시작은 running_changed(True))
    _session_ended = Signal(int)  # 내부: 처리 스레드 종료 (세션 세대 번호)

    def __init__(
        self,
        services: AppServices,
        settings: MeterSettings,
        *,
        pipeline_factory: PipelineFactory = create_pipeline,
        device_lister: DeviceLister = _list_devices,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._services = services
        self._settings = settings
        self._pipeline_factory = pipeline_factory
        self._device_lister = device_lister
        self._session = MeasurementSession(pipeline_factory)
        self._setup: MeasurementSetup | None = None
        self._run_weighting = settings.weighting
        self._run_response = settings.response
        self._calibration: CalibrationRun | None = None
        self._resume_after_calibration = False
        # 재시작 직후 이전 세션의 늦은 종료 신호가 '정지'로 표시되지 않도록 세대 번호로 구분
        self._generation = 0
        self._session_ended.connect(self._on_session_ended)

    # ------------------------------------------------------------ 상태
    @property
    def services(self) -> AppServices:
        return self._services

    @property
    def settings(self) -> MeterSettings:
        return self._settings

    @property
    def setup(self) -> MeasurementSetup | None:
        return self._setup

    @property
    def running(self) -> bool:
        return self._session.running

    @property
    def calibrating(self) -> bool:
        return self._calibration is not None and self._calibration.running

    # ------------------------------------------------------------ Sink (처리 스레드)
    def on_reading(self, reading: LevelReading) -> None:
        self.reading.emit(reading)

    def on_spectrum(self, frame: SpectrumFrame) -> None:
        self.spectrum.emit(frame)

    def on_dose(self, reading: DoseReading) -> None:
        self.dose.emit(reading)

    def _emit_error(self, exc: BaseException) -> None:
        self.error.emit(str(exc) or type(exc).__name__)

    def _on_session_ended(self, generation: int) -> None:  # 메인 스레드
        if generation == self._generation and not self.running:
            self.running_changed.emit(False)

    # ------------------------------------------------------------ 측정 (MeasurementController)
    def start(self, weighting: Weighting, response: Response) -> None:
        if self.running or self.calibrating:
            return
        self._run_weighting, self._run_response = weighting, response
        self._remember_choice(weighting, response)
        setup = self.refresh_setup()
        if setup is None:
            self.running_changed.emit(False)
            return
        if self._services.is_new_device(setup):
            self._settings = self._services.remember_device(self._settings, setup)
            self.new_device.emit(setup)
        self.input_silent.emit(False)
        sinks = [
            self,
            *self._services.input_check_sinks(setup, self.input_silent.emit),
            *self._services.recording_sinks(setup, self.session_saved.emit),
        ]
        self._generation += 1
        generation = self._generation
        try:
            self._session.start(
                # 화면 측정에서만 주파수 분석·도시미터를 붙인다 (보정 측정·CLI는 끔)
                setup.settings.model_copy(update={"analysis_enabled": True}),
                sinks,
                on_error=self._emit_error,
                on_finished=lambda: self._session_ended.emit(generation),
            )
        except Exception as exc:  # 소스 생성 실패 등
            logger.exception("측정 시작 실패")
            self._emit_error(exc)
            self.running_changed.emit(False)
            return
        self.running_changed.emit(True)

    def stop(self) -> None:
        was_running = self.running
        self._session.stop()
        if was_running:
            self.running_changed.emit(False)

    def reset(self) -> None:
        self._session.reset()
        self.measurement_reset.emit()

    def reconfigure(self, weighting: Weighting, response: Response) -> None:
        self._run_weighting, self._run_response = weighting, response
        self._remember_choice(weighting, response)
        self._session.reconfigure(weighting, response)

    def refresh_setup(self) -> MeasurementSetup | None:
        """현재 설정으로 장치·보정 상태를 확인한다 (측정을 시작하지 않음)."""
        settings = self._settings.model_copy(
            update={"weighting": self._run_weighting, "response": self._run_response}
        )
        try:
            setup = self._services.prepare(settings)
        except DbMeterError as exc:
            self._setup = None
            self._emit_error(exc)
            self.setup_changed.emit(None)
            return None
        self._setup = setup
        self.setup_changed.emit(setup)
        return setup

    # ------------------------------------------------------------ 보정
    def start_calibration(self, reference_db: float, duration_s: float) -> AutoCalibrator | None:
        """일반 측정을 멈추고 자동 보정 측정을 시작한다. 결과는 calibration_finished로 온다."""
        if self.calibrating:
            return None
        self._resume_after_calibration = self.running
        self.stop()
        setup = self.refresh_setup()
        if setup is None or not setup.is_device:
            self._resume()
            return None
        run = CalibrationRun(MeasurementSession(self._pipeline_factory))
        self._calibration = run

        def finished(result: AutoCalibrationResult) -> None:  # 처리 스레드
            self.calibration_finished.emit(result)

        try:
            return run.start(setup, reference_db, duration_s, on_finished=finished)
        except Exception as exc:
            self._emit_error(exc)
            self._calibration = None
            self._resume()
            return None

    def cancel_calibration(self) -> None:
        if self._calibration is not None:
            self._calibration.cancel()

    def end_calibration(self) -> None:
        """보정 결과 처리(저장/취소)가 끝나면 호출: 이전에 측정 중이었으면 다시 시작한다."""
        if self._calibration is not None:
            self._calibration.wait(2.0)
            self._calibration = None
        self._resume()

    def save_calibration(
        self, offset_db: float, reference: CalibrationReference
    ) -> CalibrationProfile:
        setup = self._require_device_setup()
        profile = self._services.save_calibration(setup, offset_db, reference)
        self._apply_new_calibration()
        return profile

    def apply_manual_calibration(
        self, measured_db: float, reference: CalibrationReference
    ) -> CalibrationProfile:
        """측정값·기준값으로 새 오프셋을 계산해 저장한다. 범위 밖이면 CalibrationError."""
        setup = self._require_device_setup()
        offset = compute_offset(setup.settings.offset_db, measured_db, reference.level_db)
        return self.save_calibration(offset, reference)

    def reset_calibration(self) -> bool:
        setup = self._require_device_setup()
        removed = self._services.reset_calibration(setup)
        self._apply_new_calibration()
        return removed

    def export_calibration(self, path: Path) -> None:
        setup = self._require_device_setup()
        if setup.profile is None:
            raise DbMeterError("현재 장치에 보정 프로필이 없다")
        write_profile(setup.profile, path)

    def import_calibration(self, path: Path) -> CalibrationProfile:
        setup = self._require_device_setup()
        profile = self._services.import_calibration(setup, read_profile(path))
        self._apply_new_calibration()
        return profile

    # ------------------------------------------------------------ 설정
    def list_devices(self) -> list[InputDeviceInfo]:
        try:
            return self._device_lister()
        except DbMeterError as exc:
            self._emit_error(exc)
            return []

    def apply_settings(self, new: MeterSettings) -> None:
        old = self._settings
        self._settings = new
        self._run_weighting, self._run_response = new.weighting, new.response
        self._services.save_settings(new)
        restart = self.running and any(getattr(old, f) != getattr(new, f) for f in _RESTART_FIELDS)
        if restart:
            self.stop()
            self.start(new.weighting, new.response)
        elif any(getattr(old, f) != getattr(new, f) for f in _RESTART_FIELDS):
            self.refresh_setup()
        self.settings_changed.emit(new)

    def set_preferences(self, **updates: Any) -> None:
        """측정에 영향 없는 화면 선택값(옥타브 표시, 노출 기준, 알림 등)을 바로 저장한다."""
        if all(getattr(self._settings, k) == v for k, v in updates.items()):
            return
        self._settings = self._settings.model_copy(update=updates)
        self._services.save_settings(self._settings)

    # ------------------------------------------------------------ 내부
    def _require_device_setup(self) -> MeasurementSetup:
        setup = self._setup or self.refresh_setup()
        if setup is None or not setup.is_device:
            raise DbMeterError("마이크 입력 장치만 보정할 수 있다")
        return setup

    def _apply_new_calibration(self) -> None:
        """보정값이 바뀌면 측정 세션을 새로 시작한다 (세션 기록의 offset이 일관되도록)."""
        was_running = self.running
        if was_running:
            self.stop()
        self.refresh_setup()
        if was_running:
            self.start(self._run_weighting, self._run_response)

    def _resume(self) -> None:
        if self._resume_after_calibration:
            self._resume_after_calibration = False
            self.start(self._run_weighting, self._run_response)

    def _remember_choice(self, weighting: Weighting, response: Response) -> None:
        if weighting is self._settings.weighting and response is self._settings.response:
            return
        self._settings = self._settings.model_copy(
            update={"weighting": weighting, "response": response}
        )
        self._services.save_settings(self._settings)
