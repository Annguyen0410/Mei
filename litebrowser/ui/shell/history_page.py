"""Activity History page (R4 extraction from ``shell.pages``).

Moved verbatim; its public surface is re-exported through ``shell.pages``.
"""
import datetime as _dt
import os
import time

from litebrowser.qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
QComboBox = QtWidgets.QComboBox
QFileDialog = QtWidgets.QFileDialog
QFrame = QtWidgets.QFrame
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QMenu = QtWidgets.QMenu
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.core import storage_utils
from litebrowser.services import history_service, security
from litebrowser.ui import components
from litebrowser.ui.shell._page_support import _activity_item, _format_ts, _panel

# One kind word per record family, so the context line reads like speech.
_KIND_WORDS = {
    "browser-visit": ("visit", "visits"),
    "visit": ("visit", "visits"),
    "page": ("visit", "visits"),
    "browser": ("visit", "visits"),
    "tab": ("visit", "visits"),
    "download": ("download", "downloads"),
    "note": ("note", "notes"),
    "vault_note": ("note", "notes"),
    "task": ("task", "tasks"),
    "bookmark": ("bookmark", "bookmarks"),
    "saved-page": ("saved page", "saved pages"),
    "ai-question": ("question", "questions"),
    "board": ("board", "boards"),
    "board-node": ("board", "boards"),
    "calendar": ("event", "events"),
    "event": ("event", "events"),
    "planner-item": ("plan item", "plan items"),
    "planner-course": ("plan item", "plan items"),
    "planner-block": ("plan item", "plan items"),
    "flashcard": ("card", "cards"),
    "account": ("account change", "account changes"),
}


def _middle_cut(text: str, limit: int = 64) -> str:
    """Keep both ends of a URL readable when it runs long."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    head = (limit - 1) // 2
    return text[:head] + "…" + text[-(limit - 1 - head):]

class HistoryPage(QWidget):
    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.setObjectName("HistoryWorkspace")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 24, 32, 28)
        layout.setSpacing(14)

        self.lbl_history_scope = components.badge("ALL ACTIVITY", "accent")
        layout.addWidget(
            components.page_header(
                "Activity History",
                "Everything saved here, in the order it happened.",
                kicker="History",
                trailing=self.lbl_history_scope,
            )
        )

        # Search, filter and the timeline verbs share one open toolbar line.
        toolbar = QWidget()
        toolbar.setObjectName("HistoryToolbar")
        controls_row = QHBoxLayout(toolbar)
        controls_row.setContentsMargins(0, 0, 0, 0)
        controls_row.setSpacing(6)
        self.cmb_kind = QComboBox()
        for label, value in (
            ("All kinds", "all"),
            ("Browser visits", "browser-visit"),
            ("Bookmarks", "bookmark"),
            ("Notes", "note"),
            ("Tasks", "task"),
            ("Calendar", "calendar"),
            ("Boards", "board"),
            ("Downloads", "download"),
            ("Saved pages", "saved-page"),
            ("AI questions", "ai-question"),
            ("Account", "account"),
        ):
            self.cmb_kind.addItem(label, value)
        self.cmb_kind.setMaximumWidth(150)
        controls_row.addWidget(self.cmb_kind)
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("Search history, URLs, titles…")
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.setMinimumWidth(0)
        controls_row.addWidget(self.ed_search, 1)
        self.btn_refresh = QPushButton("Refresh")
        self.btn_refresh.setObjectName("QuietButton")
        self.btn_clear_activity = QPushButton("Clear all")
        self.btn_clear_activity.setObjectName("DangerButton")
        self.btn_backup = QPushButton("Backup")
        self.btn_backup.setObjectName("GhostButton")
        self.btn_backup.setToolTip("Export or import a profile backup")
        backup_menu = QMenu(self.btn_backup)
        backup_menu.setToolTipsVisible(True)
        self.act_export = QtGui.QAction("Export backup…", self)
        self.act_import = QtGui.QAction("Import backup…", self)
        self.act_zip_include_browser_data = QtGui.QAction("Include browser state in backup", self)
        self.act_zip_include_browser_data.setCheckable(True)
        self.act_zip_include_browser_data.setToolTip(
            "Includes WebEngine cache and site storage. Larger and slower; restart after importing browser state."
        )
        backup_menu.addAction(self.act_export)
        backup_menu.addAction(self.act_import)
        backup_menu.addSeparator()
        backup_menu.addAction(self.act_zip_include_browser_data)
        self.btn_backup.setMenu(backup_menu)
        controls_row.addWidget(self.btn_refresh)
        controls_row.addWidget(self.btn_backup)
        controls_row.addWidget(self.btn_clear_activity)
        layout.addWidget(toolbar)

        self.page_store_notice = components.PageStoreNotice(
            self.shell,
            (),
            paths=("activity_history.json",),
        )
        layout.addWidget(self.page_store_notice)

        # One line of context replaces three big zeros. It counts exactly what
        # the list below shows — same query, same lock rule — and a zero is a
        # word left out, not a number printed.
        self.lbl_history_context = QLabel("")
        self.lbl_history_context.setObjectName("MutedLabel")
        self.lbl_history_context.setWordWrap(True)
        layout.addWidget(self.lbl_history_context)

        self.lbl_summary = QLabel("")
        self.lbl_summary.setObjectName("MutedLabel")
        self.lbl_summary.setWordWrap(True)
        activity_card, activity_layout = _panel(
            "Your activity",
            "A readable timeline of browser visits and workspace changes",
        )
        activity_layout.addWidget(self.lbl_summary)

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("LedgerList")
        self.list_widget.setItemDelegate(
            components.LedgerRowDelegate(self.list_widget, base_dir=getattr(self.shell, "profile_dir", None))
        )
        self.list_widget.setMouseTracking(True)
        self.list_widget.setSpacing(0)
        activity_layout.addWidget(self.list_widget, 1)
        layout.addWidget(activity_card, 1)

        self.ed_search.returnPressed.connect(self.refresh)
        self.cmb_kind.currentIndexChanged.connect(self.refresh)
        self.btn_refresh.clicked.connect(self.refresh)
        self.act_export.triggered.connect(self.export_backup)
        self.act_import.triggered.connect(self.import_backup)
        self.btn_clear_activity.clicked.connect(self.clear_activity)

    def clear_activity(self):
        self.page_store_notice.refresh()
        if self.page_store_notice.has_unavailable():
            QMessageBox.warning(
                self,
                "History",
                "Activity history is unavailable. Mei preserved the original file; "
                "restoring or clearing it now would risk data loss.",
            )
            return
        if QMessageBox.question(
            self,
            "History",
            "Delete ALL activity records? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        removed = history_service.clear_activity(self.shell.profile_dir)
        self.refresh()
        QMessageBox.information(self, "History", "Cleared %d activity records." % removed)

    def refresh(self):
        self.page_store_notice.refresh()
        unavailable = self.page_store_notice.has_unavailable()
        kind = self.cmb_kind.currentData() or "all"
        query = self.ed_search.text().strip()
        items = history_service.list_activity(self.shell.profile_dir, query=query, kind="" if kind == "all" else kind)
        if unavailable:
            items = []
        private_access = security.is_unlocked(self.shell.profile_dir) or bool(getattr(self.shell, "_unlocked_spaces", set()))
        # Activity descriptions can include note titles and AI answers.
        visible_when_locked = ("page", "browser", "tab", "download")
        locked = security.has_passcode(self.shell.profile_dir) and not private_access
        if locked:
            items = [item for item in items if item.get("kind") in visible_when_locked]
            self.act_export.setEnabled(False)
            self.act_import.setEnabled(False)
        else:
            self.act_export.setEnabled(True)
            self.act_import.setEnabled(True)
        # One navigation is one visit: fold the URL/host/title repeats that
        # per-navigation logging leaves behind (see history_service).
        rows = history_service.group_visit_rows(items)
        self.list_widget.clear()
        current_day = None
        for item in rows:
            stamp_ts = int(item.get("ts", 0) or 0)
            day = _dt.date.fromtimestamp(stamp_ts) if stamp_ts else None
            if day != current_day:
                current_day = day
                header = QListWidgetItem(day.strftime("%A %d %B") if day else "Earlier")
                header.setFlags(Qt.NoItemFlags)
                header.setData(components.LEDGER_HEADER_ROLE, True)
                self.list_widget.addItem(header)
            stamp = _format_ts(stamp_ts)
            row = _activity_item(
                item.get("kind", ""),
                item.get("title", ""),
                _middle_cut(item.get("detail", "")),
                stamp,
            )
            row.setData(Qt.UserRole, item)
            self.list_widget.addItem(row)
        counts = {}
        for item in rows:
            word = _KIND_WORDS.get((item.get("kind") or "").lower(), ("record", "records"))
            counts[word] = counts.get(word, 0) + 1
        segments = [
            f"{n} {word[0] if n == 1 else word[1]}"
            for word, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0][1]))
        ]
        self.lbl_history_context.setVisible(bool(segments))
        self.lbl_history_context.setText(" · ".join(segments))
        if self.list_widget.count() == 0:
            if unavailable:
                hint = "Activity history is unavailable — Mei kept the original file."
            elif query or kind != "all":
                hint = "No activity matches this filter."
            else:
                hint = "Nothing recorded yet — browse a page or add a note."
            self.list_widget.addItem(components.hint_list_item(hint))
            self.lbl_summary.setVisible(False)
        elif query or kind != "all":
            # The context line counts what is shown; this line only earns its
            # place when the list is a filtered view of the whole store.
            total = history_service.list_activity(self.shell.profile_dir)
            if locked:
                total = [item for item in total if item.get("kind") in visible_when_locked]
            self.lbl_summary.setVisible(True)
            self.lbl_summary.setText(f"Showing {len(rows)} of {len(total)} records")
        else:
            self.lbl_summary.setVisible(False)
        self.btn_clear_activity.setEnabled(not unavailable)

    def export_backup(self):
        if not self.shell.switch_workspace("library"):
            return
        default = os.path.join(self.shell.profile_dir, f"litebrowser-profile-backup-{time.strftime('%Y%m%d-%H%M')}.zip")
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Export profile backup", default, "Zip bundle (*.zip);;JSON (*.json)"
        )
        if not file_path:
            return
        lower = file_path.lower()
        if lower.endswith(".json"):
            payload = history_service.export_profile_payload(self.shell.profile_dir, inline_vault_files=True)
            storage_utils.write_json(file_path, payload)
        else:
            if not lower.endswith(".zip"):
                file_path = file_path + ".zip"
            inc_bd = self.act_zip_include_browser_data.isChecked()
            if inc_bd:
                confirm = QMessageBox.question(
                    self,
                    "Export backup",
                    "Including BrowserData can create a very large archive and take a long time. Continue?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes,
                )
                if confirm != QMessageBox.Yes:
                    return
            if not history_service.export_profile_to_zip(
                self.shell.profile_dir, file_path, include_browser_data=inc_bd
            ):
                QMessageBox.warning(self, "History", "Could not write the backup zip file.")
                return
        QMessageBox.information(self, "History", "Profile backup exported successfully.")

    def import_backup(self):
        if not self.shell.switch_workspace("library"):
            return
        if not self.shell.personal_page._flush_note_edits():
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Import profile backup", "", "Backup (*.zip *.json);;Zip (*.zip);;JSON (*.json)"
        )
        if not file_path:
            return
        if not history_service.import_profile_from_path(self.shell.profile_dir, file_path):
            QMessageBox.warning(self, "History", "Backup file is not valid.")
            return
        self.shell.refresh_shell()
        self.refresh()
        msg = "Profile backup imported. Your data has been restored into this profile."
        if file_path.lower().endswith(".zip"):
            msg += "\n\nIf this backup included BrowserData, close and restart Mei so WebEngine loads the restored profile cleanly."
        QMessageBox.information(self, "History", msg)
