"""아날로그 게이지. ViewModel의 spl·held·색 구간을 그린다 (자체 상태 없음)."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from dbmeter.ui.qt import theme
from dbmeter.ui.qt.viewmodels.meter_viewmodel import MeterViewModel, Zone

SCALE_MAX_DB = 130.0
START_DEG = 225.0  # 왼쪽 아래에서 시작
SPAN_DEG = 270.0  # 시계 방향으로 270°


class GaugeWidget(QWidget):
    def __init__(self, vm: MeterViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._vm = vm
        self.setMinimumSize(240, 240)
        vm.changed.connect(self.update)

    def _scale_min(self) -> float:
        return self._vm.settings.display_floor_db

    def _angle(self, level_db: float) -> float:
        lo, hi = self._scale_min(), SCALE_MAX_DB
        frac = (min(max(level_db, lo), hi) - lo) / (hi - lo)
        return START_DEG - frac * SPAN_DEG

    def paintEvent(self, event: QPaintEvent) -> None:
        side = min(self.width(), self.height()) - 16
        rect = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        center = rect.center()
        radius = side / 2
        band = max(8.0, side * 0.06)

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        arc_rect = rect.adjusted(band, band, -band, -band)

        # 색 구간 트랙
        settings = self._vm.settings
        bounds = [
            (self._scale_min(), settings.zone_warn_db, Zone.SAFE),
            (settings.zone_warn_db, settings.zone_danger_db, Zone.WARN),
            (settings.zone_danger_db, SCALE_MAX_DB, Zone.DANGER),
        ]
        for lo, hi, zone in bounds:
            if hi <= lo:
                continue
            a0, a1 = self._angle(lo), self._angle(hi)
            color = QColor(theme.ZONE_COLORS[zone])  # 공유 상수를 변경하지 않도록 복사
            color.setAlpha(90)
            pen = QPen(color, band, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            p.drawArc(arc_rect, round(a0 * 16), round((a1 - a0) * 16))

        # 현재 값 호
        spl = self._vm.spl
        if not math.isnan(spl):
            color = theme.ZONE_COLORS[self._vm.zone]
            p.setPen(QPen(color, band, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            a0, a1 = self._angle(self._scale_min()), self._angle(spl)
            p.drawArc(arc_rect, round(a0 * 16), round((a1 - a0) * 16))

        # 눈금과 라벨 (10 dB 간격)
        font = QFont(self.font())
        font.setPointSizeF(max(7.0, side * 0.035))
        p.setFont(font)
        tick_outer = radius - band * 2.2
        lo_tick = math.ceil(self._scale_min() / 10) * 10
        for level in range(int(lo_tick), int(SCALE_MAX_DB) + 1, 10):
            rad = math.radians(self._angle(level))
            cos, sin = math.cos(rad), -math.sin(rad)
            p.setPen(QPen(theme.TEXT_DIM, 2))
            p.drawLine(
                QPointF(center.x() + cos * tick_outer, center.y() + sin * tick_outer),
                QPointF(center.x() + cos * (tick_outer - 8), center.y() + sin * (tick_outer - 8)),
            )
            lr = tick_outer - 22
            label_rect = QRectF(center.x() + cos * lr - 16, center.y() + sin * lr - 9, 32, 18)
            p.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, str(level))

        # Peak Hold 표시 (삼각형 마커)
        held = self._vm.held
        if not math.isnan(held):
            rad = math.radians(self._angle(held))
            cos, sin = math.cos(rad), -math.sin(rad)
            r_tip = radius - band * 2.0
            r_base = radius - 2
            perp = QPointF(-sin, cos) * (band * 0.6)
            tip = QPointF(center.x() + cos * r_tip, center.y() + sin * r_tip)
            base = QPointF(center.x() + cos * r_base, center.y() + sin * r_base)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.ACCENT)
            p.drawPolygon(QPolygonF([tip, base + perp, base - perp]))

        # 바늘
        if not math.isnan(spl):
            rad = math.radians(self._angle(spl))
            needle = radius - band * 3.2
            p.setPen(QPen(theme.TEXT, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(
                center,
                QPointF(center.x() + math.cos(rad) * needle, center.y() - math.sin(rad) * needle),
            )
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.TEXT)
        p.drawEllipse(center, 6, 6)
        p.end()
