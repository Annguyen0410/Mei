"""Tasks page for the personal window (R4 extraction).

Moved verbatim; ``PersonalWindow`` mixes this in, so the public API is unchanged.
"""
from litebrowser.ui.dialogs.common import icon_button, primary_button
from litebrowser.qt import QtCore, QtWidgets

Qt = QtCore.Qt
Qt = QtCore.Qt
QComboBox = QtWidgets.QComboBox
QHBoxLayout = QtWidgets.QHBoxLayout
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.services import (life_service)
from litebrowser.ui import components
from litebrowser.ui.personal_support import (_format_ts)


class TasksPageMixin:
    """The tasks page: quick list with add/toggle/remove."""

    def _build_tasks_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(12, 10, 12, 12)
        l.setSpacing(6)
        l.addWidget(components.page_header("Tasks", "Across personal, work, and study"))
        top_row = QHBoxLayout()
        self.ed_task_title = QLineEdit()
        self.ed_task_title.setPlaceholderText("New task...")
        self.cmb_task_bucket = QComboBox()
        self.cmb_task_bucket.addItems(["personal", "work", "study"])
        # Row verbs on a task are glyphs: they act on the selected line, so
        # three full boxes competed with the field you actually type in.
        self.btn_add_task = primary_button("Add task")
        self.btn_toggle_task = icon_button("✓", "Tick the selected task off (or put it back)")
        self.btn_toggle_task.setAccessibleName("Complete task")
        self.btn_remove_task = icon_button("×", "Delete the selected task")
        self.btn_remove_task.setAccessibleName("Delete task")
        top_row.addWidget(self.ed_task_title, 1)
        top_row.addWidget(self.cmb_task_bucket)
        top_row.addWidget(self.btn_add_task)
        top_row.addWidget(self.btn_toggle_task)
        top_row.addWidget(self.btn_remove_task)
        self.ed_task_title.returnPressed.connect(self._add_task)
        l.addLayout(top_row)
        self.tasks_list = QListWidget()
        self.tasks_list.setObjectName("CafeList")
        l.addWidget(self.tasks_list, 1)
        self.btn_add_task.clicked.connect(self._add_task)
        self.btn_toggle_task.clicked.connect(self._toggle_task)
        self.btn_remove_task.clicked.connect(self._remove_task)
        return w

    def _refresh_tasks(self):
        self.tasks_list.clear()
        for item in life_service.load_tasks(self.base_dir):
            prefix = "[x]" if item.get("completed") else "[ ]"
            due = _format_ts(int(item.get("due_at", 0) or 0)) if int(item.get("due_at", 0) or 0) else item.get("bucket", "")
            row = QListWidgetItem(f"{prefix} {item.get('title', '')} · {due}")
            row.setData(Qt.UserRole, item.get("id", ""))
            self.tasks_list.addItem(row)
        if self.tasks_list.count() == 0:
            hint = components.hint_list_item("Add your first task above.", "○")
            hint.setFlags(Qt.NoItemFlags)
            self.tasks_list.addItem(hint)

    def _add_task(self):
        title = self.ed_task_title.text().strip()
        if not title:
            return
        life_service.add_task(self.base_dir, title, bucket=self.cmb_task_bucket.currentText())
        self.ed_task_title.clear()
        self._refresh_tasks()
        self._refresh_overview()

    def _toggle_task(self):
        item = self.tasks_list.currentItem()
        if item and item.data(Qt.UserRole):
            life_service.toggle_task(self.base_dir, item.data(Qt.UserRole))
            self._refresh_tasks()
            self._refresh_overview()

    def _remove_task(self):
        item = self.tasks_list.currentItem()
        if item and item.data(Qt.UserRole):
            life_service.remove_task(self.base_dir, item.data(Qt.UserRole))
            self._refresh_tasks()
            self._refresh_overview()
