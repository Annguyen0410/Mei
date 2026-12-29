"""AI Study Builder: preview generation, approval queue, and source recording."""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401 - activates the Qt compatibility shim

from PyQt5.QtWidgets import QApplication

from litebrowser.qt import QtCore as _QtCore
from litebrowser.core import prefs
from litebrowser.services import (
    flashcard_service,
    personal_plan,
    personal_service,
    study_builder,
)
from litebrowser.ui.dialogs.study_builder_dialog import StudyBuilderDialog

_app = QApplication.instance() or QApplication([])

_SOURCE = (
    "Photosynthesis is the process plants use to convert light energy into chemical energy.\n"
    "Chlorophyll: the green pigment that absorbs light in the thylakoid membrane.\n"
    "The light reactions happen in the thylakoid membranes and produce ATP and NADPH.\n"
    "The Calvin cycle uses ATP and NADPH to fix carbon dioxide into sugar.\n"
    "Mitochondria are the organelles that release energy from glucose during respiration.\n"
)


class _ProfileCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))

    def tearDown(self):
        self._tmp.cleanup()


class TestStudyBuilderService(_ProfileCase):
    def test_generates_all_sections_offline_with_sources(self):
        material = study_builder.generate_study_material(
            self.base,
            _SOURCE,
            title="Biology chapter 4",
            source_url="https://example.test/bio",
            mode="all",
        )
        self.assertEqual(material["planner"], "rules")
        self.assertTrue(material["cards"])
        self.assertTrue(material["quiz"])
        self.assertTrue(material["outline"])
        self.assertTrue(material["plan"])
        self.assertEqual(material["sources"][0]["url"], "https://example.test/bio")
        for card in material["cards"]:
            self.assertTrue(card["front"])
            self.assertTrue(card["back"])
        for question in material["quiz"]:
            self.assertTrue(question["question"])
            self.assertTrue(question["answer"])
            self.assertIn(question["answer"], question["options"])

    def test_specific_modes_only_fill_requested_section(self):
        flashcards = study_builder.generate_study_material(self.base, _SOURCE, mode="flashcards")
        self.assertTrue(flashcards["cards"])
        self.assertEqual(flashcards["quiz"], [])
        self.assertEqual(flashcards["outline"], [])
        self.assertEqual(flashcards["plan"], [])
        plan = study_builder.generate_study_material(self.base, _SOURCE, mode="plan")
        self.assertTrue(plan["plan"])
        self.assertEqual(plan["cards"], [])

    def test_empty_source_is_rejected(self):
        with self.assertRaises(ValueError):
            study_builder.generate_study_material(self.base, "   \n  ")

    def test_apply_only_selected_items_and_record_source(self):
        material = study_builder.generate_study_material(
            self.base, _SOURCE, title="Bio", source_url="https://example.test/bio", mode="all"
        )
        result = study_builder.apply_selected_study_items(
            self.base,
            material,
            {"cards": [0], "quiz": [], "outline": True, "plan": [0]},
        )
        self.assertEqual(result["cards"], 1)
        self.assertEqual(result["quiz_cards"], 0)
        self.assertEqual(result["plan_items"], 1)
        self.assertIsNotNone(result["outline_note"])

        cards = flashcard_service.load_cards(self.base)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["source_url"], "https://example.test/bio")
        self.assertEqual(cards[0]["source_title"], "Bio")
        notes = personal_service.list_notes(self.base)
        self.assertTrue(any(note["category"] == "Study" for note in notes))
        plan = personal_plan.load_plan(self.base)
        self.assertEqual(len(plan["items"]), 1)
        self.assertIn("https://example.test/bio", plan["items"][0]["notes"])

    def test_apply_quiz_creates_reviewable_cards(self):
        material = study_builder.generate_study_material(self.base, _SOURCE, mode="quiz")
        result = study_builder.apply_selected_study_items(
            self.base, material, {"cards": [], "quiz": [0, 1], "outline": False, "plan": []}
        )
        self.assertEqual(result["quiz_cards"], 2)
        cards = flashcard_service.load_cards(self.base)
        self.assertEqual(len(cards), 2)
        self.assertTrue(all(card["source_kind"] == "study_quiz" for card in cards))

    def test_outline_markdown_helper(self):
        text = study_builder.study_outline_markdown("Title", ["One", "Two"], "https://example.test")
        self.assertIn("# Title", text)
        self.assertIn("- One", text)
        self.assertIn("Source: https://example.test", text)


class TestStudyBuilderDialog(_ProfileCase):
    def test_preview_approval_queue_applies_only_ticked_items(self):
        source = {
            "page_title": "Biology page",
            "page_url": "https://example.test/bio",
            "page_text": _SOURCE,
            "selection": "Chlorophyll absorbs light.",
        }
        dialog = StudyBuilderDialog(self.base, source)
        try:
            self.assertEqual(dialog.cmb_source.currentData(), "page")
            self.assertIn("Photosynthesis", dialog.txt_source.toPlainText())
            dialog.cmb_mode.setCurrentIndex(dialog.cmb_mode.findData("flashcards"))
            dialog._generate()
            self.assertIsNotNone(dialog.material)
            self.assertGreater(dialog.list_cards.count(), 0)
            self.assertTrue(dialog.btn_apply.isEnabled())
            # Keep only the first flashcard ticked.
            for row in range(dialog.list_cards.count()):
                item = dialog.list_cards.item(row)
                item.setCheckState(_QtCore.Qt.Checked if row == 0 else _QtCore.Qt.Unchecked)
            dialog._apply()
            self.assertIsNotNone(dialog.last_apply_result)
            self.assertEqual(dialog.last_apply_result["cards"], 1)
            cards = flashcard_service.load_cards(self.base)
            self.assertEqual(len(cards), 1)
            self.assertEqual(cards[0]["source_url"], "https://example.test/bio")
        finally:
            dialog.deleteLater()

    def test_note_source_and_selection_source(self):
        note = personal_service.create_note(self.base, "Lecture note", "# Lecture\nOsmosis is water movement across a membrane.", "Study")
        dialog = StudyBuilderDialog(self.base, {"page_text": "", "selection": "Selected phrase about enzymes"})
        try:
            dialog.cmb_source.setCurrentIndex(dialog.cmb_source.findData("note"))
            idx = dialog.cmb_note.findData(note["id"])
            dialog.cmb_note.setCurrentIndex(idx)
            self.assertIn("Osmosis", dialog.txt_source.toPlainText())
            dialog.cmb_source.setCurrentIndex(dialog.cmb_source.findData("selection"))
            self.assertEqual(dialog.txt_source.toPlainText(), "Selected phrase about enzymes")
        finally:
            dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
