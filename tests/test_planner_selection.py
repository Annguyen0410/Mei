"""Weekly Plan row interaction: selection stays put and actions use it."""
from __future__ import annotations

import os
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import litebrowser  # noqa: E402,F401 - activates the Qt compatibility shim
from PyQt5.QtCore import QDate, Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from litebrowser.core import prefs  # noqa: E402
from litebrowser.services import personal_plan  # noqa: E402
from litebrowser.ui import personal_planner, personal_window  # noqa: E402

_app = QApplication.instance() or QApplication(["planner-selection-tests"])


def _window(tmp_path):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.save_pref(base, "reduced_motion", "reduce")
    window = personal_window.PersonalWindow(base, embedded=True)
    window.resize(1240, 820)
    window._switch_page("plan")
    window.show()
    _app.processEvents()
    return base, window


def _day_list_for_today(window):
    start = QDate.fromString(window._planner_week_start, "yyyy-MM-dd")
    offset = start.daysTo(QDate.currentDate())
    _label, day_list = window.plan_day_lists[offset]
    return day_list


def _row_with_id(day_list, item_id):
    for index in range(day_list.count()):
        row = day_list.item(index)
        if str(row.data(Qt.UserRole) or "") == item_id:
            return row
    raise AssertionError(f"row {item_id!r} not found in {day_list.count()} rows")


def _click_row(day_list, row):
    day_list.scrollToItem(row)
    _app.processEvents()
    rect = day_list.visualItemRect(row)
    assert not rect.isEmpty(), "row must be laid out before clicking"
    QTest.mouseClick(day_list.viewport(), Qt.LeftButton, Qt.KeyboardModifier.NoModifier, rect.center())
    _app.processEvents()


def test_plain_click_selects_without_rebuilding_and_study_delete_target_it(tmp_path):
    base, window = _window(tmp_path)
    try:
        first = personal_plan.create_item(
            base, "Read chapter 4", scheduled_date=QDate.currentDate().toString("yyyy-MM-dd")
        )
        second = personal_plan.create_item(
            base, "Lab report", scheduled_date=QDate.currentDate().toString("yyyy-MM-dd")
        )
        window._refresh_plan()
        _app.processEvents()
        day_list = _day_list_for_today(window)

        with mock.patch.object(window, "_refresh_plan", wraps=window._refresh_plan) as refresh:
            _click_row(day_list, _row_with_id(day_list, first["id"]))
            assert refresh.call_count == 0
        assert window._planner_selected_id() == first["id"]
        assert day_list.currentItem().data(Qt.UserRole) == first["id"]

        # A necessary refresh (e.g. another view updating) preserves the target.
        window._refresh_plan()
        _app.processEvents()
        day_list = _day_list_for_today(window)
        assert window._planner_selected_id() == first["id"]
        assert day_list.currentItem().data(Qt.UserRole) == first["id"]

        # Move to the second item and run Study: it must target item two only.
        _click_row(day_list, _row_with_id(day_list, second["id"]))
        assert window._planner_selected_id() == second["id"]
        with mock.patch.object(
            personal_planner.study_session,
            "start_for_item",
            return_value={"id": "session-1"},
        ) as start:
            QTest.mouseClick(window.btn_plan_study, Qt.LeftButton)
            _app.processEvents()
        start.assert_called_once_with(base, second["id"])

        # The post-study refresh still restores the same row, then Delete must
        # remove only that item.
        day_list = _day_list_for_today(window)
        assert window._planner_selected_id() == second["id"]
        QTest.mouseClick(window.btn_plan_delete, Qt.LeftButton)
        _app.processEvents()
        remaining = {row["id"] for row in personal_plan.load_plan(base)["items"]}
        assert second["id"] not in remaining
        assert first["id"] in remaining
        assert window._planner_selected_id() == ""
    finally:
        window.close()
        window.deleteLater()


def test_completion_toggle_refreshes_and_keeps_the_selected_item(tmp_path):
    base, window = _window(tmp_path)
    try:
        item = personal_plan.create_item(
            base, "Problem set 3", scheduled_date=QDate.currentDate().toString("yyyy-MM-dd")
        )
        window._refresh_plan()
        _app.processEvents()
        day_list = _day_list_for_today(window)
        row = _row_with_id(day_list, item["id"])
        _click_row(day_list, row)
        assert window._planner_selected_id() == item["id"]

        # Mimic Qt's checkbox toggle followed by itemClicked.
        row.setCheckState(Qt.Checked)
        with mock.patch.object(window, "_refresh_plan", wraps=window._refresh_plan) as refresh:
            window._planner_item_clicked(row)
            _app.processEvents()
            assert refresh.call_count == 1
        stored = next(
            entry
            for entry in personal_plan.load_plan(base)["items"]
            if entry["id"] == item["id"]
        )
        assert stored["completed"] is True
        day_list = _day_list_for_today(window)
        restored = _row_with_id(day_list, item["id"])
        assert restored.checkState() == Qt.Checked
        assert day_list.currentItem().data(Qt.UserRole) == item["id"]
        assert window._planner_selected_id() == item["id"]

        # Study must still see the restored item after completion changed.
        with mock.patch.object(
            personal_planner.study_session,
            "start_for_item",
            return_value={"id": "session-2"},
        ) as start:
            QTest.mouseClick(window.btn_plan_study, Qt.LeftButton)
            _app.processEvents()
        start.assert_called_once_with(base, item["id"])
    finally:
        window.close()
        window.deleteLater()


def test_focus_blocks_are_selectable_but_not_draggable_and_actions_target_them(tmp_path):
    base, window = _window(tmp_path)
    try:
        item = personal_plan.create_item(
            base, "Keep me", scheduled_date=QDate.currentDate().toString("yyyy-MM-dd")
        )
        block = personal_plan.create_time_block(
            base, "Deep work", QDate.currentDate().toString("yyyy-MM-dd"), 600, duration_minutes=45
        )
        window._refresh_plan()
        _app.processEvents()
        day_list = _day_list_for_today(window)
        block_id = f"block:{block['id']}"
        block_row = _row_with_id(day_list, block_id)
        flags = block_row.flags()
        assert bool(flags & Qt.ItemIsSelectable)
        assert bool(flags & Qt.ItemIsEnabled)
        assert not bool(flags & Qt.ItemIsDragEnabled)
        assert not bool(flags & Qt.ItemIsUserCheckable)
        # Regular planner items remain draggable.
        item_row = _row_with_id(day_list, item["id"])
        assert bool(item_row.flags() & Qt.ItemIsDragEnabled)

        _click_row(day_list, block_row)
        assert window._planner_selected_id() == block_id
        with mock.patch.object(
            personal_planner.study_session,
            "start_for_block",
            return_value={"id": "session-block"},
        ) as start:
            QTest.mouseClick(window.btn_plan_study, Qt.LeftButton)
            _app.processEvents()
        start.assert_called_once_with(base, block["id"])

        day_list = _day_list_for_today(window)
        block_row = _row_with_id(day_list, block_id)
        _click_row(day_list, block_row)
        assert window._planner_selected_id() == block_id
        QTest.mouseClick(window.btn_plan_delete, Qt.LeftButton)
        _app.processEvents()
        plan = personal_plan.load_plan(base)
        assert plan["time_blocks"] == []
        assert [entry["id"] for entry in plan["items"]] == [item["id"]]
    finally:
        window.close()
        window.deleteLater()


def test_planner_drop_reschedules_while_block_id_is_not_an_item(tmp_path):
    base, window = _window(tmp_path)
    try:
        item = personal_plan.create_item(
            base, "Move me", scheduled_date=QDate.currentDate().toString("yyyy-MM-dd")
        )
        window._refresh_plan()
        start = QDate.fromString(window._planner_week_start, "yyyy-MM-dd")
        source_offset = start.daysTo(QDate.currentDate())
        target_day = start.addDays((source_offset + 2) % 7).toString("yyyy-MM-dd")
        assert window._planner_drop_item(item["id"], target_day) is True
        stored = next(
            entry
            for entry in personal_plan.load_plan(base)["items"]
            if entry["id"] == item["id"]
        )
        assert stored["scheduled_date"] == target_day
        # A block's synthetic id is never treated as a planner item.
        assert window._planner_drop_item(f"block:{item['id']}", target_day) is False
    finally:
        window.close()
        window.deleteLater()
