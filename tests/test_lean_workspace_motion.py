"""Lean workspace + motion system (1.3.0.0) regression checks.

Covers the command palette registry/dispatch, Focus mode restore semantics,
the browser's idempotent Zen entry point, the animated AI dock and the new
motion token/window-fade primitive, including Reduced Motion settling.
"""
import os
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401 - activates the Qt shim before widget imports

from litebrowser.qt import QtCore, QtWidgets

from litebrowser.core import prefs
from litebrowser.ui import motion, theme
from litebrowser.ui.app_shell import AppShell
from litebrowser.ui.app_shell_omnibar import OmnibarMixin
from litebrowser.ui.dialogs.command_palette import CommandPaletteDialog
from litebrowser.ui.dialogs.shell_palette import (
    _build_entries,
    add_feature_row,
    quick_action_entries,
    search_entries,
)
from litebrowser.ui.main_window.window_mixins import DockingMixin
from litebrowser.ui.main_window.window_nav_mixins import NavLifecycleMixin

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["mei-lean-tests"])


def _profile(tmp_path, mode="reduce"):
    base = prefs.ensure_profile_layout(os.path.join(str(tmp_path), "profile"))
    prefs.save_pref(base, "onboarding_done", True)
    prefs.save_pref(base, "reduced_motion", mode)
    return base


def _pump(ms):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


def test_motion_tokens_and_window_fade_reduced_motion(tmp_path):
    allow = _profile(tmp_path / "allow", "allow")
    assert prefs.motion_duration_ms(allow, motion.FAST) == 120
    assert prefs.motion_duration_ms(allow, motion.SLOW) == 280
    for name in ("FAST", "SLOW", "EASE_IN", "fade_window"):
        assert name in motion.__all__

    widget = QtWidgets.QWidget()
    widget.setWindowOpacity(0.4)
    reduction = prefs.ensure_profile_layout(os.path.join(str(tmp_path), "reduce"))
    prefs.save_pref(reduction, "reduced_motion", "reduce")
    assert motion.fade_window(widget, start=0.0, end=1.0, base_dir=reduction) is None
    assert widget.windowOpacity() == 1.0

    animation = motion.fade_window(widget, start=0.0, end=1.0, base_dir=allow)
    assert animation is not None
    _pump(motion.duration(allow, motion.STANDARD) + 120)
    assert abs(widget.windowOpacity() - 1.0) < 0.01
    widget.deleteLater()


def test_quick_actions_are_searchable_without_changing_feature_registry(tmp_path):
    base = _profile(tmp_path)
    actions = quick_action_entries()
    assert len(actions) >= 10
    assert all(entry["kind"] == "action" for entry in actions)
    assert "focus-mode" in {entry["payload"] for entry in actions}

    feature_entries = _build_entries(SimpleNamespace(app_dir=os.getcwd()))
    assert "action" not in {entry["kind"] for entry in feature_entries}

    rows = search_entries(feature_entries, base, "focus")
    assert any(row["kind"] == "action" and row["payload"] == "focus-mode" for row in rows)


def test_command_palette_filters_and_runs_selected_entry(tmp_path):
    base = _profile(tmp_path)
    executed = []
    dialog = CommandPaletteDialog(
        None, base_dir=base, entries=[], on_execute=executed.append
    )
    assert dialog.list_widget.count() >= 10

    dialog.search_edit.setText("focus")
    assert any(
        row["payload"] == "focus-mode" for row in dialog._rows
    )
    assert dialog.selected_entry()["payload"] == "focus-mode"
    assert dialog.run_selected() is True
    assert executed and executed[-1]["payload"] == "focus-mode"

    dialog.search_edit.setText("zzzz-no-match")
    assert dialog.selected_entry() is None
    assert dialog.run_selected() is False
    dialog.deleteLater()


def test_palette_and_inline_rows_are_not_clipped_by_shell_qss(tmp_path):
    """Regression 1.3.0.1: the shell's QSS item padding cascaded into the
    palette dialog and shrank each custom row widget to a ~3px strip."""
    base = _profile(tmp_path)
    parent = QtWidgets.QWidget()
    parent._dialog_stylesheet = lambda: theme.dialog_qss("minimal", "brass")
    parent.setStyleSheet(theme.main_qss("minimal", "brass"))

    dialog = CommandPaletteDialog(
        parent, base_dir=base, entries=[], on_execute=lambda _entry: None
    )
    dialog.show()
    _app.processEvents()
    list_widget = dialog.list_widget
    for index in range(min(3, list_widget.count())):
        item = list_widget.item(index)
        row = list_widget.itemWidget(item)
        assert row is not None
        assert row.height() >= 27, (index, row.height())
        assert row.height() <= list_widget.visualItemRect(item).height()
        for label in row.findChildren(QtWidgets.QLabel):
            assert label.height() >= label.fontMetrics().height(), (
                label.text(),
                label.height(),
                label.fontMetrics().height(),
            )
    dialog.close()

    popup = QtWidgets.QListWidget(parent)
    popup.setObjectName("FeaturePopupList")
    for entry in _build_entries(SimpleNamespace(app_dir=os.getcwd()))[:3]:
        add_feature_row(popup, entry, base)
    popup.resize(600, 240)
    popup.show()
    _app.processEvents()
    for index in range(3):
        item = popup.item(index)
        row = popup.itemWidget(item)
        assert row is not None and row.height() >= 27
        for label in row.findChildren(QtWidgets.QLabel):
            assert label.height() >= label.fontMetrics().height()
    popup.close()


def test_palette_action_dispatch_routes_quick_actions():
    calls = []
    browser = SimpleNamespace(
        _copilot_study=lambda: calls.append("study"),
        _copilot_digest_tabs=lambda: calls.append("digest"),
    )
    host = SimpleNamespace(
        browser_page=browser,
        switch_workspace=lambda name: calls.append(("workspace", name)) or True,
        toggle_focus_mode=lambda: calls.append("focus"),
        _toggle_rail=lambda: calls.append("rail"),
        toggle_insights=lambda: calls.append("insights"),
        open_quick_capture=lambda: calls.append("capture"),
        open_memory_dialog=lambda: calls.append("memory"),
        open_highlights_dialog=lambda: calls.append("highlights"),
    )
    for action in (
        "focus-mode",
        "toggle-rail",
        "toggle-insights",
        "quick-capture",
        "memory",
        "highlights",
        "study-builder",
        "digest-tabs",
        "open-settings",
    ):
        AppShell._run_palette_action(host, action)
    assert calls == [
        "focus",
        "rail",
        "insights",
        "capture",
        "memory",
        "highlights",
        ("workspace", "browser"),
        "study",
        ("workspace", "browser"),
        "digest",
        ("workspace", "settings"),
    ]

    dispatched = []
    stub = SimpleNamespace(_run_palette_action=dispatched.append)
    OmnibarMixin._execute_shell_palette(stub, {"kind": "action", "payload": "focus-mode"})
    assert dispatched == ["focus-mode"]

    with mock.patch("litebrowser.ui.dialogs.show_hotkeys_hub") as hotkeys, mock.patch(
        "litebrowser.ui.dialogs.show_browser_control_center"
    ) as help_hub:
        AppShell._run_palette_action(host, "hotkeys")
        AppShell._run_palette_action(host, "help")
    assert hotkeys.called and help_hub.called


class _FakeWidget:
    def __init__(self, visible=True):
        self._visible = bool(visible)
        self.minimum_width = 0

    def isVisible(self):
        return self._visible

    def setVisible(self, visible):
        self._visible = bool(visible)

    def show(self):
        self._visible = True

    def hide(self):
        self._visible = False

    def setMinimumWidth(self, width):
        self.minimum_width = int(width)


class _FakeBrowserChrome:
    def __init__(self):
        self.zen_calls = []

    def set_zen_mode(self, enabled, announce=True):
        self.zen_calls.append((bool(enabled), bool(announce)))


class _FocusHost:
    def __init__(self, base_dir):
        self.profile_dir = base_dir
        self._top_bar = _FakeWidget(True)
        self._rail = _FakeWidget(True)
        self.insights = _FakeWidget(False)
        self.status_strip = _FakeWidget(True)
        self._feature_popup = _FakeWidget(True)
        self.btn_focus_exit = QtWidgets.QPushButton("Exit focus · F10")
        self.btn_focus_exit.hide()
        self.browser_page = _FakeBrowserChrome()
        self._closing = False
        self._focus_mode = False
        self._focus_restore = {}
        self._last_shell_layout_key = "initial"
        self.flashes = []
        self.layout_calls = 0

    def _hide_feature_popup(self):
        self._feature_popup.hide()

    def _apply_compact_shell_layout(self):
        self.layout_calls += 1

    def _flash_status(self, message):
        self.flashes.append(message)

    def _position_focus_exit(self):
        pass


def test_focus_mode_hides_shell_and_restores_exact_state(tmp_path):
    base = _profile(tmp_path)
    host = _FocusHost(base)
    AppShell.toggle_focus_mode(host)
    assert host._focus_mode is True
    for widget in (host._top_bar, host._rail, host.insights, host.status_strip, host._feature_popup):
        assert widget.isVisible() is False
    assert host.btn_focus_exit.isVisible() is True
    assert host.browser_page.zen_calls == [(True, False)]
    assert host.flashes and "Focus mode" in host.flashes[-1]

    AppShell.toggle_focus_mode(host)
    assert host._focus_mode is False
    assert host._top_bar.isVisible() is True
    assert host._rail.isVisible() is True
    assert host.insights.isVisible() is False  # previously hidden stays hidden
    assert host.status_strip.isVisible() is True
    assert host.btn_focus_exit.isVisible() is False
    assert host.browser_page.zen_calls[-1] == (False, False)
    host.btn_focus_exit.deleteLater()


class _ZenStub:
    def __init__(self):
        self.sidebarWidget = _FakeWidget(True)
        self.topbar = _FakeWidget(True)
        self.load_progress = _FakeWidget(True)
        self.ai_dock = _FakeWidget(True)
        self._zen_mode = False
        self._zen_restore = {}
        self.dock_sizes = 0
        self.responsive = 0
        self.flashes = []

    def _apply_dock_sizes(self):
        self.dock_sizes += 1

    def _apply_responsive_layout(self):
        self.responsive += 1

    def _flash_status(self, message):
        self.flashes.append(message)


def test_browser_zen_mode_is_idempotent_and_restores_ai_dock():
    stub = _ZenStub()
    NavLifecycleMixin.set_zen_mode(stub, True, announce=False)
    NavLifecycleMixin.set_zen_mode(stub, True, announce=False)
    assert stub.sidebarWidget.isVisible() is False
    assert stub.topbar.isVisible() is False
    assert stub.ai_dock.isVisible() is False
    assert stub.flashes == []

    NavLifecycleMixin.set_zen_mode(stub, False, announce=False)
    NavLifecycleMixin.set_zen_mode(stub, False, announce=False)
    assert stub.sidebarWidget.isVisible() is True
    assert stub.topbar.isVisible() is True
    assert stub.load_progress.isVisible() is True
    assert stub.ai_dock.isVisible() is True
    assert stub.flashes == []


class _SizeSplit(QtWidgets.QWidget):
    def __init__(self, sizes):
        super().__init__()
        self.resize(1000, 600)
        self._sizes = list(sizes)
        self.set_calls = []

    def sizes(self):
        return list(self._sizes)

    def setSizes(self, sizes):
        self._sizes = list(sizes)
        self.set_calls.append(list(sizes))


class _DockHost(DockingMixin):
    def __init__(self, base_dir, ai_visible=False):
        self.base_dir = base_dir
        self.panel_split = _SizeSplit([0, 966, 0, 0, 34])
        self.split_dock = _FakeWidget(False)
        self.panel_dock = _FakeWidget(False)
        self.ai_dock = _FakeWidget(ai_visible)


def test_ai_dock_sizes_and_reduced_motion_slide(tmp_path):
    base = _profile(tmp_path)
    host = _DockHost(base, ai_visible=False)
    assert host._dock_sizes_for(True) == [0, 606, 0, 360, 34]
    assert host._dock_sizes_for(False) == [0, 966, 0, 0, 34]

    host._animate_ai_dock(True)
    assert host.ai_dock.isVisible() is True
    assert host.ai_dock.minimum_width == 320
    assert host.panel_split.sizes() == [0, 606, 0, 360, 34]

    host._animate_ai_dock(False)
    assert host.ai_dock.isVisible() is False
    assert host.ai_dock.minimum_width == 0
    assert host.panel_split.sizes() == [0, 966, 0, 0, 34]
