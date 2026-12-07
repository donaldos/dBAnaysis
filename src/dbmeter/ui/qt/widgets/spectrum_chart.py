"""스펙트럼 그래프 (pyqtgraph): FFT 곡선, 옥타브 막대, 스펙트로그램 이미지.

ViewModel 값만 그린다.
"""

from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QVBoxLayout, QWidget

from dbmeter.core.types import FloatArray
from dbmeter.ui.i18n import tr
from dbmeter.ui.qt import theme
from dbmeter.ui.qt.viewmodels.meter_viewmodel import Zone
from dbmeter.ui.qt.viewmodels.spectrum_viewmodel import (
    SpectrogramViewModel,
    SpectrumViewModel,
    band_label,
)
from dbmeter.ui.qt.widgets.chart import Y_MAX_DB, new_plot, style_plot

# 로그 주파수 축 눈금 (Hz)
FREQ_TICKS_HZ: tuple[float, ...] = (31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
F_MIN_HZ = 20.0
F_MAX_HZ = 20_000.0


class FftChart(QWidget):
    def __init__(self, vm: SpectrumViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vm = vm
        self.plot = new_plot()
        self.plot.setLogMode(x=True, y=False)
        self.plot.setLabel("bottom", tr("spec.freq"))
        self.plot.setLabel("left", "dB")
        ticks = [(math.log10(f), band_label(f)) for f in FREQ_TICKS_HZ]
        self.plot.getAxis("bottom").setTicks([ticks, []])
        self._curve = self.plot.plot()
        self._marker = pg.ScatterPlotItem(size=9)
        self.plot.addItem(self._marker)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.plot)
        self.apply_style()

    def apply_style(self) -> None:
        pal = theme.current()
        style_plot(self.plot)
        self._curve.setPen(pg.mkPen(pal.accent, width=1.5))
        self._marker.setBrush(pg.mkBrush(pal.zones[Zone.WARN]))
        self._marker.setPen(pg.mkPen(None))
        self.refresh()

    def refresh(self) -> None:
        vm = self._vm
        f, db = vm.fft_data()
        self._curve.setData(f, db)
        hz, level = vm.dominant
        if math.isnan(hz):
            self._marker.setData([], [])
        else:
            self._marker.setData([math.log10(hz)], [level])
        floor = vm.settings.display_floor_db
        self.plot.setXRange(math.log10(F_MIN_HZ), math.log10(F_MAX_HZ), padding=0)
        self.plot.setYRange(floor, Y_MAX_DB, padding=0)


class BandChart(QWidget):
    def __init__(self, vm: SpectrumViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vm = vm
        self.plot = new_plot()
        self.plot.setLabel("bottom", tr("spec.band"))
        self.plot.setLabel("left", "dB")
        self._bars = pg.BarGraphItem(x=[], height=[], width=0.8)
        self.plot.addItem(self._bars)
        self._nominal: tuple[float, ...] = ()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.plot)
        self.apply_style()

    def apply_style(self) -> None:
        pal = theme.current()
        style_plot(self.plot)
        self._bars.setOpts(brush=pg.mkBrush(pal.accent), pen=pg.mkPen(None))
        self.refresh()

    def refresh(self) -> None:
        vm = self._vm
        nominal, values = vm.band_data()
        floor = vm.settings.display_floor_db
        if nominal != self._nominal:
            self._nominal = nominal
            # 1/3 옥타브는 옥타브 중심만 큰 눈금 라벨
            major = [
                (i, band_label(f))
                for i, f in enumerate(nominal)
                if vm.fraction == 1 or f in FREQ_TICKS_HZ
            ]
            minor = [(i, "") for i in range(len(nominal))]
            self.plot.getAxis("bottom").setTicks([major, minor])
        x = np.arange(len(values), dtype=np.float64)
        self._bars.setOpts(x=x, height=values - floor, y0=floor)
        self.plot.setXRange(-0.6, max(len(nominal), 1) - 0.4, padding=0)
        self.plot.setYRange(floor, Y_MAX_DB, padding=0)

    def bar_heights(self) -> FloatArray:
        """테스트용: 현재 막대 높이 (dB, 하한 기준)."""
        h = self._bars.opts.get("height")
        return np.asarray(h if h is not None else [], dtype=np.float64)


class SpectrogramView(QWidget):
    """x: 시간(-창 길이 … 0 s), y: 로그 주파수 격자 번호(눈금은 Hz)."""

    def __init__(self, vm: SpectrogramViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vm = vm
        self.plot = new_plot()
        self.plot.setLabel("bottom", tr("chart.time"))
        self.plot.setLabel("left", tr("spec.freq"))
        self.image = pg.ImageItem()
        cmap = pg.colormap.get("viridis")
        self.image.setLookupTable(cmap.getLookupTable(nPts=256))
        self.plot.addItem(self.image)
        self._ticks_for: int | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.plot)
        self.apply_style()

    def apply_style(self) -> None:
        style_plot(self.plot)
        self.refresh()

    def refresh(self) -> None:
        vm = self._vm
        img = vm.image()
        freqs = vm.frequencies_hz
        if img is None or freqs is None:
            self.image.clear()
            self.plot.setXRange(-vm.window_s, 0, padding=0)
            return
        bins = img.shape[1]
        # ImageItem 기본 축 순서는 image[x, y]: (시간, 주파수) 배열을 그대로 쓴다
        self.image.setImage(img, autoLevels=False, levels=vm.levels)
        self.image.setRect(QRectF(-vm.window_s, 0.0, vm.window_s, float(bins)))
        if self._ticks_for != bins:
            self._ticks_for = bins
            logf = np.log10(freqs)
            ticks = [
                (float(np.interp(math.log10(f), logf, np.arange(bins))) + 0.5, band_label(f))
                for f in FREQ_TICKS_HZ
                if freqs[0] <= f <= freqs[-1]
            ]
            self.plot.getAxis("left").setTicks([ticks, []])
        self.plot.setXRange(-vm.window_s, 0, padding=0)
        self.plot.setYRange(0, bins, padding=0)
