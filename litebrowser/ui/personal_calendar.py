"""Calendar page for the personal window (R4 extraction).

Moved verbatim; ``PersonalWindow`` mixes this in, so the public API is unchanged.
"""
import time

from litebrowser.ui.dialogs.common import more_menu, primary_button
from litebrowser.qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
QDate = QtCore.QDate
QColor = QtGui.QColor
QFont = QtGui.QFont
QIcon = QtGui.QIcon
QTextCharFormat = QtGui.QTextCharFormat
QCalendarWidget = QtWidgets.QCalendarWidget
QDialog = QtWidgets.QDialog
QFrame = QtWidgets.QFrame
QHBoxLayout = QtWidgets.QHBoxLayout
QInputDialog = QtWidgets.QInputDialog
QLabel = QtWidgets.QLabel
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QMessageBox = QtWidgets.QMessageBox
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.services import (life_service)
from litebrowser.core import app_version
from litebrowser.ui import components
from litebrowser.ui.personal_support import _friendly_when
from litebrowser.ui.personal_widgets import MeiMonthCalendar


def _plural(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count == 1 else plural}"


class CalendarPageMixin:
    """The calendar page: events by day, add/remove, today."""

    def _build_calendar_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(24, 18, 24, 22)
        l.setSpacing(14)

        header_actions = QWidget()
        actions_row = QHBoxLayout(header_actions)
        actions_row.setContentsMargins(0, 0, 0, 0)
        actions_row.setSpacing(2)
        self.btn_today = QtWidgets.QPushButton("Today")
        self.btn_today.setObjectName("QuietButton")
        self.btn_today.setToolTip("Jump back to today")
        self.btn_add_event = primary_button("Add event")
        self.btn_add_event.setToolTip("Add an event on the selected day")
        actions_row.addWidget(self.btn_today)
        actions_row.addWidget(self.btn_add_event)
        l.addWidget(
            components.page_header(
                "Calendar",
                "Your days and what is coming.",
                kicker="Schedule",
                trailing=header_actions,
            )
        )

        # The .ics exchange and delete live in one quiet overflow menu so the
        # header keeps a single filled verb.
        self._calendar_more = more_menu(
            (
                ("Import .ics…", self._import_ics),
                ("Export .ics…", self._export_ics),
                ("Delete the selected event", self._remove_event),
            ),
            label="⋯",
            tooltip="Import or export .ics, delete an event",
        )
        self._calendar_more.setObjectName("QuietButton")
        self._calendar_more.setProperty("compactIcon", True)

        body = QHBoxLayout()
        body.setSpacing(28)

        left_col = QVBoxLayout()
        left_col.setContentsMargins(0, 0, 0, 0)
        left_col.setSpacing(10)
        self.calendar_widget = MeiMonthCalendar(base_dir=self.base_dir)
        self.calendar_widget.setSelectedDate(QDate.currentDate())
        left_col.addWidget(self.calendar_widget)
        hint_row = QHBoxLayout()
        hint_row.setContentsMargins(2, 0, 0, 0)
        hint_row.setSpacing(6)
        self.lbl_calendar_hint = QLabel("")
        self.lbl_calendar_hint.setWordWrap(True)
        self.lbl_calendar_hint.setObjectName("MutedLabel")
        hint_row.addWidget(self.lbl_calendar_hint, 1)
        hint_row.addWidget(self._calendar_more, 0, Qt.AlignVCenter)
        left_col.addLayout(hint_row)
        left_col.addStretch(1)
        body.addLayout(left_col, 1)

        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(4)
        self.lbl_calendar_day = QLabel("")
        self.lbl_calendar_day.setObjectName("DisplayTitle")
        day_font = components._font(20, components.WEIGHT_DEMI, components.DISPLAY_FAMILY)
        self.lbl_calendar_day.setFont(day_font)
        right_col.addWidget(self.lbl_calendar_day)
        right_col.addSpacing(4)

        right_col.addWidget(components.eyebrow("This day"))
        self.day_events_list = QListWidget()
        self.day_events_list.setObjectName("AgendaList")
        self.day_events_list.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.day_events_list.setMaximumHeight(168)
        right_col.addWidget(self.day_events_list)
        self._empty_day_label = QLabel("A clear day. Nothing is scheduled yet.")
        self._empty_day_label.setObjectName("MutedLabel")
        self._empty_day_label.setWordWrap(True)
        right_col.addWidget(self._empty_day_label)
        right_col.addSpacing(12)

        right_col.addWidget(components.eyebrow("Coming up"))
        self.calendar_list = QListWidget()
        self.calendar_list.setObjectName("AgendaList")
        self.calendar_list.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        right_col.addWidget(self.calendar_list, 1)
        body.addLayout(right_col, 1)
        l.addLayout(body, 1)
        self.btn_add_event.clicked.connect(self._add_event)
        self.btn_today.clicked.connect(self._jump_calendar_today)
        self.calendar_widget.selectionChanged.connect(self._refresh_calendar)
        return w

    def _refresh_calendar(self):
        events = life_service.load_events(self.base_dir)
        selected_date = self.calendar_widget.selectedDate() if hasattr(self, "calendar_widget") else QDate.currentDate()
        selected_key = selected_date.toString("yyyy-MM-dd")
        events_by_day = {}
        for item in events:
            ts = int(item.get("starts_at", 0) or 0)
            date_key = time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else ""
            if not date_key:
                continue
            events_by_day.setdefault(date_key, []).append(item)

        if hasattr(self.calendar_widget, "set_marked_dates"):
            self.calendar_widget.set_marked_dates(set(events_by_day.keys()))
        self._calendar_marked_dates = set(events_by_day.keys())

        day_items = events_by_day.get(selected_key, [])
        self.lbl_calendar_day.setText(selected_date.toString("dddd, MMMM d"))
        if day_items:
            self.lbl_calendar_hint.setText(f"{_plural(len(day_items), 'event', 'events')} on this day")
        else:
            self.lbl_calendar_hint.setText("Nothing scheduled. Use Add event to place one on this day.")
        self._empty_day_label.setVisible(not day_items)

        self.day_events_list.clear()
        for item in day_items:
            label = time.strftime("%H:%M", time.localtime(int(item.get("starts_at", 0) or 0)))
            row = QListWidgetItem(f"{label}   {item.get('title', '')}")
            row.setData(Qt.UserRole, item.get("id", ""))
            self.day_events_list.addItem(row)
        self.calendar_list.clear()
        upcoming = [
            event
            for event in events
            if int(event.get("starts_at", 0) or 0) >= int(time.time())
        ][:20]
        for item in upcoming:
            row = QListWidgetItem(
                f"{item.get('title', '')} · {_friendly_when(int(item.get('starts_at', 0) or 0))}"
            )
            row.setData(Qt.UserRole, item.get("id", ""))
            self.calendar_list.addItem(row)
        if not upcoming:
            self.calendar_list.addItem(components.hint_list_item("No upcoming events"))
        self.day_events_list.setMaximumHeight(168 if day_items else 40)

    def _add_event(self):
        title, ok = QInputDialog.getText(self, "Add event", "Event title:")
        if not ok or not (title or "").strip():
            return
        selected_date = self.calendar_widget.selectedDate() if hasattr(self, "calendar_widget") else QDate.currentDate()
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Event date & time - {app_version.APP_NAME}")
        dialog.setStyleSheet(self._dialog_stylesheet())
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Start date and time"))
        start = QtWidgets.QDateTimeEdit(QtCore.QDateTime(selected_date, QtCore.QTime(9, 0)))
        start.setCalendarPopup(True)
        start.setDisplayFormat("ddd, d MMM yyyy · HH:mm")
        start.setAccessibleName("Event start")
        layout.addWidget(start)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec_() != QDialog.Accepted:
            return
        starts_at = start.dateTime().toSecsSinceEpoch()
        life_service.add_event(self.base_dir, title.strip(), starts_at)
        self._refresh_calendar()
        self._refresh_overview()

    def _remove_event(self):
        item = self.day_events_list.currentItem() if hasattr(self, "day_events_list") else None
        if not item or not item.data(Qt.UserRole):
            item = self.calendar_list.currentItem()
        if not item or not item.data(Qt.UserRole):
            return
        if QMessageBox.question(self, "Calendar", "Delete this event?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        life_service.remove_event(self.base_dir, item.data(Qt.UserRole))
        self._refresh_calendar()
        self._refresh_overview()

    def _jump_calendar_today(self):
        self.calendar_widget.setSelectedDate(QDate.currentDate())
        self._refresh_calendar()

    def select_event(self, event_id: str):
        for event in life_service.load_events(self.base_dir):
            if event.get("id") != event_id:
                continue
            ts = int(event.get("starts_at", 0) or 0)
            if ts:
                dt = time.localtime(ts)
                self.calendar_widget.setSelectedDate(QDate(dt.tm_year, dt.tm_mon, dt.tm_mday))
            self._refresh_calendar()
            for widget in (self.day_events_list, self.calendar_list):
                for index in range(widget.count()):
                    item = widget.item(index)
                    if item.data(Qt.UserRole) == event_id:
                        widget.setCurrentItem(item)
                        return
