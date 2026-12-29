"""Quiet Café layout + taskbar-clarity icon regression checks.

The layout pass removed the rail's duplicate brand and uppercase section
headings, gave the shell and workspaces a calmer rhythm, and flattened the
double sidebar/box chrome. The icon pass replaced the pale sand tile (which
disappeared on a light Windows taskbar at 16-32px) with a high-contrast
caramel/espresso tile and a cream cup, and registers the AppUserModelID before
QApplication so the taskbar entry is identified from the first frame.
"""
import os
import struct
import subprocess
import sys
import textwrap

import litebrowser  # noqa: F401 - activates the Qt shim
from litebrowser.qt import QtGui, QtWidgets
from litebrowser.ui import icons, theme

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ensure_qapp():
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication(["mei-cafe-test"])
    return app


_QAPP = _ensure_qapp()


def _luminance(color):
    def channel(value):
        value = value / 255.0
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(color.red()) + 0.7152 * channel(color.green()) + 0.0722 * channel(color.blue())


def _ico_sizes(path):
    data = open(path, "rb").read()
    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    assert reserved == 0 and kind == 1, "not an ICO file"
    sizes = set()
    for index in range(count):
        width, height = struct.unpack_from("<BB", data, 6 + index * 16)
        sizes.add((width or 256, height or 256))
    return sizes


def test_app_icon_has_taskbar_sizes_and_high_contrast_artwork():
    icon = icons.app_icon(ROOT)
    assert not icon.isNull()
    available = {(size.width(), size.height()) for size in icon.availableSizes()}
    for size in ((16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48)):
        assert size in available, (size, available)

    image = QtGui.QImage(os.path.join(ROOT, "icon.png"))
    assert not image.isNull()
    assert image.hasAlphaChannel()
    assert image.pixelColor(0, 0).alpha() == 0, "outside the rounded tile must stay transparent"

    # Sample the tile ground (left of the cup) against the cream cup body:
    # the old pale-sand icon had almost no luminance gap here.
    ground = image.pixelColor(100, 300)
    cup = image.pixelColor(300, 380)
    assert ground.alpha() > 200 and cup.alpha() > 200
    assert abs(_luminance(ground) - _luminance(cup)) > 0.35


def test_icon_ico_ships_every_windows_taskbar_size():
    sizes = _ico_sizes(os.path.join(ROOT, "icon.ico"))
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        assert (size, size) in sizes, sorted(sizes)


def test_windows_app_identity_is_registered_before_qapplication():
    source = open(os.path.join(ROOT, "litebrowser", "main.py"), encoding="utf-8").read()
    identity = source.index("SetCurrentProcessExplicitAppUserModelID")
    app_creation = source.index("app = QApplication(qt_argv)")
    assert identity < app_creation, "the taskbar id must exist before Qt creates hidden windows"
    assert "Mei.Desktop" in source
    assert "app.setWindowIcon(_icon)" in source


def test_cafe_layout_qss_is_flat_and_airy():
    qss = theme.main_qss("minimal", "brass")
    topbar = qss[qss.index("#ShellTopBar"): qss.index("#BrandWrap")]
    assert "min-height: 68px" in topbar
    assert "qlineargradient(" in topbar
    assert "border-bottom: 1px solid" in topbar

    rail = qss[qss.index("#LeftRail, #Sidebar"): qss.index("#RailSectionLabel")]
    assert "border-right: none" in rail
    # The browser's inner tab desk must not paint a second tan rail.
    sidebar_override = qss[qss.index("#Sidebar {"): qss.index("#RailSectionLabel")]
    assert "background:" in sidebar_override and "border: none" in sidebar_override

    nav = qss[qss.index("#NavButton {"): qss.index("#NavButton:hover")]
    assert "border-radius:" in nav and "border-left: none" in nav
    omnibar = qss[qss.index("#ShellOmnibar {"): qss.index("#ShellOmnibar:hover")]
    assert "min-height: 40px" in omnibar
    assert "border-radius:" in omnibar
    status = qss[qss.index("#StatusStrip {"): qss.index("#StatusPill")]
    assert "padding: 4px 12px" in status


_LAYOUT_PROBE = textwrap.dedent(
    """
    import os, sys, tempfile
    from unittest import mock
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (
        os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
        + " --disable-gpu --no-sandbox --disable-software-rasterizer"
    )
    import litebrowser  # noqa: F401
    from litebrowser.qt import QtWidgets
    from litebrowser.core import prefs
    from litebrowser.ui.app_shell import AppShell
    from litebrowser.ui.icons import app_icon

    app = QtWidgets.QApplication(["mei-layout-probe"])
    tmp = tempfile.mkdtemp(prefix="mei_cafe_probe_")
    base = prefs.ensure_profile_layout(os.path.join(tmp, "profile"))
    prefs.save_pref(base, "onboarding_done", True)
    prefs.save_pref(base, "reduced_motion", "reduce")
    with mock.patch.object(AppShell, "_startup_update_check"), mock.patch.object(
        AppShell, "_init_tray"
    ), mock.patch.object(AppShell, "_init_global_hotkey"):
        shell = AppShell(base, app_dir=os.getcwd(), window_slot="secondary")
    shell.resize(1440, 900)
    shell.show()
    for _ in range(6):
        app.processEvents()

    assert not app_icon(os.getcwd()).isNull()
    assert not shell.windowIcon().isNull(), "the shell window lost its taskbar icon"
    assert shell.findChild(QtWidgets.QLabel, "RailBrand") is None, "the rail repeats the top-bar brand"
    assert shell.rail_section_labels and all(
        not label.isVisible() for label in shell.rail_section_labels
    ), "uppercase rail sections should stay quiet"
    sizes = shell.split.sizes()
    assert 120 <= sizes[0] <= 170, "the menu rail should be narrow, got %s" % (sizes,)
    assert shell._rail.layout().contentsMargins().left() >= 12
    assert shell._rail.layout().spacing() >= 6
    assert shell._top_bar.height() >= 64, shell._top_bar.height()
    assert shell.omnibar.minimumHeight() >= 38
    for button in shell.nav_buttons.values():
        assert button.minimumHeight() >= 36 and button.isVisible()
    home_margins = shell.home_page._content_pane.layout().contentsMargins()
    assert home_margins.left() >= 32 and home_margins.top() >= 24, home_margins
    print("ALL_OK")
    """
)


def test_shell_layout_probe_reports_simplified_rail_and_icon():
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env["QTWEBENGINE_CHROMIUM_FLAGS"] = (
        env.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
        + " --disable-gpu --no-sandbox --disable-software-rasterizer"
    )
    env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, "-c", _LAYOUT_PROBE],
        capture_output=True,
        text=True,
        timeout=90,
        cwd=ROOT,
        env=env,
    )
    assert proc.returncode == 0, proc.stdout + "\n" + proc.stderr
    assert "ALL_OK" in proc.stdout, proc.stdout
