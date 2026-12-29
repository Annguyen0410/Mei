"""Starter packs: additive onboarding content, idempotency, profile isolation."""
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401 - activates the Qt compatibility shim

from litebrowser.core import prefs
from litebrowser.services import (
    flashcard_service,
    life_service,
    personal_service,
    starter_packs,
    tab_sets,
)


class _ProfileCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))

    def tearDown(self):
        self._tmp.cleanup()


class TestStarterPacks(_ProfileCase):
    def test_catalogue_has_three_packs(self):
        packs = starter_packs.list_starter_packs()
        self.assertEqual([pack["id"] for pack in packs], ["student", "research", "language"])
        self.assertTrue(all(pack["name"] and pack["description"] for pack in packs))
        # Returning copies prevents callers from mutating the catalogue.
        packs[0]["name"] = "changed"
        self.assertEqual(starter_packs.list_starter_packs()[0]["name"], "Student")

    def test_apply_creates_notes_cards_tasks_desk_and_board(self):
        result = starter_packs.apply_starter_pack(self.base, "student")
        self.assertFalse(result["already_applied"])
        self.assertEqual((result["notes"], result["cards"], result["tasks"]), (2, 4, 2))
        self.assertTrue(result["desk_id"])
        notes = personal_service.list_notes(self.base)
        self.assertEqual({note["title"] for note in notes}, {"Lecture notes template", "Exam prep checklist"})
        cards = flashcard_service.load_cards(self.base)
        self.assertEqual(len(cards), 4)
        self.assertTrue(all(card["source_kind"] == "starter_pack" and "student" in card["tags"] for card in cards))
        tasks = life_service.load_tasks(self.base)
        self.assertEqual(len(tasks), 2)
        self.assertTrue(all(task["bucket"] == "study" for task in tasks))
        sets = tab_sets.list_tab_sets(self.base)
        self.assertTrue(any(item["title"] == "Student desk" and len(item["tabs"]) == 3 for item in sets))
        boards = life_service.load_boards(self.base)
        self.assertTrue(any(board["title"] == "Student desk" for board in boards))
        self.assertIn("student", starter_packs.applied_starter_packs(self.base))

    def test_apply_twice_is_prevented_unless_forced(self):
        first = starter_packs.apply_starter_pack(self.base, "research")
        notes_after_first = len(personal_service.list_notes(self.base))
        cards_after_first = len(flashcard_service.load_cards(self.base))
        again = starter_packs.apply_starter_pack(self.base, "research")
        self.assertTrue(again["already_applied"])
        self.assertEqual((again["notes"], again["cards"], again["tasks"]), (0, 0, 0))
        self.assertEqual(len(personal_service.list_notes(self.base)), notes_after_first)
        self.assertEqual(len(flashcard_service.load_cards(self.base)), cards_after_first)
        forced = starter_packs.apply_starter_pack(self.base, "research", force=True)
        self.assertFalse(forced["already_applied"])
        self.assertEqual(len(personal_service.list_notes(self.base)), notes_after_first + 2)
        self.assertEqual(starter_packs.applied_starter_packs(self.base).count("research"), 1)
        self.assertEqual(first["name"], "Research")

    def test_unknown_pack_is_rejected_and_profiles_are_isolated(self):
        with self.assertRaises(ValueError):
            starter_packs.apply_starter_pack(self.base, "nope")
        other = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "other"))
        starter_packs.apply_starter_pack(self.base, "language")
        self.assertEqual(starter_packs.applied_starter_packs(other), [])
        self.assertEqual(personal_service.list_notes(other), [])
        self.assertEqual(flashcard_service.load_cards(other), [])
        # Applying a different pack keeps earlier content (purely additive).
        starter_packs.apply_starter_pack(self.base, "student")
        self.assertEqual(len(personal_service.list_notes(self.base)), 4)
        self.assertEqual(len(flashcard_service.load_cards(self.base)), 8)


if __name__ == "__main__":
    unittest.main()
