"""보정 화면: 현재 장치·보정 상태, 자동 보정, 수동 보정, 프로필 관리."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from dbmeter.calibration.calibrator import CALIBRATOR_LEVELS_DB
from dbmeter.ui.i18n import tr
from dbmeter.ui.qt.viewmodels.calibration_viewmodel import (
    DURATIONS_S,
    AutoState,
    CalibrationViewModel,
)


def _spin(lo: float, hi: float) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(1)
    s.setSingleStep(0.1)
    s.setSuffix(" dB")
    # 최솟값은 '입력 안 함'(NaN)을 뜻한다
    s.setSpecialValueText("—")
    return s


def _to_db(spin: QDoubleSpinBox, value: float) -> float:
    return math.nan if value <= spin.minimum() else float(value)


def _show_db(spin: QDoubleSpinBox, value: float) -> None:
    spin.blockSignals(True)
    spin.setValue(spin.minimum() if math.isnan(value) else value)
    spin.blockSignals(False)


class CalibrationPage(QWidget):
    def __init__(self, vm: CalibrationViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vm = vm

        # ---- 상태
        self.device_label = QLabel()
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        status_box = QGroupBox(tr("cal.status"))
        status_form = QFormLayout(status_box)
        status_form.addRow(tr("cal.device"), self.device_label)
        status_form.addRow(tr("cal.status"), self.status_label)

        # ---- 자동 보정
        auto_box = QGroupBox(tr("cal.auto.title"))
        auto_help = QLabel(tr("cal.auto.help"))
        auto_help.setObjectName("dim")
        auto_help.setWordWrap(True)
        self.level_combo = QComboBox()
        for lv in CALIBRATOR_LEVELS_DB:
            self.level_combo.addItem(f"{lv:.0f} dB @ 1 kHz", lv)
        self.level_combo.currentIndexChanged.connect(
            lambda i: setattr(vm, "reference_db", float(self.level_combo.itemData(i)))
        )
        self.duration_combo = QComboBox()
        for d in DURATIONS_S:
            self.duration_combo.addItem(tr("common.seconds", n=f"{d:.0f}"), d)
        self.duration_combo.setCurrentIndex(DURATIONS_S.index(vm.duration_s))
        self.duration_combo.currentIndexChanged.connect(
            lambda i: setattr(vm, "duration_s", float(self.duration_combo.itemData(i)))
        )
        self.auto_desc = QLineEdit()
        self.auto_desc.textChanged.connect(lambda t: setattr(vm, "auto_description", t))
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.result_label = QLabel()
        self.result_label.setWordWrap(True)
        self.start_button = QPushButton(tr("cal.auto.start"))
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(vm.start_auto)
        self.cancel_button = QPushButton(tr("cal.auto.cancel"))
        self.cancel_button.clicked.connect(self._cancel_or_discard)
        self.save_button = QPushButton(tr("cal.auto.save"))
        self.save_button.setObjectName("primary")
        self.save_button.clicked.connect(vm.save_auto)

        auto_form = QFormLayout()
        auto_form.addRow(tr("cal.auto.level"), self.level_combo)
        auto_form.addRow(tr("cal.auto.duration"), self.duration_combo)
        auto_form.addRow(tr("cal.description"), self.auto_desc)
        auto_buttons = QHBoxLayout()
        auto_buttons.addWidget(self.start_button)
        auto_buttons.addWidget(self.save_button)
        auto_buttons.addWidget(self.cancel_button)
        auto_buttons.addStretch(1)
        auto_layout = QVBoxLayout(auto_box)
        auto_layout.addWidget(auto_help)
        auto_layout.addLayout(auto_form)
        auto_layout.addWidget(self.progress)
        auto_layout.addWidget(self.result_label)
        auto_layout.addLayout(auto_buttons)

        # ---- 수동 보정
        manual_box = QGroupBox(tr("cal.manual.title"))
        manual_help = QLabel(tr("cal.manual.help"))
        manual_help.setObjectName("dim")
        manual_help.setWordWrap(True)
        self.measured_spin = _spin(0.0, 200.0)
        self.measured_spin.valueChanged.connect(
            lambda v: setattr(vm, "manual_measured_db", _to_db(self.measured_spin, v))
        )
        use_current = QPushButton(tr("cal.manual.use_current"))
        use_current.clicked.connect(vm.fill_current_leq)
        measured_row = QHBoxLayout()
        measured_row.addWidget(self.measured_spin, 1)
        measured_row.addWidget(use_current)
        self.reference_spin = _spin(0.0, 200.0)
        self.reference_spin.valueChanged.connect(
            lambda v: setattr(vm, "manual_reference_db", _to_db(self.reference_spin, v))
        )
        self.manual_desc = QLineEdit()
        self.manual_desc.textChanged.connect(lambda t: setattr(vm, "manual_description", t))
        self.apply_button = QPushButton(tr("cal.manual.apply"))
        self.apply_button.clicked.connect(vm.apply_manual)
        manual_form = QFormLayout()
        manual_form.addRow(tr("cal.manual.measured"), measured_row)
        manual_form.addRow(tr("cal.manual.reference"), self.reference_spin)
        manual_form.addRow(tr("cal.description"), self.manual_desc)
        manual_layout = QVBoxLayout(manual_box)
        manual_layout.addWidget(manual_help)
        manual_layout.addLayout(manual_form)
        manual_layout.addWidget(self.apply_button)

        # ---- 프로필
        profile_box = QGroupBox(tr("cal.profile.title"))
        self.export_button = QPushButton(tr("cal.profile.export"))
        self.export_button.clicked.connect(self._export)
        self.import_button = QPushButton(tr("cal.profile.import"))
        self.import_button.clicked.connect(self._import)
        self.reset_button = QPushButton(tr("cal.profile.reset"))
        self.reset_button.clicked.connect(self._reset)
        profile_layout = QHBoxLayout(profile_box)
        profile_layout.addWidget(self.export_button)
        profile_layout.addWidget(self.import_button)
        profile_layout.addStretch(1)
        profile_layout.addWidget(self.reset_button)

        cols = QHBoxLayout()
        cols.addWidget(auto_box, 1)
        cols.addWidget(manual_box, 1)
        root = QVBoxLayout(self)
        root.addWidget(status_box)
        root.addLayout(cols)
        root.addWidget(profile_box)
        root.addStretch(1)

        vm.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        vm = self._vm
        setup = vm.setup
        self.device_label.setText(
            f"{setup.device_name} ({setup.host_api})" if setup is not None else "-"
        )
        self.status_label.setText(vm.status_text())
        enabled = vm.can_calibrate
        running = vm.state is AutoState.RUNNING
        done_ok = vm.state is AutoState.DONE and vm.result is not None and vm.result.succeeded
        self.start_button.setEnabled(enabled and not running and not done_ok)
        self.save_button.setVisible(done_ok)
        self.cancel_button.setVisible(running or done_ok)
        for w in (self.level_combo, self.duration_combo, self.apply_button, self.import_button):
            w.setEnabled(enabled and not running)
        self.export_button.setEnabled(enabled and vm.profile is not None and not running)
        self.reset_button.setEnabled(enabled and vm.profile is not None and not running)
        self.progress.setVisible(vm.state is not AutoState.IDLE)
        self.progress.setValue(round(vm.progress * 100))
        self.result_label.setText(vm.result_text())
        _show_db(self.measured_spin, vm.manual_measured_db)
        _show_db(self.reference_spin, vm.manual_reference_db)

    def _cancel_or_discard(self) -> None:
        if self._vm.state is AutoState.RUNNING:
            self._vm.cancel_auto()
        else:
            self._vm.discard_auto()

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, tr("cal.profile.export"), "", "JSON (*.json)")
        if path:
            self._vm.export_profile(Path(path))

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("cal.profile.import"), "", "JSON (*.json)")
        if path:
            self._vm.import_profile(Path(path))

    def _reset(self) -> None:
        answer = QMessageBox.question(
            self, tr("cal.profile.reset"), tr("cal.profile.reset_confirm")
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._vm.reset_profile()
