"""Review insights dialog: opt-in FSRS scheduling + local review analytics.

Uses only the shared Qt facade, prefs, theme and the ``review_advanced``
service.  Opening the dialog never modifies cards; the only write is toggling
the per-profile ``review_scheduler`` preference (which only stores a pref).
"""

from litebrowser.core import prefs
from litebrowser.qt import QtCore, QtGui, QtWidgets
from litebrowser.services import review_advanced
from litebrowser.ui import theme
from litebrowser.ui.dialogs.common import dialog_footer, ghost_button, quiet_button

_HEAT_COLORS = ("#2b2f33", "#3f6b5c", "#4f8f76", "#6fb593", "#a5d9bd")


class _ForecastWidget(QtWidgets.QWidget):
    """Compact painted bar chart for the due-card forecast."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict] = []
        self.setMinimumHeight(128)
        self.setObjectName("ReviewForecastChart")

    def set_data(self, rows):
        self.rows = [dict(row) for row in (rows or []) if isinstance(row, dict)]
        self.update()

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        try:
            width = max(1, self.width())
            height = max(1, self.height())
            painter.fillRect(self.rect(), QtGui.QColor("#1f2327"))
            if not self.rows:
                painter.setPen(QtGui.QColor("#9aa3a8"))
                painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, "No upcoming reviews")
                return
            counts = [max(0, int(row.get("count", 0) or 0)) for row in self.rows]
            peak = max(counts) if counts else 0
            if peak <= 0:
                painter.setPen(QtGui.QColor("#9aa3a8"))
                painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, "Nothing scheduled in this window")
                return
            left, right, top, bottom = 8, 8, 10, 18
            usable_w = max(1, width - left - right)
            usable_h = max(1, height - top - bottom)
            slot = usable_w / len(self.rows)
            bar_w = max(1.0, min(18.0, slot * 0.72))
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor("#7fbfa3"))
            for index, count in enumerate(counts):
                if count <= 0:
                    continue
                bar_h = max(1.0, usable_h * (count / peak))
                x = left + slot * index + (slot - bar_w) / 2.0
                y = top + usable_h - bar_h
                painter.drawRect(QtCore.QRectF(x, y, bar_w, bar_h))
            painter.setPen(QtGui.QColor("#9aa3a8"))
            for index in (0, len(self.rows) - 1):
                label = str(self.rows[index].get("date", ""))[5:]
                if label:
                    x = int(left + slot * index)
                    painter.drawText(x, height - 4, label)
        finally:
            painter.end()


class _HeatmapWidget(QtWidgets.QWidget):
    """Painted 7-row calendar grid of daily review counts."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cells: list[dict] = []
        self.setMinimumHeight(96)
        self.setObjectName("ReviewHeatmap")

    def set_data(self, cells):
        self.cells = [dict(cell) for cell in (cells or []) if isinstance(cell, dict)]
        self.update()

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        try:
            painter.fillRect(self.rect(), QtGui.QColor("#1f2327"))
            if not self.cells:
                painter.setPen(QtGui.QColor("#9aa3a8"))
                painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, "No review activity yet")
                return
            columns = max(1, (len(self.cells) + 6) // 7)
            width = max(1, self.width())
            height = max(1, self.height())
            size = max(3.0, min(12.0, (width - 8) / columns - 2.0, (height - 8) / 7.0 - 2.0))
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            for index, cell in enumerate(self.cells):
                level = int(cell.get("level", 0) or 0)
                level = max(0, min(4, level))
                column = index // 7
                row = index % 7
                x = 4 + column * (size + 2.0)
                y = 4 + row * (size + 2.0)
                painter.setBrush(QtGui.QColor(_HEAT_COLORS[level]))
                painter.drawRect(QtCore.QRectF(x, y, size, size))
        finally:
            painter.end()


class ReviewInsightsDialog(QtWidgets.QDialog):
    """Review analytics + optional FSRS scheduling toggle."""

    def __init__(self, base_dir: str, parent=None, on_changed=None):
        super().__init__(parent)
        self.base_dir = base_dir
        self._on_changed = on_changed if callable(on_changed) else None
        self.setWindowTitle("Review insights")
        self.setModal(True)
        self.setMinimumWidth(560)
        self.setStyleSheet(
            theme.dialog_qss(prefs.resolved_auto_theme(base_dir), prefs.get_accent(base_dir))
        )

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)

        heading = QtWidgets.QLabel("Review insights")
        heading.setObjectName("DialogTitle")
        layout.addWidget(heading)

        self.chk_fsrs = QtWidgets.QCheckBox("Use FSRS scheduling (optional)")
        self.chk_fsrs.setToolTip(
            "Off by default: cards keep the original SM-2 schedule. "
            "Turning this on stores the preference only; existing cards are never rewritten."
        )
        self.chk_fsrs.setChecked(review_advanced.scheduler_mode(base_dir) == review_advanced.SCHEDULER_FSRS)
        self.chk_fsrs.toggled.connect(self._on_fsrs_toggled)
        layout.addWidget(self.chk_fsrs)

        self.lbl_due_summary = QtWidgets.QLabel("")
        self.lbl_due_summary.setObjectName("MutedLabel")
        self.lbl_due_summary.setWordWrap(True)
        layout.addWidget(self.lbl_due_summary)

        self.lbl_memory_rate = QtWidgets.QLabel("")
        layout.addWidget(self.lbl_memory_rate)

        self.lbl_forecast = QtWidgets.QLabel("")
        self.lbl_forecast.setObjectName("MutedLabel")
        self.lbl_forecast.setWordWrap(True)
        layout.addWidget(self.lbl_forecast)
        self.forecast_widget = _ForecastWidget(self)
        layout.addWidget(self.forecast_widget)

        heat_title = QtWidgets.QLabel("Activity — last 17 weeks")
        heat_title.setObjectName("MutedLabel")
        layout.addWidget(heat_title)
        self.heatmap_widget = _HeatmapWidget(self)
        layout.addWidget(self.heatmap_widget)

        self.lbl_leeches = QtWidgets.QLabel("")
        self.lbl_leeches.setWordWrap(True)
        self.lbl_leeches.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.lbl_leeches)

        self.btn_refresh = ghost_button("Refresh", "Reload review analytics")
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_close = quiet_button("Close", "Close this dialog (Esc)")
        self.btn_close.clicked.connect(self.reject)
        dialog_footer(layout, secondary=[self.btn_refresh], close=self.btn_close)

        self.refresh()

    def _on_fsrs_toggled(self, checked: bool) -> None:
        mode = review_advanced.SCHEDULER_FSRS if checked else review_advanced.SCHEDULER_SM2
        try:
            review_advanced.set_scheduler_mode(self.base_dir, mode)
        except (ValueError, OSError):
            return
        if self._on_changed is not None:
            self._on_changed()
        self.refresh()

    def refresh(self) -> None:
        summary = review_advanced.insights_summary(self.base_dir)
        scheduler = summary.get("scheduler", review_advanced.SCHEDULER_SM2)
        scheduler_label = "FSRS" if scheduler == review_advanced.SCHEDULER_FSRS else "SM-2"
        total = int(summary.get("total_cards", 0) or 0)
        due_now = int(summary.get("due_now", 0) or 0)
        matured = int(summary.get("matured", 0) or 0)
        if total:
            self.lbl_due_summary.setText(
                f"Scheduler: {scheduler_label} · {due_now} due now · {total} cards · {matured} matured"
            )
        else:
            self.lbl_due_summary.setText(f"Scheduler: {scheduler_label} · No flashcards yet")

        memory = summary.get("memory_rate") or {}
        reviewed = int(memory.get("reviewed", 0) or 0)
        if reviewed:
            rate = float(memory.get("rate", 0.0) or 0.0) * 100.0
            self.lbl_memory_rate.setText(
                f"Memory rate: {rate:.0f}% ({int(memory.get('passed', 0))}/{reviewed} passed)"
            )
        else:
            self.lbl_memory_rate.setText("Memory rate: no reviews yet")

        forecast_rows = summary.get("forecast") or []
        upcoming = sum(int(row.get("count", 0) or 0) for row in forecast_rows)
        if upcoming:
            today_count = int(forecast_rows[0].get("count", 0) or 0) if forecast_rows else 0
            self.lbl_forecast.setText(
                f"30-day forecast: {upcoming} review{'s' if upcoming != 1 else ''} scheduled · {today_count} due today"
            )
        else:
            self.lbl_forecast.setText("30-day forecast: nothing scheduled")
        self.forecast_widget.set_data(forecast_rows)
        self.heatmap_widget.set_data(summary.get("heatmap") or [])

        leeches = summary.get("leeches") or []
        if leeches:
            lines = [f"Leech cards (3+ lapses): {len(leeches)}"]
            for card in leeches[:10]:
                front = str(card.get("front") or "(untitled card)").strip().replace("\n", " ")
                if len(front) > 72:
                    front = front[:71] + "…"
                lines.append(f"• {front} — {int(card.get('leech_lapses', 0))} lapses")
            if len(leeches) > 10:
                lines.append(f"… and {len(leeches) - 10} more")
            self.lbl_leeches.setText("\n".join(lines))
        else:
            self.lbl_leeches.setText("No leech cards yet.")
