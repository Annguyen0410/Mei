"""Files page for the personal window (R4 extraction).

Moved verbatim; ``PersonalWindow`` mixes this in, so the public API is unchanged.
"""
import os

from litebrowser.qt import QtCore, QtWidgets

Qt = QtCore.Qt
QTimer = QtCore.QTimer
Qt = QtCore.Qt
QFileDialog = QtWidgets.QFileDialog
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.services import (personal_service)
from litebrowser.core import prefs
from litebrowser.ui import components


class FilesPageMixin:
    """The files page: local folder browser."""

    def _build_files_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(12, 10, 12, 12)
        l.setSpacing(6)
        l.addWidget(components.page_header("Files", "Browse files in your personal root"))
        search_row = QHBoxLayout()
        self.ed_file_search = QLineEdit()
        self.ed_file_search.setPlaceholderText("Search files in personal root...")
        self.btn_file_refresh = QPushButton("Refresh")
        self.btn_file_refresh.setToolTip("Reload the folder listing")
        self.btn_file_set_root = QPushButton("Set root…")
        self.btn_file_set_root.setToolTip("Choose the folder this page browses")
        self.btn_file_set_root.setAccessibleName("Set root folder")
        search_row.addWidget(self.ed_file_search, 1)
        search_row.addWidget(self.btn_file_refresh)
        search_row.addWidget(self.btn_file_set_root)
        l.addLayout(search_row)
        # Breadcrumb: the root's name leads, its path follows — never a label
        # scolding that the root is "(not set)".
        self.lbl_root = QLabel("")
        self.lbl_root.setObjectName("MutedLabel")
        self.lbl_root.setWordWrap(True)
        self.lbl_root.setVisible(False)
        l.addWidget(self.lbl_root)
        self.btn_choose_root = QPushButton("Choose folder")
        self.btn_choose_root.setObjectName("TopAccentButton")
        self.btn_choose_root.setToolTip("Pick a folder on this device to browse here")
        self.btn_choose_root.clicked.connect(self._choose_root)
        self.files_empty = components.empty_state(
            "Pick a folder on this device to browse here.",
            "",
            action=self.btn_choose_root,
            kind="folder",
        )
        self.files_empty.hide()
        l.addWidget(self.files_empty)
        self.files_list = QListWidget()
        self.files_list.setObjectName("CafeList")
        self.files_list.itemDoubleClicked.connect(self._open_file_item)
        l.addWidget(self.files_list, 1)
        self.ed_file_search.textChanged.connect(self._schedule_files_refresh)
        self.btn_file_refresh.clicked.connect(self._refresh_files)
        self.btn_file_set_root.clicked.connect(self._choose_root)
        self._files_search_timer = QTimer(self)
        self._files_search_timer.setSingleShot(True)
        self._files_search_timer.setInterval(120)  # live filter: 120ms debounce
        self._files_search_timer.timeout.connect(self._refresh_files)
        return w

    def _schedule_files_refresh(self):
        self._files_search_timer.start()

    def _choose_root(self):
        current = prefs.get_personal_root(self.base_dir) or ""
        chosen = QFileDialog.getExistingDirectory(self, "Choose personal root", current or os.path.expanduser("~"))
        if chosen:
            prefs.set_personal_root(self.base_dir, chosen)
            self._refresh_files()

    def _refresh_files(self):
        query = self.ed_file_search.text().strip() if hasattr(self, "ed_file_search") else ""
        root = prefs.get_personal_root(self.base_dir) or ""
        self.files_list.clear()
        if not root:
            # One call to action where the listing would be; the sidebar is no
            # longer the only way to set the root.
            self.lbl_root.setVisible(False)
            self.files_empty.setVisible(True)
            return
        name = os.path.basename(root.rstrip("\\/")) or root
        parent = os.path.dirname(root.rstrip("\\/"))
        self.lbl_root.setText(f"<b>{name}</b>   {parent}" if parent else f"<b>{name}</b>")
        self.lbl_root.setVisible(True)
        self.files_empty.setVisible(False)
        entries = personal_service.list_root_entries(self.base_dir, query)
        for entry in entries:
            label = ("[DIR] " if entry["kind"] == "dir" else "[FILE] ") + entry["name"]
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, entry["path"])
            self.files_list.addItem(item)
        if not entries:
            self.files_list.addItem(components.hint_list_item(
                "Nothing matches this search." if query else "This folder is empty.", "·"
            ))

    def _open_file_item(self, item: QListWidgetItem):
        path = item.data(Qt.UserRole)
        if path:
            try:
                os.startfile(path)
            except Exception:
                QMessageBox.information(self, "Files", "Cannot open:\n" + str(path))
