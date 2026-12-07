"""색상 상수와 다크 테마 스타일시트. (라이트 테마·설정 연동은 Phase 2)"""

from __future__ import annotations

from PySide6.QtGui import QColor

from dbmeter.ui.qt.viewmodels.meter_viewmodel import Zone

BG = QColor("#15181d")
SURFACE = QColor("#1f242b")
TEXT = QColor("#e8eaed")
TEXT_DIM = QColor("#8b929b")
TRACK = QColor("#2c333c")
ACCENT = QColor("#4aa8ff")

ZONE_COLORS: dict[Zone, QColor] = {
    Zone.SAFE: QColor("#3ecf6e"),
    Zone.WARN: QColor("#f2c94c"),
    Zone.DANGER: QColor("#ff5a5a"),
}

STYLESHEET = f"""
QWidget {{ background: {BG.name()}; color: {TEXT.name()}; font-size: 13px; }}
QFrame#card {{ background: {SURFACE.name()}; border-radius: 10px; }}
QLabel#cardTitle {{ color: {TEXT_DIM.name()}; font-size: 12px; background: transparent; }}
QLabel#cardValue {{ font-size: 26px; font-weight: 600; background: transparent; }}
QLabel#bigValue {{ font-size: 72px; font-weight: 700; }}
QLabel#unit {{ color: {TEXT_DIM.name()}; font-size: 18px; }}
QLabel#hold {{ color: {ACCENT.name()}; font-size: 15px; }}
QPushButton {{
    background: {SURFACE.name()}; border: 1px solid {TRACK.name()};
    border-radius: 6px; padding: 6px 14px;
}}
QPushButton:checked {{
    background: {ACCENT.name()}; color: #0b0d10; border-color: {ACCENT.name()};
}}
QPushButton#primary {{ background: {ACCENT.name()}; color: #0b0d10; font-weight: 600; }}
QPushButton:hover {{ border-color: {ACCENT.name()}; }}
QComboBox, QCheckBox {{ padding: 4px; }}
QStatusBar {{ color: {TEXT_DIM.name()}; }}
"""
