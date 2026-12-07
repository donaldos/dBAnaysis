"""측정 화면: 경고 배너 + 계기판(숫자·게이지·카드) + 실시간 차트 + 제어."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from dbmeter.app.config import MeterSettings
from dbmeter.capture.devices import current_platform
from dbmeter.core.types import Response, Weighting
from dbmeter.ui.i18n import tr
from dbmeter.ui.qt import theme
from dbmeter.ui.qt.viewmodels.alert_viewmodel import AlertViewModel
from dbmeter.ui.qt.viewmodels.meter_viewmodel import CHART_WINDOWS_S, MeterViewModel
from dbmeter.ui.qt.widgets.chart import LevelChart
from dbmeter.ui.qt.widgets.gauge import GaugeWidget
from dbmeter.ui.qt.widgets.stat_card import StatCard

UI_RESPONSES = (Response.FAST, Response.SLOW, Response.IMPULSE)


class Banner(QFrame):
    """노란 경고 줄 (+ 선택적 버튼)."""

    def __init__(self, button_text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("banner")
        self.label = QLabel()
        self.label.setWordWrap(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 8, 6)
        layout.addWidget(self.label, 1)
        self.button: QPushButton | None = None
        if button_text:
            self.button = QPushButton(button_text)
            layout.addWidget(self.button)

    def show_text(self, text: str) -> None:
        self.label.setText(text)
        self.setVisible(bool(text))


class MeterPage(QWidget):
    calibrate_requested = Signal()

    def __init__(
        self,
        vm: MeterViewModel,
        alert_vm: AlertViewModel | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._vm = vm
        self._alert_vm = alert_vm

        # ---- 경고 배너
        self.alert_banner = Banner()
        self.alert_banner.setObjectName("alert")
        self.calibration_banner = Banner(tr("meter.go_calibrate"))
        assert self.calibration_banner.button is not None
        self.calibration_banner.button.clicked.connect(self.calibrate_requested)
        self.os_banner = Banner()
        self.silent_banner = Banner()

        # ---- 제어 바
        self.start_button = QPushButton(tr("meter.start"))
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(vm.toggle_running)
        self.reset_button = QPushButton(tr("meter.reset"))
        self.reset_button.clicked.connect(vm.reset)

        self.weighting_group = QButtonGroup(self)
        weighting_box = QHBoxLayout()
        weighting_box.setSpacing(0)
        for w in Weighting:
            b = QPushButton(w.value)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, w=w: vm.set_weighting(w))
            self.weighting_group.addButton(b)
            weighting_box.addWidget(b)

        self.response_group = QButtonGroup(self)
        response_box = QHBoxLayout()
        response_box.setSpacing(0)
        for r in UI_RESPONSES:
            b = QPushButton(r.value.capitalize())
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, r=r: vm.set_response(r))
            self.response_group.addButton(b)
            response_box.addWidget(b)

        self.peak_hold_check = QCheckBox("Peak Hold")
        self.peak_hold_check.toggled.connect(vm.set_peak_hold)

        self.window_combo = QComboBox()
        for s in CHART_WINDOWS_S:
            self.window_combo.addItem(f"{s} s", s)
        self.window_combo.currentIndexChanged.connect(
            lambda i: vm.set_chart_window_s(int(self.window_combo.itemData(i)))
        )

        controls = QHBoxLayout()
        controls.addWidget(self.start_button)
        controls.addWidget(self.reset_button)
        controls.addSpacing(16)
        controls.addLayout(weighting_box)
        controls.addSpacing(16)
        controls.addLayout(response_box)
        controls.addSpacing(16)
        controls.addWidget(self.peak_hold_check)
        controls.addStretch(1)
        controls.addWidget(QLabel(tr("meter.chart")))
        controls.addWidget(self.window_combo)

        # ---- 큰 숫자 + 게이지
        self.big_label = QLabel("--.-")
        self.big_label.setObjectName("bigValue")
        self.big_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.unit_label = QLabel()
        self.unit_label.setObjectName("unit")
        self.unit_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hold_label = QLabel()
        self.hold_label.setObjectName("hold")
        self.hold_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.gauge = GaugeWidget(vm)

        meter_col = QVBoxLayout()
        meter_col.addWidget(self.gauge, 1)
        meter_col.addWidget(self.big_label)
        meter_col.addWidget(self.unit_label)
        meter_col.addWidget(self.hold_label)

        # ---- 통계 카드
        self.cards = {
            "leq": StatCard("Leq"),
            "lmax": StatCard("Max"),
            "lmin": StatCard("Min"),
            "l10": StatCard("L10"),
            "l50": StatCard("L50"),
            "l90": StatCard("L90"),
            "peak": StatCard("Peak (Z)"),
        }
        self.elapsed_card = StatCard(tr("meter.elapsed"))
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, card in enumerate(self.cards.values()):
            grid.addWidget(card, i // 3, i % 3)
        grid.addWidget(self.elapsed_card, 2, 1, 1, 2)
        grid.setRowStretch(3, 1)

        top = QHBoxLayout()
        top.addLayout(meter_col, 3)
        top.addLayout(grid, 2)

        self.chart = LevelChart(vm)

        root = QVBoxLayout(self)
        root.addWidget(self.alert_banner)
        root.addWidget(self.silent_banner)
        root.addWidget(self.calibration_banner)
        root.addWidget(self.os_banner)
        root.addLayout(controls)
        root.addLayout(top, 3)
        root.addWidget(self.chart, 2)

        vm.changed.connect(self.refresh)
        if alert_vm is not None:
            alert_vm.changed.connect(self.refresh)
        self.refresh()

    def apply_style(self, settings: MeterSettings) -> None:
        self.chart.apply_style(settings)
        self.gauge.update()
        self.refresh()

    def refresh(self) -> None:
        vm = self._vm
        fmt = vm.format_db
        self.big_label.setText(fmt(vm.spl))
        self.big_label.setStyleSheet(f"color: {theme.current().zones[vm.zone]};")
        self.unit_label.setText(f"{vm.unit_label}  ·  {vm.response.value.capitalize()}")
        self.hold_label.setText(f"HOLD {fmt(vm.held)}" if vm.peak_hold else "")
        for key, card in self.cards.items():
            card.set_value(fmt(getattr(vm, key)))
        self.elapsed_card.set_value(time.strftime("%H:%M:%S", time.gmtime(vm.elapsed_s)))
        self.start_button.setText(tr("meter.stop") if vm.running else tr("meter.start"))
        self.calibration_banner.show_text(tr("meter.uncalibrated") if vm.needs_calibration else "")
        self.os_banner.show_text(vm.os_warning)
        alert = self._alert_vm
        self.alert_banner.show_text(
            tr("alert.banner", level=vm.spl, thr=alert.config.threshold_db)
            if alert is not None and alert.active and vm.running
            else ""
        )
        self.silent_banner.show_text(
            tr("meter.silent", hint=tr(f"perm.{current_platform().value}"))
            if vm.input_silent
            else ""
        )
        self._sync_controls()

    def _sync_controls(self) -> None:
        """컨트롤 상태를 ViewModel 값에 맞춘다 (시그널 재발생 방지)."""
        vm = self._vm
        for button, w in zip(self.weighting_group.buttons(), Weighting, strict=True):
            button.setChecked(w is vm.weighting)
        for button, r in zip(self.response_group.buttons(), UI_RESPONSES, strict=True):
            button.setChecked(r is vm.response)
        self.peak_hold_check.blockSignals(True)
        self.peak_hold_check.setChecked(vm.peak_hold)
        self.peak_hold_check.blockSignals(False)
        idx = self.window_combo.findData(vm.chart_window_s)
        if idx != self.window_combo.currentIndex():
            self.window_combo.blockSignals(True)
            self.window_combo.setCurrentIndex(idx)
            self.window_combo.blockSignals(False)
