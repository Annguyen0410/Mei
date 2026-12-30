"""Mei Hub: numbered tools in one place, every row wired to a real target."""
import contextlib
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401  activates the Qt compatibility shim
from litebrowser.qt import QtWidgets
from litebrowser.ui import dialogs
from litebrowser.ui.dialogs import help_hub
from litebrowser.ui.shell.settings_page import SETTINGS_SECTIONS

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["mei-hub-tests"])


class _BrowserSpy:
    def __init__(self):
        self.calls = []
        self.tab_manager = _TabsSpy(self.calls)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))

        return call


class _TabsSpy:
    def __init__(self, calls):
        self._calls = calls

    def optimize_memory(self):
        self._calls.append(("tab_manager.optimize_memory", (), {}))


class _SettingsSpy:
    def __init__(self, calls):
        self._calls = calls

    def select_section(self, name):
        self._calls.append(("settings.select_section", (name,), {}))
        return True


class _HubHost(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.base_dir = "."
        self.app_dir = "."
        self.calls = []
        self.browser_page = _BrowserSpy()
        self.settings_page = _SettingsSpy(self.calls)
        self.flashed = []

    def switch_workspace(self, name):
        self.calls.append(("switch_workspace", (name,), {}))
        return True

    def open_command_palette(self):
        self.calls.append(("open_command_palette", (), {}))

    def _run_sync_now(self):
        self.calls.append(("_run_sync_now", (), {}))

    def open_quick_capture(self):
        self.calls.append(("open_quick_capture", (), {}))

    def open_memory_dialog(self):
        self.calls.append(("open_memory_dialog", (), {}))

    def open_highlights_dialog(self):
        self.calls.append(("open_highlights_dialog", (), {}))

    def open_study_pack_dialog(self):
        self.calls.append(("open_study_pack_dialog", (), {}))

    def _flash_status(self, message):
        self.flashed.append(message)


class TestHubCatalog(unittest.TestCase):
    def test_sections_are_numbered_and_in_daily_use_order(self):
        self.assertEqual(
            [section.key for section in help_hub.HUB_SECTIONS],
            ["browse", "read", "privacy", "sync", "extend", "settings"],
        )
        for index, section in enumerate(help_hub.HUB_SECTIONS, start=1):
            self.assertTrue(section.title.startswith(f"{index} · "), section.title)
            self.assertGreaterEqual(len(section.actions), 7, section.title)
            self.assertGreater(len(section.summary), 20, section.title)

    def test_action_keys_are_unique_and_described(self):
        keys = [action.key for section in help_hub.HUB_SECTIONS for action in section.actions]
        self.assertEqual(len(keys), len(set(keys)))
        for section in help_hub.HUB_SECTIONS:
            for action in section.actions:
                self.assertTrue(action.label.strip())
                self.assertGreater(len(action.detail), 20, action.key)

    def test_every_action_target_exists_on_the_real_app_classes(self):
        from litebrowser.browser.tab_manager import TabManager
        from litebrowser.ui.app_shell import _WORKSPACE_LABELS, AppShell
        from litebrowser.ui.main_window.window import SearchWindow

        classes = {"browser": SearchWindow, "shell": AppShell, "tab_manager": TabManager}
        for section in help_hub.HUB_SECTIONS:
            for action in section.actions:
                with self.subTest(action=action.key):
                    if action.dialog:
                        self.assertTrue(callable(getattr(dialogs, action.dialog, None)), action.dialog)
                    elif action.section:
                        self.assertIn(action.section, SETTINGS_SECTIONS)
                    elif action.workspace:
                        self.assertIn(action.workspace, _WORKSPACE_LABELS)
                    elif action.method:
                        cls = classes[action.target]
                        self.assertTrue(hasattr(cls, action.method), f"{action.target}.{action.method}")
                    else:
                        self.fail(f"{action.key} has no target")

    def test_every_action_resolves_to_a_real_callable(self):
        host = _HubHost()
        dialog_calls = {}
        with contextlib.ExitStack() as stack:
            for section in help_hub.HUB_SECTIONS:
                for action in section.actions:
                    if not action.dialog:
                        continue

                    def record(*args, _name=action.dialog, **kwargs):
                        dialog_calls[_name] = (args, kwargs)

                    stack.enter_context(mock.patch.object(dialogs, action.dialog, record))
            for section in help_hub.HUB_SECTIONS:
                for action in section.actions:
                    with self.subTest(action=action.key):
                        self.assertTrue(help_hub._resolve_hub_action(host, action), action.key)

        dialog_names = {
            action.dialog
            for section in help_hub.HUB_SECTIONS
            for action in section.actions
            if action.dialog
        }
        self.assertEqual(set(dialog_calls), dialog_names)
        self.assertEqual(dialog_calls["show_profiles_dialog"][0], (host.browser_page, "."))
        # Data management reads profile_dir and switch_workspace: it must be
        # anchored on the AppShell, not on the browser page.
        self.assertEqual(dialog_calls["show_data_management"][0], (host,))

        browser_calls = {name for name, _args, _kwargs in host.browser_page.calls}
        self.assertIn("add_new_tab", browser_calls)
        self.assertIn("_refresh_adblock_now", browser_calls)
        incognito_kwargs = [
            tuple((k, v) for k, v in kwargs.items())
            for name, _args, kwargs in host.browser_page.calls
            if name == "add_new_tab"
        ]
        self.assertIn((("is_incognito", True),), incognito_kwargs)
        self.assertIn(("tab_manager.optimize_memory", (), {}), host.browser_page.calls)
        shell_calls = [name for name, _args, _kwargs in host.calls]
        self.assertIn("_run_sync_now", shell_calls)
        self.assertIn("open_quick_capture", shell_calls)
        self.assertIn("open_memory_dialog", shell_calls)
        self.assertIn("open_highlights_dialog", shell_calls)
        self.assertIn("open_study_pack_dialog", shell_calls)
        self.assertIn("open_command_palette", shell_calls)
        self.assertIn(("switch_workspace", ("home",), {}), host.calls)
        self.assertIn(("switch_workspace", ("personal",), {}), host.calls)
        self.assertIn(("switch_workspace", ("ai",), {}), host.calls)
        self.assertIn(("switch_workspace", ("library",), {}), host.calls)
        self.assertIn(("switch_workspace", ("settings",), {}), host.calls)
        selected = [args[0] for name, args, _kwargs in host.calls if name == "settings.select_section"]
        self.assertEqual(
            selected,
            [
                "Sync & devices",
                "Sync & devices",
                "Tools & maintenance",
                "Tools & maintenance",
                *SETTINGS_SECTIONS,
            ],
        )
        self.assertEqual(host.flashed, [])
        host.deleteLater()


class TestHubDialog(unittest.TestCase):
    def _open(self, host=None):
        captured = []
        host = host or _HubHost()

        def fake_exec(dialog, *_args, **_kwargs):
            captured.append(dialog)
            return 0

        with mock.patch.object(help_hub.QDialog, "exec_", fake_exec):
            help_hub.show_browser_control_center(host)
        self.assertEqual(len(captured), 1)
        return host, captured[0]

    def test_dialog_lists_every_section_and_one_open_button_per_action(self):
        host, dialog = self._open()
        sections = dialog.findChild(QtWidgets.QListWidget, "HubSections")
        self.assertIsNotNone(sections)
        self.assertEqual(sections.count(), len(help_hub.HUB_SECTIONS) + 1)
        self.assertEqual(sections.item(0).text(), "1 · Browse & tabs")
        self.assertEqual(sections.item(sections.count() - 1).text(), "7 · Reference & search")
        expected_keys = {
            action.key for section in help_hub.HUB_SECTIONS for action in section.actions
        }
        # Section pages are built lazily; visiting every row must materialise
        # exactly one Open button per action.
        for row in range(len(help_hub.HUB_SECTIONS)):
            sections.setCurrentRow(row)
        buttons = [
            button
            for button in dialog.findChildren(QtWidgets.QPushButton)
            if button.property("hubAction")
        ]
        self.assertEqual({button.property("hubAction") for button in buttons}, expected_keys)
        self.assertEqual(len(buttons), len(expected_keys))
        for button in buttons:
            self.assertGreater(button.receivers(button.clicked), 0, button.accessibleName())
            self.assertTrue(button.accessibleName().startswith("Open: "))
        dialog.deleteLater()
        host.deleteLater()

    def test_clicking_an_open_button_accepts_and_runs_the_action(self):
        host, dialog = self._open()
        sections = dialog.findChild(QtWidgets.QListWidget, "HubSections")
        sections.setCurrentRow(1)  # 2 · Read & capture
        button = next(
            button
            for button in dialog.findChildren(QtWidgets.QPushButton)
            if button.property("hubAction") == "reader"
        )
        with mock.patch.object(help_hub, "_resolve_hub_action") as resolve:
            button.click()
        accepted_action = resolve.call_args.args[1]
        self.assertEqual(accepted_action.key, "reader")
        self.assertEqual(dialog.result(), QtWidgets.QDialog.DialogCode.Accepted)
        dialog.deleteLater()
        host.deleteLater()

    def test_section_pages_are_built_on_first_visit(self):
        host, dialog = self._open()
        sections = dialog.findChild(QtWidgets.QListWidget, "HubSections")
        self.assertEqual(
            len(dialog.findChildren(QtWidgets.QPushButton)),
            # only section 1's Open buttons + Close exist before visiting others
            len(help_hub.HUB_SECTIONS[0].actions) + 1,
        )
        sections.setCurrentRow(1)
        self.assertGreater(
            len([b for b in dialog.findChildren(QtWidgets.QPushButton) if b.property("hubAction")]),
            len(help_hub.HUB_SECTIONS[0].actions),
        )
        dialog.deleteLater()
        host.deleteLater()

    def test_search_reaches_actions_and_reference_then_restores_section(self):
        host, dialog = self._open()
        search = dialog.findChild(QtWidgets.QLineEdit, "HubSearch")
        results = dialog.findChild(QtWidgets.QListWidget, "HubSearchResults")
        stack = dialog.findChild(QtWidgets.QStackedWidget, "HubPages")
        self.assertIsNotNone(search)
        self.assertIsNotNone(results)
        self.assertIsNotNone(stack)
        search.setText("reader")
        rows = [results.item(index).text() for index in range(results.count())]
        self.assertTrue(any("Reader mode" in row for row in rows), rows)
        self.assertEqual(stack.currentIndex(), stack.count() - 1)
        search.setText("zen")
        rows = [results.item(index).text() for index in range(results.count())]
        self.assertTrue(any("Zen mode" in row for row in rows))
        search.setText("")
        self.assertEqual(results.count(), 0)
        self.assertEqual(stack.currentIndex(), 0)
        dialog.deleteLater()
        host.deleteLater()

    def test_reference_rows_run_commands_on_double_click(self):
        host, dialog = self._open()
        host._handle_omnibar_text = lambda text: host.calls.append(("omnibar", text))
        search = dialog.findChild(QtWidgets.QLineEdit, "HubSearch")
        results = dialog.findChild(QtWidgets.QListWidget, "HubSearchResults")
        search.setText("/task")
        row = next(
            results.item(index)
            for index in range(results.count())
            if results.item(index).text().startswith("Command   ·   /task")
        )
        results.itemDoubleClicked.emit(row)
        self.assertIn(("omnibar", "/task"), host.calls)
        self.assertEqual(dialog.result(), QtWidgets.QDialog.DialogCode.Accepted)
        dialog.deleteLater()
        host.deleteLater()


if __name__ == "__main__":
    unittest.main()
