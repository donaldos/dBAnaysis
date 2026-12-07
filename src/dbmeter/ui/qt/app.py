"""GUI 진입점: ViewModel·화면을 컨트롤러에 연결한다.

파이프라인·저장소 생성은 app.pipeline(Composition Root)에 위임한다.
"""

from __future__ import annotations

import logging
import sys
from datetime import UTC, datetime

from PySide6.QtWidgets import QApplication

from dbmeter.app.config import MeterSettings
from dbmeter.app.pipeline import create_pipeline
from dbmeter.app.services import AppServices
from dbmeter.ui import i18n
from dbmeter.ui.qt import theme
from dbmeter.ui.qt.controller import AppController, DeviceLister, PipelineFactory, _list_devices
from dbmeter.ui.qt.main_window import AskFn, MainWindow, _ask
from dbmeter.ui.qt.viewmodels.calibration_viewmodel import CalibrationViewModel
from dbmeter.ui.qt.viewmodels.history_viewmodel import HistoryViewModel
from dbmeter.ui.qt.viewmodels.meter_viewmodel import MeterViewModel
from dbmeter.ui.qt.viewmodels.settings_viewmodel import SettingsViewModel

logger = logging.getLogger(__name__)


def build_window(
    services: AppServices,
    settings: MeterSettings,
    *,
    pipeline_factory: PipelineFactory = create_pipeline,
    device_lister: DeviceLister = _list_devices,
    ask: AskFn = _ask,
) -> MainWindow:
    """컨트롤러·ViewModel·창을 만들고 연결한다 (테스트에서도 사용)."""
    i18n.set_language(settings.language)
    theme.apply(settings.theme)

    controller = AppController(
        services, settings, pipeline_factory=pipeline_factory, device_lister=device_lister
    )
    meter_vm = MeterViewModel(controller, settings)
    calibration_vm = CalibrationViewModel(controller, current_leq=lambda: meter_vm.leq)
    history_vm = HistoryViewModel(services.repository)
    settings_vm = SettingsViewModel(controller, data_dir=str(services.paths.data_dir))

    controller.reading.connect(meter_vm.on_reading)
    controller.error.connect(meter_vm.on_error)
    controller.running_changed.connect(meter_vm.on_running_changed)
    controller.input_silent.connect(meter_vm.on_input_silent)
    controller.setup_changed.connect(meter_vm.on_setup)
    controller.setup_changed.connect(calibration_vm.on_setup)
    controller.calibration_finished.connect(calibration_vm.on_calibration_finished)
    controller.session_saved.connect(history_vm.on_session_saved)

    window = MainWindow(controller, meter_vm, calibration_vm, history_vm, settings_vm, ask=ask)
    controller.setParent(window)
    history_vm.refresh()
    return window


def run_gui(services: AppServices, settings: MeterSettings, *, autostart: bool = True) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    assert isinstance(app, QApplication)
    app.setApplicationName("dbmeter")
    try:
        services.repository.recover_unfinished(datetime.now(UTC))
    except Exception:
        logger.exception("비정상 종료 세션 복구 실패")
    window = build_window(services, settings)
    window.show()
    if autostart:
        window.meter_vm.start()
    return app.exec()
