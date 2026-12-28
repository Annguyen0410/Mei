"""Tasks page for the personal window (R4 extraction).

The page is one quick-add line and a quiet ledger of tasks: open items first,
finished items under a small "Done" divider. Rows paint their own round tick,
title, bucket and due date; clicking the tick (or double-clicking a row)
completes it, and right-click offers complete/delete.
"""
import time

from litebrowser.ui.dialogs.common import primary_button
from litebrowser.qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
QComboBox = QtWidgets.QComboBox
QHBoxLayout = QtWidgets.QHBoxLayout
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.services import life_service
from litebrowser.ui import components
from litebrowser.ui.personal_widgets import TASK_ROW_ROLE, TaskRowDelegate

_BUCKETS = (
    ("personal", "Personal"),
    ("work", "Work"),
    ("study", "Study"),
)


def _task_due_label(stamp, completed: bool = False) -> str:
    """A short human due date: Today 19:47, Tomorrow 09:00, or 28 Nov."""
    try:
        stamp = int(stamp or 0)
    except (TypeError, ValueError):
        return ""
    if stamp <= 0:
        return ""
    due = time.localtime(stamp)
    now = time.localtime()
    due_date = (due.tm_year, due.tm_mon, due.tm_mday)
    now_date = (now.tm_year, now.tm_mon, now.tm_mday)
    tomorrow = time.localtime(time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 12, 0, 0, 0, 0, -1)) + 86400)
    tomorrow_date = (tomorrow.tm_year, tomorrow.tm_mon, tomorrow.tm_mday)
    if due_date == now_date:
        return f"Today {time.strftime('%H:%M', due)}"
    if due_date == tomorrow_date:
        return f"Tomorrow {time.strftime('%H:%M', due)}"
    if stamp < time.time() and not completed:
        return f"Overdue · {time.strftime('%d %b', due)}"
    return time.strftime("%d %b", due)


class TasksPageMixin:
    """The tasks page: quick list with add/toggle/remove."""

    def _build_tasks_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(24, 18, 24, 22)
        l.setSpacing(14)
        l.addWidget(
            components.page_header(
                "Tasks",
                "Small, concrete things — one list, no noise.",
                kicker="To-do",
            )
        )

        add_row = QHBoxLayout()
        add_row.setContentsMargins(0, 0, 0, 0)
        add_row.setSpacing(8)
        self.ed_task_title = QLineEdit()
        self.ed_task_title.setPlaceholderText("Add a task and press Enter…")
        self.ed_task_title.setClearButtonEnabled(True)
        self.ed_task_title.setAccessibleName("New task")
        add_row.addWidget(self.ed_task_title, 1)

        # Bucket chips mirror the hidden combo so existing code/tests that read
        # cmb_task_bucket keep working.
        self.cmb_task_bucket = QComboBox()
        self.cmb_task_bucket.addItems([key for key, _label in _BUCKETS])
        self.cmb_task_bucket.setParent(w)
        self.cmb_task_bucket.hide()
        self._task_bucket_buttons = {}
        bucket_group = QtWidgets.QButtonGroup(self)
        bucket_group.setExclusive(True)
        for index, (key, label) in enumerate(_BUCKETS):
            chip = components.chip(label, checkable=True)
            chip.setObjectName("ChipButton")
            chip.setChecked(index == 0)
            chip.setToolTip(f"Add to {label}")
            chip.clicked.connect(lambda checked, i=index: self.cmb_task_bucket.setCurrentIndex(i))
            bucket_group.addButton(chip, index)
            self._task_bucket_buttons[key] = chip
            add_row.addWidget(chip)
        self.cmb_task_bucket.currentIndexChanged.connect(self._sync_task_bucket_chips)

        self.btn_add_task = primary_button("Add task")
        self.btn_add_task.setToolTip("Add the task to the list")
        add_row.addWidget(self.btn_add_task)
        self.ed_task_title.returnPressed.connect(self._add_task)
        l.addLayout(add_row)

        # Kept for callers that still reach the old row verbs; the list itself
        # completes on tick click / double-click and right-click deletes.
        self.btn_toggle_task = QtWidgets.QPushButton("Complete", w)
        self.btn_toggle_task.setObjectName("QuietButton")
        self.btn_toggle_task.setAccessibleName("Complete task")
        self.btn_toggle_task.hide()
        self.btn_remove_task = QtWidgets.QPushButton("Delete", w)
        self.btn_remove_task.setObjectName("QuietButton")
        self.btn_remove_task.setAccessibleName("Delete task")
        self.btn_remove_task.hide()
        self.btn_add_task.clicked.connect(self._add_task)
        self.btn_toggle_task.clicked.connect(self._toggle_task)
        self.btn_remove_task.clicked.connect(self._remove_task)

        self.tasks_list = QListWidget()
        self.tasks_list.setObjectName("TaskList")
        self.tasks_list.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.tasks_list.setMouseTracking(True)
        self.tasks_list.setSpacing(0)
        self.tasks_list.setUniformItemSizes(False)
        self.tasks_list.setItemDelegate(TaskRowDelegate(self.tasks_list, base_dir=self.base_dir))
        self.tasks_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tasks_list.itemClicked.connect(self._on_task_item_clicked)
        self.tasks_list.itemDoubleClicked.connect(self._on_task_item_activated)
        self.tasks_list.customContextMenuRequested.connect(self._show_task_menu)
        l.addWidget(self.tasks_list, 1)

        self.tasks_empty = components.empty_state(
            "Add your first task above.",
            "One line, one bucket, one next step.",
            kind="task",
            compact=True,
        )
        l.addWidget(self.tasks_empty)
        l.addStretch(0)
        return w

    def _sync_task_bucket_chips(self, index: int):
        key = self.cmb_task_bucket.itemText(index)
        button = self._task_bucket_buttons.get(key)
        if button is not None and not button.isChecked():
            button.setChecked(True)

    def _task_row_payload(self, item: dict) -> dict:
        completed = bool(item.get("completed"))
        bucket = str(item.get("bucket") or "personal").strip() or "personal"
        due_at = int(item.get("due_at", 0) or 0)
        due = _task_due_label(due_at, completed) if due_at else ""
        overdue = bool(due_at and not completed and due_at < time.time())
        return {
            "title": str(item.get("title") or ""),
            "bucket": bucket,
            "completed": completed,
            "due": due,
            "overdue": overdue,
        }

    def _refresh_tasks(self):
        self.tasks_list.clear()
        tasks = list(life_service.load_tasks(self.base_dir))
        open_tasks = [task for task in tasks if not task.get("completed")]
        done_tasks = [task for task in tasks if task.get("completed")]
        for item in open_tasks + done_tasks:
            if done_tasks and item is done_tasks[0]:
                divider = QListWidgetItem("")
                divider.setFlags(Qt.NoItemFlags)
                divider.setData(TASK_ROW_ROLE, {"header": True, "title": f"Done · {len(done_tasks)}"})
                self.tasks_list.addItem(divider)
            payload = self._task_row_payload(item)
            row = QListWidgetItem("")
            row.setData(Qt.UserRole, item.get("id", ""))
            row.setData(TASK_ROW_ROLE, payload)
            row.setToolTip(payload["title"])
            role = getattr(Qt, "AccessibleTextRole", getattr(Qt, "AccessibleText", 11))
            row.setData(role, payload["title"])
            self.tasks_list.addItem(row)
        has_tasks = bool(tasks)
        self.tasks_list.setVisible(has_tasks)
        self.tasks_empty.setVisible(not has_tasks)

    def _on_task_item_clicked(self, item):
        if item is None or not item.data(Qt.UserRole):
            return
        try:
            viewport = self.tasks_list.viewport()
            pos = viewport.mapFromGlobal(QtGui.QCursor.pos())
            rect = self.tasks_list.visualItemRect(item)
            if pos.x() - rect.left() <= TaskRowDelegate.TICK_ZONE:
                self._toggle_task_item(item)
        except (AttributeError, RuntimeError):
            return

    def _on_task_item_activated(self, item):
        if item is not None and item.data(Qt.UserRole):
            self._toggle_task_item(item)

    def _show_task_menu(self, pos):
        item = self.tasks_list.itemAt(pos)
        if item is None or not item.data(Qt.UserRole):
            return
        menu = QtWidgets.QMenu(self.tasks_list)
        done = bool((item.data(TASK_ROW_ROLE) or {}).get("completed"))
        toggle = menu.addAction("Reopen task" if done else "Mark as done")
        remove = menu.addAction("Delete task")
        chosen = menu.exec(self.tasks_list.viewport().mapToGlobal(pos))
        if chosen is toggle:
            self._toggle_task_item(item)
        elif chosen is remove:
            self._remove_task_item(item)

    def _toggle_task_item(self, item):
        task_id = item.data(Qt.UserRole) if item is not None else None
        if not task_id:
            return
        life_service.toggle_task(self.base_dir, task_id)
        self._refresh_tasks()
        self._refresh_overview()

    def _remove_task_item(self, item):
        task_id = item.data(Qt.UserRole) if item is not None else None
        if not task_id:
            return
        life_service.remove_task(self.base_dir, task_id)
        self._refresh_tasks()
        self._refresh_overview()

    def _add_task(self):
        title = self.ed_task_title.text().strip()
        if not title:
            return
        life_service.add_task(self.base_dir, title, bucket=self.cmb_task_bucket.currentText())
        self.ed_task_title.clear()
        self._refresh_tasks()
        self._refresh_overview()

    def _toggle_task(self):
        self._toggle_task_item(self.tasks_list.currentItem())

    def _remove_task(self):
        self._remove_task_item(self.tasks_list.currentItem())
