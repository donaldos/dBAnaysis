"""알림 화면: 임계치 설정(바로 적용·저장)과 이번 실행의 알림 기록."""

from __future__ import annotations

import math

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dbmeter.app.alerts import ALERT_HYSTERESIS_DB
from dbmeter.ui.i18n import tr
from dbmeter.ui.qt.viewmodels.alert_viewmodel import AlertViewModel
from dbmeter.ui.qt.viewmodels.dosimeter_viewmodel import format_duration


def _db(v: float) -> str:
    return "" if math.isnan(v) or math.isinf(v) else f"{v:.1f} dB"


class AlertPage(QWidget):
    def __init__(self, vm: AlertViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vm = vm
        self.enabled_check = QCheckBox(tr("alert.enabled"))
        self.enabled_check.toggled.connect(vm.set_enabled)
        self.threshold_spin = QDoubleSpinBox()
        self.threshold_spin.setRange(30.0, 140.0)
        self.threshold_spin.setDecimals(1)
        self.threshold_spin.setSuffix(" dB")
        self.threshold_spin.setKeyboardTracking(False)
        self.threshold_spin.valueChanged.connect(vm.set_threshold_db)
        self.hold_spin = QDoubleSpinBox()
        self.hold_spin.setRange(0.0, 60.0)
        self.hold_spin.setDecimals(1)
        self.hold_spin.setSingleStep(0.5)
        self.hold_spin.setSuffix(" s")
        self.hold_spin.setKeyboardTracking(False)
        self.hold_spin.valueChanged.connect(vm.set_hold_s)
        self.sound_check = QCheckBox(tr("alert.sound"))
        self.sound_check.toggled.connect(vm.set_sound)
        help_label = QLabel(tr("alert.help", hyst=ALERT_HYSTERESIS_DB))
        help_label.setObjectName("dim")
        help_label.setWordWrap(True)

        box = QGroupBox(tr("alert.settings"))
        form = QFormLayout()
        form.addRow("", self.enabled_check)
        form.addRow(tr("alert.threshold"), self.threshold_spin)
        form.addRow(tr("alert.hold"), self.hold_spin)
        form.addRow("", self.sound_check)
        box_layout = QVBoxLayout(box)
        box_layout.addWidget(help_label)
        box_layout.addLayout(form)

        self.state_label = QLabel()
        self.state_label.setObjectName("hold")

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            [
                tr(k)
                for k in (
                    "alert.col.time",
                    "alert.col.start",
                    "alert.col.max",
                    "alert.col.duration",
                )
            ]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.clear_button = QPushButton(tr("alert.clear"))
        self.clear_button.clicked.connect(vm.clear_log)
        log_header = QHBoxLayout()
        log_title = QLabel(tr("alert.log"))
        log_title.setObjectName("dim")
        log_header.addWidget(log_title)
        log_header.addStretch(1)
        log_header.addWidget(self.clear_button)

        root = QVBoxLayout(self)
        root.addWidget(box)
        root.addWidget(self.state_label)
        root.addLayout(log_header)
        root.addWidget(self.table, 1)

        vm.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        vm = self._vm
        cfg = vm.config
        for widget, value in (
            (self.enabled_check, cfg.enabled),
            (self.sound_check, vm.sound),
        ):
            widget.blockSignals(True)
            widget.setChecked(value)
            widget.blockSignals(False)
        for spin, v in ((self.threshold_spin, cfg.threshold_db), (self.hold_spin, cfg.hold_s)):
            if not spin.hasFocus():
                spin.blockSignals(True)
                spin.setValue(v)
                spin.blockSignals(False)
        if not cfg.enabled:
            self.state_label.setText(tr("alert.state.off"))
        elif vm.active:
            self.state_label.setText(tr("alert.state.active"))
        else:
            self.state_label.setText(tr("alert.state.idle", thr=cfg.threshold_db))
        name = "danger" if cfg.enabled and vm.active else "hold"
        if self.state_label.objectName() != name:
            self.state_label.setObjectName(name)
            self.state_label.style().unpolish(self.state_label)
            self.state_label.style().polish(self.state_label)

        log = vm.log
        self.table.setRowCount(len(log))
        for row, e in enumerate(log):
            values = (
                e.started_at.strftime("%H:%M:%S"),
                _db(e.start_db),
                _db(e.max_db) if not math.isnan(e.duration_s) else tr("alert.ongoing"),
                format_duration(e.duration_s) if not math.isnan(e.duration_s) else "",
            )
            for col, text in enumerate(values):
                self.table.setItem(row, col, QTableWidgetItem(text))
