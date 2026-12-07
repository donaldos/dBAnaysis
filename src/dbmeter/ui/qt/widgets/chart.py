"""레벨 차트 (pyqtgraph). 실시간 차트와 기록 상세 차트."""

from __future__ import annotations

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from dbmeter.app.config import MeterSettings
from dbmeter.ui.i18n import tr
from dbmeter.ui.qt import theme
from dbmeter.ui.qt.viewmodels.history_viewmodel import HistoryViewModel
from dbmeter.ui.qt.viewmodels.meter_viewmodel import MeterViewModel, Zone

Y_MAX_DB = 120.0


def style_plot(plot: pg.PlotWidget) -> None:
    """현재 테마 색으로 배경·축·격자를 칠한다."""
    pal = theme.current()
    plot.setBackground(pal.bg)
    plot.showGrid(x=True, y=True, alpha=0.15)
    for axis in ("left", "bottom"):
        ax = plot.getAxis(axis)
        ax.setPen(pg.mkPen(pal.text_dim))
        ax.setTextPen(pg.mkPen(pal.text_dim))


def new_plot() -> pg.PlotWidget:
    plot = pg.PlotWidget()
    plot.setMenuEnabled(False)
    plot.setMouseEnabled(x=False, y=False)
    plot.hideButtons()
    return plot


class _BaseChart(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._plot = new_plot()
        self._plot.setLabel("left", "dB")
        self._zone_lines: list[pg.InfiniteLine] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._plot)

    def apply_style(self, settings: MeterSettings) -> None:
        """테마·색 구간·표시 하한이 바뀌면 호출한다."""
        pal = theme.current()
        style_plot(self._plot)
        for line in self._zone_lines:
            self._plot.removeItem(line)
        self._zone_lines = []
        for level, zone in (
            (settings.zone_warn_db, Zone.WARN),
            (settings.zone_danger_db, Zone.DANGER),
        ):
            pen = pg.mkPen(pal.zones[zone], width=1, style=Qt.PenStyle.DashLine)
            line = pg.InfiniteLine(pos=level, angle=0, pen=pen)
            self._plot.addItem(line)
            self._zone_lines.append(line)
        self._plot.setYRange(settings.display_floor_db, Y_MAX_DB, padding=0)


class LevelChart(_BaseChart):
    """측정 화면: 최근 N초 순간 레벨."""

    def __init__(self, vm: MeterViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vm = vm
        self._plot.setLabel("bottom", tr("chart.time"))
        self._curve = self._plot.plot()
        self.apply_style(vm.settings)
        vm.changed.connect(self.refresh)
        self.refresh()

    def apply_style(self, settings: MeterSettings) -> None:
        super().apply_style(settings)
        if hasattr(self, "_curve"):
            self._curve.setPen(pg.mkPen(theme.current().accent, width=2))

    def refresh(self) -> None:
        x, y = self._vm.chart_data()
        self._curve.setData(x, y)
        self._plot.setXRange(-self._vm.chart_window_s, 0, padding=0)
        self._plot.setTitle(self._vm.unit_label, color=theme.current().text_dim)


class SessionChart(_BaseChart):
    """기록 화면: 세션의 1초 Leq·Lmax."""

    def __init__(
        self, vm: HistoryViewModel, settings: MeterSettings, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._vm = vm
        self._plot.setLabel("bottom", tr("chart.time"))
        self._plot.addLegend(offset=(10, 10))
        self._lmax = self._plot.plot(name="Lmax")
        self._leq = self._plot.plot(name="Leq (1 s)")
        self.apply_style(settings)
        vm.changed.connect(self.refresh)
        self.refresh()

    def apply_style(self, settings: MeterSettings) -> None:
        super().apply_style(settings)
        if hasattr(self, "_leq"):
            pal = theme.current()
            self._leq.setPen(pg.mkPen(pal.accent, width=2))
            self._lmax.setPen(pg.mkPen(pal.text_dim, width=1))

    def refresh(self) -> None:
        x, leq, lmax = self._vm.chart_data()
        self._leq.setData(x, leq, connect="finite")
        self._lmax.setData(x, lmax, connect="finite")
        if len(x):
            self._plot.setXRange(0, max(float(x[-1]), 1.0), padding=0.01)
