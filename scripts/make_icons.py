"""앱 아이콘 생성 (개발용, 결과물은 저장소에 포함).

    uv run python scripts/make_icons.py

출력:
    src/dbmeter/ui/qt/resources/dbmeter.png   1024 px (창 아이콘, macOS 앱 아이콘 원본)
    launchers/windows/dbmeter.ico             16~256 px (PNG 압축 항목, Windows Vista+)
"""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen

ROOT = Path(__file__).resolve().parents[1]
PNG_OUT = ROOT / "src" / "dbmeter" / "ui" / "qt" / "resources" / "dbmeter.png"
ICO_OUT = ROOT / "launchers" / "windows" / "dbmeter.ico"
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)

BG = QColor("#1b1f27")
ZONES = (("#3ecf6a", 0.55), ("#f2c744", 0.78), ("#ef5350", 1.0))  # 녹·노·빨 (게이지 비율)
NEEDLE = QColor("#ffffff")
TEXT = QColor("#e6e9ef")


def draw(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = float(size)

    # 배경: 둥근 사각형 (macOS 아이콘 격자처럼 약간 안쪽)
    m = s * 0.06
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(BG)
    p.drawRoundedRect(QRectF(m, m, s - 2 * m, s - 2 * m), s * 0.2, s * 0.2)

    # 게이지 호: 225° → -45° (시계 방향 270°)
    width = s * 0.085
    r = s * 0.30
    c = QPointF(s / 2, s * 0.53)
    rect = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
    start, span = 225.0, -270.0
    prev = 0.0
    for color, end in ZONES:
        pen = QPen(QColor(color), width)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(pen)
        p.drawArc(rect, round((start + span * prev) * 16), round(span * (end - prev) * 16))
        prev = end

    # 바늘 (약 70 % 위치)
    ang = math.radians(start + span * 0.68)
    tip = QPointF(c.x() + math.cos(ang) * r * 0.92, c.y() - math.sin(ang) * r * 0.92)
    pen = QPen(NEEDLE, max(1.0, s * 0.035))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.drawLine(c, tip)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(NEEDLE)
    p.drawEllipse(c, s * 0.045, s * 0.045)

    # "dB" (작은 크기에서는 생략)
    if size >= 32:
        f = QFont()
        f.setBold(True)
        f.setPixelSize(max(1, round(s * 0.17)))
        p.setFont(f)
        p.setPen(TEXT)
        p.drawText(QRectF(0, s * 0.66, s, s * 0.22), Qt.AlignmentFlag.AlignCenter, "dB")
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data.data())


def write_ico(path: Path, sizes: tuple[int, ...]) -> None:
    """PNG 압축 항목으로 다중 크기 ICO를 만든다 (ICONDIR + ICONDIRENTRY*n + PNG*n)."""
    images = [png_bytes(draw(n)) for n in sizes]
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries = b""
    for n, data in zip(sizes, images, strict=True):
        dim = 0 if n >= 256 else n  # 0 = 256
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.write_bytes(header + entries + b"".join(images))


def main() -> None:
    _app = QGuiApplication(sys.argv)
    PNG_OUT.parent.mkdir(parents=True, exist_ok=True)
    ICO_OUT.parent.mkdir(parents=True, exist_ok=True)
    draw(1024).save(str(PNG_OUT), "PNG")
    write_ico(ICO_OUT, ICO_SIZES)
    print(f"{PNG_OUT.relative_to(ROOT)}\n{ICO_OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
