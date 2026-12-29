# -*- coding: utf-8 -*-
"""Generate the Mei brand icons from the illustrated cup mark.

The logo is the quiet-table coffee cup: sage porcelain, a terracotta coffee
surface, pale steam and two coral steam strokes.  Two transparent cut-outs
live in ``litebrowser/ui/assets`` (``brand_light.png`` and ``brand_dark.png``)
so the shell, the new-tab header and the app icon all read one artwork.

This script wraps that mark on a rounded tile and emits:

* ``icon.png`` / ``icon.ico``            - light theme (cream tile)
* ``icon-dark.png`` / ``icon-dark.ico``  - dark theme (espresso tile)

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
QRectF = QtCore.QRectF
QColor, QImage, QPainter, QPainterPath = (
    QtGui.QColor,
    QtGui.QImage,
    QtGui.QPainter,
    QtGui.QPainterPath,
)

SIZE = 640
DESIGN = 256.0
TILE_BACKGROUNDS = {
    False: QColor("#FFF8EE"),
    True: QColor("#28201E"),
}
ASSET_DIR = os.path.join(ROOT, "litebrowser", "ui", "assets")


def brand_art_path(dark: bool) -> str:
    return os.path.join(ASSET_DIR, "brand_dark.png" if dark else "brand_light.png")


def _draw(painter: QPainter, size: int, dark: bool) -> None:
    """Draw one icon in a 256x256 coordinate space at *size* pixels."""
    p = painter
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    scale = size / DESIGN
    if scale != 1.0:
        p.scale(scale, scale)

    # Rounded tile: cream paper for the light theme, deep espresso for dark.
    tile = QRectF(8, 8, 240, 240)
    rounded = QPainterPath()
    rounded.addRoundedRect(tile, 54, 54)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(TILE_BACKGROUNDS[dark])
    p.drawPath(rounded)

    # The cup mark is already a transparent, square-padded cut-out; keep it
    # inside the tile with an even breathing margin.
    art = QImage(brand_art_path(dark))
    if not art.isNull():
        p.save()
        p.setClipPath(rounded)
        target = tile.adjusted(16, 13, -16, -13)
        scaled = art.scaled(
            int(target.width()), int(target.height()),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        x = target.x() + (target.width() - scaled.width()) / 2.0
        y = target.y() + (target.height() - scaled.height()) / 2.0
        p.drawImage(int(round(x)), int(round(y)), scaled)
        p.restore()


def render(size: int, dark: bool = False) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    _draw(painter, size, dark)
    painter.end()
    return image


def _png_bytes(image: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    buf.close()
    return bytes(ba.data())


def build_ico(sizes=(256, 128, 64, 48, 40, 32, 24, 20, 16), dark: bool = False) -> bytes:
    """Assemble a multi-size ICO using PNG-compressed entries (Vista+)."""
    entries = []
    for size in sizes:
        entries.append((size, _png_bytes(render(size, dark=dark))))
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
    outputs = (
        ("icon.png", "icon.ico", False),
        ("icon-dark.png", "icon-dark.ico", True),
    )
    for png_name, ico_name, dark in outputs:
        png_path = os.path.join(ROOT, png_name)
        ico_path = os.path.join(ROOT, ico_name)
        render(SIZE, dark=dark).save(png_path, "PNG")
        with open(ico_path, "wb") as fh:
            fh.write(build_ico(dark=dark))
        print("wrote", png_path, os.path.getsize(png_path), "bytes")
        print("wrote", ico_path, os.path.getsize(ico_path), "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
