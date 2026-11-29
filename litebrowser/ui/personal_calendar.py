"""Calendar page for the personal window (R4 extraction).

Moved verbatim; ``PersonalWindow`` mixes this in, so the public API is unchanged.
"""
import time

from litebrowser.ui.dialogs.common import ghost_button, more_menu, primary_button
from litebrowser.qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
QDate = QtCore.QDate
Qt = QtCore.Qt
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
from litebrowser.ui import components, theme
from litebrowser.ui.personal_support import (_format_ts)


class CalendarPageMixin:
    """The calendar page: events by day, add/remove, today."""

    def _build_calendar_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(12, 10, 12, 12)
        l.setSpacing(6)
        l.addWidget(components.page_header("Calendar", "Events and your day view"))
        row = QHBoxLayout()
        # Adding is the action; deleting one event is a row chore, and the two
        # .ics verbs are a pair of icon buttons instead of two more full boxes.
        self.btn_add_event = primary_button("Add event")
        self.btn_today = ghost_button("Today", "Jump back to today")
        self.btn_ics_import = ghost_button("Import .ics", "Import events from an .ics file")
        self.btn_ics_export = ghost_button("Export .ics", "Export your calendar as .ics")
        row.addWidget(self.btn_add_event)
        row.addWidget(self.btn_today)
        row.addWidget(self.btn_ics_import)
        row.addWidget(self.btn_ics_export)
        row.addWidget(more_menu((("🗑  Delete the selected event", self._remove_event),), tooltip="Calendar chores"))
        row.addStretch(1)
        l.addLayout(row)
        body = QHBoxLayout()
        body.setSpacing(6)
        left_card = QFrame()
        left_card.setObjectName("SectionCard")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(10, 10, 10, 10)
        left_layout.setSpacing(6)
        self.calendar_widget = QCalendarWidget()
        self.calendar_widget.setGridVisible(False)
        self.calendar_widget.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self.calendar_widget.setSelectedDate(QDate.currentDate())
        # Native Qt calendar chevrons can retain white icons on light themes.
        # Text-only navigation follows the same foreground/focus tokens as chrome.
        for name, glyph, label in (("qt_calendar_prevmonth", "‹", "Previous month"), ("qt_calendar_nextmonth", "›", "Next month")):
            button = self.calendar_widget.findChild(QtWidgets.QToolButton, name)
            if button is not None:
                button.setIcon(QIcon())
                button.setText(glyph)
                button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextOnly)
                button.setAccessibleName(label)
                button.setToolTip(label)
                button.setMinimumSize(34, 34)
        left_layout.addWidget(self.calendar_widget)
        self.lbl_calendar_hint = QLabel("")
        self.lbl_calendar_hint.setWordWrap(True)
        self.lbl_calendar_hint.setObjectName("MutedLabel")
        left_layout.addWidget(self.lbl_calendar_hint)
        body.addWidget(left_card, 1)

        right_col = QVBoxLayout()
        right_col.setSpacing(6)
        self.lbl_calendar_day = QLabel("")
        self.lbl_calendar_day.setFont(components._font(15, components.WEIGHT_BOLD))
        right_col.addWidget(self.lbl_calendar_day)

        self.day_events_list = QListWidget()
        self.day_events_list.setObjectName("CafeList")
        # Both cards list a handful of rows; without a ceiling they stretched to
        # half the page and read as two empty sheets rather than two lists.
        self.day_events_list.setMaximumHeight(140)
        right_col.addWidget(self._wrap_list_card("Events on selected day", "Click a date to see its events", self.day_events_list), 1)

        self.calendar_list = QListWidget()
        self.calendar_list.setObjectName("CafeList")
        self.calendar_list.setMaximumHeight(140)
        right_col.addWidget(self._wrap_list_card("Upcoming", "Across all events", self.calendar_list), 1)
        right_col.addStretch(1)
        body.addLayout(right_col, 1)
        l.addLayout(body, 1)
        self.btn_add_event.clicked.connect(self._add_event)
        self.btn_today.clicked.connect(self._jump_calendar_today)
        self.btn_ics_import.clicked.connect(self._import_ics)
        self.btn_ics_export.clicked.connect(self._export_ics)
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

        if hasattr(self, "calendar_widget"):
            for date_key in getattr(self, "_calendar_marked_dates", set()):
                year, month, day = [int(part) for part in date_key.split("-")]
                self.calendar_widget.setDateTextFormat(QDate(year, month, day), QTextCharFormat())
            # Theme-aware event marks: v6.4 hard-coded beige/ink on every theme.
            p = theme.palette()
            accent_fmt = QTextCharFormat()
            accent_fmt.setBackground(QColor(p["ACCENT"]))
            accent_fmt.setForeground(QColor(p["TEXT_ON_ACCENT"]))
            accent_fmt.setFontWeight(QFont.DemiBold)
            for date_key in events_by_day:
                year, month, day = [int(part) for part in date_key.split("-")]
                self.calendar_widget.setDateTextFormat(QDate(year, month, day), accent_fmt)
            self._calendar_marked_dates = set(events_by_day.keys())

        day_items = events_by_day.get(selected_key, [])
        self.lbl_calendar_day.setText(selected_date.toString("dddd, MMMM d"))
        if day_items:
            self.lbl_calendar_hint.setText(f"{len(day_items)} event(s) on this day")
        else:
            self.lbl_calendar_hint.setText("No events on this day yet. Use Add event to place one on the selected date.")

        self.day_events_list.clear()
        for item in day_items:
            label = time.strftime("%H:%M", time.localtime(int(item.get("starts_at", 0) or 0)))
            row = QListWidgetItem(f"{label}  {item.get('title', '')}")
            row.setData(Qt.UserRole, item.get("id", ""))
            self.day_events_list.addItem(row)
        if self.day_events_list.count() == 0:
            placeholder = QListWidgetItem("No events scheduled")
            placeholder.setFlags(Qt.NoItemFlags)
            self.day_events_list.addItem(placeholder)
        self.calendar_list.clear()
        upcoming = [
            event
            for event in events
            if int(event.get("starts_at", 0) or 0) >= int(time.time())
        ][:20]
        for item in upcoming:
            row = QListWidgetItem(f"{item.get('title', '')} · {_format_ts(int(item.get('starts_at', 0) or 0))}")
            row.setData(Qt.UserRole, item.get("id", ""))
            self.calendar_list.addItem(row)
        if not upcoming:
            self.calendar_list.addItem(components.hint_list_item("No upcoming events", "○"))
        # Compact while the cards are only a placeholder; hand the height back
        # to the list as soon as it has real rows to show.
        self.day_events_list.setMaximumHeight(140 if not day_items else 16777215)
        self.calendar_list.setMaximumHeight(140 if not upcoming else 16777215)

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
