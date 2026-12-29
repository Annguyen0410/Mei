"""Local Reading Memory service, privacy rules, and MemoryDialog."""
import os
import tempfile
import unittest
from unittest import mock

from litebrowser.qt import QtWidgets

QApplication = QtWidgets.QApplication
QDialog = QtWidgets.QDialog
QMessageBox = QtWidgets.QMessageBox

from litebrowser.core import prefs
from litebrowser.services import reading_memory_service as rm
from litebrowser.ui.dialogs.memory_dialog import MemoryDialog

_app = QApplication.instance() or QApplication([])

_BODY = (
    "Photosynthesis converts light energy into chemical energy inside chloroplasts. "
    "The light-dependent reactions produce ATP and NADPH while releasing oxygen. "
    "The Calvin cycle then fixes carbon dioxide into glucose using those energy carriers. "
)


class _ProfileCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))

    def tearDown(self):
        self._tmp.cleanup()


class TestReadingMemoryService(_ProfileCase):
    def test_remember_list_read_find_and_search(self):
        record = rm.remember_page(
            self.base,
            "https://example.test/article?utm_source=news#section",
            "Chloroplast notes",
            _BODY,
            now=1_700_000_000,
        )
        self.assertIsNotNone(record)
        self.assertEqual(record["url"], "https://example.test/article")
        self.assertEqual(record["domain"], "example.test")
        self.assertEqual(record["visit_count"], 1)
        self.assertEqual(record["title"], "Chloroplast notes")
        self.assertIn("chloroplasts", record["excerpt"].lower())
        pages = rm.list_memory_pages(self.base)
        self.assertEqual(len(pages), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.base, "reading_memory", record["text_file"])))
        stored = rm.read_memory_text(self.base, record["id"])
        self.assertIn("Calvin cycle", stored)
        found = rm.find_memory_for_url(self.base, "https://example.test/article#other")
        self.assertEqual(found["id"], record["id"])
        self.assertEqual(rm.get_memory_page(self.base, record["id"])["title"], "Chloroplast notes")
        self.assertEqual(rm.get_memory_page(self.base, "missing"), None)

        results = rm.search_memory(self.base, "calvin glucose")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], record["id"])
        self.assertIn("Calvin cycle", results[0]["snippet"])
        self.assertGreater(results[0]["score"], 0)
        self.assertEqual(rm.search_memory(self.base, "quantum entanglement"), [])
        self.assertEqual(rm.search_memory(self.base, "   "), [])

    def test_same_url_updates_visit_count_and_text_without_duplicates(self):
        first = rm.remember_page(self.base, "https://example.test/p", "First", _BODY, now=100)
        second = rm.remember_page(
            self.base,
            "https://example.test/p",
            "Second",
            _BODY + " Additional paragraph about stomata and gas exchange in leaves.",
            now=200,
        )
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(second["visit_count"], 2)
        self.assertEqual(second["first_seen"], 100)
        self.assertEqual(second["last_seen"], 200)
        self.assertEqual(len(rm.list_memory_pages(self.base)), 1)
        self.assertIn("stomata", rm.read_memory_text(self.base, first["id"]))

    def test_private_disabled_and_weak_pages_are_not_saved(self):
        self.assertIsNone(
            rm.remember_page(self.base, "https://example.test/a", "A", _BODY, private=True)
        )
        self.assertFalse(os.path.exists(rm.memory_path(self.base)))
        self.assertIsNone(rm.remember_page(self.base, "https://example.test/a", "A", "tiny"))
        rm.set_memory_enabled(self.base, False)
        self.assertFalse(rm.is_memory_enabled(self.base))
        self.assertIsNone(rm.remember_page(self.base, "https://example.test/a", "A", _BODY))
        self.assertEqual(rm.list_memory_pages(self.base), [])
        rm.set_memory_enabled(self.base, True)
        self.assertIsNotNone(rm.remember_page(self.base, "https://example.test/a", "A", _BODY))

    def test_disabling_keeps_existing_pages(self):
        record = rm.remember_page(self.base, "https://example.test/keep", "Keep", _BODY)
        rm.set_memory_enabled(self.base, False)
        self.assertEqual(len(rm.list_memory_pages(self.base)), 1)
        self.assertEqual(rm.read_memory_text(self.base, record["id"]), " ".join(_BODY.split()))
        self.assertIsNone(rm.remember_page(self.base, "https://example.test/new", "New", _BODY))
        self.assertEqual(len(rm.list_memory_pages(self.base)), 1)

    def test_sensitive_and_non_web_urls_are_rejected(self):
        sensitive = [
            "https://example.test/login",
            "https://example.test/sign-in?next=/",
            "https://example.test/reset-password",
            "https://example.test/article?token=abc",
            "https://example.test/article?code=123&state=xyz",
            "https://user:pass@example.test/article",
            "file:///C:/secret.txt",
            "about:blank",
            "javascript:alert(1)",
        ]
        for url in sensitive:
            with self.subTest(url=url):
                self.assertFalse(rm.is_rememberable_url(url))
                self.assertIsNone(rm.remember_page(self.base, url, "Title", _BODY))
        self.assertEqual(rm.list_memory_pages(self.base), [])
        self.assertTrue(rm.is_rememberable_url("https://example.test/blog/post?page=2"))

    def test_capture_js_skips_password_fields_and_caps_text(self):
        script = rm.MEMORY_CAPTURE_JS
        self.assertIn("input[type=\"password\"]", script)
        self.assertIn("innerText", script)
        self.assertNotIn(".value", script)
        self.assertIn("slice(0, ", script)

    def test_text_and_page_limits_evict_oldest_entries(self):
        with self.subTest("text cap"):
            old_cap = rm.MAX_TEXT_CHARS
            try:
                rm.MAX_TEXT_CHARS = 200
                record = rm.remember_page(self.base, "https://example.test/long", "Long", _BODY * 5)
                self.assertEqual(len(rm.read_memory_text(self.base, record["id"])), 200)
            finally:
                rm.MAX_TEXT_CHARS = old_cap
        with self.subTest("page cap"):
            old_pages = rm.MAX_PAGES
            try:
                rm.MAX_PAGES = 3
                rm.clear_memory(self.base)
                ids = []
                for index in range(4):
                    record = rm.remember_page(
                        self.base,
                        f"https://example.test/p{index}",
                        f"Page {index}",
                        _BODY + f" Marker{index} leaf{index}.",
                        now=100 + index,
                    )
                    ids.append(record["id"])
                remaining = rm.list_memory_pages(self.base)
                self.assertEqual(len(remaining), 3)
                self.assertNotIn(ids[0], [row["id"] for row in remaining])
                self.assertFalse(
                    os.path.exists(os.path.join(self.base, "reading_memory", f"{ids[0]}.txt"))
                )
            finally:
                rm.MAX_PAGES = old_pages

    def test_forget_delete_clear_and_stats(self):
        rm.remember_page(self.base, "https://alpha.test/one", "Alpha", _BODY, now=10)
        rm.remember_page(self.base, "https://alpha.test/two", "Alpha two", _BODY, now=20)
        c = rm.remember_page(self.base, "https://beta.test/one", "Beta", _BODY, now=30)
        stats = rm.memory_stats(self.base)
        self.assertTrue(stats["enabled"])
        self.assertEqual(stats["pages"], 3)
        self.assertGreater(stats["bytes"], 0)
        self.assertEqual(stats["last_seen"], 30)
        self.assertEqual(rm.forget_memory_domain(self.base, "www.alpha.test"), 2)
        self.assertEqual([row["id"] for row in rm.list_memory_pages(self.base)], [c["id"]])
        self.assertTrue(rm.delete_memory_page(self.base, c["id"]))
        self.assertFalse(rm.delete_memory_page(self.base, c["id"]))
        self.assertEqual(rm.memory_stats(self.base)["pages"], 0)

        rm.remember_page(self.base, "https://alpha.test/one", "Alpha", _BODY)
        rm.set_memory_enabled(self.base, False)
        self.assertEqual(rm.clear_memory(self.base), 1)
        self.assertEqual(rm.list_memory_pages(self.base), [])
        self.assertFalse(rm.is_memory_enabled(self.base))

    def test_profiles_are_isolated_and_index_reads_defensively(self):
        other = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "other"))
        rm.remember_page(self.base, "https://example.test/a", "A", _BODY)
        self.assertEqual(len(rm.list_memory_pages(self.base)), 1)
        self.assertEqual(rm.list_memory_pages(other), [])
        self.assertEqual(rm.search_memory(other, "chloroplast"), [])
        with open(rm.memory_path(other), "w", encoding="utf-8") as handle:
            handle.write("{ not valid json")
        self.assertTrue(rm.is_memory_enabled(other))
        self.assertEqual(rm.list_memory_pages(other), [])
        self.assertEqual(rm.memory_stats(other)["pages"], 0)


class TestMemoryDialog(_ProfileCase):
    def test_search_preview_toggle_and_open(self):
        rm.remember_page(self.base, "https://example.test/a", "Alpha page", _BODY)
        rm.remember_page(self.base, "https://example.test/b", "Beta page", _BODY + " Beta-only marker.")
        opened = []
        changes = []
        dialog = MemoryDialog(
            self.base,
            on_open_url=opened.append,
            on_changed=lambda: changes.append("changed"),
        )
        try:
            self.assertEqual(dialog.list_pages.count(), 2)
            dialog.ed_search.setText("Beta-only")
            dialog._refresh_list()
            self.assertEqual(dialog.list_pages.count(), 1)
            dialog.list_pages.setCurrentRow(0)
            self.assertIn("Beta-only marker", dialog.txt_preview.toPlainText())
            self.assertIn("2 pages", dialog.lbl_stats.text())

            dialog.chk_enabled.setChecked(False)
            self.assertFalse(rm.is_memory_enabled(self.base))
            self.assertIn("Paused", dialog.lbl_stats.text())
            dialog.chk_enabled.setChecked(True)
            self.assertTrue(rm.is_memory_enabled(self.base))
            self.assertEqual(len(changes), 2)

            dialog._open_selected()
            self.assertEqual(opened, ["https://example.test/b"])
            self.assertEqual(dialog.result(), QDialog.Accepted)
        finally:
            dialog.deleteLater()

    def test_forget_forget_site_and_clear_all(self):
        rm.remember_page(self.base, "https://alpha.test/one", "Alpha 1", _BODY, now=10)
        rm.remember_page(self.base, "https://alpha.test/two", "Alpha 2", _BODY, now=20)
        rm.remember_page(self.base, "https://beta.test/one", "Beta", _BODY, now=30)
        dialog = MemoryDialog(self.base)
        try:
            # Rows are newest first: beta, alpha/two, alpha/one.
            dialog.list_pages.setCurrentRow(1)
            with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                dialog._forget_site()
            self.assertEqual([row["domain"] for row in rm.list_memory_pages(self.base)], ["beta.test"])

            dialog.list_pages.setCurrentRow(0)
            with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                dialog._forget_selected()
            self.assertEqual(rm.memory_stats(self.base)["pages"], 0)

            with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                dialog._clear_all()
            self.assertIn("already empty", dialog.lbl_status.text())

            rm.remember_page(self.base, "https://alpha.test/one", "Alpha 1", _BODY, now=40)
            rm.remember_page(self.base, "https://beta.test/one", "Beta", _BODY, now=50)
            dialog._refresh_list()
            with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No):
                dialog._clear_all()
            self.assertEqual(rm.memory_stats(self.base)["pages"], 2)
            with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                dialog._clear_all()
            self.assertEqual(rm.memory_stats(self.base)["pages"], 0)
            self.assertEqual(dialog.list_pages.count(), 0)
        finally:
            dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
