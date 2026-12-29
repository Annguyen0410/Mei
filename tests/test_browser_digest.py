"""Browser digest service, multi-tab digest dialog, and Copilot browser actions."""
import json
import os
import tempfile
import unittest
from unittest import mock

from litebrowser.qt import QtCore, QtWidgets

Qt = QtCore.Qt
QApplication = QtWidgets.QApplication
QLabel = QtWidgets.QLabel
QPlainTextEdit = QtWidgets.QPlainTextEdit
QWidget = QtWidgets.QWidget

from litebrowser.core import prefs
from litebrowser.services import (
    browser_digest_service as digest,
    personal_service,
    reading_memory_service as rm,
)
from litebrowser.ui.dialogs.tab_digest_dialog import TabDigestDialog
from litebrowser.ui.main_window.window_ai_context import AiContextMixin

_app = QApplication.instance() or QApplication([])

_TEXT = (
    "Photosynthesis converts light energy into chemical energy inside chloroplasts. "
    "The light-dependent reactions produce ATP and NADPH while releasing oxygen gas. "
    "The Calvin cycle then fixes carbon dioxide into glucose using those energy carriers. "
    "Stomata open to let carbon dioxide enter the leaf and water vapour leave it. "
    "Chlorophyll absorbs red and blue light most strongly for the light reactions. "
    "Glucose produced by photosynthesis can be stored as starch for later use. "
)


class _ProfileCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))

    def tearDown(self):
        self._tmp.cleanup()


class TestDigestService(_ProfileCase):
    def test_extract_key_points_selects_relevant_sentences_in_reading_order(self):
        points = digest.extract_key_points(_TEXT, max_points=3)
        self.assertEqual(len(points), 3)
        self.assertTrue(all(point.endswith(".") for point in points))
        self.assertLess(_TEXT.index(points[0]), _TEXT.index(points[1]))
        self.assertLess(_TEXT.index(points[1]), _TEXT.index(points[2]))
        joined = " ".join(points).lower()
        self.assertTrue("photosynthesis" in joined or "chlorophyll" in joined or "calvin" in joined)
        self.assertEqual(digest.extract_key_points("short"), ["short"])
        self.assertEqual(digest.extract_key_points(""), [])
        self.assertEqual(digest.extract_key_points("   "), [])
        one = digest.extract_key_points(_TEXT + " " + _TEXT, max_points=8)
        self.assertEqual(len(one), len(set(one)), "duplicate sentences must be collapsed")

    def test_extract_key_points_handles_vietnamese_text(self):
        text = (
            "Quang hợp là quá trình cây xanh chuyển hóa năng lượng ánh sáng thành năng lượng hóa học. "
            "Diệp lục hấp thụ ánh sáng đỏ và xanh lam trong lục lạp của lá cây. "
            "Khí khổng mở ra để carbon dioxide đi vào lá và hơi nước thoát ra ngoài. "
        )
        points = digest.extract_key_points(text, max_points=2)
        self.assertEqual(len(points), 2)
        self.assertIn("quá trình", points[0].lower() + points[1].lower())

    def test_page_digest_and_markdown(self):
        result = digest.build_page_digest("Photosynthesis", "https://bio.test/photo", _TEXT)
        self.assertEqual(result["title"], "Photosynthesis")
        self.assertEqual(result["url"], "https://bio.test/photo")
        self.assertGreater(result["word_count"], 30)
        self.assertTrue(result["key_points"])
        self.assertTrue(result["excerpt"].endswith("…"))
        self.assertLessEqual(len(result["excerpt"]), digest.MAX_EXCERPT_CHARS + 1)
        markdown = digest.page_digest_markdown("Photosynthesis", "https://bio.test/photo", _TEXT)
        self.assertIn("# Photosynthesis", markdown)
        self.assertIn("Source: https://bio.test/photo", markdown)
        self.assertIn("## Key points", markdown)
        self.assertIn("## Excerpt", markdown)
        self.assertTrue(markdown.endswith("\n"))
        self.assertEqual(digest.digest_note_title("Photosynthesis"), "Key points: Photosynthesis")
        self.assertEqual(digest.word_count("one two three"), 3)

    def test_save_page_digest_note_creates_unique_clippings_notes(self):
        first = digest.save_page_digest_note(
            self.base, "Photosynthesis", "https://bio.test/photo", _TEXT
        )
        second = digest.save_page_digest_note(
            self.base, "Photosynthesis", "https://bio.test/photo", _TEXT
        )
        self.assertEqual(first["category"], "Clippings")
        self.assertNotEqual(first["id"], second["id"])
        self.assertIn("# Photosynthesis", first["content"])
        self.assertIn("Key points", first["content"])
        notes = personal_service.list_notes(self.base, "Key points")
        self.assertEqual(len(notes), 2)

    def test_tab_digest_combines_pages_and_ignores_empty_ones(self):
        tabs = [
            {"title": "Photosynthesis", "url": "https://bio.test/photo", "text": _TEXT},
            {"title": "Empty", "url": "https://bio.test/empty", "text": "   "},
            {"title": "Stomata", "url": "https://bio.test/stomata", "text": _TEXT * 2},
        ]
        markdown = digest.build_tab_digest(tabs, title="Biology revision", now=1_700_000_000)
        self.assertIn("# Biology revision", markdown)
        self.assertIn("2 pages", markdown)
        self.assertIn("## 1. Photosynthesis", markdown)
        self.assertIn("## 2. Stomata", markdown)
        self.assertIn("Source: https://bio.test/stomata", markdown)
        self.assertNotIn("Empty", markdown)
        self.assertNotIn("https://bio.test/empty", markdown)
        default_title = digest.build_tab_digest(tabs[:1], now=1_700_000_000)
        self.assertIn("# Tab digest — ", default_title)
        empty = digest.build_tab_digest([], title="Nothing")
        self.assertIn("No pages with readable text", empty)
        note = digest.save_digest_note(self.base, "Biology revision", markdown)
        self.assertEqual(note["category"], "Research")
        self.assertIn("Biology revision", note["content"])


class TestTabDigestDialog(_ProfileCase):
    def _tabs(self):
        return [
            {"title": "Photosynthesis", "url": "https://bio.test/photo", "text": _TEXT},
            {"title": "Private tab", "url": "https://secret.test/private", "text": _TEXT, "private": True},
            {"title": "Empty tab", "url": "https://bio.test/empty", "text": "  "},
        ]

    def test_private_tab_excluded_and_digest_saved_copied_and_sent_to_study(self):
        saved = []
        dialog = TabDigestDialog(self.base, self._tabs(), on_saved=saved.append)
        try:
            self.assertEqual(dialog.list_tabs.count(), 2)
            self.assertIn("Private tabs excluded", dialog.lbl_status.text())
            dialog.ed_title.setText("Revision digest")
            dialog.list_tabs.item(1).setCheckState(Qt.Unchecked)
            dialog._build_digest()
            self.assertIn("# Revision digest", dialog.markdown)
            self.assertIn("Photosynthesis", dialog.txt_preview.toPlainText())
            self.assertNotIn("secret.test", dialog.markdown)
            self.assertTrue(dialog.btn_save.isEnabled())
            self.assertTrue(dialog.btn_study.isEnabled())
            self.assertTrue(dialog.btn_copy.isEnabled())

            dialog._copy_markdown()
            self.assertEqual(QApplication.clipboard().text(), dialog.markdown)

            dialog._save_note()
            notes = personal_service.list_notes(self.base, "Revision digest")
            self.assertEqual(len(notes), 1)
            self.assertEqual(notes[0]["category"], "Research")
            self.assertEqual(len(saved), 1)
            self.assertIn("Saved to Notes", dialog.lbl_status.text())

            with mock.patch(
                "litebrowser.ui.dialogs.tab_digest_dialog.StudyBuilderDialog"
            ) as study_cls:
                dialog._send_to_study()
            study_cls.assert_called_once()
            _base, kwargs = study_cls.call_args.args[0], study_cls.call_args.kwargs
            self.assertEqual(kwargs["source"]["page_title"], "Revision digest")
            self.assertIn("# Revision digest", kwargs["source"]["page_text"])
            study_cls.return_value.exec.assert_called_once()
        finally:
            dialog.deleteLater()

    def test_no_selection_and_no_readable_text_paths(self):
        dialog = TabDigestDialog(self.base, self._tabs())
        try:
            dialog._set_all_checked(False)
            dialog._build_digest()
            self.assertIn("Select at least one tab", dialog.lbl_status.text())
            self.assertEqual(dialog.markdown, "")

            dialog._set_all_checked(True)
            dialog.list_tabs.item(0).setCheckState(Qt.Unchecked)
            dialog._build_digest()
            self.assertIn("No readable text", dialog.lbl_status.text())
            self.assertEqual(dialog.markdown, "")
            self.assertFalse(dialog.btn_save.isEnabled())
        finally:
            dialog.deleteLater()

    def test_extracts_text_from_live_browser_and_handles_timeout(self):
        class _Page:
            def __init__(self, answer):
                self.answer = answer
                self.scripts = []

            def runJavaScript(self, script, callback=None):
                self.scripts.append(script)
                if self.answer is not None:
                    callback(self.answer)

        class _Browser:
            def __init__(self, answer):
                self._page = _Page(answer)

            def page(self):
                return self._page

        live = _Browser(_TEXT)
        stuck = _Browser(None)
        tabs = [
            {"title": "Live", "url": "https://bio.test/live", "browser": live},
            {"title": "Later", "url": "https://bio.test/later", "text": _TEXT},
            {"title": "Stuck", "url": "https://bio.test/stuck", "browser": stuck},
        ]
        dialog = TabDigestDialog(self.base, tabs)
        try:
            dialog._build_digest()
            # The first tab returned synchronously, the second was supplied as text,
            # and the third is waiting for a JS callback or its timeout.
            self.assertEqual(len(live._page.scripts), 1)
            self.assertEqual(len(stuck._page.scripts), 1)
            self.assertIn("input[type=\"password\"]", live._page.scripts[0])
            self.assertTrue(dialog._busy)
            dialog._on_extract_timeout()
            self.assertFalse(dialog._busy)
            self.assertIn("## 1. Live", dialog.markdown)
            self.assertIn("## 2. Later", dialog.markdown)
            self.assertNotIn("Stuck", dialog.markdown)
            self.assertIn("Digest ready", dialog.lbl_status.text())
        finally:
            dialog.deleteLater()

    def test_caps_selected_tabs_at_twelve(self):
        tabs = [
            {"title": f"Tab {index}", "url": f"https://bio.test/{index}", "text": _TEXT}
            for index in range(15)
        ]
        dialog = TabDigestDialog(self.base, tabs)
        try:
            dialog._build_digest()
            self.assertEqual(dialog.markdown.count("## "), 12)
        finally:
            dialog.deleteLater()


class _FakeUrl:
    def __init__(self, value):
        self._value = value

    def toString(self):
        return self._value


class _FakePage:
    def __init__(self, result):
        self.result = result
        self.scripts = []

    def runJavaScript(self, script, callback=None):
        self.scripts.append(script)
        if callback is not None:
            callback(self.result)


class _FakeBrowser:
    def __init__(self, title, url, result="", private=False):
        self._title = title
        self._url = _FakeUrl(url)
        self._page = _FakePage(result)
        self.is_private = private

    def title(self):
        return self._title

    def url(self):
        return self._url

    def page(self):
        return self._page


class _FakeShell:
    def __init__(self):
        self.refreshes = 0
        self.library_page = None

    def refresh_shell(self):
        self.refreshes += 1


class _CopilotStub(QWidget, AiContextMixin):
    def __init__(self, base, browser, shell=None):
        super().__init__()
        self.base_dir = base
        self.browser = browser
        self.shell = shell or _FakeShell()
        self._closing = False
        self.inline_ai_answer = QPlainTextEdit(self)
        self.lbl_copilot_memory = QLabel("", self)
        self.flashes = []
        self.memory_changes = 0
        self.tab_manager = None

    def current_browser(self):
        return self.browser

    def _browser_is_private(self, browser=None):
        target = browser if browser is not None else self.current_browser()
        return bool(getattr(target, "is_private", False))

    def _flash_status(self, message):
        self.flashes.append(message)

    def _host_shell(self):
        return self.shell

    def _run_inline_ai(self):
        pass


class TestCopilotBrowserActions(_ProfileCase):
    def test_key_points_saves_note_on_regular_tab_and_previews_only_on_private(self):
        shell = _FakeShell()
        browser = _FakeBrowser("Photosynthesis", "https://bio.test/photo", _TEXT)
        window = _CopilotStub(self.base, browser, shell)
        try:
            window._copilot_key_points()
            notes = personal_service.list_notes(self.base, "Key points")
            self.assertEqual(len(notes), 1)
            self.assertEqual(notes[0]["category"], "Clippings")
            self.assertIn("Saved to Notes", window.inline_ai_answer.toPlainText())
            self.assertTrue(any("Saved key points note" in msg for msg in window.flashes))
            self.assertEqual(shell.refreshes, 1)
            self.assertIn("input[type=\"password\"]", browser.page().scripts[0])

            private_browser = _FakeBrowser(
                "Bank", "https://bank.test/account", _TEXT, private=True
            )
            private_window = _CopilotStub(self.base, private_browser, shell)
            private_window._copilot_key_points()
            self.assertEqual(len(personal_service.list_notes(self.base, "Key points")), 1)
            self.assertIn("Private tab", private_window.inline_ai_answer.toPlainText())
            self.assertEqual(shell.refreshes, 1)
        finally:
            window.deleteLater()

    def test_key_points_handles_unreadable_page_and_save_failure(self):
        window = _CopilotStub(
            self.base,
            _FakeBrowser("Login", "https://example.test/login", ""),
        )
        try:
            window._copilot_key_points()
            self.assertIn("No readable text", window.inline_ai_answer.toPlainText())
            browser = _FakeBrowser("Broken", "https://example.test/a", _TEXT)
            window.browser = browser
            with mock.patch.object(
                digest, "save_page_digest_note", side_effect=OSError("disk full")
            ):
                window._copilot_key_points()
            self.assertIn("Could not save note", window.inline_ai_answer.toPlainText())
            self.assertIn("Could not save key points note", window.flashes[-1])
        finally:
            window.deleteLater()

    def test_study_builder_blocks_private_tab_and_sends_regular_page_context(self):
        private_window = _CopilotStub(
            self.base,
            _FakeBrowser("Secret", "https://secret.test/a", "{}", private=True),
        )
        private_window._copilot_study()
        self.assertIn("Private tab", private_window.inline_ai_answer.toPlainText())

        payload = json.dumps({"text": _TEXT, "selection": "Calvin cycle"})
        browser = _FakeBrowser("Photosynthesis", "https://bio.test/photo", payload)
        window = _CopilotStub(self.base, browser, _FakeShell())
        captured = {}

        class _FakeStudyDialog:
            def __init__(self, base_dir, source=None, parent=None, on_applied=None):
                captured["base_dir"] = base_dir
                captured["source"] = source
                captured["on_applied"] = on_applied

            def exec_(self):
                captured["executed"] = True

        with mock.patch(
            "litebrowser.ui.dialogs.study_builder_dialog.StudyBuilderDialog",
            _FakeStudyDialog,
        ):
            window._copilot_study()
        self.assertTrue(captured.get("executed"))
        self.assertEqual(captured["base_dir"], self.base)
        self.assertEqual(captured["source"]["page_url"], "https://bio.test/photo")
        self.assertEqual(captured["source"]["selection"], "Calvin cycle")
        self.assertIn("Photosynthesis", captured["source"]["page_text"])
        self.assertTrue(callable(captured["on_applied"]))
        captured["on_applied"](None)
        self.assertIn("Study material added", window.flashes[-1])

    def test_digest_tabs_collects_open_tabs_and_marks_private_and_hibernated(self):
        browser_a = _FakeBrowser("Regular", "https://a.test/")
        browser_b = _FakeBrowser("Hidden tab", "https://b.test/", private=True)
        browser_c = _FakeBrowser("Asleep", "https://c.test/")

        class _Item:
            def __init__(self, meta):
                self.meta = meta

            def data(self, _role):
                return self.meta

        class _TabList:
            def __init__(self, metas):
                self.metas = metas

            def count(self):
                return len(self.metas)

            def item(self, row):
                return _Item(self.metas[row])

        class _Manager:
            def __init__(self):
                self.browsers = [browser_a, browser_b, browser_c]
                self.tab_list = _TabList(
                    [
                        {"title": "Regular", "url": "https://a.test/", "incognito": False},
                        {"title": "Hidden tab", "url": "https://b.test/", "incognito": True},
                        {"title": "Asleep", "url": "https://c.test/", "hibernated": True},
                    ]
                )

        window = _CopilotStub(self.base, browser_a, _FakeShell())
        window.tab_manager = _Manager()
        captured = {}

        class _FakeDigestDialog:
            def __init__(self, base_dir, tabs=None, parent=None, on_saved=None):
                captured["base_dir"] = base_dir
                captured["tabs"] = tabs
                captured["on_saved"] = on_saved

            def exec_(self):
                captured["executed"] = True

        with mock.patch(
            "litebrowser.ui.dialogs.tab_digest_dialog.TabDigestDialog",
            _FakeDigestDialog,
        ):
            window._copilot_digest_tabs()
        self.assertTrue(captured.get("executed"))
        self.assertEqual(captured["base_dir"], self.base)
        self.assertEqual(len(captured["tabs"]), 2)
        by_url = {tab["url"]: tab for tab in captured["tabs"]}
        self.assertFalse(by_url["https://a.test/"]["private"])
        self.assertTrue(by_url["https://b.test/"]["private"])
        self.assertNotIn("https://c.test/", by_url)
        captured["on_saved"](None)
        self.assertEqual(window.shell.refreshes, 1)

        window.tab_manager = None
        window._copilot_digest_tabs()
        self.assertIn("Open a few web tabs first", window.flashes[-1])

    def test_memory_capture_schedule_remember_private_and_status(self):
        shell = _FakeShell()
        browser = _FakeBrowser("Photosynthesis", "https://bio.test/photo", _TEXT)
        window = _CopilotStub(self.base, browser, shell)
        try:
            window._refresh_copilot_status()
            self.assertIn("Local memory is on", window.lbl_copilot_memory.text())
            window._schedule_memory_capture(browser)
            timer = window._memory_capture_timer
            self.assertTrue(timer.isActive())
            timer.stop()
            self.assertEqual(window._memory_pending[1], "https://bio.test/photo")
            window._capture_memory_now()
            self.assertEqual(len(rm.list_memory_pages(self.base)), 1)
            self.assertIn("In local memory", window.lbl_copilot_memory.text())
            self.assertEqual(shell.refreshes, 0)

            private_browser = _FakeBrowser(
                "Secret", "https://secret.test/page", _TEXT, private=True
            )
            window.browser = private_browser
            window._schedule_memory_capture(private_browser)
            self.assertFalse(getattr(window, "_memory_pending", None))
            window._refresh_copilot_status()
            self.assertIn("Private tab", window.lbl_copilot_memory.text())
            window._capture_memory_now()
            self.assertEqual(len(rm.list_memory_pages(self.base)), 1)

            rm.set_memory_enabled(self.base, False)
            window.browser = browser
            window._refresh_copilot_status()
            self.assertIn("paused", window.lbl_copilot_memory.text().lower())
            window._schedule_memory_capture(browser)
            self.assertFalse(getattr(window, "_memory_pending", None))
            self.assertEqual(len(rm.list_memory_pages(self.base)), 1)
        finally:
            window.deleteLater()

    def test_capture_skips_loads_that_changed_url_or_returned_empty_text(self):
        window = _CopilotStub(
            self.base,
            _FakeBrowser("Photosynthesis", "https://bio.test/photo", _TEXT),
        )
        try:
            window._memory_pending = (
                window.browser,
                "https://bio.test/old",
                "Old",
            )
            window._capture_memory_now()
            self.assertEqual(rm.list_memory_pages(self.base), [])

            empty = _FakeBrowser("Empty", "https://bio.test/empty", "")
            window.browser = empty
            window._memory_pending = (empty, "https://bio.test/empty", "Empty")
            window._capture_memory_now()
            self.assertEqual(rm.list_memory_pages(self.base), [])
        finally:
            window.deleteLater()

    def test_memory_dialog_and_open_url_helpers(self):
        opened = []

        class _Manager:
            def add_tab(self, url, label, is_active=False):
                opened.append((url.toString(), label, is_active))

        window = _CopilotStub(
            self.base,
            _FakeBrowser("Photosynthesis", "https://bio.test/photo", _TEXT),
        )
        window.tab_manager = _Manager()
        captured = {}

        class _FakeMemoryDialog:
            def __init__(self, base_dir, parent=None, on_open_url=None, on_changed=None):
                captured["base_dir"] = base_dir
                captured["on_open_url"] = on_open_url
                captured["on_changed"] = on_changed

            def exec_(self):
                captured["executed"] = True

        with mock.patch(
            "litebrowser.ui.dialogs.memory_dialog.MemoryDialog", _FakeMemoryDialog
        ):
            window._copilot_open_memory()
        self.assertTrue(captured.get("executed"))
        self.assertEqual(captured["base_dir"], self.base)
        captured["on_open_url"]("https://bio.test/photo")
        self.assertEqual(opened, [("https://bio.test/photo", "Reading memory", True)])
        captured["on_changed"]()
        self.assertEqual(window.shell.refreshes, 1)

    def test_save_offline_copilot_action_uses_existing_snapshot_path(self):
        window = _CopilotStub(
            self.base,
            _FakeBrowser("Page", "https://example.test/a", _TEXT),
        )
        calls = []
        window.save_current_page_offline = lambda: calls.append(True) or True
        window._copilot_save_offline()
        self.assertEqual(calls, [True])
        self.assertIn("Saving offline snapshot", window.inline_ai_answer.toPlainText())


if __name__ == "__main__":
    unittest.main()
