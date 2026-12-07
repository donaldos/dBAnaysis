"""스펙트럼 화면 (FFT / 1/3·1/1 옥타브 막대 + 지배 주파수)과 스펙트로그램 화면."""

from __future__ import annotations

import math

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from dbmeter.ui.i18n import tr
from dbmeter.ui.qt.viewmodels.spectrum_viewmodel import (
    SpectrogramViewModel,
    SpectrumMode,
    SpectrumViewModel,
    format_hz,
)
from dbmeter.ui.qt.widgets.spectrum_chart import BandChart, FftChart, SpectrogramView

# (버튼 라벨 키, 모드, 옥타브 분할)
_VIEWS: tuple[tuple[str, SpectrumMode, int | None], ...] = (
    ("spec.third", SpectrumMode.OCTAVE, 3),
    ("spec.octave", SpectrumMode.OCTAVE, 1),
    ("spec.fft", SpectrumMode.FFT, None),
)


class SpectrumPage(QWidget):
    def __init__(self, vm: SpectrumViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vm = vm
        self.view_group = QButtonGroup(self)
        views = QHBoxLayout()
        views.setSpacing(0)
        for key, mode, fraction in _VIEWS:
            b = QPushButton(tr(key))
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, m=mode, f=fraction: vm.set_mode(m, f))
            self.view_group.addButton(b)
            views.addWidget(b)
        self.leq_check = QCheckBox(tr("spec.leq"))
        self.leq_check.toggled.connect(vm.set_use_leq)
        self.dominant_label = QLabel()
        self.dominant_label.setObjectName("hold")
        self.unit_label = QLabel()
        self.unit_label.setObjectName("dim")

        controls = QHBoxLayout()
        controls.addLayout(views)
        controls.addSpacing(16)
        controls.addWidget(self.leq_check)
        controls.addStretch(1)
        controls.addWidget(self.dominant_label)
        controls.addSpacing(12)
        controls.addWidget(self.unit_label)

        self.band_chart = BandChart(vm)
        self.fft_chart = FftChart(vm)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.band_chart)
        self.stack.addWidget(self.fft_chart)
        self.note = QLabel()
        self.note.setObjectName("dim")

        root = QVBoxLayout(self)
        root.addLayout(controls)
        root.addWidget(self.stack, 1)
        root.addWidget(self.note)

        vm.changed.connect(self.refresh)
        self.refresh()

    def apply_style(self) -> None:
        self.band_chart.apply_style()
        self.fft_chart.apply_style()
        self.refresh()

    def refresh(self) -> None:
        vm = self._vm
        for button, (_, mode, fraction) in zip(self.view_group.buttons(), _VIEWS, strict=True):
            button.setChecked(mode is vm.mode and (fraction is None or fraction == vm.fraction))
        fft = vm.mode is SpectrumMode.FFT
        self.leq_check.setVisible(not fft)
        self.leq_check.blockSignals(True)
        self.leq_check.setChecked(vm.use_leq)
        self.leq_check.blockSignals(False)
        self.stack.setCurrentWidget(self.fft_chart if fft else self.band_chart)
        (self.fft_chart if fft else self.band_chart).refresh()
        hz, level = vm.dominant
        self.dominant_label.setText(
            tr("spec.dominant_none")
            if math.isnan(hz)
            else tr("spec.dominant", freq=format_hz(hz), level=f"{level:.1f}")
        )
        self.unit_label.setText(vm.unit_label)
        if vm.frame is None:
            self.note.setText(tr("spec.waiting"))
        else:
            self.note.setText(tr("spec.fft_note") if fft else "IEC 61260-1 · Butterworth 6차")


class SpectrogramPage(QWidget):
    def __init__(self, vm: SpectrogramViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vm = vm
        self.view = SpectrogramView(vm)
        self.note = QLabel()
        self.note.setObjectName("dim")
        root = QVBoxLayout(self)
        root.addWidget(self.view, 1)
        root.addWidget(self.note)
        vm.changed.connect(self.refresh)
        self.refresh()

    def apply_style(self) -> None:
        self.view.apply_style()
        self.refresh()

    def refresh(self) -> None:
        vm = self._vm
        self.view.refresh()
        lo, hi = vm.levels
        self.note.setText(
            tr("sgram.note", s=vm.window_s, lo=lo, hi=hi, unit=vm.unit_label)
            if vm.frames
            else tr("spec.waiting")
        )
