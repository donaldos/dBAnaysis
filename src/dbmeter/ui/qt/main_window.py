"""메인 창: 측정·분석·기록·보정·알림·설정 탭과 상태 표시줄."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QMessageBox,
    QTabWidget,
    QWidget,
)

from dbmeter.app.alerts import AlertEvent
from dbmeter.app.config import MeterSettings
from dbmeter.app.services import MeasurementSetup
from dbmeter.ui.i18n import tr
from dbmeter.ui.qt import theme
from dbmeter.ui.qt.controller import AppController
from dbmeter.ui.qt.pages.alert_page import AlertPage
from dbmeter.ui.qt.pages.calibration_page import CalibrationPage
from dbmeter.ui.qt.pages.dosimeter_page import DosimeterPage
from dbmeter.ui.qt.pages.history_page import HistoryPage
from dbmeter.ui.qt.pages.meter_page import MeterPage
from dbmeter.ui.qt.pages.settings_page import SettingsPage
from dbmeter.ui.qt.pages.spectrum_page import SpectrogramPage, SpectrumPage
from dbmeter.ui.qt.viewmodels.alert_viewmodel import AlertViewModel
from dbmeter.ui.qt.viewmodels.calibration_viewmodel import CalibrationViewModel
from dbmeter.ui.qt.viewmodels.dosimeter_viewmodel import DosimeterViewModel
from dbmeter.ui.qt.viewmodels.history_viewmodel import HistoryViewModel
from dbmeter.ui.qt.viewmodels.meter_viewmodel import MeterViewModel
from dbmeter.ui.qt.viewmodels.settings_viewmodel import SettingsViewModel
from dbmeter.ui.qt.viewmodels.spectrum_viewmodel import SpectrogramViewModel, SpectrumViewModel

MESSAGE_TIMEOUT_MS = 6000

AskFn = Callable[[QWidget, str, str], bool]


def _ask(parent: QWidget, title: str, text: str) -> bool:
    return QMessageBox.question(parent, title, text) == QMessageBox.StandardButton.Yes


@dataclass(frozen=True)
class ViewModels:
    meter: MeterViewModel
    calibration: CalibrationViewModel
    history: HistoryViewModel
    settings: SettingsViewModel
    spectrum: SpectrumViewModel
    spectrogram: SpectrogramViewModel
    dosimeter: DosimeterViewModel
    alert: AlertViewModel


class MainWindow(QMainWindow):
    def __init__(
        self,
        controller: AppController,
        vms: ViewModels,
        *,
        ask: AskFn = _ask,
        beep: Callable[[], None] = QApplication.beep,
    ) -> None:
        super().__init__()
        self._controller = controller
        self.vms = vms
        self.meter_vm = vms.meter
        self.calibration_vm = vms.calibration
        self.history_vm = vms.history
        self.settings_vm = vms.settings
        self.ask = ask
        self.beep = beep
        self.setWindowTitle("dbmeter")
        self.resize(1120, 780)

        settings = controller.settings
        self.meter_page = MeterPage(vms.meter, vms.alert)
        self.spectrum_page = SpectrumPage(vms.spectrum)
        self.spectrogram_page = SpectrogramPage(vms.spectrogram)
        self.dosimeter_page = DosimeterPage(vms.dosimeter)
        self.history_page = HistoryPage(vms.history, settings)
        self.calibration_page = CalibrationPage(vms.calibration)
        self.alert_page = AlertPage(vms.alert)
        self.settings_page = SettingsPage(vms.settings)
        self.tabs = QTabWidget()
        for page, key in (
            (self.meter_page, "tab.meter"),
            (self.spectrum_page, "tab.spectrum"),
            (self.spectrogram_page, "tab.spectrogram"),
            (self.dosimeter_page, "tab.dosimeter"),
            (self.history_page, "tab.history"),
            (self.calibration_page, "tab.calibration"),
            (self.alert_page, "tab.alerts"),
            (self.settings_page, "tab.settings"),
        ):
            self.tabs.addTab(page, tr(key))
        self.setCentralWidget(self.tabs)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        self.state_label = QLabel()
        self.statusBar().addPermanentWidget(self.state_label)

        self.meter_page.calibrate_requested.connect(self.show_calibration)
        controller.new_device.connect(self._on_new_device)
        controller.settings_changed.connect(self.apply_settings)
        vms.meter.changed.connect(self._update_state)
        for vm in (vms.calibration, vms.history, vms.settings):
            vm.message.connect(self.show_message)
            vm.error.connect(self.show_error)
        controller.error.connect(self.show_error)
        vms.alert.alert_started.connect(self._on_alert)
        self._update_state()

    # ------------------------------------------------------------ 동작
    def show_calibration(self) -> None:
        self.tabs.setCurrentWidget(self.calibration_page)

    def show_message(self, text: str) -> None:
        self.statusBar().showMessage(text, MESSAGE_TIMEOUT_MS)

    def show_error(self, text: str) -> None:
        self.statusBar().showMessage(tr("meter.error", msg=text), MESSAGE_TIMEOUT_MS * 2)

    def apply_settings(self, settings: MeterSettings) -> None:
        """설정 화면에서 저장된 값 적용: 테마·표시 범위·색 구간·갱신 주기."""
        theme.apply(settings.theme)
        self.meter_vm.update_settings(settings)
        self.vms.spectrum.update_settings(settings)
        self.vms.spectrogram.update_settings(settings)
        self.meter_page.apply_style(settings)
        self.history_page.apply_style(settings)
        self.spectrum_page.apply_style()
        self.spectrogram_page.apply_style()

    def _on_alert(self, event: AlertEvent) -> None:
        """임계치 초과: 상태 표시줄 + (설정 시) 소리. 배너는 측정 화면이 그린다."""
        self.show_message(tr("alert.message", level=event.level_db))
        if self.vms.alert.sound:
            self.beep()

    def _update_state(self) -> None:
        vm = self.meter_vm
        state = tr("meter.running") if vm.running else tr("meter.stopped")
        self.state_label.setText(f"{state}  ·  {vm.source_label}" if vm.source_label else state)

    def _on_tab_changed(self, index: int) -> None:
        page = self.tabs.widget(index)
        if page is self.history_page:
            self.history_vm.refresh()
        elif page is self.calibration_page and self._controller.setup is None:
            self._controller.refresh_setup()

    def _on_new_device(self, setup: MeasurementSetup) -> None:
        """CLAUDE.md 5절: 장치가 바뀌면 사용자에게 보정 여부를 묻는다."""
        if setup.profile is None:
            if self.ask(
                self, tr("device.new.title"), tr("device.new.uncalibrated", name=setup.device_name)
            ):
                self.show_calibration()
        else:
            when = setup.profile.created_at.astimezone().strftime("%Y-%m-%d")
            self.show_message(
                tr(
                    "device.new.calibrated",
                    name=setup.device_name,
                    offset=setup.profile.offset_db,
                    date=when,
                ).replace("\n", " ")
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        self._controller.cancel_calibration()
        self._controller.stop()
        super().closeEvent(event)
