"""Characterization tests for ``litebrowser/ui/shell/pages.py`` (R4 protocol §7.1).

Written BEFORE any decomposition commit. They pin the four page classes' public
identity, method signatures, settings round-trip and layout presence against the
*current* implementation, so an extraction that changes any of those fails here
instead of shipping. These are refactor tripwires, not mirrors of internals.
"""
import inspect
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401  activates the Qt compatibility shim
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QMessageBox, QWidget

from litebrowser.core import prefs
from litebrowser.services import history_service
from litebrowser.ui import theme
from litebrowser.ui.shell import library_page as library_page_module
from litebrowser.ui.shell import pages as pages_module

_app = QApplication.instance() or QApplication([])


class _StubShell(QWidget):
    """Everything the pages read, with every unknown call a no-op."""

    def __init__(self, base_dir):
        super().__init__()
        self.profile_dir = base_dir
        self.base_dir = base_dir
        self.app_dir = "."
        self.update_status_text = ""
        self._pending_update_info = None
        self._unlocked_spaces = set()

    def run_in_background(self, work, on_done=None):
        return None

    def refresh_shell(self, force_deep=False):
        return None

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class _PagesBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))
        self.shell = _StubShell(self.base)

    def tearDown(self):
        self.shell.deleteLater()
        self._tmp.cleanup()


class TestPageIdentity(_PagesBase):
    def test_all_page_classes_keep_their_public_identity(self):
        for cls in (
            pages_module.HomeDashboardPage,
            pages_module.LibraryPage,
            pages_module.SettingsPage,
            pages_module.HistoryPage,
        ):
            with self.subTest(cls=cls.__name__):
                self.assertTrue(issubclass(cls, QWidget))
                page = cls(self.shell)
                self.assertTrue(page.layout() is not None and page.layout().count() > 0)
                page.deleteLater()

    def test_public_method_signatures_are_unchanged(self):
        expected = {
            (pages_module.HomeDashboardPage, "refresh"): "(self)",
            (pages_module.LibraryPage, "refresh"): "(self, query: str | None = None)",
            (pages_module.SettingsPage, "refresh"): "(self)",
            (pages_module.SettingsPage, "save_ui"): "(self)",
            (pages_module.SettingsPage, "save_account"): "(self)",
            (pages_module.SettingsPage, "save_sync"): "(self)",
            (pages_module.SettingsPage, "sync_now"): "(self)",
            (pages_module.SettingsPage, "save_mobile_bridge"): "(self)",
            (pages_module.HistoryPage, "refresh"): "(self)",
            (pages_module.HistoryPage, "clear_activity"): "(self)",
            (pages_module.HistoryPage, "export_backup"): "(self)",
            (pages_module.HistoryPage, "import_backup"): "(self)",
        }
        for (cls, name), signature in expected.items():
            with self.subTest(f"{cls.__name__}.{name}"):
                self.assertEqual(str(inspect.signature(getattr(cls, name))), signature)

    def test_chart_widgets_stay_instantiable(self):
        page = pages_module.HomeDashboardPage(self.shell)
        try:
            for widget in (
                pages_module._DomainWeekChart(page),
                pages_module._WeekActivityChart(page),
                pages_module._EditorialSplit(QWidget(), QWidget()),
            ):
                with self.subTest(widget=type(widget).__name__):
                    self.assertIsInstance(widget, QWidget)
        finally:
            page.deleteLater()


class TestSettingsRoundTrip(_PagesBase):
    def test_save_ui_then_refresh_round_trips_the_appearance_settings(self):
        page = pages_module.SettingsPage(self.shell)
        self.addCleanup(page.deleteLater)
        page.refresh()
        theme_index = page._theme_ids.index(theme.DEFAULT_THEME)
        page.cmb_theme.setCurrentIndex(theme_index)
        page.spin_max_live_tabs.setValue(12)
        with mock.patch.object(QMessageBox, "information", return_value=QMessageBox.Ok):
            page.save_ui()
        self.assertEqual(prefs.get_max_live_tabs(self.base), 12)
        self.assertEqual(prefs.get_shell_theme(self.base), theme.DEFAULT_THEME)

        # A fresh page reflects what was saved.
        fresh = pages_module.SettingsPage(self.shell)
        self.addCleanup(fresh.deleteLater)
        fresh.refresh()
        self.assertEqual(fresh.spin_max_live_tabs.value(), 12)
        self.assertEqual(fresh.cmb_theme.currentIndex(), theme_index)


class TestHistoryBehavior(_PagesBase):
    def test_clear_activity_needs_confirmation_and_clears_on_yes(self):
        history_service.log_event(self.base, "note", "kept then cleared", "memory://x")
        page = pages_module.HistoryPage(self.shell)
        self.addCleanup(page.deleteLater)

        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            page.clear_activity()
        self.assertTrue(history_service.list_activity(self.base), "No must keep every record")

        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), mock.patch.object(
            QMessageBox, "information", return_value=QMessageBox.Ok
        ):
            page.clear_activity()
        self.assertEqual(history_service.list_activity(self.base), [])

    def test_refresh_survives_an_empty_profile(self):
        page = pages_module.HistoryPage(self.shell)
        self.addCleanup(page.deleteLater)
        page.refresh()  # must not raise on a fresh profile
        self.assertTrue(page.lbl_history_context.isHidden(), "no records, no numbers")

    def test_context_line_counts_the_timeline_it_lists(self):
        history_service.log_event(self.base, "browser-visit", "example.com", "https://example.com/")
        history_service.log_event(self.base, "note", "Draft", "memory://note")
        page = pages_module.HistoryPage(self.shell)
        self.addCleanup(page.deleteLater)
        page.refresh()
        self.assertIn("1 visit", page.lbl_history_context.text())
        self.assertIn("1 note", page.lbl_history_context.text())

    def test_one_navigation_stays_one_visit_row(self):
        # urlChanged logs the same page three ways — bare URL, host title, real
        # title — but one visit is one row, with the best title.
        url = "https://www.google.com/"
        history_service.log_event(self.base, "browser-visit", url, url, {"url": url})
        history_service.log_event(self.base, "browser-visit", "google.com", url, {"url": url})
        history_service.log_event(self.base, "browser-visit", "Google", url, {"url": url})
        page = pages_module.HistoryPage(self.shell)
        self.addCleanup(page.deleteLater)
        page.refresh()
        stored = history_service.list_activity(self.base)
        self.assertEqual(len(stored), 1, "one navigation is one visit")
        self.assertEqual(stored[0]["title"], "Google", "the real title wins")
        rows = [
            page.list_widget.item(i)
            for i in range(page.list_widget.count())
            if page.list_widget.item(i).flags() & Qt.ItemIsSelectable
        ]
        self.assertEqual(len(rows), 1, "day headers are not rows")
        self.assertIn("Google", rows[0].text())
        self.assertIn("1 visit", page.lbl_history_context.text())

    def test_url_titles_normalize_to_the_host(self):
        rows = history_service.group_visit_rows(
            [{"kind": "browser-visit", "title": "https://www.google.com/", "detail": "https://www.google.com/", "ts": 100}]
        )
        self.assertEqual(rows[0]["title"], "google.com")


class TestLibraryBehavior(_PagesBase):
    def test_empty_shelf_shows_one_quiet_state_instead_of_noise(self):
        page = pages_module.LibraryPage(self.shell)
        self.addCleanup(page.deleteLater)
        page.refresh()
        self.assertFalse(page.library_empty.isHidden(), "one illustrated state carries the message")
        self.assertEqual(page.list_widget.count(), 0, "the state is a widget, not a row")
        self.assertTrue(page.lbl_summary.isHidden(), "the state already says it once")
        self.assertTrue(page.library_filter_row.isHidden(), "filters add noise on an empty shelf")
        self.assertTrue(page.library_stats_row.isHidden())

    def test_filled_shelf_states_its_scope(self):
        page = pages_module.LibraryPage(self.shell)
        self.addCleanup(page.deleteLater)
        with mock.patch.object(
            library_page_module.life_service,
            "load_saved_pages",
            return_value=[{"id": "p1", "title": "Kept", "url": "https://example.com/"}],
        ):
            page.refresh()
        self.assertFalse(page.lbl_summary.isHidden())
        self.assertIn("ready to reopen", page.lbl_summary.text())


if __name__ == "__main__":
    unittest.main()
