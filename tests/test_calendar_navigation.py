"""Month calendar navigation, selection sync, resize and page integration."""
from __future__ import annotations

import os
from datetime import datetime

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import litebrowser  # noqa: E402,F401 - activates the Qt compatibility shim
from PyQt5.QtCore import QDate, QPointF, Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from litebrowser.core import prefs  # noqa: E402
from litebrowser.services import life_service  # noqa: E402
from litebrowser.ui import personal_window  # noqa: E402
from litebrowser.ui.personal_widgets import MeiMonthCalendar  # noqa: E402

_app = QApplication.instance() or QApplication(["calendar-navigation-tests"])


def _base(tmp_path, reduced="reduce"):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.save_pref(base, "reduced_motion", reduced)
    return base


def _calendar(base, size=(360, 316)):
    cal = MeiMonthCalendar(base_dir=base)
    cal.resize(*size)
    cal.show()
    _app.processEvents()
    return cal


def _click_nav(cal, which):
    prev_rect, next_rect = cal._nav_rects(cal._content_rect())
    rect = next_rect if which == "next" else prev_rect
    QTest.mouseClick(cal, Qt.LeftButton, Qt.KeyboardModifier.NoModifier, rect.center())
    _app.processEvents()


def _assert_same_month(cal):
    selected = cal.selectedDate()
    shown = cal.monthShown()
    assert (selected.year(), selected.month()) == (shown.year(), shown.month())


def _assert_center_matches(cal):
    target = cal._day_center(cal.selectedDate())
    assert abs(cal._sel_center.x() - target.x()) <= 1.01
    assert abs(cal._sel_center.y() - target.y()) <= 1.01


def test_mouse_arrows_sync_selected_date_day_clamping_and_year_transitions(tmp_path):
    base = _base(tmp_path)
    cal = _calendar(base)
    try:
        cal.setSelectedDate(QDate(2024, 1, 31))
        _app.processEvents()
        events = []
        cal.selectionChanged.connect(lambda: events.append(cal.selectedDate()))
        _assert_center_matches(cal)

        _click_nav(cal, "next")
        assert cal.monthShown() == QDate(2024, 2, 1)
        assert cal.selectedDate() == QDate(2024, 2, 29)  # leap February clamps 31
        assert events == [QDate(2024, 2, 29)]
        _assert_same_month(cal)
        _assert_center_matches(cal)

        _click_nav(cal, "prev")
        assert cal.monthShown() == QDate(2024, 1, 1)
        assert cal.selectedDate() == QDate(2024, 1, 29)
        assert len(events) == 2
        _assert_same_month(cal)

        # Year rollover in both directions keeps day 31 where the target has it.
        cal.setSelectedDate(QDate(2025, 12, 31))
        _app.processEvents()
        events.clear()
        _click_nav(cal, "next")
        assert cal.monthShown() == QDate(2026, 1, 1)
        assert cal.selectedDate() == QDate(2026, 1, 31)
        assert events == [QDate(2026, 1, 31)]
        _click_nav(cal, "prev")
        assert cal.monthShown() == QDate(2025, 12, 1)
        assert cal.selectedDate() == QDate(2025, 12, 31)
        assert len(events) == 2
        _assert_same_month(cal)
    finally:
        cal.close()
        cal.deleteLater()
        _app.processEvents()


def test_keyboard_page_keys_arrows_and_return_emit_and_stay_in_sync(tmp_path):
    base = _base(tmp_path)
    cal = _calendar(base)
    try:
        cal.setSelectedDate(QDate(2026, 1, 31))
        _app.processEvents()
        events = []
        cal.selectionChanged.connect(lambda: events.append(cal.selectedDate()))

        QTest.keyClick(cal, Qt.Key_PageDown)
        _app.processEvents()
        assert cal.monthShown() == QDate(2026, 2, 1)
        assert cal.selectedDate() == QDate(2026, 2, 28)
        assert events == [QDate(2026, 2, 28)]
        _assert_same_month(cal)

        cal.setSelectedDate(QDate(2026, 3, 31))
        _app.processEvents()
        events.clear()
        QTest.keyClick(cal, Qt.Key_PageUp)
        _app.processEvents()
        assert cal.monthShown() == QDate(2026, 2, 1)
        assert cal.selectedDate() == QDate(2026, 2, 28)
        assert events == [QDate(2026, 2, 28)]

        # Arrow navigation crosses month boundaries and updates the shown month.
        cal.setSelectedDate(QDate(2026, 1, 31))
        _app.processEvents()
        events.clear()
        QTest.keyClick(cal, Qt.Key_Right)
        _app.processEvents()
        assert cal.selectedDate() == QDate(2026, 2, 1)
        assert cal.monthShown() == QDate(2026, 2, 1)
        assert events == [QDate(2026, 2, 1)]
        QTest.keyClick(cal, Qt.Key_Left)
        _app.processEvents()
        assert cal.selectedDate() == QDate(2026, 1, 31)
        assert cal.monthShown() == QDate(2026, 1, 1)
        assert events[-1] == QDate(2026, 1, 31)

        cal.setSelectedDate(QDate(2026, 3, 1))
        _app.processEvents()
        events.clear()
        QTest.keyClick(cal, Qt.Key_Left)
        _app.processEvents()
        assert cal.selectedDate() == QDate(2026, 2, 28)
        assert cal.monthShown() == QDate(2026, 2, 1)
        QTest.keyClick(cal, Qt.Key_Down)
        _app.processEvents()
        assert cal.selectedDate() == QDate(2026, 3, 7)
        assert cal.monthShown() == QDate(2026, 3, 1)
        _assert_same_month(cal)

        # Return/Space are explicit refresh requests for the current date (not
        # a date change, but they still notify listeners exactly once).
        current = cal.selectedDate()
        events.clear()
        QTest.keyClick(cal, Qt.Key_Return)
        _app.processEvents()
        assert events == [current]
        assert cal.selectedDate() == current
    finally:
        cal.close()
        cal.deleteLater()
        _app.processEvents()


def test_set_current_page_clamps_day_is_idempotent_and_ignores_invalid(tmp_path):
    base = _base(tmp_path)
    cal = _calendar(base)
    try:
        cal.setSelectedDate(QDate(2024, 1, 31))
        _app.processEvents()
        events = []
        cal.selectionChanged.connect(lambda: events.append(cal.selectedDate()))

        cal.setCurrentPage(2024, 2)
        _app.processEvents()
        assert cal.monthShown() == QDate(2024, 2, 1)
        assert cal.selectedDate() == QDate(2024, 2, 29)
        assert events == [QDate(2024, 2, 29)]
        _assert_center_matches(cal)

        cal.setCurrentPage(2024, 2)
        _app.processEvents()
        assert events == [QDate(2024, 2, 29)]
        cal.setCurrentPage(2024, 13)
        cal.setSelectedDate(QDate())
        _app.processEvents()
        assert cal.monthShown() == QDate(2024, 2, 1)
        assert cal.selectedDate() == QDate(2024, 2, 29)

        cal.showSelectedDate()
        _assert_center_matches(cal)
    finally:
        cal.close()
        cal.deleteLater()
        _app.processEvents()


def test_resize_recalculates_sel_center_and_cancels_a_stale_selection_animation(tmp_path):
    allow = _base(tmp_path, "allow")
    cal = _calendar(allow)
    try:
        cal.setSelectedDate(QDate(2026, 5, 15))
        _app.processEvents()
        assert cal._sel_anim is not None
        old_center = QPointF(cal._sel_center)
        old_target = cal._day_center(cal.selectedDate())
        cal.resize(560, 324)
        _app.processEvents()
        assert cal._sel_anim is None
        new_target = cal._day_center(cal.selectedDate())
        assert new_target != old_target
        assert cal._sel_center == new_target
        assert cal._sel_center != old_center
        assert cal._sel_center.x() == pytest.approx(new_target.x())
        assert cal._sel_center.y() == pytest.approx(new_target.y())
    finally:
        cal.close()
        cal.deleteLater()
        _app.processEvents()

    reduce = _base(tmp_path, "reduce")
    cal2 = _calendar(reduce, size=(500, 320))
    try:
        cal2.setSelectedDate(QDate(2026, 7, 4))
        cal2.setSelectedDate(QDate(2026, 8, 9))
        _app.processEvents()
        assert cal2._sel_anim is None
        assert cal2._month_anim is None
        assert cal2._month_slide == 0.0
        _assert_center_matches(cal2)
    finally:
        cal2.close()
        cal2.deleteLater()
        _app.processEvents()


def test_calendar_page_header_selection_and_agenda_stay_on_the_same_date(tmp_path):
    base = _base(tmp_path)
    event_ts = int(datetime(2026, 6, 10, 10, 0).timestamp())
    life_service.add_event(base, "Study group", event_ts)
    window = personal_window.PersonalWindow(base, embedded=True)
    window.resize(1220, 820)
    window.show()
    window._switch_page("calendar")
    _app.processEvents()
    try:
        cal = window.calendar_widget
        cal.setSelectedDate(QDate(2026, 6, 10))
        _app.processEvents()
        assert "June" in window.lbl_calendar_day.text()
        assert "10" in window.lbl_calendar_day.text()
        assert window.day_events_list.count() == 1
        assert "Study group" in window.day_events_list.item(0).text()

        _click_nav(cal, "next")
        assert cal.selectedDate() == QDate(2026, 7, 10)
        assert cal.monthShown() == QDate(2026, 7, 1)
        assert "July" in window.lbl_calendar_day.text()
        assert "10" in window.lbl_calendar_day.text()
        assert window.day_events_list.count() == 0
        assert not window._empty_day_label.isHidden()

        QTest.keyClick(cal, Qt.Key_PageUp)
        _app.processEvents()
        assert cal.selectedDate() == QDate(2026, 6, 10)
        assert cal.monthShown() == QDate(2026, 6, 1)
        assert "June" in window.lbl_calendar_day.text()
        assert window.day_events_list.count() == 1
        assert "Study group" in window.day_events_list.item(0).text()
        _assert_same_month(cal)

        QTest.keyClick(cal, Qt.Key_PageDown)
        _app.processEvents()
        assert cal.selectedDate() == QDate(2026, 7, 10)
        assert "July" in window.lbl_calendar_day.text()
        assert window.day_events_list.count() == 0
        _assert_same_month(cal)
    finally:
        window.close()
        window.deleteLater()
        _app.processEvents()
