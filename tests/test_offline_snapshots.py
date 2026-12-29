"""Offline page snapshots, reading progress tracking, and snapshot search."""
import json
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401 - activates the Qt compatibility shim

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QUrl

from litebrowser.core import prefs
from litebrowser.services import life_service, offline_snapshot_service
from litebrowser.ui.dialogs.quick_capture import QuickCaptureDialog
from litebrowser.ui.main_window.window_nav_mixins import NavLifecycleMixin
from litebrowser.ui.main_window.window_webtools_mixins import WebToolsMixin

_app = QApplication.instance() or QApplication([])


class _ProfileCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))

    def tearDown(self):
        self._tmp.cleanup()


class TestOfflineSnapshotService(_ProfileCase):
    def test_save_read_search_and_delete_snapshot(self):
        record = offline_snapshot_service.save_html_snapshot(
            self.base,
            "https://example.test/article",
            "Example article",
            "<html><head><title>A</title></head><body><p>Unique offline koala phrase</p></body></html>",
            "Unique offline koala phrase",
        )
        self.assertTrue(os.path.isfile(os.path.join(self.base, "snapshots", record["file"])))
        items = offline_snapshot_service.list_snapshots(self.base)
        self.assertEqual(len(items), 1)
        self.assertEqual(offline_snapshot_service.get_snapshot(self.base, record["id"])["title"], "Example article")
        self.assertEqual(offline_snapshot_service.find_snapshot_for_url(self.base, "https://example.test/article")["id"], record["id"])
        html = offline_snapshot_service.read_snapshot_html(self.base, record["id"])
        self.assertIn('rel="base"', '<rel="base">')
        self.assertIn('<base href="https://example.test/article">', html)
        found = offline_snapshot_service.search_snapshots(self.base, "KOALA")
        self.assertEqual(len(found), 1)
        self.assertIn("koala", found[0]["snippet"].lower())
        self.assertEqual(offline_snapshot_service.search_snapshots(self.base, "missing"), [])
        self.assertTrue(offline_snapshot_service.delete_snapshot(self.base, record["id"]))
        self.assertEqual(offline_snapshot_service.list_snapshots(self.base), [])
        self.assertFalse(offline_snapshot_service.delete_snapshot(self.base, record["id"]))

    def test_invalid_snapshot_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            offline_snapshot_service.save_html_snapshot(self.base, "file:///etc/passwd", "Bad", "<p>x</p>")
        with self.assertRaises(ValueError):
            offline_snapshot_service.save_html_snapshot(self.base, "https://example.test", "Empty", "   ")

    def test_attach_links_saved_page_and_supports_private_safe_read_later(self):
        page = life_service.add_saved_page(self.base, "Read later", "https://example.test/read")
        record = offline_snapshot_service.attach_snapshot(
            self.base,
            "https://example.test/read",
            "Read later",
            "<html><body>read later body</body></html>",
            "read later body",
        )
        self.assertEqual(record["url"], "https://example.test/read")
        pages = life_service.load_saved_pages(self.base)
        target = next(item for item in pages if item["id"] == page["id"])
        self.assertEqual(target["snapshot_id"], record["id"])
        self.assertTrue(target["offline_available"])
        self.assertEqual(offline_snapshot_service.find_snapshot_for_url(self.base, target["url"])["id"], record["id"])
        self.assertTrue(offline_snapshot_service.search_snapshots(self.base, "later body"))

    def test_attach_creates_saved_page_for_new_page(self):
        offline_snapshot_service.attach_snapshot(
            self.base, "https://example.test/new", "New page", "<html><body>fresh</body></html>", "fresh"
        )
        pages = life_service.load_saved_pages(self.base)
        self.assertEqual(len(pages), 1)
        self.assertTrue(pages[0]["snapshot_id"])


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
    def __init__(self, browser, payload):
        self.browser = browser
        self.payload = payload
        self._profile = _FakeProfile(False)
        self.scripts = []

    def profile(self):
        return self._profile

    def runJavaScript(self, script, callback=None):
        self.scripts.append(script)
        value = self.payload(script)
        if callback is not None:
            callback(value)


class _FakeBrowser:
    def __init__(self, url, payload):
        self._url = _FakeUrl(url)
        self._page = _FakePage(self, payload)
        self.html = ""
        self.base_url = None
        self.title_value = "Page title"

    def url(self):
        return self._url

    def title(self):
        return self.title_value

    def page(self):
        return self._page

    def setHtml(self, html, base=None):
        self.html = html
        self.base_url = base


class _StubWindow(WebToolsMixin):
    def __init__(self, base, browser, shell=None):
        self.base_dir = base
        self._browser = browser
        self._shell = shell
        self.statuses = []
        self._closing = False
        self.tabs = []

    def current_browser(self):
        return self._browser

    def _host_shell(self):
        return self._shell

    def _flash_status(self, message):
        self.statuses.append(message)

    def add_new_tab(self, qurl=None, label="New Tab", is_active=True, is_incognito=False):
        self.tabs.append((qurl, label))
        return self._browser


class TestBrowserOfflineAndProgress(_ProfileCase):
    def test_save_current_page_offline_and_reopen_snapshot(self):
        payload = {
            "html": "<html><body><p>Saved offline content</p></body></html>",
            "text": "Saved offline content",
        }
        browser = _FakeBrowser("https://example.test/page", lambda script: json.dumps(payload))
        window = _StubWindow(self.base, browser)
        self.assertTrue(window.save_current_page_offline())
        snapshots = offline_snapshot_service.list_snapshots(self.base)
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(snapshots[0]["url"], "https://example.test/page")
        pages = life_service.load_saved_pages(self.base)
        self.assertEqual(pages[0]["snapshot_id"], snapshots[0]["id"])

        browser2 = _FakeBrowser("about:blank", lambda script: None)
        window2 = _StubWindow(self.base, browser2)
        self.assertTrue(window2.open_offline_snapshot(snapshots[0]["id"]))
        self.assertIn("Saved offline content", browser2.html)
        self.assertEqual(browser2.base_url, QUrl("https://example.test/page"))

    def test_private_browser_never_saves_snapshot(self):
        browser = _FakeBrowser("https://example.test/page", lambda script: json.dumps({"html": "<p>x</p>", "text": "x"}))
        browser.page()._profile = _FakeProfile(True)
        window = _StubWindow(self.base, browser)
        self.assertFalse(window.save_current_page_offline())
        self.assertEqual(offline_snapshot_service.list_snapshots(self.base), [])
        self.assertIn("Private", window.statuses[-1])

    def test_reading_progress_updates_only_saved_pages(self):
        life_service.add_saved_page(self.base, "Read later", "https://example.test/article")
        browser = _FakeBrowser("https://example.test/article", lambda script: 62)
        window = _StubWindow(self.base, browser)
        window._track_reading_progress()
        page = life_service.load_saved_pages(self.base)[0]
        self.assertEqual(page["read_percent"], 62)
        self.assertEqual(life_service.continue_reading_page(self.base)["url"], "https://example.test/article")

    def test_reading_progress_ignores_unsaved_page_and_starts_timer(self):
        browser = _FakeBrowser("https://example.test/other", lambda script: 50)
        window = _StubWindow(self.base, browser)
        window._track_reading_progress()
        self.assertEqual(browser.page().scripts, [])
        window._ensure_reading_progress_timer()
        self.assertIsNotNone(window._reading_progress_timer)
        self.assertTrue(window._reading_progress_timer.isActive())
        window._reading_progress_timer.stop()
        window._reading_progress_timer.deleteLater()


class TestReadingProgressMixinWiring(_ProfileCase):
    def test_timer_callback_resolves_without_type_error_under_real_mro(self):
        life_service.add_saved_page(self.base, "Read later", "https://example.test/article")
        browser = _FakeBrowser("https://example.test/article", lambda script: 62)

        class _CombinedMixinWindow(NavLifecycleMixin, WebToolsMixin):
            def __init__(self, base, target):
                self.base_dir = base
                self._browser = target
                self._closing = False

            def current_browser(self):
                return self._browser

        window = _CombinedMixinWindow(self.base, browser)
        window._ensure_reading_progress_timer()
        try:
            # QTimer.timeout emits no arguments; on_load_finished passes the browser.
            window._track_reading_progress()
            self.assertEqual(life_service.load_saved_pages(self.base)[0]["read_percent"], 62)
            window._track_reading_progress(browser)
            self.assertNotIn("_track_reading_progress", NavLifecycleMixin.__dict__)
        finally:
            window._reading_progress_timer.stop()
            window._reading_progress_timer.deleteLater()


class TestQuickCapturePreselection(_ProfileCase):
    def test_bubble_initial_kind_preselects_form_and_task_excerpt(self):
        dialog = QuickCaptureDialog(
            self.base,
            {
                "title": "Page",
                "url": "https://example.test",
                "selected_text": "Selected task excerpt",
                "initial_kind": "task",
            },
        )
        try:
            self.assertEqual(dialog.cmb_kind.currentData(), "task")
            self.assertEqual(dialog._forms["task"]["title"].text(), "Selected task excerpt")
        finally:
            dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
