"""실시간 레벨 차트 (pyqtgraph). ViewModel.chart_data()를 그린다."""

from __future__ import annotations

import pyqtgraph as pg
from PySide6.QtWidgets import QVBoxLayout, QWidget

from dbmeter.ui.qt import theme
from dbmeter.ui.qt.viewmodels.meter_viewmodel import MeterViewModel, Zone

Y_MAX_DB = 120.0


class LevelChart(QWidget):
    def __init__(self, vm: MeterViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vm = vm
        settings = vm.settings

        self._plot = pg.PlotWidget(background=theme.BG)
        self._plot.setMenuEnabled(False)
        self._plot.setMouseEnabled(x=False, y=False)
        self._plot.hideButtons()
        self._plot.showGrid(x=True, y=True, alpha=0.15)
        self._plot.setLabel("bottom", "시간 (s)")
        self._plot.setLabel("left", "dB")
        self._plot.setYRange(settings.display_floor_db, Y_MAX_DB, padding=0)

        for level, zone in (
            (settings.zone_warn_db, Zone.WARN),
            (settings.zone_danger_db, Zone.DANGER),
        ):
            pen = pg.mkPen(theme.ZONE_COLORS[zone], width=1, style=pg.QtCore.Qt.PenStyle.DashLine)
            self._plot.addItem(pg.InfiniteLine(pos=level, angle=0, pen=pen))

        self._curve = self._plot.plot(pen=pg.mkPen(theme.ACCENT, width=2))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._plot)

        vm.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        x, y = self._vm.chart_data()
        self._curve.setData(x, y)
        self._plot.setXRange(-self._vm.chart_window_s, 0, padding=0)
        self._plot.setTitle(self._vm.unit_label, color=theme.TEXT_DIM.name())
