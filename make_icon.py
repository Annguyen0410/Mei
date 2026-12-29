# -*- coding: utf-8 -*-
"""Generate the Mei brand icon: a warm espresso tile with a cream cup.

The icon is drawn for taskbar clarity first: the old pale-sand tile vanished
against a light Windows taskbar at 16-32px.  This version uses a deep
caramel-to-espresso ground with a bold cream cup, so the silhouette holds at
16px and still feels like the café table the rest of the app paints.

Emits icon.png (640x640) and a multi-resolution icon.ico (16-256px).
Run from the repository root:  python make_icon.py
"""
import os
import struct
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from litebrowser.qt import QtCore, QtGui

Qt = QtCore.Qt
QBuffer, QByteArray, QIODevice = QtCore.QBuffer, QtCore.QByteArray, QtCore.QIODevice
QPointF, QRectF = QtCore.QPointF, QtCore.QRectF
QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen = (
    QtGui.QColor,
    QtGui.QImage,
    QtGui.QLinearGradient,
    QtGui.QPainter,
    QtGui.QPainterPath,
    QtGui.QPen,
)

SIZE = 640
DESIGN = 256.0


def _stroke(base_logical: float, scale: float, minimum_px: float) -> float:
    """A stroke that scales with the icon but never thins below *minimum_px*."""
    return max(base_logical, minimum_px / max(scale, 0.001))


def _draw(painter: QPainter, size: int) -> None:
    """Draw the icon in a 256x256 coordinate space at *size* physical pixels."""
    p = painter
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    scale = size / DESIGN
    if scale != 1.0:
        p.scale(scale, scale)

    # --- Ground: a rich caramel / espresso rounded tile ---------------------
    # The strong mid-dark ground is what makes the icon visible on both a light
    # Windows taskbar and a dark one at 16px.
    tile = QRectF(8, 8, 240, 240)
    gradient = QLinearGradient(8, 8, 248, 248)
    gradient.setColorAt(0.0, QColor("#D39A62"))
    gradient.setColorAt(0.48, QColor("#A5683F"))
    gradient.setColorAt(1.0, QColor("#5C3722"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(gradient)
    p.drawRoundedRect(tile, 58, 58)

    # A very quiet inner rim catches the eye on dark taskbars without turning
    # into a border at large sizes.
    rim = QColor(255, 240, 219, 72)
    rim_pen = QPen(rim, _stroke(2.4, scale, 0.9))
    p.setPen(rim_pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(tile.adjusted(2.5, 2.5, -2.5, -2.5), 55.5, 55.5)

    cream = QColor("#FBF2E2")
    cream_soft = QColor(251, 242, 226, 228)

    # --- Saucer: one generous cream line under the cup ----------------------
    saucer_pen = QPen(cream_soft, _stroke(13, scale, 2.0))
    saucer_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(saucer_pen)
    p.drawLine(QPointF(50, 211), QPointF(188, 211))

    # --- Handle: drawn before the body so the join stays clean --------------
    handle_pen = QPen(cream, _stroke(17, scale, 2.4))
    handle_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(handle_pen)
    handle = QPainterPath(QPointF(158, 124))
    handle.cubicTo(QPointF(204, 128), QPointF(204, 168), QPointF(150, 170))
    p.drawPath(handle)

    # --- Cup body: a bold cream silhouette ----------------------------------
    cup = QPainterPath()
    cup.moveTo(54, 98)
    cup.lineTo(160, 98)
    cup.lineTo(149, 185)
    cup.quadTo(147, 197, 134, 197)
    cup.lineTo(82, 197)
    cup.quadTo(69, 197, 67, 185)
    cup.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(cream)
    p.drawPath(cup)

    # --- Coffee surface -----------------------------------------------------
    p.setBrush(QColor("#4E2B15"))
    p.drawEllipse(QRectF(60, 86, 94, 23))
    p.setBrush(QColor("#7A4723"))
    p.drawEllipse(QRectF(73, 91, 68, 11))

    # --- Steam: two broad curls, legible even at 16px ------------------------
    steam_pen = QPen(QColor(251, 242, 226, 226), _stroke(11, scale, 1.6))
    steam_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(steam_pen)
    for x, bend in ((86, 15), (130, 14)):
        steam = QPainterPath(QPointF(x, 77))
        steam.cubicTo(QPointF(x - bend, 61), QPointF(x + bend, 48), QPointF(x, 29))
        p.drawPath(steam)


def render(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    _draw(painter, size)
    painter.end()
    return image


def _png_bytes(image: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    buf.close()
    return bytes(ba.data())


def build_ico(sizes=(256, 128, 64, 48, 40, 32, 24, 20, 16)) -> bytes:
    """Assemble a multi-size ICO using PNG-compressed entries (Vista+)."""
    entries = []
    for size in sizes:
        entries.append((size, _png_bytes(render(size))))
    header = struct.pack("<HHH", 0, 1, len(entries))
    offset = 6 + 16 * len(entries)
    out = bytearray(header)
    for size, data in entries:
        dim = 0 if size >= 256 else size
        out += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    for _size, data in entries:
        out += data
    return bytes(out)


def main():
    png_path = os.path.join(ROOT, "icon.png")
    ico_path = os.path.join(ROOT, "icon.ico")
    render(SIZE).save(png_path, "PNG")
    with open(ico_path, "wb") as fh:
        fh.write(build_ico())
    print("wrote", png_path, os.path.getsize(png_path), "bytes")
    print("wrote", ico_path, os.path.getsize(ico_path), "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
