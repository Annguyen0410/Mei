"""Characterization tests for ``litebrowser/ui/personal_window.py`` (R4 protocol §7.1).

Written BEFORE any personal_window decomposition. They pin the module's public
identity (every helper widget class and the main window), the public method
signatures, and three runtime behaviours (state read, refresh, persist) against
the *current* implementation. Refactor tripwires, not a mirror of internals.

The Sites tab builds a real QWebEngineView, which hangs offscreen — the probe
replaces ``_build_site_view`` exactly like ``test_boards_page_ui`` does, and the
teardown copies that suite's close/setParent/gc recipe.
"""
import gc
import inspect
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401  activates the Qt compatibility shim
from PyQt5.QtWidgets import QApplication, QWidget  # noqa: F401  QWidget used by the fake site view

from litebrowser.core import prefs
from litebrowser.ui import personal_window as pw

_app = QApplication.instance() or QApplication(["mei-tests"])

HELPER_WIDGETS = (
    "_MinuteTimeSpin",
    "NeuralGraphWidget",
    "StickyCardItem",
    "EdgeItem",
    "MeiNotesList",
    "CategoryDropList",
    "FlowLayout",
    "BoardSettingsHost",
    "NoteRowDelegate",
    "BoardRowDelegate",
    "WikiLinkHighlighter",
    "PlannerDayList",
    "_CourseDialog",
    "_BlockDialog",
)

SIGNATURES = {
    "refresh_all": "(self)",
    "select_note": "(self, note_id: str)",
    "make_flashcard_from_note": "(self, front: str, back: str, note_id: str = '')",
    "select_event": "(self, event_id: str)",
    "open_plan_item": "(self, item_id: str)",
    "open_plan_block": "(self, block_id: str)",
    "open_plan_course": "(self, course_id: str)",
    "open_flashcard": "(self, card_id: str)",
    "open_life_item": "(self, kind: str, item_id: str)",
    "get_current_state": "(self)",
    "save_current_set": "(self)",
    "persist_state": "(self) -> bool",
    "shutdown": "(self)",
}


class TestPersonalIdentity(unittest.TestCase):
    def test_every_helper_widget_keeps_its_name(self):
        # Delegates, highlighters and graphics items are QObjects/QGraphicsItems,
        # not QWidgets; identity through the module is what the split must keep.
        for name in HELPER_WIDGETS:
            with self.subTest(widget=name):
                cls = getattr(pw, name)
                self.assertTrue(inspect.isclass(cls), name)
                self.assertEqual(cls.__name__, name)

    def test_public_method_signatures_are_unchanged(self):
        for name, signature in SIGNATURES.items():
            with self.subTest(method=name):
                self.assertEqual(str(inspect.signature(getattr(pw.PersonalWindow, name))), signature)


class TestPersonalBehaviour(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))

        class _FakeSiteView(QWidget):
            def __getattr__(self, name):
                return lambda *a, **k: None

        self._real_site_view = pw.PersonalWindow._build_site_view
        pw.PersonalWindow._build_site_view = lambda self: _FakeSiteView()
        self.window = pw.PersonalWindow(self.base, embedded=True)

    def tearDown(self):
        pw.PersonalWindow._build_site_view = self._real_site_view
        self.window.close()
        self.window.setParent(None)
        self.window = None
        gc.collect()
        QApplication.processEvents()
        self._tmp.cleanup()

    def test_state_refresh_and_persist_survive_a_fresh_profile(self):
        self.assertEqual(self.window.get_current_state(), self.window.get_current_state())
        self.window.refresh_all()
        self.assertIs(self.window.persist_state(), True)


if __name__ == "__main__":
    unittest.main()
