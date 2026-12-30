"""Programmatically drawn icons that follow the active theme.

Qt stylesheets cannot recolor icons, so theme-following icons are painted
with QPainter into a pixmap and re-generated whenever the theme/accent
changes (the shell does this in refresh_shell).
"""
from functools import lru_cache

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

__all__ = [
    "search_icon",
    "close_icon",
    "app_icon_path",
    "app_ico_path",
    "app_icon",
    "themed_app_icon",
    "brand_logo_path",
    "brand_pixmap",
    "refresh_taskbar_icon",
    "ui_asset_path",
    "lock_pixmap",
    "extension_icon",
]


def _app_asset_path(app_dir: str | None, filename: str) -> str:
    import os
    import sys

    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, filename))
    if app_dir:
        candidates.append(os.path.join(app_dir, filename))
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(os.path.dirname(os.path.dirname(here)), filename))
    for path in candidates:
        if os.path.isfile(path):
            return path
    return ""


def app_icon_path(app_dir: str | None = None, dark: bool = False) -> str:
    """Where icon.png (or icon-dark.png) lives for *this* run ("" if none).

    A frozen onefile build bundles the icons inside the archive
    (``sys._MEIPASS``) — they are NOT next to Mei.exe. Resolving only
    ``app_dir`` gave a null QIcon at runtime: the desktop shortcut looked fine
    (its icon comes from the .exe resource) while the taskbar showed a blank
    icon.
    """
    if dark:
        dark_path = _app_asset_path(app_dir, "icon-dark.png")
        if dark_path:
            return dark_path
    return _app_asset_path(app_dir, "icon.png")


def app_ico_path(app_dir: str | None = None, dark: bool = False) -> str:
    """Where the multi-size Windows icon.ico lives ("" when there is none)."""
    if dark:
        dark_path = _app_asset_path(app_dir, "icon-dark.ico")
        if dark_path:
            return dark_path
    return _app_asset_path(app_dir, "icon.ico")


def ui_asset_path(filename: str, app_dir: str | None = None) -> str:
    """Resolve our own PNG painting assets in dev and in a frozen one-file build."""
    import os
    import sys

    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, "litebrowser", "ui", "assets", filename))
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(here, "assets", filename))
    if app_dir:
        candidates.append(os.path.join(app_dir, "litebrowser", "ui", "assets", filename))
    for path in candidates:
        if os.path.isfile(path):
            return path
    return ""


@lru_cache(maxsize=64)
def _scaled_asset_pixmap_cached(path: str, size: int) -> QPixmap:
    source = QPixmap(path)
    if source.isNull():
        return source
    return source.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def lock_pixmap(state: str, size: int = 16, app_dir: str | None = None) -> QPixmap:
    """The address-bar lock asset: green when HTTPS, red when plain HTTP.

    Returns a null pixmap for non-web states (about/file/search), which the
    toolbar hides instead of showing a meaningless padlock.
    """
    filename = "lock_secure.png" if state == "secure" else "lock_insecure.png" if state == "insecure" else ""
    if not filename:
        return QPixmap()
    path = ui_asset_path(filename, app_dir)
    if not path:
        return QPixmap()
    return _scaled_asset_pixmap_cached(path, size)


@lru_cache(maxsize=16)
def _extension_icon_cached(path: str) -> QIcon:
    source = QPixmap(path)
    if source.isNull():
        return QIcon()
    icon = QIcon()
    for edge in (16, 18, 20, 24, 32):
        scaled = source.scaled(edge, edge, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if not scaled.isNull():
            icon.addPixmap(scaled)
    return icon


def extension_icon(app_dir: str | None = None) -> QIcon:
    """Our custom puzzle-piece asset for the Extensions toolbar button."""
    path = ui_asset_path("extension.png", app_dir)
    if not path:
        return QIcon()
    return QIcon(_extension_icon_cached(path))


def brand_logo_path(app_dir: str | None = None, dark: bool = False) -> str:
    """Where the transparent cup mark used by the shell lives ("" if none)."""
    import os
    import sys

    filename = "brand_dark.png" if dark else "brand_light.png"
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, "litebrowser", "ui", "assets", filename))
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(here, "assets", filename))
    if app_dir:
        candidates.append(
            os.path.join(app_dir, "litebrowser", "ui", "assets", filename)
        )
    for path in candidates:
        if os.path.isfile(path):
            return path
    return ""


def brand_pixmap(app_dir: str | None = None, dark: bool = False, size: int = 34):
    """The cup mark scaled for the shell's brand slot (null if unavailable)."""
    path = brand_logo_path(app_dir, dark=dark)
    if not path:
        return QPixmap()
    return _scaled_asset_pixmap_cached(path, size)


@lru_cache(maxsize=16)
def _app_icon_cached(path: str) -> QIcon:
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


def app_icon(app_dir: str | None = None, dark: bool = False) -> QIcon:
    """The Mei application icon, resolved the same way in every window.

    Returns a null QIcon when no icon.png is available so callers can keep
    their existing window icon instead of replacing it with a blank one.
    When *dark* is true the espresso-tile variant is used, falling back to the
    light icon if the dark file is missing.

    A QIcon loaded from the 640px PNG carries only one source bitmap; Windows
    then asks Qt to squash it down to 16px for the title bar and taskbar. Adding
    the standard taskbar sizes explicitly gives Qt a crisp pre-scaled pixmap
    for each slot.
    """
    path = app_icon_path(app_dir, dark=dark)
    if not path:
        return QIcon()
    return QIcon(_app_icon_cached(path))


def themed_app_icon(app_dir: str | None = None, base_dir: str | None = None) -> QIcon:
    """The app icon matching the profile's currently resolved light/dark theme."""
    dark = False
    try:
        from litebrowser.core import prefs
        from litebrowser.ui import theme

        palette = theme.palette(base_dir=base_dir or prefs.DEFAULT_BASE_DIR)
        dark = not theme._is_light_color(palette["MAIN_BG"])
    except (ImportError, KeyError, TypeError, ValueError):
        dark = False
    return app_icon(app_dir, dark=dark)


def _send_native_taskbar_icon(hwnd: int, ico_path: str) -> bool:
    """Publish fresh HICONs on *hwnd* through WM_SETICON (Windows only)."""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        load_image = user32.LoadImageW
        load_image.argtypes = [
            wintypes.HINSTANCE,
            wintypes.LPCWSTR,
            ctypes.c_uint,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]
        load_image.restype = ctypes.c_void_p
        send_message = user32.SendMessageW
        send_message.argtypes = [
            wintypes.HWND,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        send_message.restype = ctypes.c_void_p

        # SM_CXICON/SM_CYICON and SM_CXSMICON/SM_CYSMICON. Loading a fresh
        # handle per slot lets Explorer replace an icon it cached during the
        # first-show race instead of deduplicating the old HICON away.
        big_w = int(user32.GetSystemMetrics(11)) or 32
        big_h = int(user32.GetSystemMetrics(12)) or 32
        small_w = int(user32.GetSystemMetrics(49)) or 16
        small_h = int(user32.GetSystemMetrics(50)) or 16
        image_icon = 1
        lr_loadfromfile = 0x0010
        hbig = load_image(None, ico_path, image_icon, big_w, big_h, lr_loadfromfile)
        hsmall = load_image(None, ico_path, image_icon, small_w, small_h, lr_loadfromfile)
        if not hbig or not hsmall:
            return False
        send_message(hwnd, 0x0080, 1, hbig)  # WM_SETICON, ICON_BIG
        send_message(hwnd, 0x0080, 0, hsmall)  # WM_SETICON, ICON_SMALL
        return True
    except (AttributeError, OSError, ValueError):
        return False


def refresh_taskbar_icon(widget, app_dir: str | None = None, dark: bool = False) -> bool:
    """Make Explorer replace Qt's generic fallback with the Mei app icon.

    The window becomes visible before the first deferred stylesheet polish
    (~0.5 s on a complex shell). Windows asks for WM_GETICON during that
    window; when the request lands inside the blocked main thread Explorer
    falls back to Qt's generic class icon and caches it for the taskbar button.
    Re-publishing the icon once initial refresh ends refreshes that cached
    button (fresh HICON handles, or a Qt clear+set fallback).
    """
    import sys

    if sys.platform != "win32":
        return False
    try:
        hwnd = int(widget.winId())
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return False
    if not hwnd:
        return False
    ico = app_ico_path(app_dir, dark=dark)
    if ico and _send_native_taskbar_icon(hwnd, ico):
        return True
    icon = app_icon(app_dir, dark=dark)
    if icon.isNull():
        return False
    try:
        widget.setWindowIcon(QIcon())
        widget.setWindowIcon(icon)
    except (AttributeError, RuntimeError, TypeError):
        return False
    return True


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
