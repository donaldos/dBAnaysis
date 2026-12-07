"""설정 화면."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from dbmeter.app.config import Language, ThemeName
from dbmeter.capture.devices import exclusive_mode_available
from dbmeter.core.types import SUPPORTED_SAMPLE_RATES_HZ
from dbmeter.ui.i18n import tr
from dbmeter.ui.qt.viewmodels.settings_viewmodel import SettingsViewModel


def _spin(lo: float, hi: float, decimals: int = 1, suffix: str = "") -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    s.setSuffix(suffix)
    return s


class SettingsPage(QWidget):
    def __init__(self, vm: SettingsViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vm = vm

        # ---- 입력
        self.device_combo = QComboBox()
        self.device_combo.currentIndexChanged.connect(
            lambda i: self._set("device", self.device_combo.itemData(i))
        )
        self.rate_combo = QComboBox()
        for r in SUPPORTED_SAMPLE_RATES_HZ:
            self.rate_combo.addItem(f"{r} Hz", r)
        self.rate_combo.currentIndexChanged.connect(
            lambda i: self._set("sample_rate", int(self.rate_combo.itemData(i)))
        )
        self.exclusive_check = QCheckBox(tr("set.exclusive"))
        self.exclusive_check.toggled.connect(lambda v: self._set("wasapi_exclusive", v))
        self.record_check = QCheckBox(tr("set.record"))
        self.record_check.toggled.connect(lambda v: self._set("record_sessions", v))
        input_box = QGroupBox(tr("set.device"))
        input_form = QFormLayout(input_box)
        input_form.addRow(tr("set.device"), self.device_combo)
        input_form.addRow(tr("set.sample_rate"), self.rate_combo)
        if exclusive_mode_available():
            input_form.addRow("", self.exclusive_check)
        else:  # macOS·Linux에는 해당 설정이 없다
            self.exclusive_check.hide()
        input_form.addRow("", self.record_check)

        # ---- 표시
        self.theme_combo = QComboBox()
        self.theme_combo.addItem(tr("set.theme.dark"), ThemeName.DARK)
        self.theme_combo.addItem(tr("set.theme.light"), ThemeName.LIGHT)
        self.theme_combo.currentIndexChanged.connect(
            lambda i: self._set("theme", self.theme_combo.itemData(i))
        )
        self.language_combo = QComboBox()
        self.language_combo.addItem("한국어", Language.KO)
        self.language_combo.addItem("English", Language.EN)
        self.language_combo.currentIndexChanged.connect(
            lambda i: self._set("language", self.language_combo.itemData(i))
        )
        self.floor_spin = _spin(-20.0, 100.0, suffix=" dB")
        self.floor_spin.valueChanged.connect(lambda v: self._set("display_floor_db", v))
        self.refresh_spin = _spin(1.0, 60.0, decimals=0, suffix=" Hz")
        self.refresh_spin.valueChanged.connect(lambda v: self._set("ui_refresh_hz", v))
        self.warn_spin = _spin(0.0, 200.0, suffix=" dB")
        self.warn_spin.valueChanged.connect(lambda v: self._set("zone_warn_db", v))
        self.danger_spin = _spin(0.0, 200.0, suffix=" dB")
        self.danger_spin.valueChanged.connect(lambda v: self._set("zone_danger_db", v))
        display_box = QGroupBox(tr("set.theme"))
        display_form = QFormLayout(display_box)
        display_form.addRow(tr("set.theme"), self.theme_combo)
        display_form.addRow(tr("set.language"), self.language_combo)
        display_form.addRow(tr("set.floor"), self.floor_spin)
        display_form.addRow(tr("set.refresh"), self.refresh_spin)
        display_form.addRow(tr("set.zone_warn"), self.warn_spin)
        display_form.addRow(tr("set.zone_danger"), self.danger_spin)

        self.save_button = QPushButton(tr("set.save"))
        self.save_button.setObjectName("primary")
        self.save_button.clicked.connect(vm.save)
        self.revert_button = QPushButton(tr("set.revert"))
        self.revert_button.clicked.connect(vm.revert)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.revert_button)
        buttons.addWidget(self.save_button)

        data_label = QLabel(tr("set.data_dir", path=vm.data_dir))
        data_label.setObjectName("dim")
        data_label.setWordWrap(True)

        root = QVBoxLayout(self)
        root.addWidget(input_box)
        root.addWidget(display_box)
        root.addLayout(buttons)
        root.addWidget(data_label)
        root.addStretch(1)

        self._updating = False
        vm.changed.connect(self.refresh)
        vm.refresh_devices()
        self.refresh()

    def _set(self, field: str, value: Any) -> None:
        if not self._updating:
            self._vm.set_value(field, value)

    def refresh(self) -> None:
        vm = self._vm
        self._updating = True
        try:
            self.device_combo.clear()
            for label, value in vm.devices:
                self.device_combo.addItem(label, value)
            self.device_combo.setCurrentIndex(
                max(0, self.device_combo.findData(vm.value("device")))
            )
            self.rate_combo.setCurrentIndex(self.rate_combo.findData(vm.value("sample_rate")))
            self.exclusive_check.setChecked(bool(vm.value("wasapi_exclusive")))
            self.record_check.setChecked(bool(vm.value("record_sessions")))
            self.theme_combo.setCurrentIndex(self.theme_combo.findData(vm.value("theme")))
            self.language_combo.setCurrentIndex(self.language_combo.findData(vm.value("language")))
            self.floor_spin.setValue(float(vm.value("display_floor_db")))
            self.refresh_spin.setValue(float(vm.value("ui_refresh_hz")))
            self.warn_spin.setValue(float(vm.value("zone_warn_db")))
            self.danger_spin.setValue(float(vm.value("zone_danger_db")))
            self.save_button.setEnabled(vm.dirty)
            self.revert_button.setEnabled(vm.dirty)
        finally:
            self._updating = False
