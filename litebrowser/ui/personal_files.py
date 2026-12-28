"""Files page for the personal window (R4 extraction).

A quiet browser over one folder on this device: search and root actions in one
line, the root as a small breadcrumb line, then a ledger of folders and files
painted by :class:`FileRowDelegate`. When no root is chosen yet, the page asks
for one with a single centered action instead of an empty folder slab.
"""
import os

from litebrowser.qt import QtCore, QtWidgets

Qt = QtCore.Qt
QTimer = QtCore.QTimer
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
from litebrowser.ui.personal_widgets import FILE_ROW_ROLE, FileRowDelegate


def _size_label(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _entry_meta(path: str, kind: str) -> str:
    if kind == "dir":
        return "Folder"
    ext = os.path.splitext(path)[1].lstrip(".").upper()
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    bits = [bit for bit in (ext, _size_label(size) if size else "") if bit]
    return " · ".join(bits) or "File"


class FilesPageMixin:
    """The files page: local folder browser."""

    def _build_files_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(24, 18, 24, 22)
        l.setSpacing(12)
        l.addWidget(
            components.page_header(
                "Files",
                "One folder on this device, close at hand.",
                kicker="Local files",
            )
        )

        search_row = QHBoxLayout()
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.setSpacing(4)
        self.ed_file_search = QLineEdit()
        self.ed_file_search.setPlaceholderText("Search this folder…")
        self.ed_file_search.setClearButtonEnabled(True)
        self.ed_file_search.setAccessibleName("Search files")
        self.btn_file_refresh = QPushButton("Refresh")
        self.btn_file_refresh.setObjectName("QuietButton")
        self.btn_file_refresh.setToolTip("Reload the folder listing")
        self.btn_file_set_root = QPushButton("Change folder…")
        self.btn_file_set_root.setObjectName("QuietButton")
        self.btn_file_set_root.setToolTip("Choose the folder this page browses")
        self.btn_file_set_root.setAccessibleName("Set root folder")
        search_row.addWidget(self.ed_file_search, 1)
        search_row.addWidget(self.btn_file_refresh)
        search_row.addWidget(self.btn_file_set_root)
        self._files_toolbar = QWidget()
        self._files_toolbar.setObjectName("FilesToolbar")
        self._files_toolbar.setLayout(search_row)
        l.addWidget(self._files_toolbar)

        # Breadcrumb: the root's name leads, its path follows — never a label
        # scolding that the root is "(not set)".
        self.lbl_root = QLabel("")
        self.lbl_root.setObjectName("MutedLabel")
        self.lbl_root.setWordWrap(True)
        self.lbl_root.setTextFormat(Qt.RichText)
        self.lbl_root.setVisible(False)
        l.addWidget(self.lbl_root)

        self.btn_choose_root = QPushButton("Choose folder")
        self.btn_choose_root.setObjectName("PrimaryButton")
        self.btn_choose_root.setToolTip("Pick a folder on this device to browse here")
        self.btn_choose_root.clicked.connect(self._choose_root)
        self.files_empty = components.empty_state(
            "Choose a folder to browse here.",
            "Mei lists one folder on this device. Nothing is uploaded or copied.",
            action=self.btn_choose_root,
            kind="folder",
        )
        self.files_empty.hide()
        l.addWidget(self.files_empty)
        self._files_empty_gap = QWidget()
        l.addWidget(self._files_empty_gap)
        self.files_list = QListWidget()
        self.files_list.setObjectName("LedgerList")
        self.files_list.setItemDelegate(FileRowDelegate(self.files_list, base_dir=self.base_dir))
        self.files_list.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.files_list.setMouseTracking(True)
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
            self._files_toolbar.setVisible(False)
            self.files_list.setVisible(False)
            self.files_empty.setVisible(True)
            self._files_empty_gap.setVisible(True)
            return
        self._files_toolbar.setVisible(True)
        self.files_list.setVisible(True)
        self.files_empty.setVisible(False)
        self._files_empty_gap.setVisible(False)
        name = os.path.basename(root.rstrip("\\/")) or root
        parent = os.path.dirname(root.rstrip("\\/"))
        escaped_name = name.replace("&", "&amp;").replace("<", "&lt;")
        escaped_parent = parent.replace("&", "&amp;").replace("<", "&lt;")
        self.lbl_root.setText(
            f"<b>{escaped_name}</b>&nbsp;&nbsp;{escaped_parent}" if parent else f"<b>{escaped_name}</b>"
        )
        self.lbl_root.setVisible(True)
        entries = personal_service.list_root_entries(self.base_dir, query)
        for entry in entries:
            kind = entry.get("kind") or "file"
            item = QListWidgetItem("")
            item.setData(Qt.UserRole, entry["path"])
            item.setData(
                FILE_ROW_ROLE,
                {
                    "name": entry["name"],
                    "kind": kind,
                    "meta": _entry_meta(entry["path"], kind),
                },
            )
            role = getattr(Qt, "AccessibleTextRole", getattr(Qt, "AccessibleText", 11))
            item.setData(role, entry["name"])
            item.setToolTip(entry["path"])
            self.files_list.addItem(item)
        if not entries:
            self.files_list.addItem(components.hint_list_item(
                "Nothing matches this search." if query else "This folder is empty."
            ))

    def _open_file_item(self, item: QListWidgetItem):
        path = item.data(Qt.UserRole)
        if path:
            try:
                os.startfile(path)
            except Exception:
                QMessageBox.information(self, "Files", "Cannot open:\n" + str(path))
