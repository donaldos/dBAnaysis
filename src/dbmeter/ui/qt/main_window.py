"""메인 창: 계기판(숫자·게이지·카드) + 실시간 차트 + 제어."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from dbmeter.core.types import Response, Weighting
from dbmeter.ui.qt import theme
from dbmeter.ui.qt.viewmodels.meter_viewmodel import CHART_WINDOWS_S, MeterViewModel
from dbmeter.ui.qt.widgets.chart import LevelChart
from dbmeter.ui.qt.widgets.gauge import GaugeWidget
from dbmeter.ui.qt.widgets.stat_card import StatCard

# Phase 1은 Fast/Slow만 지원 (Impulse는 Phase 3)
UI_RESPONSES = (Response.FAST, Response.SLOW)


class MainWindow(QMainWindow):
    def __init__(self, vm: MeterViewModel, source_label: str = "") -> None:
        super().__init__()
        self._vm = vm
        self.setWindowTitle("dbmeter")
        self.resize(1000, 720)

        # ---- 제어 바
        self.start_button = QPushButton("시작")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(vm.toggle_running)
        self.reset_button = QPushButton("리셋")
        self.reset_button.clicked.connect(vm.reset)

        self.weighting_group = QButtonGroup(self)
        weighting_box = QHBoxLayout()
        weighting_box.setSpacing(0)
        for w in Weighting:
            b = QPushButton(w.value)
            b.setCheckable(True)
            b.setChecked(w is vm.weighting)
            b.clicked.connect(lambda _=False, w=w: vm.set_weighting(w))
            self.weighting_group.addButton(b)
            weighting_box.addWidget(b)

        self.response_group = QButtonGroup(self)
        response_box = QHBoxLayout()
        response_box.setSpacing(0)
        for r in UI_RESPONSES:
            b = QPushButton(r.value.capitalize())
            b.setCheckable(True)
            b.setChecked(r is vm.response)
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
        controls.addWidget(QLabel("차트"))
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
            "peak": StatCard("Peak (Z)"),
        }
        self.elapsed_card = StatCard("경과 시간")
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, card in enumerate(self.cards.values()):
            grid.addWidget(card, i // 2, i % 2)
        grid.addWidget(self.elapsed_card, 2, 0, 1, 2)
        grid.setRowStretch(3, 1)

        top = QHBoxLayout()
        top.addLayout(meter_col, 3)
        top.addLayout(grid, 2)

        self.chart = LevelChart(vm)

        root = QVBoxLayout()
        root.addLayout(controls)
        root.addLayout(top, 3)
        root.addWidget(self.chart, 2)
        central = QWidget()
        central.setLayout(root)
        self.setCentralWidget(central)

        self._source_label = source_label
        vm.changed.connect(self.refresh)
        vm.error_occurred.connect(lambda msg: self.statusBar().showMessage(f"오류: {msg}"))
        self.refresh()

    @property
    def view_model(self) -> MeterViewModel:
        return self._vm

    def refresh(self) -> None:
        vm = self._vm
        fmt = vm.format_db
        self.big_label.setText(fmt(vm.spl))
        color = theme.ZONE_COLORS[vm.zone].name()
        self.big_label.setStyleSheet(f"color: {color};")
        self.unit_label.setText(f"{vm.unit_label}  ·  {vm.response.value.capitalize()}")
        self.hold_label.setText(f"HOLD {fmt(vm.held)}" if vm.peak_hold else "")
        for key, card in self.cards.items():
            card.set_value(fmt(getattr(vm, key)))
        self.elapsed_card.set_value(time.strftime("%H:%M:%S", time.gmtime(vm.elapsed_s)))
        self.start_button.setText("정지" if vm.running else "시작")
        self._sync_controls()
        if not vm.error:
            state = "측정 중" if vm.running else "정지"
            self.statusBar().showMessage(f"{state}  ·  {self._source_label}")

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

    def closeEvent(self, event: QCloseEvent) -> None:
        self._vm.stop()
        super().closeEvent(event)
