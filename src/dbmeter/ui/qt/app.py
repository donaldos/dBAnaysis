"""GUI 진입점: Qt 객체를 연결한다. 파이프라인 생성은 app.pipeline(Composition Root)에 위임."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from dbmeter.app.config import MeterSettings
from dbmeter.app.session import MeasurementSession
from dbmeter.ui.qt import theme
from dbmeter.ui.qt.bridge import ReadingBridge, SessionController
from dbmeter.ui.qt.main_window import MainWindow
from dbmeter.ui.qt.viewmodels.meter_viewmodel import MeterViewModel


def _source_label(settings: MeterSettings) -> str:
    if settings.source == "file":
        return f"파일: {settings.input_file}"
    if settings.source == "synthetic":
        return "합성 신호"
    device = "기본 입력 장치" if settings.device is None else f"장치 {settings.device}"
    return f"{device}  ·  {settings.sample_rate} Hz  ·  offset {settings.offset_db:.1f} dB"


def run_gui(settings: MeterSettings, *, autostart: bool = True) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    assert isinstance(app, QApplication)
    app.setApplicationName("dbmeter")
    app.setStyleSheet(theme.STYLESHEET)

    bridge = ReadingBridge()
    controller = SessionController(MeasurementSession(), settings, bridge)
    vm = MeterViewModel(controller, settings)
    bridge.reading.connect(vm.on_reading)
    bridge.error.connect(vm.on_error)
    bridge.finished.connect(vm.on_finished)

    window = MainWindow(vm, _source_label(settings))
    window.show()
    if autostart:
        vm.start()
    return app.exec()
