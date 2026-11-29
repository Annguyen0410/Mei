"""Activity History page (R4 extraction from ``shell.pages``).

Moved verbatim; its public surface is re-exported through ``shell.pages``.
"""
import os
import time

from litebrowser.qt import QtCore, QtWidgets

Qt = QtCore.Qt
QCheckBox = QtWidgets.QCheckBox
QComboBox = QtWidgets.QComboBox
QFileDialog = QtWidgets.QFileDialog
QFrame = QtWidgets.QFrame
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.core import storage_utils
from litebrowser.services import history_service, security
from litebrowser.ui import components
from litebrowser.ui.shell._page_support import _activity_item, _format_ts, _panel

class HistoryPage(QWidget):
    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.setObjectName("HistoryWorkspace")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(12)

        hero = QFrame()
        hero.setObjectName("HeroCard")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(16, 14, 16, 14)
        hero_layout.setSpacing(8)
        title_row = QHBoxLayout()
        page = components.page_header("Activity History", "Every saved action, kept readable and close at hand")
        title_row.addWidget(page, 1)
        self.lbl_history_scope = components.badge("ALL ACTIVITY", "accent")
        title_row.addWidget(self.lbl_history_scope, 0, Qt.AlignTop)
        hero_layout.addLayout(title_row)

        controls_row = QHBoxLayout()
        controls_row.setSpacing(8)
        self.cmb_kind = QComboBox()
        self.cmb_kind.addItems(["all", "browser-visit", "bookmark", "note", "task", "calendar", "board", "download", "saved-page", "ai-question", "account"])
        controls_row.addWidget(self.cmb_kind)
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("Search URLs, notes, tasks, AI questions, downloads, boards...")
        self.ed_search.setMinimumWidth(0)
        self.cmb_kind.setMaximumWidth(150)
        controls_row.addWidget(self.ed_search, 1)
        self.btn_refresh = QPushButton("Refresh")
        self.btn_export = QPushButton("Export backup")
        self.btn_import = QPushButton("Import backup")
        self.btn_clear_activity = QPushButton("Clear all")
        self.btn_refresh.setObjectName("TopAccentButton")
        controls_row.addWidget(self.btn_refresh)
        hero_layout.addLayout(controls_row)
        backup_row = QHBoxLayout()
        backup_row.addWidget(self.btn_export)
        backup_row.addWidget(self.btn_import)
        backup_row.addStretch(1)
        self.btn_clear_activity.setObjectName("DangerButton")
        backup_row.addWidget(self.btn_clear_activity)
        hero_layout.addLayout(backup_row)
        layout.addWidget(hero)

        self.page_store_notice = components.PageStoreNotice(
            self.shell,
            (),
            paths=("activity_history.json",),
        )
        layout.addWidget(self.page_store_notice)

        self.history_stats = {
            "all": components.stat_tile("0", "activity records"),
            "visits": components.stat_tile("0", "browser visits"),
            "workspace": components.stat_tile("0", "workspace updates"),
        }
        layout.addWidget(components.stat_row(list(self.history_stats.values())))

        self.lbl_summary = QLabel("")
        self.lbl_summary.setObjectName("MutedLabel")
        self.lbl_summary.setWordWrap(True)
        activity_card, activity_layout = _panel(
            "Your activity",
            "A readable timeline of browser visits and workspace changes",
        )
        activity_layout.addWidget(self.lbl_summary)

        self.chk_zip_include_browser_data = QCheckBox(
            "Include browser state in backup (larger export)"
        )
        self.chk_zip_include_browser_data.setObjectName("MutedLabel")
        # It qualifies the export verbs, so it belongs on their row rather than
        # floating between the stat tiles and the activity panel.
        backup_row.insertWidget(2, self.chk_zip_include_browser_data)

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("CafeList")
        self.list_widget.setSpacing(2)
        activity_layout.addWidget(self.list_widget, 1)
        layout.addWidget(activity_card, 1)

        self.ed_search.returnPressed.connect(self.refresh)
        self.cmb_kind.currentIndexChanged.connect(self.refresh)
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_export.clicked.connect(self.export_backup)
        self.btn_import.clicked.connect(self.import_backup)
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
        kind = self.cmb_kind.currentText()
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
            self.btn_export.setEnabled(False)
            self.btn_import.setEnabled(False)
        else:
            self.btn_export.setEnabled(True)
            self.btn_import.setEnabled(True)
        # The tiles were hard-coded to zero, so a full timeline still read as an
        # empty profile. They count the whole store, not the filtered view, and
        # follow the same lock rule as the rows so the two can never disagree.
        if unavailable:
            all_items = []
        elif not query and kind == "all":
            all_items = items
        else:
            all_items = history_service.list_activity(self.shell.profile_dir)
            if locked:
                all_items = [item for item in all_items if item.get("kind") in visible_when_locked]
        visit_kinds = ("browser-visit", "visit", "page", "browser", "tab", "download")
        visits = sum(1 for item in all_items if item.get("kind") in visit_kinds)
        self.history_stats["all"]._value.setText(str(len(all_items)))
        self.history_stats["visits"]._value.setText(str(visits))
        self.history_stats["workspace"]._value.setText(str(len(all_items) - visits))
        self.list_widget.clear()
        for item in items:
            stamp = _format_ts(int(item.get("ts", 0) or 0))
            row = _activity_item(item.get("kind", ""), item.get("title", ""), item.get("detail", ""), stamp)
            row.setData(Qt.UserRole, item)
            self.list_widget.addItem(row)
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
            # The stat tiles already state the total; this line only earns its
            # place when the list is a filtered view of that total.
            self.lbl_summary.setVisible(True)
            self.lbl_summary.setText(f"Showing {len(items)} of {len(all_items)} records")
        else:
            self.lbl_summary.setVisible(False)
        self.btn_clear_activity.setEnabled(not unavailable)
        self.chk_zip_include_browser_data.setToolTip("Includes WebEngine cache and site storage. Larger and slower; restart after importing browser state.")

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
            inc_bd = self.chk_zip_include_browser_data.isChecked()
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
