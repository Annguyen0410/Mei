"""Review advanced enhancements: opt-in FSRS scheduler, history log, analytics, dialog.

All tests use temporary profiles created through ``prefs.ensure_profile_layout``;
no real profile or global state is touched.
"""
import json
import os
import tempfile
import unittest
from datetime import date, datetime, time as dt_time, timedelta

import pytest

from litebrowser.core import prefs
from litebrowser.core.storage_utils import read_json
from litebrowser.qt import QtWidgets
from litebrowser.services import flashcard_service, review_advanced as ra
from litebrowser.ui.dialogs.review_insights_dialog import ReviewInsightsDialog


def _make_profile(root: str, name: str = "profile") -> str:
    return prefs.ensure_profile_layout(os.path.join(root, name))


@pytest.fixture()
def base(tmp_path):
    return _make_profile(str(tmp_path))


def _local_now(year=2030, month=6, day=15, hour=12):
    return int(datetime(year, month, day, hour, 0, 0).timestamp())


def _day_ts(now: int, offset_days: int) -> int:
    """Noon local time on the calendar day ``offset_days`` away from ``now``."""
    day = date.fromtimestamp(now) + timedelta(days=offset_days)
    return int(datetime.combine(day, dt_time(12, 0)).timestamp())


def _seed_card(base, **overrides):
    card = {
        "id": "c1",
        "front": "front",
        "back": "back",
        "source_note_id": "",
        "ease": 2.5,
        "interval": 0,
        "due": 0,
        "created_at": 0,
        "reviews": 0,
        "lapses": 0,
    }
    card.update(overrides)
    flashcard_service.save_cards(base, [card])
    return card


# --------------------------------------------------------------- scheduler pref


def test_scheduler_defaults_to_sm2(base):
    assert ra.scheduler_mode(base) == "sm2"
    assert prefs.get_pref(base, "review_scheduler", "sm2") == "sm2"


def test_scheduler_mode_round_trip_and_validation(base):
    assert ra.set_scheduler_mode(base, "fsrs") == "fsrs"
    assert ra.scheduler_mode(base) == "fsrs"
    assert ra.set_scheduler_mode(base, "SM2") == "sm2"
    assert ra.scheduler_mode(base) == "sm2"
    with pytest.raises(ValueError):
        ra.set_scheduler_mode(base, "anki")
    with pytest.raises(ValueError):
        ra.set_scheduler_mode(base, "")
    with pytest.raises(ValueError):
        ra.set_scheduler_mode(base, None)
    assert ra.scheduler_mode(base) == "sm2"


def test_invalid_stored_scheduler_falls_back_to_sm2(base):
    prefs.save_pref(base, "review_scheduler", "bogus")
    assert ra.scheduler_mode(base) == "sm2"


def test_changing_scheduler_never_rewrites_cards(base):
    _seed_card(base, ease=2.15, interval=17.0, due=1234567890, reviews=9, lapses=2, custom="keep")
    path = flashcard_service.cards_path(base)
    before = open(path, "rb").read()
    ra.set_scheduler_mode(base, "fsrs")
    ra.set_scheduler_mode(base, "sm2")
    ra.set_scheduler_mode(base, "fsrs")
    assert open(path, "rb").read() == before
    card = flashcard_service.load_cards(base)[0]
    assert card["ease"] == 2.15
    assert card["interval"] == 17.0
    assert card["due"] == 1234567890
    assert card["custom"] == "keep"


# ------------------------------------------------------------- SM-2 & FSRS paths


def test_default_review_is_still_exact_sm2(base):
    card = _seed_card(base)
    now = _local_now()
    reviewed = flashcard_service.review_card(base, card["id"], "good", now=now)
    assert reviewed["ease"] == pytest.approx(2.5, abs=0.001)
    assert reviewed["interval"] == pytest.approx(1.0, abs=0.001)
    assert reviewed["due"] == now + 86400
    assert reviewed["reviews"] == 1
    assert "fsrs_stability" not in reviewed
    events = ra.load_review_history(base)
    assert len(events) == 1
    assert events[0] == {
        "card_id": "c1",
        "grade": "good",
        "reviewed_at": now,
        "scheduler": "sm2",
        "interval_before": 0.0,
        "interval_after": 1.0,
    }


def test_fsrs_review_schedules_review_later_and_handles_again(base):
    ra.set_scheduler_mode(base, "fsrs")
    card = flashcard_service.add_card(base, "Q", "A")
    now = _local_now()
    first = flashcard_service.review_card(base, card["id"], "good", now=now)
    assert first["interval"] >= 1
    assert first["due"] == now + int(round(first["interval"])) * 86400
    assert first["fsrs_stability"] > 0
    assert 1.0 <= first["fsrs_difficulty"] <= 10.0
    assert first["fsrs_reps"] == 1
    assert first["fsrs_lapses"] == 0
    assert first["last_reviewed_at"] == now
    assert first["reviews"] == 1
    assert first["ease"] == 2.5  # FSRS never rewrites ease
    assert flashcard_service.due_cards(base, now=now + 60) == []
    assert len(flashcard_service.due_cards(base, now=first["due"] + 60)) == 1

    later = first["due"] + 60
    second = flashcard_service.review_card(base, card["id"], "good", now=later)
    assert second["interval"] > first["interval"]
    assert second["fsrs_stability"] > first["fsrs_stability"]
    assert second["fsrs_reps"] == 2
    assert second["reviews"] == 2
    assert second["due"] > first["due"]

    lapsed_at = second["due"] + 60
    third = flashcard_service.review_card(base, card["id"], "again", now=lapsed_at)
    assert third["interval"] == 0
    assert third["due"] == lapsed_at + 10 * 60
    assert third["lapses"] == 1
    assert third["fsrs_lapses"] == 1
    assert third["fsrs_reps"] == 3
    assert third["reviews"] == 3
    assert third["fsrs_stability"] < second["fsrs_stability"]
    assert third["fsrs_difficulty"] > second["fsrs_difficulty"]
    assert len(flashcard_service.due_cards(base, now=lapsed_at + 11 * 60)) == 1

    events = ra.load_review_history(base)
    assert [event["scheduler"] for event in events] == ["fsrs", "fsrs", "fsrs"]
    assert [event["grade"] for event in events] == ["good", "good", "again"]
    assert events[-1]["interval_before"] == pytest.approx(second["interval"])
    assert events[-1]["interval_after"] == 0.0


def test_fsrs_migration_from_sm2_preserves_existing_fields(base):
    now = _local_now()
    legacy = {
        "id": "legacy",
        "front": "Old question",
        "back": "Old answer",
        "source_note_id": "note-1",
        "ease": 2.3,
        "interval": 10,
        "due": now - 86400,
        "created_at": 111,
        "reviews": 5,
        "lapses": 1,
        "custom_field": {"nested": True},
        "history": ["kept"],
    }
    flashcard_service.save_cards(base, [legacy])
    ra.set_scheduler_mode(base, "fsrs")
    reviewed = flashcard_service.review_card(base, "legacy", "good", now=now)
    assert reviewed["ease"] == 2.3  # untouched
    assert reviewed["front"] == "Old question"
    assert reviewed["back"] == "Old answer"
    assert reviewed["source_note_id"] == "note-1"
    assert reviewed["created_at"] == 111
    assert reviewed["custom_field"] == {"nested": True}
    assert reviewed["history"] == ["kept"]
    assert reviewed["fsrs_reps"] == 6
    assert reviewed["fsrs_lapses"] == 1
    assert reviewed["reviews"] == 6
    assert 1 <= reviewed["interval"] <= 3650
    assert reviewed["due"] == now + int(round(reviewed["interval"])) * 86400
    assert 1.0 <= reviewed["fsrs_difficulty"] <= 10.0
    assert reviewed["fsrs_stability"] > 0
    raw = read_json(flashcard_service.cards_path(base), {})
    stored = raw["cards"][0]
    assert stored["custom_field"] == {"nested": True}
    assert stored["ease"] == 2.3
    assert stored["history"] == ["kept"]


def test_fsrs_invalid_grade_is_ignored_like_sm2(base):
    ra.set_scheduler_mode(base, "fsrs")
    _seed_card(base, ease=2.4, interval=4, due=100)
    before = open(flashcard_service.cards_path(base), "rb").read()
    assert flashcard_service.review_card(base, "c1", "amazing", now=_local_now()) is None
    assert open(flashcard_service.cards_path(base), "rb").read() == before
    assert ra.load_review_history(base) == []
    with pytest.raises(ValueError):
        ra.apply_fsrs_review({"id": "x"}, "amazing", _local_now())


def test_fsrs_easy_and_hard_are_deterministic(base):
    ra.set_scheduler_mode(base, "fsrs")
    now = _local_now()
    flashcard_service.save_cards(base, [
        {"id": "hard", "front": "H", "back": "A"},
        {"id": "easy", "front": "E", "back": "A"},
    ])
    hard = flashcard_service.review_card(base, "hard", "hard", now=now)
    easy = flashcard_service.review_card(base, "easy", "easy", now=now)
    assert hard["interval"] >= 1
    assert easy["interval"] > hard["interval"]
    assert easy["fsrs_stability"] > hard["fsrs_stability"]


# --------------------------------------------------------------- review history


def test_review_history_file_is_created_atomically_with_expected_format(base):
    _seed_card(base)
    now = _local_now()
    ra.append_review_event(base, {
        "card_id": "c1",
        "grade": "easy",
        "reviewed_at": now,
        "scheduler": "fsrs",
        "interval_before": 2.5,
        "interval_after": 5,
    })
    ra.append_review_event(base, {
        "card_id": "c1", "grade": "again", "reviewed_at": now + 1, "scheduler": "sm2",
        "interval_before": 5, "interval_after": 0,
    })
    path = ra.review_history_path(base)
    assert os.path.isfile(path)
    payload = json.loads(open(path, encoding="utf-8").read())
    assert payload["version"] == 1
    events = payload["events"]
    assert len(events) == 2
    assert set(events[0]) == {
        "card_id", "grade", "reviewed_at", "scheduler", "interval_before", "interval_after"
    }
    assert events[0]["scheduler"] == "fsrs"
    assert events[1]["grade"] == "again"
    assert ra.load_review_history(base) == events
    leftovers = [
        name for name in os.listdir(base)
        if "review_history.json" in name and name.endswith(".tmp")
    ]
    assert leftovers == []
    assert ra.append_review_event(base, "not a dict") is None


def test_history_tolerates_absent_and_corrupt_log(base):
    assert not os.path.exists(ra.review_history_path(base))
    assert ra.load_review_history(base) == []
    now = _local_now()
    assert ra.memory_rate(base, now=now)["reviewed"] == 0
    assert [cell["count"] for cell in ra.heatmap(base, days=7, now=now)] == [0] * 7

    with open(ra.review_history_path(base), "w", encoding="utf-8") as handle:
        handle.write("{ this is not json")
    assert ra.load_review_history(base) == []
    assert [cell["level"] for cell in ra.heatmap(base, days=7, now=now)] == [0] * 7
    assert ra.memory_rate(base, now=now)["rate"] == 0.0
    # Appending still works because storage_utils preserves a quarantine copy.
    record = ra.append_review_event(base, {
        "card_id": "c1", "grade": "good", "reviewed_at": now, "scheduler": "fsrs",
        "interval_before": 0, "interval_after": 3,
    })
    assert record is not None
    assert ra.load_review_history(base) == [record]
    corrupt_copies = [name for name in os.listdir(base) if "review_history.json.corrupt-" in name]
    assert corrupt_copies, "the damaged log must be quarantined, not silently destroyed"


# ---------------------------------------------------------------------- forecast


def test_forecast_buckets_overdue_today_and_future_days(base):
    now = _local_now()
    today = date.fromtimestamp(now)
    cards = [
        {"id": "overdue", "front": "a", "back": "b", "due": _day_ts(now, -3)},
        {"id": "today", "front": "a", "back": "b", "due": _day_ts(now, 0)},
        {"id": "tomorrow", "front": "a", "back": "b", "due": _day_ts(now, 1)},
        {"id": "in2", "front": "a", "back": "b", "due": _day_ts(now, 2)},
        {"id": "far", "front": "a", "back": "b", "due": _day_ts(now, 40)},
    ]
    flashcard_service.save_cards(base, cards)
    forecast = ra.forecast(base, days=30, now=now)
    assert len(forecast) == 30
    assert [row["day"] for row in forecast] == list(range(30))
    assert forecast[0] == {"day": 0, "date": today.isoformat(), "count": 2}
    assert forecast[1] == {
        "day": 1, "date": (today + timedelta(days=1)).isoformat(), "count": 1
    }
    assert forecast[2]["count"] == 1
    assert forecast[3]["count"] == 0
    assert sum(row["count"] for row in forecast) == 4  # +40 days is outside the window
    assert ra.forecast(base, days=0, now=now) == []
    assert len(ra.forecast(base, days=3, now=now)) == 3
    assert ra.forecast(base, days="bad", now=now) == ra.forecast(base, days=30, now=now)


# ----------------------------------------------------------------------- heatmap


def test_heatmap_counts_levels_and_window(base):
    now = _local_now()
    today = date.fromtimestamp(now)
    for offset, grade in ((0, "good"), (0, "good"), (1, "again"), (2, "easy"), (10, "good")):
        ra.append_review_event(base, {
            "card_id": "c1",
            "grade": grade,
            "reviewed_at": now - offset * 86400,
            "scheduler": "sm2",
            "interval_before": 0,
            "interval_after": 1,
        })
    cells = ra.heatmap(base, days=7, now=now)
    assert len(cells) == 7
    assert cells[0]["date"] == (today - timedelta(days=6)).isoformat()
    assert cells[-1]["date"] == today.isoformat()
    by_date = {cell["date"]: cell for cell in cells}
    assert by_date[today.isoformat()] == {"date": today.isoformat(), "count": 2, "level": 4}
    yesterday = (today - timedelta(days=1)).isoformat()
    two_days = (today - timedelta(days=2)).isoformat()
    assert by_date[yesterday]["count"] == 1
    assert by_date[yesterday]["level"] == 2
    assert by_date[two_days]["count"] == 1
    assert by_date[two_days]["level"] == 2
    assert sum(cell["count"] for cell in cells) == 4  # the 10-day-old event is outside 7 days
    assert all(0 <= cell["level"] <= 4 for cell in cells)
    assert ra.heatmap(base, days=0, now=now) == []
    assert len(ra.heatmap(base, days=119, now=now)) == 119


# ------------------------------------------------------------------- memory_rate


def test_memory_rate_overall_and_last_30_days(base):
    now = _local_now()
    for offset, grade in ((1, "good"), (2, "easy"), (3, "hard"), (4, "again"), (40, "again")):
        ra.append_review_event(base, {
            "card_id": "c1",
            "grade": grade,
            "reviewed_at": now - offset * 86400,
            "scheduler": "sm2",
            "interval_before": 0,
            "interval_after": 1,
        })
    # Unknown grades are ignored rather than counted as failures.
    ra.append_review_event(base, {
        "card_id": "c1", "grade": "invalid", "reviewed_at": now, "scheduler": "sm2",
        "interval_before": 0, "interval_after": 1,
    })
    memory = ra.memory_rate(base, now=now)
    assert memory["reviewed"] == 5
    assert memory["passed"] == 3
    assert memory["failed"] == 2
    assert memory["rate"] == pytest.approx(0.6)
    recent = memory["last_30_days"]
    assert recent["reviewed"] == 4
    assert recent["passed"] == 3
    assert recent["failed"] == 1
    assert recent["rate"] == pytest.approx(0.75)


def test_memory_rate_empty_profile(base):
    memory = ra.memory_rate(base, now=_local_now())
    assert memory["rate"] == 0.0
    assert memory["reviewed"] == 0
    assert memory["passed"] == 0
    assert memory["failed"] == 0
    assert memory["last_30_days"]["rate"] == 0.0


# ------------------------------------------------------------------ leech_cards


def test_leech_cards_threshold_and_stats(base):
    now = _local_now()
    cards = [
        {"id": "a", "front": "Two lapses", "back": "b", "lapses": 2, "due": now - 10},
        {"id": "b", "front": "Five lapses", "back": "b", "lapses": 5, "due": now + 10},
        {"id": "c", "front": "FSRS leech", "back": "b", "lapses": 1, "fsrs_lapses": 4, "due": now - 50},
    ]
    flashcard_service.save_cards(base, cards)
    leeches = ra.leech_cards(base, threshold=3, now=now)
    assert [card["id"] for card in leeches] == ["b", "c"]
    assert all(card["leech"] is True for card in leeches)
    assert leeches[0]["leech_lapses"] == 5
    assert leeches[1]["leech_lapses"] == 4
    assert leeches[0]["overdue"] is False
    assert leeches[1]["overdue"] is True
    assert leeches[0]["front"] == "Five lapses"
    # Thresholds below 1 are clamped to 1.
    assert {card["id"] for card in ra.leech_cards(base, threshold=0, now=now)} == {"a", "b", "c"}
    assert ra.leech_cards(base, threshold=99, now=now) == []
    # Stored cards are unchanged by the query.
    assert "leech" not in flashcard_service.load_cards(base)[0]


# ----------------------------------------------------------------- insights_summary


def test_insights_summary_combines_every_section(base):
    now = _local_now()
    ra.set_scheduler_mode(base, "fsrs")
    _seed_card(base, due=now - 10, lapses=4, front="Leech front")
    summary = ra.insights_summary(base, now=now)
    assert summary["scheduler"] == "fsrs"
    assert summary["total_cards"] == 1
    assert summary["due_now"] == 1
    assert summary["matured"] == 0
    assert len(summary["forecast"]) == 30
    assert len(summary["heatmap"]) == 119
    assert summary["memory_rate"]["reviewed"] == 0
    assert len(summary["leeches"]) == 1
    assert summary["leeches"][0]["front"] == "Leech front"


# ---------------------------------------------------------------- profile isolation


def test_two_profiles_are_independent(base, tmp_path):
    other = _make_profile(str(tmp_path), "other")
    ra.set_scheduler_mode(base, "fsrs")
    assert ra.scheduler_mode(base) == "fsrs"
    assert ra.scheduler_mode(other) == "sm2"

    now = _local_now()
    card = flashcard_service.add_card(base, "Only in A", "Answer")
    flashcard_service.review_card(base, card["id"], "again", now=now)
    assert len(ra.load_review_history(base)) == 1
    assert ra.load_review_history(other) == []
    assert ra.memory_rate(base, now=now)["reviewed"] == 1
    assert ra.memory_rate(other, now=now)["reviewed"] == 0
    assert sum(row["count"] for row in ra.heatmap(base, days=7, now=now)) == 1
    assert sum(row["count"] for row in ra.heatmap(other, days=7, now=now)) == 0
    assert flashcard_service.load_cards(other) == []
    # B's own scheduler and cards stay independent.
    card_b = flashcard_service.add_card(other, "Only in B", "Answer")
    reviewed_b = flashcard_service.review_card(other, card_b["id"], "good", now=now)
    assert reviewed_b["interval"] == 1.0  # SM-2, B never opted into FSRS
    assert "fsrs_stability" not in reviewed_b
    assert len(flashcard_service.load_cards(base)) == 1


# ------------------------------------------------------------------------- dialog


class TestReviewInsightsDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = _make_profile(self._tmp.name, "profile")

    def tearDown(self):
        self._tmp.cleanup()

    def test_empty_profile_dialog_smoke_and_paint(self):
        dlg = ReviewInsightsDialog(self.base)
        try:
            self.assertTrue(dlg.isModal())
            self.assertFalse(dlg.chk_fsrs.isChecked())
            self.assertIn("No flashcards yet", dlg.lbl_due_summary.text())
            self.assertIn("no reviews yet", dlg.lbl_memory_rate.text().lower())
            self.assertIn("nothing scheduled", dlg.lbl_forecast.text().lower())
            self.assertIn("No leech cards", dlg.lbl_leeches.text())
            self.assertEqual(len(dlg.heatmap_widget.cells), 119)
            self.assertEqual(len(dlg.forecast_widget.rows), 30)
            self.assertTrue(dlg.btn_refresh.isEnabled())
            # Trigger paintEvent paths offscreen — no crash and no assumptions.
            dlg.show()
            self._app.processEvents()
            dlg.forecast_widget.grab()
            dlg.heatmap_widget.grab()
            dlg.btn_refresh.click()
            self._app.processEvents()
        finally:
            dlg.close()

    def test_toggling_fsrs_updates_pref_callback_and_keeps_cards(self):
        flashcard_service.add_card(self.base, "Untouched", "Card")
        cards_file = flashcard_service.cards_path(self.base)
        before = open(cards_file, "rb").read()
        changed = []
        dlg = ReviewInsightsDialog(self.base, on_changed=lambda: changed.append(True))
        try:
            self.assertFalse(dlg.chk_fsrs.isChecked())
            self.assertEqual(ra.scheduler_mode(self.base), "sm2")
            dlg.chk_fsrs.setChecked(True)
            self.assertEqual(ra.scheduler_mode(self.base), "fsrs")
            self.assertEqual(len(changed), 1)
            self.assertIn("FSRS", dlg.lbl_due_summary.text())
            dlg.chk_fsrs.setChecked(False)
            self.assertEqual(ra.scheduler_mode(self.base), "sm2")
            self.assertEqual(len(changed), 2)
            self.assertIn("SM-2", dlg.lbl_due_summary.text())
            self.assertEqual(open(cards_file, "rb").read(), before)
        finally:
            dlg.close()

    def test_refresh_populates_rate_forecast_and_leeches(self):
        card = flashcard_service.add_card(self.base, "Leech question", "Answer")
        for _ in range(3):
            flashcard_service.review_card(self.base, card["id"], "again")
        flashcard_service.add_card(self.base, "Fresh question", "Answer")
        dlg = ReviewInsightsDialog(self.base)
        try:
            self.assertNotIn("no reviews yet", dlg.lbl_memory_rate.text().lower())
            self.assertIn("%", dlg.lbl_memory_rate.text())
            self.assertIn("Leech question", dlg.lbl_leeches.text())
            self.assertIn("lapses", dlg.lbl_leeches.text())
            self.assertIn("due today", dlg.lbl_forecast.text().lower())
            good = flashcard_service.add_card(self.base, "Another", "Answer")
            flashcard_service.review_card(self.base, good["id"], "good")
            dlg.btn_refresh.click()
            self.assertIn("3 cards", dlg.lbl_due_summary.text())
            self.assertTrue(dlg.heatmap_widget.cells)
            self.assertTrue(any(cell["count"] > 0 for cell in dlg.heatmap_widget.cells))
            dlg.heatmap_widget.grab()
            dlg.forecast_widget.grab()
        finally:
            dlg.close()

    def test_dialog_reflects_existing_fsrs_pref(self):
        ra.set_scheduler_mode(self.base, "fsrs")
        dlg = ReviewInsightsDialog(self.base)
        try:
            self.assertTrue(dlg.chk_fsrs.isChecked())
            self.assertIn("FSRS", dlg.lbl_due_summary.text())
        finally:
            dlg.close()


if __name__ == "__main__":
    unittest.main()
