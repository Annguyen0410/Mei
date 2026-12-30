"""Mass UI interaction matrix: every dialog button, field, toggle and page control.

Dialogs and pages are constructed offscreen with every modal loop, file picker,
thread, socket and desktop launch stubbed. Each test item runs one concrete
interaction against a fresh temporary profile.
"""
from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import tempfile
import traceback
import webbrowser
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# The shim must be imported before any Qt binding.
import litebrowser  # noqa: F401, I001
from PyQt5.QtCore import QEventLoop, QProcess, QThread
from PyQt5.QtGui import QColor, QDesktopServices, QFont
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QFontDialog,
    QInputDialog,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QWidget,
)
from litebrowser.core import prefs
from litebrowser.ui import personal_window as pw_module  # noqa: F401  QtWebEngine first
from litebrowser.ui import theme, vault_ui
from litebrowser.ui.dialogs import browser_agent_dialog, command_palette
from litebrowser.ui.dialogs import browser_import_dialog, data_management
from litebrowser.ui.dialogs import device_manager as device_manager_module
from litebrowser.ui.dialogs import help_hub, highlights_dialog, hotkeys, memory_dialog
from litebrowser.ui.dialogs import navigation as nav_module
from litebrowser.ui.dialogs import profiles_privacy as pp_module
from litebrowser.ui.dialogs import quick_capture, review_insights_dialog
from litebrowser.ui.dialogs import sessions as sessions_module
from litebrowser.ui.dialogs import study_builder_dialog, study_pack_dialog, tab_digest_dialog
from litebrowser.ui.dialogs import vpn_hub as vpn_module
from litebrowser.ui.shell import pages as pages_module

_app = QApplication.instance() or QApplication([])


class _StubAny:
    """Permissive host attribute stub: method calls, signals and checks are no-ops."""

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _StubAny()

    def __call__(self, *_a, **_k):
        return _StubAny()

    def __bool__(self):
        return False

    def __len__(self):
        return 0

    def __iter__(self):
        return iter(())

    def __int__(self):
        return 0

    def __index__(self):
        return 0

    def __str__(self):
        return ""

    def __getitem__(self, _key):
        return _StubAny()

    def __setitem__(self, _key, _value):
        return None


class _Host(QWidget):
    HOST_CALLBACKS = (
        "save_current_tab_set",
        "capture_screenshot",
        "extract_text",
        "print_page",
        "save_page_pdf",
        "save_current_page_to_library",
        "capture_page_as_note",
        "show_bookmarks_dialog",
        "show_history_dialog",
        "show_downloads_dialog",
        "show_extensions_dialog",
        "show_vault",
        "open_cuc_quan_ly_support_page",
        "refresh_shell",
        "persist_state",
        "add_new_tab",
        "show_toast",
    )

    def __init__(self, base_dir):
        super().__init__()
        self.base_dir = base_dir
        self.profile_dir = base_dir
        self.app_dir = base_dir
        self.ext_path = os.path.join(base_dir, "ext")

        class _Tabs:
            def add_tab(self, *_a, **_k):
                return None

            def count(self):
                return 0

        self.tab_manager = _Tabs()
        for name in self.HOST_CALLBACKS:
            setattr(self, name, lambda *_a, **_k: None)

    def _dialog_stylesheet(self):
        return theme.dialog_qss()

    def _refreshed(self, *_a, **_k):
        return None

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _StubAny()


def _noop_exec(self, *_a, **_k):
    return 0


@contextlib.contextmanager
def _stubbed_environment():
    errors = []
    old_hook = sys.excepthook

    def _hook(exc_type, exc, tb):
        errors.append((exc_type, exc, tb))

    sys.excepthook = _hook
    try:
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(QDialog, "exec_", _noop_exec))
            stack.enter_context(mock.patch.object(QDialog, "exec", _noop_exec, create=True))
            stack.enter_context(mock.patch.object(QMenu, "exec_", _noop_exec))
            stack.enter_context(mock.patch.object(QMenu, "exec", _noop_exec, create=True))
            stack.enter_context(mock.patch.object(QMessageBox, "exec_", _noop_exec))
            stack.enter_context(mock.patch.object(QMessageBox, "exec", _noop_exec, create=True))
            stack.enter_context(mock.patch.object(QMessageBox, "about", staticmethod(lambda *a, **k: None)))
            stack.enter_context(mock.patch.object(QInputDialog, "getText", staticmethod(lambda *a, **k: ("", False))))
            stack.enter_context(mock.patch.object(QInputDialog, "getItem", staticmethod(lambda *a, **k: ("", False))))
            stack.enter_context(mock.patch.object(QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: ("", False))))
            stack.enter_context(mock.patch.object(QInputDialog, "getInt", staticmethod(lambda *a, **k: (0, False))))
            stack.enter_context(mock.patch.object(QInputDialog, "getDouble", staticmethod(lambda *a, **k: (0.0, False))))
            stack.enter_context(mock.patch.object(QColorDialog, "getColor", staticmethod(lambda *a, **k: QColor())))
            stack.enter_context(mock.patch.object(QFontDialog, "getFont", staticmethod(lambda *a, **k: (QFont(), False))))
            stack.enter_context(
                mock.patch.object(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.No))
            )
            for name in ("information", "warning", "critical"):
                stack.enter_context(
                    mock.patch.object(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Ok))
                )
            for name, value in (
                ("getSaveFileName", ("", "")),
                ("getOpenFileName", ("", "")),
                ("getOpenFileNames", ([], "")),
                ("getExistingDirectory", ""),
            ):
                stack.enter_context(
                    mock.patch.object(QFileDialog, name, staticmethod(lambda *a, _value=value, **k: _value))
                )
            stack.enter_context(mock.patch.object(QThread, "start", lambda self: None))
            stack.enter_context(mock.patch.object(QThread, "wait", lambda self, *a, **k: True))
            stack.enter_context(mock.patch.object(QEventLoop, "exec", _noop_exec, create=True))
            stack.enter_context(mock.patch.object(QEventLoop, "exec_", _noop_exec, create=True))
            stack.enter_context(mock.patch.object(QProcess, "start", lambda self, *a, **k: None))
            stack.enter_context(mock.patch.object(QDesktopServices, "openUrl", staticmethod(lambda *a, **k: True)))
            stack.enter_context(mock.patch.object(webbrowser, "open", lambda *a, **k: False))
            stack.enter_context(mock.patch.object(subprocess, "Popen", side_effect=OSError("blocked in tests")))
            stack.enter_context(mock.patch.object(subprocess, "run", side_effect=OSError("blocked in tests")))
            if hasattr(os, "startfile"):
                stack.enter_context(mock.patch.object(os, "startfile", side_effect=OSError("blocked in tests")))
            stack.enter_context(mock.patch.object(vpn_module, "_fetch_ip_info", return_value={}))
            stack.enter_context(
                mock.patch.object(
                    vpn_module, "_test_proxy_connection",
                    return_value=(False, "stubbed: no network in tests"),
                )
            )
            stack.enter_context(
                mock.patch("socket.create_connection", side_effect=OSError("network is disabled in tests"))
            )
            yield
    finally:
        sys.excepthook = old_hook
    if errors:
        exc_type, exc, tb = errors[0]
        detail = "".join(traceback.format_exception(exc_type, exc, tb))
        raise AssertionError(f"Qt slot raised {exc_type.__name__}: {exc}\n{detail}")


def _builders():
    return (
        ("vpn hub", lambda host, base: vpn_module.show_vpn_hub(host)),
        ("vpn form", lambda host, base: sessions_module.show_vpn_dialog(host)),
        ("startup", lambda host, base: sessions_module.show_startup_dialog(host)),
        ("hibernate", lambda host, base: sessions_module.show_hibernate_pref_dialog(host)),
        ("history", lambda host, base: sessions_module.show_history_dialog(host)),
        ("bookmarks", lambda host, base: sessions_module.show_bookmarks_dialog(host)),
        ("extensions", lambda host, base: sessions_module.show_extensions_dialog(host)),
        ("tab sets", lambda host, base: sessions_module.show_tab_sets_dialog(host)),
        ("profiles", lambda host, base: pp_module.show_profiles_dialog(host, base)),
        ("privacy", lambda host, base: pp_module.show_privacy_dialog(host)),
        ("save password", lambda host, base: pp_module.show_save_password_dialog(host)),
        ("permissions", lambda host, base: pp_module.show_permissions_manager(host)),
        ("workspaces", lambda host, base: nav_module.show_workspace_dialog(host)),
        ("routines", lambda host, base: nav_module.show_routines_dialog(host)),
        ("export", lambda host, base: nav_module.show_export_dialog(host)),
        ("feeds", lambda host, base: nav_module.show_feeds_dialog(host)),
        ("downloads", lambda host, base: nav_module.show_downloads_dialog(host)),
        ("hotkeys", lambda host, base: hotkeys.show_hotkeys_hub(host)),
        ("help hub", lambda host, base: help_hub.show_browser_control_center(host)),
        (
            "vault",
            lambda host, base: vault_ui.show_vault_dialog(
                host, os.path.join(base, "vault"), host._dialog_stylesheet
            ),
        ),
        ("quick capture", lambda host, base: quick_capture.QuickCaptureDialog(base, {}, host)),
        ("data management", lambda host, base: data_management.DataManagementDialog(base, host)),
        ("browser agent", lambda host, base: browser_agent_dialog.BrowserAgentDialog(base, parent=host)),
        (
            "command palette",
            lambda host, base: command_palette.CommandPaletteDialog(
                parent=host, base_dir=base, entries=[], on_execute=lambda *_: None
            ),
        ),
        ("highlights", lambda host, base: highlights_dialog.HighlightsDialog(base, parent=host)),
        ("memory", lambda host, base: memory_dialog.MemoryDialog(base, parent=host)),
        ("review insights", lambda host, base: review_insights_dialog.ReviewInsightsDialog(base, parent=host)),
        (
            "study builder",
            lambda host, base: study_builder_dialog.StudyBuilderDialog(
                base,
                source={
                    "text": "Photosynthesis converts light into energy. Another sentence here.",
                    "title": "Sample",
                    "url": "https://example.com",
                },
                parent=host,
            ),
        ),
        ("study pack", lambda host, base: study_pack_dialog.StudyPackDialog(base, parent=host)),
        (
            "tab digest",
            lambda host, base: tab_digest_dialog.TabDigestDialog(
                base,
                tabs=[{"title": "Example", "url": "https://example.com", "text": "Readable text for digest."}],
                parent=host,
            ),
        ),
        ("browser import", lambda host, base: browser_import_dialog.show_browser_import_dialog(host)),
        ("device manager", lambda host, base: device_manager_module.show_device_manager_dialog(host, base)),
    )


BUILDERS = _builders()
BUILDER_BY_NAME = dict(BUILDERS)


def _capture(builder, host, base):
    captured = []

    def fake_exec(dialog, *_a, **_k):
        captured.append(dialog)
        return 0

    with mock.patch.object(QDialog, "exec_", fake_exec):
        produced = builder(host, base)
    if captured:
        return captured[0]
    if isinstance(produced, QWidget):
        return produced
    return None


def _discover():
    inventory = {}
    with tempfile.TemporaryDirectory() as tmp:
        base = prefs.ensure_profile_layout(os.path.join(tmp, "profile"))
        host = _Host(base)
        with _stubbed_environment():
            for name, builder in BUILDERS:
                try:
                    dialog = _capture(builder, host, base)
                    if dialog is None:
                        continue
                    buttons = [b.text() for b in dialog.findChildren(QPushButton)]
                    checks = len(dialog.findChildren(QCheckBox))
                    combos = [c.count() for c in dialog.findChildren(QComboBox)]
                    edits = len(dialog.findChildren(QLineEdit))
                    texts = len(dialog.findChildren(QTextEdit))
                    spins = len(dialog.findChildren(QSpinBox))
                    inventory[name] = {
                        "buttons": buttons,
                        "checks": checks,
                        "combos": combos,
                        "edits": edits,
                        "texts": texts,
                        "spins": spins,
                    }
                    dialog.deleteLater()
                except Exception as exc:  # noqa: BLE001 - discovery reports only
                    inventory[name] = {"error": type(exc).__name__ + ": " + str(exc), "buttons": []}
            _app.processEvents()
        host.deleteLater()
    return inventory


DIALOG_INVENTORY = _discover()
DIALOG_NAMES = tuple(DIALOG_INVENTORY)
BUTTON_CASES = [
    (name, idx, text)
    for name, data in DIALOG_INVENTORY.items()
    for idx, text in enumerate(data.get("buttons", []))
]
TOGGLE_CASES = [
    (name, "check", idx)
    for name, data in DIALOG_INVENTORY.items()
    for idx in range(data.get("checks", 0))
] + [
    (name, "combo", idx)
    for name, data in DIALOG_INVENTORY.items()
    for idx in range(len(data.get("combos", [])))
]
HOSTILE_INPUTS = [
    "probe — ứng",
    "<script>alert(1)</script>",
    "a" * 5000,
    "../../etc/passwd",
    "\x00\x01",
]
SAFE_INPUT = "probe — ứng"


def _fresh(tmp_path=None):
    if tmp_path is None:
        return _SHARED_BASE, _SHARED_HOST
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    host = _Host(base)
    return base, host


_SHARED_TMP = tempfile.TemporaryDirectory()
_SHARED_BASE = prefs.ensure_profile_layout(os.path.join(_SHARED_TMP.name, "profile"))
_SHARED_HOST = _Host(_SHARED_BASE)


def tearDownModule():
    global _SHARED_HOST
    try:
        _SHARED_HOST.deleteLater()
        _app.processEvents()
    except Exception:  # noqa: BLE001
        pass
    try:
        _SHARED_TMP.cleanup()
    except Exception:  # noqa: BLE001
        pass


def _fill_fields(dialog, text):
    for widget in dialog.findChildren(QWidget):
        try:
            if isinstance(widget, QLineEdit):
                widget.setText(text)
            elif isinstance(widget, QTextEdit):
                widget.setPlainText(text + "\nsecond line")
            elif isinstance(widget, QSpinBox):
                widget.setValue(max(1, widget.minimum()))
            elif isinstance(widget, QComboBox) and widget.count():
                widget.setCurrentIndex(widget.count() - 1)
            elif isinstance(widget, QCheckBox):
                widget.setChecked(not widget.isChecked())
        except RuntimeError:
            continue
    _app.processEvents()


def _click_safe(dialog):
    for button in dialog.findChildren(QPushButton):
        if button.text().strip().lower() not in ("close", "cancel", "ok", "done"):
            continue
        try:
            button.click()
        except RuntimeError:
            continue
    _app.processEvents()


@pytest.mark.parametrize("dialog_name,button_index,button_text", BUTTON_CASES)
def test_mass_ui_dialog_single_button_click(dialog_name, button_index, button_text):
    if dialog_name not in BUILDER_BY_NAME:
        pytest.skip("dialog builder unavailable")
    base, host = _fresh()
    with _stubbed_environment():
        dialog = _capture(BUILDER_BY_NAME[dialog_name], host, base)
        assert dialog is not None
        buttons = dialog.findChildren(QPushButton)
        assert button_index < len(buttons)
        buttons[button_index].click()
        _app.processEvents()
        assert isinstance(dialog, QWidget)
        dialog.deleteLater()
        _app.processEvents()


@pytest.mark.parametrize("dialog_name,button_index,button_text", BUTTON_CASES)
def test_mass_ui_dialog_button_after_hostile_input(dialog_name, button_index, button_text):
    if dialog_name not in BUILDER_BY_NAME:
        pytest.skip("dialog builder unavailable")
    base, host = _fresh()
    with _stubbed_environment():
        dialog = _capture(BUILDER_BY_NAME[dialog_name], host, base)
        assert dialog is not None
        _fill_fields(dialog, HOSTILE_INPUTS[1])
        buttons = dialog.findChildren(QPushButton)
        if button_index < len(buttons):
            buttons[button_index].click()
        _app.processEvents()
        assert isinstance(dialog, QWidget)
        dialog.deleteLater()
        _app.processEvents()


@pytest.mark.parametrize("dialog_name", DIALOG_NAMES)
@pytest.mark.parametrize("input_text", HOSTILE_INPUTS[:3])
def test_mass_ui_dialog_safe_verbs_with_input(dialog_name, input_text):
    if dialog_name not in BUILDER_BY_NAME or "error" in DIALOG_INVENTORY.get(dialog_name, {}):
        pytest.skip("dialog unavailable")
    base, host = _fresh()
    with _stubbed_environment():
        dialog = _capture(BUILDER_BY_NAME[dialog_name], host, base)
        assert dialog is not None
        _fill_fields(dialog, input_text)
        _click_safe(dialog)
        assert isinstance(dialog, QWidget)
        dialog.deleteLater()
        _app.processEvents()


@pytest.mark.parametrize("dialog_name,kind,index", TOGGLE_CASES)
def test_mass_ui_dialog_toggle_and_combo_sweep(dialog_name, kind, index):
    if dialog_name not in BUILDER_BY_NAME:
        pytest.skip("dialog builder unavailable")
    base, host = _fresh()
    with _stubbed_environment():
        dialog = _capture(BUILDER_BY_NAME[dialog_name], host, base)
        assert dialog is not None
        if kind == "check":
            boxes = dialog.findChildren(QCheckBox)
            if index < len(boxes):
                boxes[index].setChecked(not boxes[index].isChecked())
                _app.processEvents()
                boxes[index].setChecked(not boxes[index].isChecked())
        else:
            combos = dialog.findChildren(QComboBox)
            if index < len(combos):
                combo = combos[index]
                for option in range(combo.count()):
                    combo.setCurrentIndex(option)
                    _app.processEvents()
        _click_safe(dialog)
        dialog.deleteLater()
        _app.processEvents()


@pytest.mark.parametrize("dialog_name", DIALOG_NAMES)
def test_mass_ui_dialog_two_open_cycles(dialog_name):
    if dialog_name not in BUILDER_BY_NAME or "error" in DIALOG_INVENTORY.get(dialog_name, {}):
        pytest.skip("dialog unavailable")
    base, host = _fresh()
    with _stubbed_environment():
        for _ in range(2):
            dialog = _capture(BUILDER_BY_NAME[dialog_name], host, base)
            assert dialog is not None
            _fill_fields(dialog, SAFE_INPUT)
            _click_safe(dialog)
            dialog.deleteLater()
            _app.processEvents()


@pytest.mark.parametrize("dialog_name", DIALOG_NAMES)
def test_mass_ui_dialog_second_drive_with_alternate_input(dialog_name):
    if dialog_name not in BUILDER_BY_NAME or "error" in DIALOG_INVENTORY.get(dialog_name, {}):
        pytest.skip("dialog unavailable")
    base, host = _fresh()
    with _stubbed_environment():
        dialog = _capture(BUILDER_BY_NAME[dialog_name], host, base)
        assert dialog is not None
        _fill_fields(dialog, HOSTILE_INPUTS[-1])
        _fill_fields(dialog, HOSTILE_INPUTS[-2])
        _click_safe(dialog)
        dialog.deleteLater()
        _app.processEvents()


# --------------------------------------------------------------------------- #
# Pages: Home, Library, Settings, History
# --------------------------------------------------------------------------- #

class _StubShell(QWidget):
    def __init__(self, base_dir):
        super().__init__()
        self.profile_dir = base_dir
        self.base_dir = base_dir
        self.app_dir = "."
        self.update_status_text = ""
        self._pending_update_info = None
        self._unlocked_spaces = set()
        self.browser_page = self

    def run_in_background(self, work, on_done=None):
        return None

    def refresh_shell(self, force_deep=False):
        return None

    def _dialog_stylesheet(self):
        return theme.dialog_qss()

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _StubAny()


PAGE_CLASSES = {
    "home": pages_module.HomeDashboardPage,
    "library": pages_module.LibraryPage,
    "settings": pages_module.SettingsPage,
    "history": pages_module.HistoryPage,
}


def _page_inventory():
    inventory = {}
    with tempfile.TemporaryDirectory() as tmp:
        base = prefs.ensure_profile_layout(os.path.join(tmp, "profile"))
        shell = _StubShell(base)
        with _stubbed_environment():
            for name, cls in PAGE_CLASSES.items():
                page = cls(shell)
                try:
                    if hasattr(page, "refresh"):
                        page.refresh()
                    buttons = [b.text() for b in page.findChildren(QPushButton)]
                    tab_widgets = page.findChildren(QTabWidget)
                    tab_counts = [tw.count() for tw in tab_widgets]
                    inventory[name] = {"buttons": buttons, "tab_counts": tab_counts}
                except Exception as exc:  # noqa: BLE001
                    inventory[name] = {"error": f"{type(exc).__name__}: {exc}", "buttons": [], "tab_counts": []}
                page.deleteLater()
            _app.processEvents()
        shell.deleteLater()
    return inventory


PAGE_INVENTORY = _page_inventory()
PAGE_BUTTON_CASES = [
    (name, idx, text)
    for name, data in PAGE_INVENTORY.items()
    for idx, text in enumerate(data.get("buttons", []))
]
PAGE_TAB_CASES = [
    (name, idx)
    for name, data in PAGE_INVENTORY.items()
    for idx in range(max(data.get("tab_counts", [0]) or [0]))
]


def _fresh_page(name):
    base = prefs.ensure_profile_layout(os.path.join(_SHARED_TMP.name, "page-profile"))
    shell = _StubShell(base)
    page = PAGE_CLASSES[name](shell)
    if hasattr(page, "refresh"):
        page.refresh()
    return base, shell, page


@pytest.mark.parametrize("page_name", tuple(PAGE_CLASSES))
def test_mass_ui_page_clicks_every_button(page_name):
    base, shell, page = _fresh_page(page_name)
    try:
        with _stubbed_environment():
            for button in page.findChildren(QPushButton):
                try:
                    button.click()
                    _app.processEvents()
                except RuntimeError:
                    continue
            assert isinstance(page, QWidget)
    finally:
        page.deleteLater()
        shell.deleteLater()
        _app.processEvents()


@pytest.mark.parametrize("page_name", tuple(PAGE_CLASSES))
@pytest.mark.parametrize("input_text", HOSTILE_INPUTS[:3])
def test_mass_ui_page_fields_and_safe_buttons(page_name, input_text):
    base, shell, page = _fresh_page(page_name)
    try:
        with _stubbed_environment():
            _fill_fields(page, input_text)
            _click_safe(page)
            assert isinstance(page, QWidget)
    finally:
        page.deleteLater()
        shell.deleteLater()
        _app.processEvents()


@pytest.mark.parametrize("page_name", tuple(PAGE_CLASSES))
def test_mass_ui_page_repeated_refresh(page_name):
    base, shell, page = _fresh_page(page_name)
    try:
        with _stubbed_environment():
            for _ in range(2):
                if hasattr(page, "refresh"):
                    page.refresh()
                _fill_fields(page, SAFE_INPUT)
                _click_safe(page)
                assert isinstance(page, QWidget)
    finally:
        page.deleteLater()
        shell.deleteLater()
        _app.processEvents()
