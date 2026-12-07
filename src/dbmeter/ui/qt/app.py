"""GUI 진입점: ViewModel·화면을 컨트롤러에 연결한다.

파이프라인·저장소 생성은 app.pipeline(Composition Root)에 위임한다.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from dbmeter.app.config import MeterSettings
from dbmeter.app.pipeline import create_pipeline
from dbmeter.app.services import AppServices
from dbmeter.ui import i18n
from dbmeter.ui.qt import theme
from dbmeter.ui.qt.controller import AppController, DeviceLister, PipelineFactory, _list_devices
from dbmeter.ui.qt.main_window import AskFn, MainWindow, ViewModels, _ask
from dbmeter.ui.qt.viewmodels.alert_viewmodel import AlertViewModel
from dbmeter.ui.qt.viewmodels.calibration_viewmodel import CalibrationViewModel
from dbmeter.ui.qt.viewmodels.dosimeter_viewmodel import DosimeterViewModel
from dbmeter.ui.qt.viewmodels.history_viewmodel import HistoryViewModel
from dbmeter.ui.qt.viewmodels.meter_viewmodel import MeterViewModel
from dbmeter.ui.qt.viewmodels.settings_viewmodel import SettingsViewModel
from dbmeter.ui.qt.viewmodels.spectrum_viewmodel import SpectrogramViewModel, SpectrumViewModel

logger = logging.getLogger(__name__)

APP_ICON = Path(__file__).parent / "resources" / "dbmeter.png"  # scripts/make_icons.py로 생성


def build_window(
    services: AppServices,
    settings: MeterSettings,
    *,
    pipeline_factory: PipelineFactory = create_pipeline,
    device_lister: DeviceLister = _list_devices,
    ask: AskFn = _ask,
    beep: Callable[[], None] | None = None,
) -> MainWindow:
    """컨트롤러·ViewModel·창을 만들고 연결한다 (테스트에서도 사용)."""
    i18n.set_language(settings.language)
    theme.apply(settings.theme)

    controller = AppController(
        services, settings, pipeline_factory=pipeline_factory, device_lister=device_lister
    )
    meter_vm = MeterViewModel(controller, settings)
    vms = ViewModels(
        meter=meter_vm,
        calibration=CalibrationViewModel(controller, current_leq=lambda: meter_vm.leq),
        history=HistoryViewModel(services.repository),
        settings=SettingsViewModel(controller, data_dir=str(services.paths.data_dir)),
        spectrum=SpectrumViewModel(controller, settings),
        spectrogram=SpectrogramViewModel(settings),
        dosimeter=DosimeterViewModel(controller),
        alert=AlertViewModel(controller),
    )

    controller.reading.connect(meter_vm.on_reading)
    controller.reading.connect(vms.alert.on_reading)
    controller.spectrum.connect(vms.spectrum.on_spectrum)
    controller.spectrum.connect(vms.spectrogram.on_spectrum)
    controller.dose.connect(vms.dosimeter.on_dose)
    controller.error.connect(meter_vm.on_error)
    for vm in (meter_vm, vms.spectrum, vms.spectrogram, vms.dosimeter, vms.alert):
        controller.running_changed.connect(vm.on_running_changed)
    for clear in (
        vms.spectrum.clear,
        vms.spectrogram.clear,
        vms.dosimeter.clear,
        vms.alert.on_reset,
    ):
        controller.measurement_reset.connect(clear)
    controller.input_silent.connect(meter_vm.on_input_silent)
    controller.setup_changed.connect(meter_vm.on_setup)
    controller.setup_changed.connect(vms.calibration.on_setup)
    controller.calibration_finished.connect(vms.calibration.on_calibration_finished)
    controller.session_saved.connect(vms.history.on_session_saved)

    window = MainWindow(controller, vms, ask=ask, **({"beep": beep} if beep is not None else {}))
    controller.setParent(window)
    vms.history.refresh()
    return window


def run_gui(services: AppServices, settings: MeterSettings, *, autostart: bool = True) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    assert isinstance(app, QApplication)
    app.setApplicationName("dbmeter")
    if APP_ICON.is_file():
        app.setWindowIcon(QIcon(str(APP_ICON)))
    try:
        services.repository.recover_unfinished(datetime.now(UTC))
    except Exception:
        logger.exception("비정상 종료 세션 복구 실패")
    window = build_window(services, settings)
    window.show()
    if autostart:
        window.meter_vm.start()
    return app.exec()
