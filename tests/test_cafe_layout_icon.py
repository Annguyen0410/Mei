"""Quiet Café layout + taskbar-clarity icon regression checks.

The layout pass removed the rail's duplicate brand and uppercase section
headings, gave the shell and workspaces a calmer rhythm, and flattened the
double sidebar/box chrome. The icon pass uses the illustrated quiet-table cup
mark (sage porcelain, terracotta coffee, pale steam and coral strokes) on a
light cream tile and a dark espresso tile; the shell, new-tab header and taskbar
switch between the light and dark cut-outs with the resolved theme, and the
AppUserModelID is registered before QApplication so the taskbar entry is
identified from the first frame.
"""
import os
import struct
import subprocess
import sys
import textwrap
import types
from unittest import mock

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
    for dark, filename in ((False, "icon.png"), (True, "icon-dark.png")):
        icon = icons.app_icon(ROOT, dark=dark)
        assert not icon.isNull(), filename
        available = {(size.width(), size.height()) for size in icon.availableSizes()}
        for size in ((16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48)):
            assert size in available, (filename, size, available)

        image = QtGui.QImage(os.path.join(ROOT, filename))
        assert not image.isNull(), filename
        assert image.hasAlphaChannel()
        assert image.pixelColor(0, 0).alpha() == 0, (
            "outside the rounded tile must stay transparent: " + filename
        )

        # Sample the tile ground against the cup/steam artwork: the mark must
        # stay clearly legible on both light and dark taskbars.
        ground = image.pixelColor(100, 300)
        mark = image.pixelColor(320, 300)
        assert ground.alpha() > 200 and mark.alpha() > 200
        assert abs(_luminance(ground) - _luminance(mark)) > 0.35, filename


def test_theme_logo_assets_and_dark_icon_selection():
    for name in ("brand_light.png", "brand_dark.png"):
        path = os.path.join(ROOT, "litebrowser", "ui", "assets", name)
        assert os.path.isfile(path), name
        image = QtGui.QImage(path)
        assert not image.isNull() and image.hasAlphaChannel(), name
        assert image.pixelColor(0, 0).alpha() == 0, f"{name} must be a transparent cut-out"

    assert icons.app_icon_path(ROOT, dark=True).endswith("icon-dark.png")
    assert icons.app_ico_path(ROOT, dark=True).endswith("icon-dark.ico")
    assert not icons.brand_pixmap(ROOT, dark=False, size=34).isNull()
    assert not icons.brand_pixmap(ROOT, dark=True, size=34).isNull()
    assert not icons.themed_app_icon(ROOT).isNull()


def test_taskbar_icon_republish_uses_the_dark_icon_when_theme_is_dark():
    ico = os.path.join(ROOT, "icon-dark.ico")
    widget = mock.Mock()
    widget.winId.return_value = 43210
    with mock.patch.object(sys, "platform", "win32"), mock.patch.object(
        icons, "_send_native_taskbar_icon", return_value=True
    ) as send_native:
        assert icons.refresh_taskbar_icon(widget, ROOT, dark=True) is True
    send_native.assert_called_once_with(43210, ico)


def test_icon_ico_ships_every_windows_taskbar_size():
    sizes = _ico_sizes(os.path.join(ROOT, "icon.ico"))
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        assert (size, size) in sizes, sorted(sizes)


def test_taskbar_icon_republish_sends_fresh_handles_without_clearing():
    ico = os.path.join(ROOT, "icon.ico")
    assert icons.app_ico_path(ROOT) == ico
    widget = mock.Mock()
    widget.winId.return_value = 43210
    with mock.patch.object(sys, "platform", "win32"), mock.patch.object(
        icons, "app_ico_path", return_value=ico
    ), mock.patch.object(
        icons, "_send_native_taskbar_icon", return_value=True
    ) as send_native:
        assert icons.refresh_taskbar_icon(widget, ROOT) is True
    send_native.assert_called_once_with(43210, ico)
    widget.setWindowIcon.assert_not_called()


def test_taskbar_icon_republish_falls_back_to_qt_resend():
    widget = mock.Mock()
    widget.winId.return_value = 43210
    with mock.patch.object(sys, "platform", "win32"), mock.patch.object(
        icons, "app_ico_path", return_value=""
    ), mock.patch.object(icons, "_send_native_taskbar_icon") as send_native:
        assert icons.refresh_taskbar_icon(widget, ROOT) is True
    send_native.assert_not_called()
    assert widget.setWindowIcon.call_count == 2
    assert widget.setWindowIcon.call_args_list[1].args[0].isNull() is False


def test_app_shell_republishes_taskbar_icon_once_after_refresh():
    from litebrowser.ui.app_shell import AppShell

    fake = types.SimpleNamespace(app_dir=ROOT)
    with mock.patch.object(icons, "refresh_taskbar_icon", return_value=True) as refresh:
        AppShell._refresh_taskbar_icon(fake)
        AppShell._refresh_taskbar_icon(fake)
    refresh.assert_called_once_with(fake, ROOT)

    dark_fake = types.SimpleNamespace(app_dir=ROOT, _brand_dark=True)
    with mock.patch.object(icons, "refresh_taskbar_icon", return_value=True) as refresh:
        AppShell._refresh_taskbar_icon(dark_fake)
    refresh.assert_called_once_with(dark_fake, ROOT, dark=True)


def test_apply_brand_logo_swaps_mark_icon_and_taskbar_on_theme_flip():
    from litebrowser.ui.app_shell import AppShell

    fake = types.SimpleNamespace(
        app_dir=ROOT,
        _taskbar_icon_refreshed=True,
        brand_glyph=mock.Mock(),
        tray=None,
    )
    fake.setWindowIcon = mock.Mock()
    pixmap = QtGui.QPixmap(34, 34)
    icon = QtGui.QIcon(pixmap)
    with mock.patch.object(icons, "brand_pixmap", return_value=pixmap) as brand, \
            mock.patch.object(icons, "app_icon", return_value=icon) as app_i, \
            mock.patch.object(icons, "refresh_taskbar_icon", return_value=True) as refresh, \
            mock.patch("litebrowser.ui.app_shell.QApplication") as qapp:
        qapp.instance.return_value = None
        AppShell._apply_brand_logo(fake, False)
        refresh.assert_not_called()
        AppShell._apply_brand_logo(fake, True)
    brand.assert_called_with(ROOT, dark=True, size=34)
    app_i.assert_called_with(ROOT, dark=True)
    fake.brand_glyph.setPixmap.assert_called_with(pixmap)
    assert fake.setWindowIcon.call_count >= 1
    refresh.assert_called_once_with(fake, ROOT, dark=True)


def test_deferred_init_republishes_icon_after_shell_refresh():
    source = open(os.path.join(ROOT, "litebrowser", "ui", "app_shell.py"), encoding="utf-8").read()
    deferred = source.split("def _deferred_init", 1)[1].split("def _refresh_taskbar_icon", 1)[0]
    assert "self.refresh_shell()" in deferred
    assert "self._refresh_taskbar_icon()" in deferred
    assert deferred.index("self.refresh_shell()") < deferred.index("self._refresh_taskbar_icon()")


class _FakeStack:
    def __init__(self, index=0):
        self._index = index
        self.page = None

    def currentIndex(self):
        return self._index

    def setCurrentIndex(self, index):
        self._index = index

    def currentWidget(self):
        return self.page


class _FakeButton:
    def __init__(self):
        self.checked = None

    def setChecked(self, value):
        self.checked = value


class _FakeLabel:
    def __init__(self):
        self.text = ""

    def setText(self, text):
        self.text = text


def _workspace_switch_shell():
    return types.SimpleNamespace(
        workspace_index={"home": 0, "ai": 1, "personal": 2, "library": 3},
        stack=_FakeStack(),
        nav_buttons={"home": _FakeButton(), "ai": _FakeButton()},
        lbl_status=_FakeLabel(),
        profile_dir=os.path.join(ROOT, "unused-profile"),
        _unlocked_spaces=set(),
        _hide_feature_popup=lambda: None,
        _sync_rail_indicator=lambda animate=True: None,
        _apply_compact_shell_layout=lambda: None,
        _animate_workspace_change=lambda name, previous="": None,
        _active_workspace="home",
        _private_locked=True,
        _insight_cache=None,
        insights=types.SimpleNamespace(isVisible=lambda: False),
        home_page=types.SimpleNamespace(refresh=lambda: None),
        ai_page=types.SimpleNamespace(_privacy_locked=True),
        personal_page=types.SimpleNamespace(refresh_all=lambda: None),
        library_page=types.SimpleNamespace(
            refresh=lambda query: None,
            ed_search=types.SimpleNamespace(text=lambda: ""),
        ),
        width=lambda: 1280,
    )


def test_passcode_prompt_uses_ask_ai_label_for_ai_workspace():
    import litebrowser.ui.app_shell as app_shell_mod
    from litebrowser.ui.app_shell import AppShell

    shell = _workspace_switch_shell()
    with mock.patch.object(
        app_shell_mod.security, "is_unlocked", return_value=False
    ), mock.patch.object(
        app_shell_mod.security, "ensure_unlocked", return_value=True
    ) as ensure, mock.patch.object(
        app_shell_mod.theme, "animate_entrance"
    ):
        assert AppShell.switch_workspace(shell, "ai") is True
    ensure.assert_called_once_with(shell, shell.profile_dir, title="Open Ask AI")
    assert shell.lbl_status.text == "Workspace: Ask AI"

    for name, label in (("personal", "Personal"), ("library", "Library")):
        shell = _workspace_switch_shell()
        shell.workspace_index[name] = shell.stack.currentIndex() + 1
        with mock.patch.object(
            app_shell_mod.security, "is_unlocked", return_value=False
        ), mock.patch.object(
            app_shell_mod.security, "ensure_unlocked", return_value=True
        ) as ensure, mock.patch.object(
            app_shell_mod.theme, "animate_entrance"
        ):
            assert AppShell.switch_workspace(shell, name) is True
        ensure.assert_called_once_with(shell, shell.profile_dir, title=f"Open {label}")
        assert shell.lbl_status.text == f"Workspace: {label}"


def test_reduced_motion_workspace_status_never_shows_raw_ai_key():
    from litebrowser.ui.app_shell import AppShell

    shell = types.SimpleNamespace(
        lbl_status=_FakeLabel(),
        profile_dir=os.path.join(ROOT, "unused-profile"),
        stack=_FakeStack(),
        _fast_status_reveal=None,
    )
    with mock.patch("litebrowser.ui.motion.allowed", return_value=False):
        AppShell._animate_workspace_change(shell, "ai")
    assert shell.lbl_status.text == "Workspace: Ask AI"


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
    # The bar opens at its compact single-row height; a hard 68px min-height
    # made it start oversized and only shrink after a collapse/expand round trip.
    assert "min-height: 68px" not in topbar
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
    brand_glyph = shell.findChild(QtWidgets.QLabel, "BrandGlyph")
    brand_pix = brand_glyph.pixmap() if brand_glyph is not None else None
    assert brand_pix is not None and not brand_pix.isNull(), "the top-bar cup logo is missing"
    brand_sub = shell.findChild(QtWidgets.QLabel, "BrandSub")
    assert brand_sub is not None and brand_sub.text() == "The Quiet Place", (
        brand_sub.text() if brand_sub is not None else "BrandSub missing"
    )
    assert shell.findChild(QtWidgets.QLabel, "RailBrand") is None, "the rail repeats the top-bar brand"
    assert shell.rail_section_labels and all(
        not label.isVisible() for label in shell.rail_section_labels
    ), "uppercase rail sections should stay quiet"
    sizes = shell.split.sizes()
    assert 120 <= sizes[0] <= 170, "the menu rail should be narrow, got %s" % (sizes,)
    assert shell._rail.layout().contentsMargins().left() >= 12
    assert shell._rail.layout().spacing() >= 6
    initial_top = shell._top_bar.height()
    assert 64 <= initial_top <= 72, (
        "the top bar should open at its compact single-row height, got %s" % initial_top
    )
    # Collapse -> expand must not change the frame: the collapsed strip keeps
    # the expand chip compact at the right edge, and expanding returns to the
    # exact same compact height it opened at.
    shell.btn_toggle_topbar.click()
    for _ in range(3):
        app.processEvents()
    collapsed_top = shell._top_bar.height()
    assert collapsed_top <= 40, collapsed_top
    toggle = shell.btn_toggle_topbar
    assert toggle.isVisible() and toggle.width() <= 70, toggle.geometry()
    assert toggle.geometry().right() >= shell._top_bar.width() - 40, toggle.geometry()
    shell.btn_toggle_topbar.click()
    for _ in range(3):
        app.processEvents()
    assert shell._top_bar.height() == initial_top, (
        "expanding after collapse resized the top bar from %s to %s"
        % (initial_top, shell._top_bar.height())
    )
    rail_toggle = shell.btn_rail_toggle
    rail_before = rail_toggle.size()
    shell.btn_rail_toggle.click()
    for _ in range(3):
        app.processEvents()
    shell.btn_rail_toggle.click()
    for _ in range(3):
        app.processEvents()
    assert rail_toggle.size() == rail_before, (
        "rail collapse/expand changed the toggle frame from %s to %s"
        % (rail_before, rail_toggle.size())
    )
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
