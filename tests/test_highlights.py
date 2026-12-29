"""Persistent web highlights, annotations, and selection-bubble captures."""
import os
import tempfile
import unittest
from unittest import mock
from urllib.parse import quote

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401 - activates the Qt compatibility shim

from PyQt5.QtWidgets import QApplication

from litebrowser.core import prefs
from litebrowser.services import flashcard_service, highlight_service, personal_service
from litebrowser.ui.dialogs.highlights_dialog import HighlightsDialog
from litebrowser.ui.main_window.window_webtools_mixins import WebToolsMixin

_app = QApplication.instance() or QApplication([])


class _ProfileCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))

    def tearDown(self):
        self._tmp.cleanup()


class TestHighlightService(_ProfileCase):
    def test_add_list_filter_and_update(self):
        first = highlight_service.add_highlight(
            self.base,
            "https://example.test/a",
            "Page A",
            "First key passage",
            note="remember this",
            color="green",
            tags="biology, exam",
            desk="Student desk",
        )
        second = highlight_service.add_highlight(
            self.base, "https://example.test/b", "Page B", "Second passage", color="blue", tags=["history"]
        )
        self.assertEqual(len(highlight_service.load_highlights(self.base)), 2)
        self.assertEqual([h["id"] for h in highlight_service.list_highlights(self.base, url="https://example.test/a")], [first["id"]])
        self.assertEqual([h["id"] for h in highlight_service.list_highlights(self.base, desk="student desk")], [first["id"]])
        self.assertEqual([h["id"] for h in highlight_service.list_highlights(self.base, tag="exam")], [first["id"]])
        self.assertEqual([h["id"] for h in highlight_service.list_highlights(self.base, color="blue")], [second["id"]])
        self.assertEqual([h["id"] for h in highlight_service.list_highlights(self.base, query="passage")][0], second["id"])

        updated = highlight_service.update_highlight(self.base, first["id"], note="changed", color="pink", tags="new, tag")
        self.assertEqual(updated["note"], "changed")
        self.assertEqual(updated["color"], "pink")
        self.assertEqual(updated["tags"], ["new", "tag"])

        pages = highlight_service.highlight_pages(self.base)
        self.assertEqual(len(pages), 2)
        topics = {item["tag"] for item in highlight_service.highlight_topics(self.base)}
        self.assertIn("new", topics)
        self.assertIn("history", topics)
        desks = highlight_service.highlight_desks(self.base)
        self.assertEqual(desks[0]["desk"], "Student desk")

    def test_invalid_or_empty_records_are_rejected_and_missing_update_is_none(self):
        with self.assertRaises(ValueError):
            highlight_service.add_highlight(self.base, "https://example.test", "Title", "   ")
        self.assertIsNone(highlight_service.update_highlight(self.base, "missing", note="x"))
        self.assertFalse(highlight_service.delete_highlight(self.base, "missing"))
        item = highlight_service.add_highlight(self.base, "https://example.test", "Title", "Excerpt")
        self.assertTrue(highlight_service.delete_highlight(self.base, item["id"]))
        self.assertEqual(highlight_service.load_highlights(self.base), [])

    def test_highlight_converts_to_note_and_flashcard(self):
        item = highlight_service.add_highlight(
            self.base,
            "https://example.test/lesson",
            "Lesson",
            "Mitochondria produce ATP.",
            note="energy",
            tags="cell",
        )
        note = highlight_service.highlight_to_note(self.base, item["id"])
        self.assertIsNotNone(note)
        self.assertIn("Mitochondria", note["content"])
        self.assertIn("https://example.test/lesson", note["content"])

        card = highlight_service.highlight_to_card(self.base, item["id"])
        self.assertIsNotNone(card)
        cards = flashcard_service.load_cards(self.base)
        self.assertEqual(cards[0]["front"], "Mitochondria produce ATP.")
        self.assertEqual(cards[0]["source_url"], "https://example.test/lesson")
        self.assertEqual(cards[0]["source_highlight_id"], item["id"])

        refreshed = highlight_service.load_highlights(self.base)[0]
        self.assertEqual(refreshed["note_id"], note["id"])
        self.assertEqual(refreshed["card_id"], card["id"])

    def test_two_profiles_do_not_share_highlights(self):
        other = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "other"))
        highlight_service.add_highlight(self.base, "https://a.test", "A", "one")
        self.assertEqual(len(highlight_service.load_highlights(self.base)), 1)
        self.assertEqual(highlight_service.load_highlights(other), [])
        highlight_service.add_highlight(other, "https://b.test", "B", "two")
        self.assertEqual(len(highlight_service.load_highlights(self.base)), 1)


class TestHighlightInjectionChannel(_ProfileCase):
    def test_page_highlight_js_builds_and_clears_marks(self):
        item = highlight_service.add_highlight(self.base, "https://example.test", "Page", "Some text")
        script = highlight_service.build_page_highlights_js([item])
        self.assertIn("data-mei-highlight-id", script)
        self.assertIn("clearMarks", script)
        self.assertIn(item["id"], script)
        self.assertIn("shouldSkip", script)
        self.assertIn("data-mei-highlight-color", script)

    def test_selection_bubble_exposes_all_actions(self):
        js = litebrowser.browser.browser_page.build_text_highlight_js(True)
        for token in ("mei-capture://", "Highlight", "Note", "Card", "Task", "Desk", "Copy", "lite-copy-bubble"):
            self.assertIn(token, js)
        disabled = litebrowser.browser.browser_page.build_text_highlight_js(False)
        self.assertIn("delete window.__liteTextHighlightInstalled", disabled)

    def test_parse_capture_action_decodes_excerpt_and_rejects_bad_scheme(self):
        target = (
            "mei-capture://note?text=" + quote("A quoted passage") + "&title=" + quote("Page")
            + "&url=" + quote("https://example.test/x")
        )
        parsed = highlight_service.parse_capture_action(target)
        self.assertEqual(parsed["action"], "note")
        self.assertEqual(parsed["text"], "A quoted passage")
        self.assertEqual(parsed["title"], "Page")
        self.assertEqual(parsed["url"], "https://example.test/x")
        self.assertEqual(highlight_service.parse_capture_action("https://example.test"), {})
        self.assertEqual(highlight_service.parse_capture_action("mei-capture://bogus?text=x"), {})


class _FakeProfile:
    def __init__(self, private=False):
        self.private = private

    def isOffTheRecord(self):
        return self.private


class _FakeUrl:
    def __init__(self, value):
        self.value = value

    def toString(self):
        return self.value


class _FakePage:
    def __init__(self, private=False):
        self._profile = _FakeProfile(private)
        self.scripts = []

    def profile(self):
        return self._profile

    def runJavaScript(self, script, callback=None):
        self.scripts.append(script)
        if callback is not None:
            callback(0)


class _FakeBrowser:
    def __init__(self, url="https://example.test/page", private=False):
        self._url = _FakeUrl(url)
        self._page = _FakePage(private)

    def url(self):
        return self._url

    def title(self):
        return "Example page"

    def page(self):
        return self._page


class _FakeShell:
    def __init__(self):
        self.contexts = []
        self.refreshed = 0

    def _open_quick_capture_context(self, context):
        self.contexts.append(context)

    def refresh_shell(self):
        self.refreshed += 1


class _StubWindow(WebToolsMixin):
    def __init__(self, base, browser, shell):
        self.base_dir = base
        self._browser = browser
        self._shell = shell
        self.statuses = []
        self._closing = False

    def current_browser(self):
        return self._browser

    def _host_shell(self):
        return self._shell

    def _flash_status(self, message):
        self.statuses.append(message)


class TestSelectionCaptureHandler(_ProfileCase):
    def _target(self, action, text="Selected passage"):
        return (
            f"mei-capture://{action}?text=" + quote(text) + "&title=" + quote("Example page")
            + "&url=" + quote("https://example.test/page")
        )

    def test_highlight_action_saves_and_repaints(self):
        browser = _FakeBrowser()
        shell = _FakeShell()
        window = _StubWindow(self.base, browser, shell)
        window._on_page_capture_action(self._target("highlight"))
        items = highlight_service.load_highlights(self.base)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["text"], "Selected passage")
        self.assertTrue(browser.page().scripts)
        self.assertIn("Highlight saved", window.statuses[-1])

    def test_note_card_and_task_open_quick_capture_with_initial_kind(self):
        browser = _FakeBrowser()
        shell = _FakeShell()
        window = _StubWindow(self.base, browser, shell)
        for action, kind in (("note", "note"), ("card", "flashcard"), ("task", "task")):
            window._on_page_capture_action(self._target(action))
            self.assertEqual(shell.contexts[-1]["initial_kind"], kind)
            self.assertEqual(shell.contexts[-1]["selected_text"], "Selected passage")
        self.assertEqual(highlight_service.load_highlights(self.base), [])

    def test_save_to_desk_tags_highlight_with_active_research_workspace(self):
        from litebrowser.services import tab_sets

        tab_sets.add_tab_set(
            self.base,
            "workspace",
            "Biology desk",
            [{"title": "Example", "url": "https://example.test/page"}],
        )
        workspace = tab_sets.list_tab_sets(self.base)[0]
        self.assertTrue(tab_sets.set_active_research_workspace(self.base, workspace["id"]))
        browser = _FakeBrowser()
        window = _StubWindow(self.base, browser, _FakeShell())
        window._on_page_capture_action(self._target("desk"))
        items = highlight_service.load_highlights(self.base)
        self.assertEqual(items[0]["desk"], "Biology desk")
        self.assertEqual(items[0]["tags"], ["desk"])
        self.assertIn("Saved to Biology desk", window.statuses[-1])

    def test_private_tab_never_persists_highlight_or_opens_capture(self):
        browser = _FakeBrowser(private=True)
        shell = _FakeShell()
        window = _StubWindow(self.base, browser, shell)
        window._on_page_capture_action(self._target("highlight"))
        window._on_page_capture_action(self._target("note"))
        self.assertEqual(highlight_service.load_highlights(self.base), [])
        self.assertEqual(shell.contexts, [])
        self.assertIn("Private", window.statuses[-1])

    def test_private_tab_never_saves_offline_snapshot(self):
        browser = _FakeBrowser(private=True)
        window = _StubWindow(self.base, browser, _FakeShell())
        self.assertFalse(window.save_current_page_offline())
        self.assertFalse(os.path.exists(os.path.join(self.base, "snapshots.json")))


class TestHighlightsDialog(_ProfileCase):
    def test_dialog_filters_and_edits_annotation(self):
        highlight_service.add_highlight(
            self.base, "https://example.test/a", "Page A", "First passage", tags=["t1"]
        )
        dialog = HighlightsDialog(self.base)
        try:
            self.assertEqual(dialog.list_highlights.count(), 1)
            dialog.list_highlights.setCurrentRow(0)
            self.assertTrue(dialog.btn_save.isEnabled())
            dialog.ed_note.setPlainText("My annotation")
            dialog.ed_tags.setText("alpha, beta")
            dialog._save_selected()
            updated = highlight_service.load_highlights(self.base)[0]
            self.assertEqual(updated["note"], "My annotation")
            self.assertEqual(updated["tags"], ["alpha", "beta"])
            dialog._to_note()
            self.assertTrue(any(n["category"] == "Highlights" for n in personal_service.list_notes(self.base)))
            dialog._to_card()
            self.assertEqual(len(flashcard_service.load_cards(self.base)), 1)
            from litebrowser.ui.dialogs.highlights_dialog import QMessageBox

            with mock.patch("litebrowser.ui.dialogs.highlights_dialog.QMessageBox.question", return_value=QMessageBox.Yes):
                dialog._delete_selected()
            self.assertEqual(highlight_service.load_highlights(self.base), [])
        finally:
            dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
