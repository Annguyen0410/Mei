"""Global command palette (Ctrl+Shift+P): every workspace, page, site,
command, quick action and your own notes/tasks/cards in one search box.

The row registry is ``shell_palette`` so the omnibar finder and this dialog
can never drift apart. This dialog adds the two things a real palette needs:
a searchable top-level surface that can be opened from any workspace, and
keyboard-only driving (up/down/Enter/Esc) without reaching for the mouse.
"""
from __future__ import annotations

from litebrowser.qt import QtCore, QtWidgets

from litebrowser.ui import motion
from litebrowser.ui.dialogs.common import _stylesheet
from litebrowser.ui.dialogs.shell_palette import (
    add_feature_row,
    clear_feature_rows,
    search_entries,
)

Qt = QtCore.Qt
QEvent = QtCore.QEvent
QDialog = QtWidgets.QDialog
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QVBoxLayout = QtWidgets.QVBoxLayout


class CommandPaletteDialog(QDialog):
    """Searchable command palette wired to the shell's own dispatcher."""

    def __init__(self, parent=None, base_dir: str = "", entries=None, on_execute=None):
        super().__init__(parent)
        self._base_dir = str(base_dir or "")
        self._feature_entries = list(entries or [])
        self._on_execute = on_execute
        self.setWindowTitle("Mei Command Palette")
        self.setModal(True)
        self.resize(640, 480)
        self.setMinimumSize(440, 300)
        self.setStyleSheet(_stylesheet(parent))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(8)

        self.search_edit = QLineEdit(self)
        self.search_edit.setObjectName("PaletteSearch")
        self.search_edit.setPlaceholderText("Search workspaces, pages, sites, commands, actions, notes and tasks…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setAccessibleName("Command palette search")
        self.search_edit.installEventFilter(self)
        layout.addWidget(self.search_edit)

        self.list_widget = QListWidget(self)
        self.list_widget.setObjectName("FeaturePopupList")
        self.list_widget.setUniformItemSizes(True)
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list_widget.itemActivated.connect(self._execute_item)
        self.list_widget.itemClicked.connect(self._execute_item)
        layout.addWidget(self.list_widget, 1)

        self.hint_label = QLabel("↑↓ move  ·  Enter run  ·  Esc close", self)
        self.hint_label.setObjectName("MutedLabel")
        layout.addWidget(self.hint_label)

        self.search_edit.textChanged.connect(self._refresh)
        self._refresh("")

    def showEvent(self, event):
        super().showEvent(event)
        motion.fade_window(
            self,
            start=0.0,
            end=1.0,
            transition=motion.FAST,
            base_dir=self._base_dir,
        )
        self.search_edit.setFocus()

    def eventFilter(self, obj, event):
        if obj is self.search_edit and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            count = self.list_widget.count()
            if key == Qt.Key.Key_Down and count:
                self.list_widget.setCurrentRow(min(count - 1, self.list_widget.currentRow() + 1))
                return True
            if key == Qt.Key.Key_Up and count:
                self.list_widget.setCurrentRow(max(0, self.list_widget.currentRow() - 1))
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.run_selected()
                return True
            if key == Qt.Key.Key_Escape:
                self.reject()
                return True
        return super().eventFilter(obj, event)

    def _refresh(self, query: str = ""):
        clear_feature_rows(self.list_widget)
        self._rows = search_entries(self._feature_entries, self._base_dir, query)
        visible = self._rows[:40]
        for entry in visible:
            item = add_feature_row(self.list_widget, entry, self._base_dir)
            item.setData(Qt.ItemDataRole.UserRole, entry)
        if not visible:
            hint = QListWidgetItem("No matches — try a workspace name, 'note', or a command like /task")
            hint.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list_widget.addItem(hint)
        else:
            self.list_widget.setCurrentRow(0)

    def selected_entry(self):
        item = self.list_widget.currentItem()
        if item is None:
            return None
        entry = item.data(Qt.ItemDataRole.UserRole)
        return entry if isinstance(entry, dict) else None

    def run_selected(self):
        entry = self.selected_entry()
        if entry is None:
            return False
        self._execute_entry(entry)
        return True

    def _execute_item(self, item):
        if item is None:
            return
        entry = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(entry, dict):
            self._execute_entry(entry)

    def _execute_entry(self, entry):
        self.accept()
        callback = self._on_execute
        if callback is not None:
            callback(entry)
