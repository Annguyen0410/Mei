# -*- coding: utf-8 -*-
"""Generate the Mei brand icon: a minimal espresso tile with an M monogram.

The mark is a professional, reduced logo: a deep espresso rounded tile, a bold
cream "M" drawn as a single rounded stroke, and a small gold coffee bean above
the valley.  It keeps the café identity of the product while staying legible at
16-32px on both light and dark Windows taskbars.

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
QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient = (
    QtGui.QColor,
    QtGui.QImage,
    QtGui.QLinearGradient,
    QtGui.QPainter,
    QtGui.QPainterPath,
    QtGui.QPen,
    QtGui.QRadialGradient,
)

SIZE = 640
DESIGN = 256.0

CREAM = QColor("#F8ECDB")
GOLD = QColor("#E7B879")
INK = QColor("#2A170D")


def _stroke(base_logical: float, scale: float, minimum_px: float) -> float:
    """A stroke that scales with the icon but never thins below *minimum_px*."""
    return max(base_logical, minimum_px / max(scale, 0.001))


def _monogram_path() -> QPainterPath:
    path = QPainterPath(QPointF(62, 184))
    path.lineTo(QPointF(62, 88))
    path.lineTo(QPointF(128, 150))
    path.lineTo(QPointF(194, 88))
    path.lineTo(QPointF(194, 184))
    return path


def _bean_crease_path() -> QPainterPath:
    path = QPainterPath(QPointF(111, 49))
    path.cubicTo(QPointF(121, 40), QPointF(133, 57), QPointF(145, 47))
    return path


def _draw(painter: QPainter, size: int) -> None:
    """Draw the icon in a 256x256 coordinate space at *size* physical pixels."""
    p = painter
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    scale = size / DESIGN
    if scale != 1.0:
        p.scale(scale, scale)

    # --- Ground: deep espresso rounded tile --------------------------------
    tile = QRectF(8, 8, 240, 240)
    gradient = QLinearGradient(34, 8, 226, 248)
    gradient.setColorAt(0.0, QColor("#3B2418"))
    gradient.setColorAt(0.55, QColor("#28160D"))
    gradient.setColorAt(1.0, QColor("#180C06"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(gradient)
    p.drawRoundedRect(tile, 54, 54)

    if size >= 32:
        # Soft warm light from the top-left; skipped on tiny taskbar sizes so
        # the silhouette stays crisp instead of washing out.
        glow = QRadialGradient(QPointF(84, 54), 175)
        glow.setColorAt(0.0, QColor(255, 226, 192, 26))
        glow.setColorAt(1.0, QColor(255, 226, 192, 0))
        p.setBrush(glow)
        p.drawRoundedRect(tile.adjusted(1, 1, -1, -1), 53, 53)

        rim = QPen(QColor(255, 236, 214, 36), _stroke(1.8, scale, 0.7))
        p.setPen(rim)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(tile.adjusted(2.2, 2.2, -2.2, -2.2), 52, 52)

    # --- M monogram: one bold cream stroke ---------------------------------
    pen = QPen(CREAM, _stroke(28, scale, 2.6))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(_monogram_path())

    # --- Coffee bean above the valley --------------------------------------
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(GOLD)
    p.save()
    p.translate(128, 49)
    p.rotate(-26)
    p.drawEllipse(QRectF(-19, -11, 38, 22))
    p.restore()
    if size >= 32:
        crease = QPen(INK, _stroke(3.4, scale, 1.0))
        crease.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(crease)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(_bean_crease_path())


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
