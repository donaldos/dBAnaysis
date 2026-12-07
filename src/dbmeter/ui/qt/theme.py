"""라이트/다크 테마. 위젯은 그릴 때마다 current()의 색을 읽는다."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from dbmeter.app.config import ThemeName
from dbmeter.ui.qt.viewmodels.meter_viewmodel import Zone


@dataclass(frozen=True)
class Palette:
    name: ThemeName
    bg: str
    surface: str
    text: str
    text_dim: str
    track: str
    accent: str
    on_accent: str
    warn_bg: str
    warn_text: str
    zones: dict[Zone, str]

    def color(self, attr: str) -> QColor:
        return QColor(getattr(self, attr))

    def zone_color(self, zone: Zone) -> QColor:
        return QColor(self.zones[zone])


DARK = Palette(
    name=ThemeName.DARK,
    bg="#15181d",
    surface="#1f242b",
    text="#e8eaed",
    text_dim="#8b929b",
    track="#2c333c",
    accent="#4aa8ff",
    on_accent="#0b0d10",
    warn_bg="#3a2f12",
    warn_text="#f2c94c",
    zones={Zone.SAFE: "#3ecf6e", Zone.WARN: "#f2c94c", Zone.DANGER: "#ff5a5a"},
)

LIGHT = Palette(
    name=ThemeName.LIGHT,
    bg="#f5f6f8",
    surface="#ffffff",
    text="#1c1f24",
    text_dim="#5f6670",
    track="#d9dde3",
    accent="#1f6fd1",
    on_accent="#ffffff",
    warn_bg="#fff4d6",
    warn_text="#7a5600",
    zones={Zone.SAFE: "#1f9d4d", Zone.WARN: "#c98a00", Zone.DANGER: "#d93636"},
)

_PALETTES = {ThemeName.DARK: DARK, ThemeName.LIGHT: LIGHT}
_current = DARK
_FUSION_PROP = "dbmeterFusionStyle"


def current() -> Palette:
    return _current


def stylesheet(p: Palette) -> str:
    return f"""
QWidget {{ background: {p.bg}; color: {p.text}; font-size: 13px; }}
QFrame#card {{ background: {p.surface}; border-radius: 10px; }}
QGroupBox {{
    background: {p.surface}; border: 1px solid {p.track}; border-radius: 10px;
    margin-top: 14px; padding: 10px;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {p.text_dim}; }}
QGroupBox QLabel, QGroupBox QCheckBox {{ background: transparent; }}
QLabel#cardTitle {{ color: {p.text_dim}; font-size: 12px; background: transparent; }}
QLabel#cardValue {{ font-size: 26px; font-weight: 600; background: transparent; }}
QLabel#bigValue {{ font-size: 72px; font-weight: 700; }}
QLabel#unit {{ color: {p.text_dim}; font-size: 18px; }}
QLabel#hold {{ color: {p.accent}; font-size: 15px; }}
QLabel#danger {{ color: {p.zones[Zone.DANGER]}; font-size: 15px; font-weight: 700; }}
QLabel#dim {{ color: {p.text_dim}; background: transparent; }}
QFrame#banner {{ background: {p.warn_bg}; border-radius: 8px; }}
QFrame#banner QLabel {{ color: {p.warn_text}; background: transparent; }}
QFrame#alert {{ background: {p.zones[Zone.DANGER]}; border-radius: 8px; }}
QFrame#alert QLabel {{ color: #ffffff; font-weight: 700; background: transparent; }}
QPushButton {{
    background: {p.surface}; border: 1px solid {p.track};
    border-radius: 6px; padding: 6px 14px;
}}
QPushButton:checked {{ background: {p.accent}; color: {p.on_accent}; border-color: {p.accent}; }}
QPushButton#primary {{ background: {p.accent}; color: {p.on_accent}; font-weight: 600; }}
QPushButton:hover {{ border-color: {p.accent}; }}
QPushButton:disabled {{ color: {p.text_dim}; }}
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{
    background: {p.surface}; border: 1px solid {p.track}; border-radius: 6px; padding: 4px 6px;
}}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0; border: none; }}
QCheckBox::indicator {{
    width: 14px; height: 14px; border: 1px solid {p.text_dim}; border-radius: 3px;
    background: {p.surface};
}}
QCheckBox::indicator:checked {{ background: {p.accent}; border-color: {p.accent}; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ padding: 8px 18px; color: {p.text_dim}; border: none; }}
QTabBar::tab:selected {{ color: {p.text}; border-bottom: 2px solid {p.accent}; }}
QTableWidget {{ background: {p.surface}; gridline-color: {p.track}; border: 1px solid {p.track}; }}
QTableWidget::item {{ padding: 2px 6px; }}
QTableWidget::item:selected {{ background: {p.accent}; color: {p.on_accent}; }}
QHeaderView::section {{ background: {p.bg}; color: {p.text_dim}; border: none; padding: 4px; }}
QProgressBar {{ border: 1px solid {p.track}; border-radius: 6px; text-align: center; }}
QProgressBar::chunk {{ background: {p.accent}; border-radius: 6px; }}
QStatusBar {{ color: {p.text_dim}; }}
"""


def qpalette(p: Palette) -> QPalette:
    """스타일시트가 닿지 않는 곳(대화상자·툴팁·메뉴·스크롤바)도 테마 색을 쓰게 한다.

    지정하지 않으면 OS 다크/라이트 모드(macOS·Windows)가 섞여 들어온다.
    """
    role = QPalette.ColorRole
    pal = QPalette()
    for r, c in (
        (role.Window, p.bg), (role.WindowText, p.text), (role.Base, p.surface),
        (role.AlternateBase, p.bg), (role.Text, p.text), (role.Button, p.surface),
        (role.ButtonText, p.text), (role.Highlight, p.accent),
        (role.HighlightedText, p.on_accent), (role.ToolTipBase, p.surface),
        (role.ToolTipText, p.text), (role.PlaceholderText, p.text_dim), (role.Link, p.accent),
        (role.Mid, p.track), (role.Dark, p.track), (role.Light, p.surface),
    ):  # fmt: skip
        pal.setColor(r, QColor(c))
    for r in (role.Text, role.WindowText, role.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, r, QColor(p.text_dim))
    return pal


def apply(name: ThemeName, app: QApplication | None = None) -> Palette:
    """테마를 바꾸고 스타일시트를 적용한다. 그래프 등은 호출자가 다시 그리게 한다."""
    global _current
    _current = _PALETTES[name]
    target = app if app is not None else QApplication.instance()
    if isinstance(target, QApplication):
        # 플랫폼 기본 스타일(windows11, macOS)은 스타일시트와 섞이면 스핀박스·체크박스가
        # 깨지므로 모든 OS에서 Fusion을 쓴다 (같은 모양)
        # (스타일시트가 적용되면 style().name()이 비므로 속성으로 한 번만 지정)
        if not target.property(_FUSION_PROP):
            target.setStyle("Fusion")
            target.setProperty(_FUSION_PROP, True)
        target.setPalette(qpalette(_current))
        target.setStyleSheet(stylesheet(_current))
    return _current
