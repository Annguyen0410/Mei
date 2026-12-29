"""Agentic browser control: policy, planning, approval, logging, stop/undo."""
import json
import os
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401 - activates the Qt compatibility shim

from PyQt5.QtWidgets import QApplication

from litebrowser.core import prefs
from litebrowser.services import (
    agent_actions,
    browser_agent_service,
    personal_service,
)
from litebrowser.ui.browser_agent_controller import BrowserAgentController
from litebrowser.ui.dialogs.browser_agent_dialog import BrowserAgentDialog

_app = QApplication.instance() or QApplication([])


def _wait_until(predicate, timeout=1.5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        QApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.005)
    QApplication.processEvents()
    return bool(predicate())


class _FakeUrl:
    def __init__(self, value):
        self.value = value

    def toString(self):
        return self.value


class _FakeProfile:
    def __init__(self, private=False):
        self.private = private

    def isOffTheRecord(self):
        return self.private


class _FakePage:
    def __init__(self, browser, private=False):
        self.browser = browser
        self.profile_obj = _FakeProfile(private)
        self.scripts = []

    def profile(self):
        return self.profile_obj

    def runJavaScript(self, script, callback=None):
        self.scripts.append(script)
        result = None
        if "slice(0,12000)" in script:
            result = {"title": self.browser.title(), "url": self.browser.url().toString(), "text": "Page context"}
        elif "slice(0,20000)" in script:
            result = {
                "title": self.browser.title(),
                "url": self.browser.url().toString(),
                "text": "Extracted body text",
            }
        elif "Refusing to fill a password field" in script:
            result = {"ok": True, "tag": "INPUT", "previous": "old value"}
        elif "Refusing to click a password field" in script:
            result = {"ok": True, "tag": "BUTTON"}
        elif "var direction = " in script:
            result = {"ok": True, "previous": 120}
        elif "window.scrollTo(0, " in script:
            result = True
        elif "el.value=" in script:
            result = True
        else:
            result = {"ok": True}
        if callback is not None:
            if isinstance(result, (dict, list)):
                callback(json.dumps(result))
            else:
                callback(result)

    def setHtml(self, html, base_url=None):
        self.browser.html = html


class _FakeBrowser:
    def __init__(self, url="https://start.test/page", private=False):
        self._url = _FakeUrl(url)
        self._page = _FakePage(self, private)
        self.html = ""
        self.zoom = 1.0
        self.reloaded = 0

    def url(self):
        return self._url

    def title(self):
        return "Fake tab"

    def page(self):
        return self._page

    def setUrl(self, qurl):
        value = qurl.toString() if hasattr(qurl, "toString") else str(qurl)
        self._url = _FakeUrl(value)

    def reload(self):
        self.reloaded += 1

    def back(self):
        pass

    def forward(self):
        pass


class _FakeTabList:
    def __init__(self):
        self._count = 1
        self._row = 0

    def count(self):
        return self._count

    def currentRow(self):
        return self._row


class _FakeTabManager:
    def __init__(self):
        self.tab_list = _FakeTabList()
        self.changed = []
        self.closed = []

    def change_tab(self, index):
        self.changed.append(index)
        self.tab_list._row = index

    def close_tab(self, index):
        self.closed.append(index)

    def add_tab(self, qurl, label, is_active=True):
        return None


class _FakeSearch:
    def __init__(self, browser):
        self._browser = browser
        self.tab_manager = _FakeTabManager()
        self.refreshed = 0
        self.added_tabs = []

    def current_browser(self):
        return self._browser

    def add_new_tab(self, qurl=None, label="New Tab", is_active=True, is_incognito=False):
        self.added_tabs.append((qurl, label, is_active, is_incognito))
        self._browser.setUrl(qurl)
        self.tab_manager.tab_list._count += 1
        return self._browser

    def refresh_shell(self):
        self.refreshed += 1


class _ProfileCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))
        browser_agent_service.set_agent_enabled(self.base, True)

    def tearDown(self):
        self._tmp.cleanup()


class TestAgentPolicyAndValidation(_ProfileCase):
    def test_agent_is_opt_in_and_policy_is_per_profile(self):
        other = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "other"))
        self.assertFalse(browser_agent_service.is_agent_enabled(other))
        self.assertTrue(browser_agent_service.is_agent_enabled(self.base))
        browser_agent_service.set_agent_enabled(self.base, False)
        self.assertFalse(browser_agent_service.is_agent_enabled(self.base))
        self.assertEqual(browser_agent_service.get_allowed_domains(self.base), ["*"])

    def test_allowlist_blocklist_and_url_checks(self):
        browser_agent_service.set_allowed_domains(self.base, "example.test, docs.python.org")
        self.assertEqual(browser_agent_service.get_allowed_domains(self.base), ["example.test", "docs.python.org"])
        self.assertTrue(browser_agent_service.is_url_allowed(self.base, "https://example.test/a"))
        self.assertTrue(browser_agent_service.is_url_allowed(self.base, "https://sub.example.test/a"))
        self.assertFalse(browser_agent_service.is_url_allowed(self.base, "https://evil.test/a"))
        self.assertFalse(browser_agent_service.is_url_allowed(self.base, "file:///etc/passwd"))
        self.assertFalse(browser_agent_service.is_url_allowed(self.base, "javascript:alert(1)"))
        self.assertFalse(browser_agent_service.is_url_allowed(self.base, "https://user:pass@example.test/"))
        policy = browser_agent_service.get_agent_policy(self.base)
        policy["blocked_domains"] = ["docs.python.org"]
        browser_agent_service._save_agent_policy(self.base, policy)
        self.assertFalse(browser_agent_service.is_url_allowed(self.base, "https://docs.python.org/3/"))

    def test_validate_plan_blocks_unsafe_actions_and_password_fields(self):
        plan = browser_agent_service.validate_agent_plan(
            self.base,
            {
                "goal": "unsafe",
                "steps": [
                    {"action": "open_url", "url": "https://example.test/a"},
                    {"action": "fill", "selector": "input[type=password]", "value": "x"},
                    {"action": "fill", "selector": "#name", "value": "token=abc"},
                    {"action": "open_url", "url": "file:///etc/passwd"},
                    {"action": "eval", "code": "1+1"},
                ],
            },
        )
        self.assertFalse(plan["valid"])
        reasons = " ".join(item["reason"] for item in plan["errors"])
        self.assertIn("password", reasons.lower())
        self.assertIn("http", reasons.lower())
        self.assertIn("not allowed", reasons.lower())
        self.assertEqual(plan["steps"][0]["allowed"], True)
        self.assertEqual(plan["steps"][1]["allowed"], False)

    def test_valid_plan_and_descriptions(self):
        plan = browser_agent_service.validate_agent_plan(
            self.base,
            {
                "goal": "read",
                "steps": [
                    {"action": "open_url", "url": "https://example.test/a"},
                    {"action": "click", "text": "Next"},
                    {"action": "fill", "selector": "#search", "value": "cats"},
                    {"action": "scroll", "direction": "down", "pixels": 400},
                    {"action": "extract_text"},
                ],
            },
        )
        self.assertTrue(plan["valid"], plan["errors"])
        for step in plan["steps"]:
            self.assertTrue(browser_agent_service.describe_step(step))
        self.assertFalse(browser_agent_service.validate_agent_plan(self.base, {"steps": []})["valid"])

    def test_ai_plan_json_is_parsed_and_rules_plan_works_offline(self):
        rules = browser_agent_service.plan_browser_goal(
            self.base, "Open https://example.test/start then extract text"
        )
        self.assertEqual(rules["planner"], "rules")
        self.assertTrue(rules["valid"], rules["errors"])
        self.assertEqual(rules["steps"][0]["action"], "open_url")
        with mock.patch.object(
            agent_actions,
            "_ai_answer",
            return_value='```json\n{"steps":[{"action":"open_url","url":"https://example.test/x","reason":"go"}]}\n```',
        ):
            plan = browser_agent_service.plan_browser_goal(self.base, "go where I said")
        self.assertEqual(plan["planner"], "ai")
        self.assertTrue(plan["valid"])
        self.assertEqual(plan["steps"][0]["url"], "https://example.test/x")

    def test_action_log_redacts_fill_values_and_is_profile_scoped(self):
        browser_agent_service.append_action_log(
            self.base,
            {
                "goal": "fill",
                "step_index": 0,
                "action": "fill",
                "status": "done",
                "params": {"selector": "#q", "value": "my private value"},
                "result": "ok",
            },
        )
        raw = open(browser_agent_service.agent_log_path(self.base), encoding="utf-8").read()
        self.assertNotIn("my private value", raw)
        self.assertEqual(browser_agent_service.load_action_log(self.base)[0]["params"]["value"], "***")
        browser_agent_service.clear_action_log(self.base)
        self.assertEqual(browser_agent_service.load_action_log(self.base), [])


class TestBrowserAgentController(_ProfileCase):
    def _controller(self, private=False):
        browser = _FakeBrowser(private=private)
        search = _FakeSearch(browser)
        controller = BrowserAgentController(self.base, search)
        controller._settle_ms = 0
        return controller, browser, search

    def test_execute_plan_open_extract_save_note_and_undo_navigation(self):
        controller, browser, search = self._controller()
        plan = browser_agent_service.plan_browser_goal(
            self.base, "Open https://example.test/lesson then extract text and save as note"
        )
        done = []
        self.assertTrue(controller.execute_plan(plan, on_done=done.append))
        self.assertTrue(_wait_until(lambda: bool(done)))
        summary = done[0]
        self.assertTrue(summary["ok"], summary)
        self.assertEqual(browser.url().toString(), "https://example.test/lesson")
        self.assertEqual(search.added_tabs, [])
        notes = personal_service.list_notes(self.base)
        self.assertTrue(any("Extracted body text" in note["content"] for note in notes))
        log = browser_agent_service.load_action_log(self.base)
        self.assertEqual([entry["action"] for entry in log], ["open_url", "extract_text"])
        self.assertTrue(all(entry["status"] == "done" for entry in log))
        self.assertTrue(controller.undo_last())
        self.assertEqual(browser.url().toString(), "https://start.test/page")

    def test_fill_and_scroll_are_reversible_and_fill_log_is_redacted(self):
        controller, browser, search = self._controller()
        plan = browser_agent_service.validate_agent_plan(
            self.base,
            {
                "goal": "search",
                "steps": [
                    {"action": "fill", "selector": "#q", "value": "python"},
                    {"action": "scroll", "direction": "down", "pixels": 300},
                ],
            },
        )
        done = []
        self.assertTrue(controller.execute_plan(plan, on_done=done.append))
        self.assertTrue(_wait_until(lambda: bool(done)))
        self.assertTrue(done[0]["ok"], done[0])
        raw = open(browser_agent_service.agent_log_path(self.base), encoding="utf-8").read()
        self.assertNotIn("python", raw)
        self.assertTrue(controller.undo_last())
        self.assertTrue(browser.page().scripts[-1].startswith("window.scrollTo"))
        self.assertTrue(controller.undo_last())
        self.assertIn("el.value=", browser.page().scripts[-1])

    def test_disabled_agent_or_blocked_plan_never_executes(self):
        controller, browser, search = self._controller()

        def never_run(*_args, **_kwargs):
            raise AssertionError("browser JS must not run")

        browser.page().runJavaScript = never_run
        browser_agent_service.set_agent_enabled(self.base, False)
        plan = browser_agent_service.validate_agent_plan(
            self.base, {"goal": "x", "steps": [{"action": "extract_text"}]}
        )
        done = []
        self.assertFalse(controller.execute_plan(plan, on_done=done.append))
        self.assertFalse(done[0]["ok"])
        self.assertIn("disabled", done[0]["error"].lower())

        browser_agent_service.set_agent_enabled(self.base, True)
        blocked = browser_agent_service.validate_agent_plan(
            self.base, {"goal": "x", "steps": [{"action": "open_url", "url": "file:///etc/passwd"}]}
        )
        done.clear()
        self.assertFalse(controller.execute_plan(blocked, on_done=done.append))
        self.assertFalse(done[0]["ok"])

    def test_private_tab_is_refused(self):
        controller, browser, search = self._controller(private=True)
        plan = browser_agent_service.validate_agent_plan(
            self.base, {"goal": "read", "steps": [{"action": "extract_text"}]}
        )
        done = []
        self.assertTrue(controller.execute_plan(plan, on_done=done.append))
        self.assertTrue(_wait_until(lambda: bool(done)))
        self.assertFalse(done[0]["ok"])
        self.assertIn("private", done[0]["error"].lower())

    def test_stop_halts_before_next_step_and_logs_stopped(self):
        controller, browser, search = self._controller()
        plan = browser_agent_service.validate_agent_plan(
            self.base,
            {
                "goal": "wait",
                "steps": [
                    {"action": "wait", "ms": 120},
                    {"action": "extract_text"},
                ],
            },
        )
        done = []
        self.assertTrue(controller.execute_plan(plan, on_done=done.append))
        QApplication.processEvents()
        controller.stop()
        self.assertTrue(_wait_until(lambda: bool(done), timeout=2.0))
        self.assertFalse(done[0]["ok"])
        self.assertTrue(done[0]["stopped"])
        log = browser_agent_service.load_action_log(self.base)
        self.assertEqual(log[-1]["status"], "stopped")

    def test_new_tab_switch_and_close_tab(self):
        controller, browser, search = self._controller()
        plan = browser_agent_service.validate_agent_plan(
            self.base,
            {
                "goal": "tabs",
                "steps": [
                    {"action": "new_tab", "url": "https://example.test/new"},
                    {"action": "switch_tab", "index": 1},
                    {"action": "close_tab"},
                ],
            },
        )
        done = []
        self.assertTrue(controller.execute_plan(plan, on_done=done.append))
        self.assertTrue(_wait_until(lambda: bool(done)))
        self.assertTrue(done[0]["ok"], done[0])
        self.assertEqual(search.added_tabs[0][0], "https://example.test/new")
        self.assertEqual(search.tab_manager.changed, [1])
        self.assertEqual(search.tab_manager.closed, [1])
        # Undo the close: the closed tab's URL is reopened.
        self.assertTrue(controller.undo_last())
        self.assertEqual(search.added_tabs[-1][0], "https://example.test/new")
        # Undo the new tab: close the tab that was appended at the previous count.
        self.assertTrue(controller.undo_last())
        self.assertEqual(search.tab_manager.closed[-1], 1)


class TestBrowserAgentDialog(_ProfileCase):
    def test_dialog_settings_plan_approval_run_and_log(self):
        browser = _FakeBrowser()
        search = _FakeSearch(browser)
        controller = BrowserAgentController(self.base, search)
        controller._settle_ms = 0
        dialog = BrowserAgentDialog(self.base, controller)
        try:
            self.assertTrue(dialog.chk_enabled.isChecked())
            dialog.ed_domains.setText("example.test")
            dialog._save_domains()
            self.assertEqual(browser_agent_service.get_allowed_domains(self.base), ["example.test"])
            dialog.ed_goal.setText("Open https://example.test/next then extract text")
            dialog._plan_goal()
            self.assertIsNotNone(dialog.plan)
            self.assertTrue(dialog.plan["valid"], dialog.plan["errors"])
            self.assertEqual(dialog.list_plan.count(), 2)
            self.assertTrue(dialog.btn_run.isEnabled())
            from litebrowser.ui.dialogs.browser_agent_dialog import QMessageBox

            with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                dialog._approve_and_run()
            self.assertTrue(_wait_until(lambda: dialog.last_summary is not None))
            self.assertTrue(dialog.last_summary["ok"], dialog.last_summary)
            self.assertEqual(dialog.list_log.count(), 2)
            self.assertIn("Finished", dialog.lbl_status.text())
            self.assertTrue(dialog.btn_undo.isEnabled())
            dialog._undo()
            self.assertEqual(browser.url().toString(), "https://start.test/page")
        finally:
            dialog.deleteLater()

    def test_blocked_plan_shows_errors_and_cannot_run(self):
        browser = _FakeBrowser()
        search = _FakeSearch(browser)
        controller = BrowserAgentController(self.base, search)
        dialog = BrowserAgentDialog(self.base, controller)
        try:
            plan = browser_agent_service.validate_agent_plan(
                self.base, {"goal": "bad", "steps": [{"action": "fill", "selector": "input[type=password]", "value": "x"}]}
            )
            dialog._show_plan(plan)
            self.assertFalse(dialog.btn_run.isEnabled())
            self.assertIn("blocked", dialog.lbl_status.text().lower())
            self.assertIn("BLOCKED", dialog.list_plan.item(0).text())
        finally:
            dialog.deleteLater()

    def test_stop_button_forwards_to_controller(self):
        browser = _FakeBrowser()
        search = _FakeSearch(browser)
        controller = BrowserAgentController(self.base, search)
        dialog = BrowserAgentDialog(self.base, controller)
        try:
            with mock.patch.object(controller, "stop") as stop:
                dialog._stop()
            stop.assert_called_once()
        finally:
            dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
