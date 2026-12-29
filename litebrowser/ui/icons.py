"""Programmatically drawn icons that follow the active theme.

Qt stylesheets cannot recolor icons, so theme-following icons are painted
with QPainter into a pixmap and re-generated whenever the theme/accent
changes (the shell does this in refresh_shell).
"""
from litebrowser.qt import QtCore, QtGui

Qt = QtCore.Qt
QPointF, QRectF = QtCore.QPointF, QtCore.QRectF
QColor, QIcon, QPainter, QPen, QPixmap = (
    QtGui.QColor,
    QtGui.QIcon,
    QtGui.QPainter,
    QtGui.QPen,
    QtGui.QPixmap,
)

__all__ = ["search_icon", "close_icon", "app_icon_path", "app_icon"]


def app_icon_path(app_dir: str | None = None) -> str:
    """Where icon.png lives for *this* run ("" when there is none).

    A frozen onefile build bundles icon.png inside the archive
    (``sys._MEIPASS``) — it is NOT next to Mei.exe. Resolving only ``app_dir``
    gave a null QIcon at runtime: the desktop shortcut looked fine (its icon
    comes from the .exe resource) while the taskbar showed a blank icon.
    """
    import os
    import sys

    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, "icon.png"))
    if app_dir:
        candidates.append(os.path.join(app_dir, "icon.png"))
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(os.path.dirname(os.path.dirname(here)), "icon.png"))
    for path in candidates:
        if os.path.isfile(path):
            return path
    return ""


def app_icon(app_dir: str | None = None) -> QIcon:
    """The Mei application icon, resolved the same way in every window.

    Returns a null QIcon when no icon.png is available so callers can keep
    their existing window icon instead of replacing it with a blank one.

    A QIcon loaded from the 640px PNG carries only one source bitmap; Windows
    then asks Qt to squash it down to 16px for the title bar and taskbar. Adding
    the standard taskbar sizes explicitly gives Qt a crisp pre-scaled pixmap
    for each slot, which keeps the cream cup legible in the taskbar.
    """
    path = app_icon_path(app_dir)
    if not path:
        return QIcon()
    icon = QIcon(path)
    source = QPixmap(path)
    if source.isNull():
        return icon
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        scaled = source.scaled(
            size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        if not scaled.isNull():
            icon.addPixmap(scaled)
    return icon


def search_icon(color: str = "#9ca3af") -> QIcon:
    """A magnifying-glass search glyph drawn in ``color``."""
    pm = QPixmap(32, 32)
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing, True)
    pen = QPen(QColor(color))
    pen.setWidth(3)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.drawEllipse(QRectF(6.0, 6.0, 15.0, 15.0))
    handle_pen = QPen(QColor(color))
    handle_pen.setWidth(4)
    handle_pen.setCapStyle(Qt.RoundCap)
    painter.setPen(handle_pen)
    painter.drawLine(QPointF(19.0, 19.0), QPointF(25.5, 25.5))
    painter.end()
    return QIcon(pm)

def close_icon(color: str = "#8a7a66") -> QIcon:
    """A thin cross drawn in ``color`` (replaces the stock Windows close glyph)."""
    pm = QPixmap(32, 32)
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing, True)
    pen = QPen(QColor(color))
    pen.setWidth(2)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.drawLine(QPointF(9.0, 9.0), QPointF(23.0, 23.0))
    painter.drawLine(QPointF(23.0, 9.0), QPointF(9.0, 23.0))
    painter.end()
    return QIcon(pm)
