"""Overview page for the personal window (R4 extraction).

Moved verbatim; ``PersonalWindow`` mixes this in, so the public API is unchanged.
"""
import os
import time

from litebrowser.ui.focus_heatmap import FocusHeatmap
from litebrowser.qt import QtWidgets

QFileDialog = QtWidgets.QFileDialog
QFrame = QtWidgets.QFrame
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QListWidget = QtWidgets.QListWidget
QMessageBox = QtWidgets.QMessageBox
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.services import (focus_service, life_service, personal_service)
from litebrowser.ui import components
from litebrowser.ui.personal_support import _friendly_when


def overview_summary_line(
    tasks: int = 0, events: int = 0, boards: int = 0, notes: int = 0, focus_minutes: int = 0
) -> str:
    """One horizontal summary line: inline numbers, never a row of zeros.

    Zero is not news. When there is nothing to count, the line says what to do
    about it instead.
    """
    segments = []
    for value, label in (
        (tasks, "open"),
        (events, "coming"),
        (boards, "boards"),
        (notes, "notes"),
        (focus_minutes, "min poured"),
    ):
        if value:
            segments.append(f"{value} {label}")
    if not segments:
        # The header sentence above already invites the first pour; this line
        # is just the grouped "all clear" strip.
        return "All clear."
    return " · ".join(segments)


class OverviewPageMixin:
    """The overview dashboard page and its ICS import/export."""

    def _build_overview_page(self):
        import time as _time

        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(24, 18, 24, 22)
        l.setSpacing(14)
        self._overview_masthead = components.masthead(
            _time.strftime("Personal · %A %d %B"),
            "Your day, at a glance",
            "Nothing open. 25 minutes would be a fine start.",
        )
        l.addWidget(self._overview_masthead)

        # Numbers as one quiet line with inline counts, not five zero tiles.
        self.lbl_overview_summary = QLabel("")
        self.lbl_overview_summary.setObjectName("DisplayDeck")
        self.lbl_overview_summary.setWordWrap(True)
        l.addWidget(self.lbl_overview_summary)

        # Focus streak heatmap (12 weeks, Duolingo-style) — visible motivation.
        self.focus_heatmap = FocusHeatmap()
        l.addWidget(components.section_header("Focus history", "Minutes poured across the last twelve weeks", kicker="Rhythm"))
        heatmap_card = QFrame()
        heatmap_card.setObjectName("SectionCard")
        heatmap_layout = QVBoxLayout(heatmap_card)
        heatmap_layout.setContentsMargins(14, 12, 14, 12)
        heatmap_layout.addWidget(self.focus_heatmap)
        l.addWidget(heatmap_card)

        body = QHBoxLayout()
        body.setSpacing(24)
        self.overview_focus_list = QListWidget()
        self.overview_focus_list.setObjectName("CafeList")
        self.overview_timeline_list = QListWidget()
        self.overview_timeline_list.setObjectName("CafeList")
        focus_col = QWidget()
        focus_layout = QVBoxLayout(focus_col)
        focus_layout.setContentsMargins(0, 0, 0, 0)
        focus_layout.setSpacing(4)
        focus_layout.addWidget(components.section_header("In hand", "Active tasks", kicker="Focus"))
        focus_layout.addWidget(components.rule())
        focus_layout.addWidget(self.overview_focus_list, 1)
        upcoming_col = QWidget()
        upcoming_layout = QVBoxLayout(upcoming_col)
        upcoming_layout.setContentsMargins(0, 0, 0, 0)
        upcoming_layout.setSpacing(4)
        upcoming_layout.addWidget(components.section_header("Ahead", "Calendar events", kicker="Upcoming"))
        upcoming_layout.addWidget(components.rule())
        upcoming_layout.addWidget(self.overview_timeline_list, 1)
        body.addWidget(focus_col, 1)
        body.addWidget(upcoming_col, 1)
        l.addLayout(body, 1)
        return w

    def _wrap_list_card(self, title_text: str, subtitle: str, list_widget: QListWidget):
        card = QFrame()
        card.setObjectName("SectionCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addWidget(components.section_header(title_text, subtitle))
        layout.addWidget(list_widget, 1)
        return card

    def _refresh_overview(self):
        snapshot = life_service.get_dashboard_snapshot(self.base_dir)
        tasks = snapshot["tasks_pending"]
        events = len(snapshot["events_upcoming"])
        boards = snapshot["boards_total"]
        notes = len(personal_service.list_notes(self.base_dir))
        minutes = focus_service.today_focus_seconds(self.base_dir) // 60
        self.lbl_overview_summary.setText(
            overview_summary_line(
                tasks=tasks, events=events, boards=boards, notes=notes, focus_minutes=minutes
            )
        )
        # The header sentence follows the data: a quiet invitation when nothing
        # is open, plain reassurance when the loop has items in it.
        deck = (
            "Nothing open. 25 minutes would be a fine start."
            if not any((tasks, events, boards, notes, minutes))
            else "The open loop in one place: what is active, what is coming, and how the week is going."
        )
        deck_lbl = getattr(self._overview_masthead, "_masthead_deck", None)
        if deck_lbl is not None:
            deck_lbl.setText(deck)
        if getattr(self, "focus_heatmap", None) is not None:
            self.focus_heatmap.refresh(self.base_dir)
        self.overview_focus_list.clear()
        for item in [task for task in life_service.load_tasks(self.base_dir) if not task.get("completed")] [:8]:
            self.overview_focus_list.addItem(f"{item.get('title', '')} · {item.get('bucket', '')}")
        if self.overview_focus_list.count() == 0:
            self.overview_focus_list.addItem(components.hint_list_item("No active tasks"))
        self.overview_timeline_list.clear()
        for event in life_service.load_events(self.base_dir)[:8]:
            self.overview_timeline_list.addItem(
                f"{event.get('title', '')} · {_friendly_when(int(event.get('starts_at', 0) or 0))}"
            )
        if self.overview_timeline_list.count() == 0:
            self.overview_timeline_list.addItem(components.hint_list_item("No calendar events yet"))

    def _import_ics(self):
        from litebrowser.services import ics_service

        path, _ = QFileDialog.getOpenFileName(self, "Import ICS calendar", "", "iCalendar (*.ics);;All files (*)")
        if not path:
            return
        try:
            count = ics_service.import_ics_file(self.base_dir, path)
        except Exception as exc:
            QMessageBox.warning(self, "Calendar", f"Import failed: {exc}")
            return
        self._refresh_calendar()
        self._refresh_overview()
        QMessageBox.information(self, "Calendar", f"Imported {count} events from the .ics file.")

    def _export_ics(self):
        from litebrowser.services import ics_service

        default = os.path.join(self.base_dir, "mei-calendar-" + time.strftime("%Y%m%d") + ".ics")
        path, _ = QFileDialog.getSaveFileName(self, "Export calendar", default, "iCalendar (*.ics)")
        if not path:
            return
        try:
            count = ics_service.export_ics_file(self.base_dir, path)
        except Exception as exc:
            QMessageBox.warning(self, "Calendar", f"Export failed: {exc}")
            return
        QMessageBox.information(self, "Calendar", f"Exported {count} events to:\n{path}")
