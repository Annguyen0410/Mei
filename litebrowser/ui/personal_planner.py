"""Study planner page for the personal window (R4 extraction).

Moved verbatim; ``PersonalWindow`` mixes this in, so the public API is unchanged.
"""
from litebrowser.services import link_service, personal_plan, study_session
from litebrowser.ui.dialogs.common import ghost_button, icon_button, primary_button
from litebrowser.qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
QDate = QtCore.QDate
Qt = QtCore.Qt
QColor = QtGui.QColor
QComboBox = QtWidgets.QComboBox
QDateEdit = QtWidgets.QDateEdit
QDialog = QtWidgets.QDialog
QFrame = QtWidgets.QFrame
QGridLayout = QtWidgets.QGridLayout
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QScrollArea = QtWidgets.QScrollArea
QSpinBox = QtWidgets.QSpinBox
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.services import (study_flow)
from litebrowser.core import app_version
from litebrowser.ui import components
from litebrowser.ui.personal_widgets import (PlannerDayList, _BlockDialog, _CourseDialog, _MinuteTimeSpin, install_mei_calendar)


class PlannerPageMixin:
    """The study planner page: weeks, courses, blocks, items."""

    def _build_plan_page(self):
        """Build the weekly student planner surface on the shared plan schema."""
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(12, 10, 12, 12)
        l.setSpacing(6)
        header = QHBoxLayout()
        header.addWidget(
            components.page_header(
                "Weekly Plan",
                "A paper planner for the week: deadlines, blocks, and the study loop",
                kicker="Planner",
            ),
            1,
        )
        self.btn_plan_prev = QPushButton("‹")
        self.btn_plan_prev.setToolTip("Previous week")
        self.btn_plan_today = QPushButton("Today")
        self.btn_plan_next = QPushButton("›")
        self.lbl_plan_week = QLabel("")
        self.lbl_plan_week.setObjectName("PlanWeek")
        self.btn_plan_settings = QPushButton("⚙ Semester")
        self.btn_plan_settings.setToolTip(
            "Semester name and dates — the planner keeps its term settings in the plan store"
        )
        self.btn_plan_settings.clicked.connect(self._edit_plan_settings)
        header.addWidget(self.btn_plan_settings)
        l.addLayout(header)

        # Week navigation gets its own quiet strip: the header says where you
        # are, this says which week you are looking at.  Keeping them apart is
        # what stops a date field from being clipped by five neighbours.
        week_strip = QFrame()
        week_strip.setObjectName("PlanToolbar")
        week_layout = QHBoxLayout(week_strip)
        week_layout.setContentsMargins(8, 4, 8, 4)
        week_layout.setSpacing(6)
        week_layout.addWidget(self.btn_plan_prev)
        week_layout.addWidget(self.btn_plan_today)
        week_layout.addWidget(self.btn_plan_next)
        week_layout.addWidget(self.lbl_plan_week)
        week_layout.addStretch(1)
        l.addWidget(week_strip)

        form_frame = QFrame()
        form_frame.setObjectName("PlanToolbar")
        form = QHBoxLayout(form_frame)
        form.setContentsMargins(8, 6, 8, 6)
        form.setSpacing(7)
        self.ed_plan_title = QLineEdit()
        self.ed_plan_title.setPlaceholderText("New assignment or task...")
        self.cmb_plan_kind = QComboBox()
        self.cmb_plan_kind.addItems(["task", "assignment", "exam", "project", "study"])
        self.ed_plan_date = QDateEdit(QDate.currentDate())
        self.ed_plan_date.setCalendarPopup(True)
        self.ed_plan_date.setDisplayFormat("yyyy-MM-dd")
        self.ed_plan_date.setToolTip("The day this item appears in the weekly planner")
        self.ed_plan_due = QDateEdit(QDate.currentDate())
        self.ed_plan_due.setCalendarPopup(True)
        self.ed_plan_due.setDisplayFormat("yyyy-MM-dd")
        self.ed_plan_due.setToolTip("The deadline; it follows the planned date until you edit it")
        self._planner_due_follows_schedule = True
        self.ed_plan_date.dateChanged.connect(self._planner_sync_due_date)
        self.ed_plan_due.dateChanged.connect(self._planner_due_date_edited)
        # Themed calendar on both date fields: Monday-first, quiet weekends,
        # and a popup that keeps its whole grid (the stock one cropped the
        # last week row under the themed fonts).
        install_mei_calendar(self.ed_plan_date, self.base_dir)
        install_mei_calendar(self.ed_plan_due, self.base_dir)
        self.cmb_plan_priority = QComboBox()
        self.cmb_plan_priority.addItems(["low", "medium", "high", "urgent"])
        self.cmb_plan_course = QComboBox()
        self.cmb_plan_course.setToolTip("Tag the item with the course it belongs to")
        self.spin_plan_duration = QSpinBox()
        self.spin_plan_duration.setRange(5, 1440)
        self.spin_plan_duration.setValue(personal_plan.DEFAULT_DURATION_MINUTES)
        self.spin_plan_duration.setSuffix(" min")
        # The form row is mostly fields; the two row chores are glyphs now, so
        # the only filled control in it is the one that creates the item.
        self.btn_plan_add = primary_button("Add item")
        self.btn_plan_add.setToolTip("Create the item and show it on its planned day")
        self.btn_plan_delete = icon_button("🗑", "Delete the selected planner item or focus block")
        self.btn_plan_study = ghost_button("Study")
        self.btn_plan_study.setToolTip(
            "Pour a focus session for the selected item or block; the minutes are credited back"
        )
        form.addWidget(self.ed_plan_title, 2)
        self.ed_plan_title.setMinimumWidth(120)
        self.ed_plan_date.setAccessibleName("Planned date")
        # Date fields carry a calendar button; without a floor the form squeezed
        # the year out of "2026-09-30" at 1440px. The floor is measured from the
        # date font plus the native calendar button, so a DPI or font change
        # moves it with the text instead of leaving a magic width behind.
        # The editor field is laid out inside the widget minus the native
        # calendar button, so the floor is the real date string plus that
        # button and the field's own margins (a fixed 122 clipped the last
        # digit at 1200px).
        sample = self.ed_plan_date.date().toString(self.ed_plan_date.displayFormat())
        date_text = self.ed_plan_date.fontMetrics().horizontalAdvance(sample)
        self.ed_plan_date.setMinimumWidth(date_text + 72)
        self.ed_plan_due.setMinimumWidth(date_text + 72)
        form.addWidget(QLabel("On"))
        form.addWidget(self.ed_plan_date)
        self.btn_plan_details = components.chip("Details ▾", checkable=True, checked=False)
        form.addWidget(self.btn_plan_details)
        form.addWidget(self.btn_plan_add)
        form.addWidget(self.btn_plan_study)
        form.addWidget(self.btn_plan_delete)
        l.addWidget(form_frame)
        self._plan_details = QWidget()
        detail_grid = QGridLayout(self._plan_details)
        detail_grid.setContentsMargins(0, 0, 0, 0)
        for index, (label, control) in enumerate((("Type", self.cmb_plan_kind), ("Deadline", self.ed_plan_due), ("Priority", self.cmb_plan_priority), ("Course", self.cmb_plan_course), ("Duration", self.spin_plan_duration))):
            row_index, col = index // 3, (index % 3) * 2
            control.setAccessibleName(label)
            control.setMinimumWidth(0)
            detail_grid.addWidget(QLabel(label), row_index, col)
            detail_grid.addWidget(control, row_index, col + 1)
        self._plan_details.hide()
        self.btn_plan_details.toggled.connect(self._plan_details.setVisible)
        l.addWidget(self._plan_details)
        self.btn_plan_setup = components.chip("Focus blocks & courses ▾", checkable=True, checked=False)
        l.addWidget(self.btn_plan_setup, 0, Qt.AlignLeft)
        self._plan_setup = QWidget()
        setup_layout = QVBoxLayout(self._plan_setup)
        setup_layout.setContentsMargins(0, 0, 0, 0)
        self._plan_setup.hide()
        self.btn_plan_setup.toggled.connect(self._plan_setup.setVisible)
        l.addWidget(self._plan_setup)
        block_form = QGridLayout()
        self.ed_plan_block_title = QLineEdit()
        self.ed_plan_block_title.setPlaceholderText("Study block title...")
        self.spin_plan_block_start = _MinuteTimeSpin()
        self.spin_plan_block_start.setRange(0, 1439)
        self.spin_plan_block_start.setValue(9 * 60)
        self.spin_plan_block_start.setSingleStep(15)
        self.spin_plan_block_start.setAccessibleName("Focus block start time")
        self.spin_plan_block_duration = QSpinBox()
        self.spin_plan_block_duration.setRange(5, 1440)
        self.spin_plan_block_duration.setValue(50)
        self.spin_plan_block_duration.setSuffix(" block min")
        self.cmb_plan_block_course = QComboBox()
        self.cmb_plan_block_course.setToolTip("Optional course for this focus block")
        self.btn_plan_add_block = ghost_button("Add time block")
        self.btn_plan_add_block.setToolTip("Add a focused study block to the selected planned day")
        block_form.addWidget(self.ed_plan_block_title, 0, 0, 1, 5)
        block_form.addWidget(QLabel("Start"), 1, 0)
        block_form.addWidget(self.spin_plan_block_start, 1, 1)
        block_form.addWidget(QLabel("Duration"), 1, 2)
        block_form.addWidget(self.spin_plan_block_duration, 1, 3)
        block_form.addWidget(self.cmb_plan_block_course, 1, 4)
        block_form.addWidget(self.btn_plan_add_block, 0, 5, 2, 1)
        setup_layout.addLayout(block_form)

        courses_card = QFrame()
        courses_card.setObjectName("SectionCard")
        courses_layout = QVBoxLayout(courses_card)
        courses_layout.setContentsMargins(8, 6, 8, 6)
        courses_layout.setSpacing(4)
        courses_header = QHBoxLayout()
        courses_header.addWidget(
            components.section_header("Courses", "Optional subjects for your study plan"), 1
        )
        self.btn_plan_course_add = ghost_button("＋ Course", "Add a course to plan items against")
        self.btn_plan_course_edit = icon_button("✎", "Edit the selected course")
        self.btn_plan_course_delete = icon_button(
            "🗑", "Delete the selected course; its items are kept, just detached"
        )
        courses_header.addWidget(self.btn_plan_course_add)
        courses_header.addWidget(self.btn_plan_course_edit)
        courses_header.addWidget(self.btn_plan_course_delete)
        courses_layout.addLayout(courses_header)
        self.plan_courses_list = QListWidget()
        self.plan_courses_list.setObjectName("CafeList")
        self.plan_courses_list.setMaximumHeight(72)
        self.plan_courses_list.setToolTip("Double-click a course to edit it")
        courses_layout.addWidget(self.plan_courses_list)
        setup_layout.addWidget(courses_card)

        self.lbl_plan_guide = QLabel(
            "Tick to complete · drag to reschedule · double-click a focus block to edit"
        )
        self.lbl_plan_guide.setObjectName("MutedLabel")
        self.lbl_plan_guide.setWordWrap(True)
        # The manual line reads better as a tooltip than as another paragraph;
        # it explains the columns, so it lives on them.
        self.lbl_plan_guide.setVisible(False)
        self.lbl_plan_study = QLabel("")
        self.lbl_plan_study.setObjectName("MutedLabel")
        self.lbl_plan_study.setWordWrap(True)
        l.addWidget(self.lbl_plan_study)
        self.lbl_plan_summary = QLabel("")
        self.lbl_plan_summary.setObjectName("MutedLabel")
        l.addWidget(self.lbl_plan_summary)
        self.plan_columns_wrap = QWidget()
        self.plan_columns_wrap.setToolTip(
            "Tick to complete · drag to reschedule · double-click a focus block to edit"
        )
        columns = QHBoxLayout(self.plan_columns_wrap)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(5)
        self.plan_day_lists = {}
        for offset in range(7):
            card = QFrame()
            card.setObjectName("PlanColumn")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(0, 0, 0, 0)
            card_layout.setSpacing(6)
            day_label = QLabel("")
            day_label.setObjectName("PlanDayHead")
            day_label.setAlignment(Qt.AlignCenter)
            day_list = PlannerDayList(self, "", card)
            day_list.setObjectName("CafeList")
            day_list.itemClicked.connect(self._planner_item_clicked)
            day_list.itemDoubleClicked.connect(self._planner_edit_clicked)
            day_body = QFrame()
            day_body.setObjectName("PlanColumnBody")
            day_body_layout = QVBoxLayout(day_body)
            day_body_layout.setContentsMargins(4, 4, 4, 4)
            day_body_layout.setSpacing(0)
            day_body_layout.addWidget(day_list, 1)
            card_layout.addWidget(day_label)
            card_layout.addWidget(day_body, 1)
            card.setMinimumWidth(128)
            columns.addWidget(card, 1)
            self.plan_day_lists[offset] = (day_label, day_list)
        self.plan_scroll = QScrollArea()
        self.plan_scroll.setWidget(self.plan_columns_wrap)
        self.plan_scroll.setWidgetResizable(True)
        self.plan_scroll.setFrameShape(QFrame.NoFrame)
        self.plan_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        l.addWidget(self.plan_scroll, 1)

        self._planner_week_start = personal_plan.week_key()
        self._planner_drag_item_id = ""
        self._planner_drag_source_day = ""
        self.btn_plan_prev.clicked.connect(lambda: self._shift_planner_week(-7))
        self.btn_plan_today.clicked.connect(self._planner_today)
        self.btn_plan_next.clicked.connect(lambda: self._shift_planner_week(7))
        self.btn_plan_add.clicked.connect(self._planner_add_item)
        self.btn_plan_add_block.clicked.connect(self._planner_add_block)
        self.btn_plan_delete.clicked.connect(self._planner_delete_selected)
        self.btn_plan_study.clicked.connect(self._planner_study_selected)
        self.btn_plan_course_add.clicked.connect(self._planner_add_course)
        self.btn_plan_course_edit.clicked.connect(self._planner_edit_course)
        self.btn_plan_course_delete.clicked.connect(self._planner_delete_course)
        self.plan_courses_list.itemDoubleClicked.connect(lambda _row: self._planner_edit_course())
        self._refresh_plan()
        return w

    def _planner_due_date_edited(self, _date):
        self._planner_due_follows_schedule = False

    def _planner_sync_due_date(self, scheduled_date):
        if not self._planner_due_follows_schedule:
            return
        self.ed_plan_due.blockSignals(True)
        self.ed_plan_due.setDate(scheduled_date)
        self.ed_plan_due.blockSignals(False)

    def _shift_planner_week(self, days: int):
        anchor = QDate.fromString(self._planner_week_start, "yyyy-MM-dd").addDays(days)
        self._planner_week_start = personal_plan.week_key(anchor.toString("yyyy-MM-dd"))
        self._refresh_plan()

    def _planner_today(self):
        self._planner_week_start = personal_plan.week_key()
        self._refresh_plan()

    def _reset_planner_form_dates(self):
        """The quick-add row always lands on today.

        The date fields are ephemeral — the "New assignment or task..." row —
        so coming back to the planner shows the current day unless something
        is being typed. The picker used to open wherever the last spin of its
        year spinner left it (a year ahead), and read as "next year".
        """
        if self.ed_plan_title.text().strip():
            return  # mid-edit: leave the picked dates alone
        today = QDate.currentDate()
        self.ed_plan_date.setDate(today)
        self._planner_due_follows_schedule = True
        self._planner_sync_due_date(today)

    def _planner_add_item(self):
        title = self.ed_plan_title.text().strip()
        if not title:
            return
        scheduled = self.ed_plan_date.date().toString("yyyy-MM-dd")
        due = self.ed_plan_due.date().toString("yyyy-MM-dd")
        course = self._planner_course_fields(self.cmb_plan_course)
        try:
            personal_plan.create_item(
                self.base_dir,
                title,
                kind=self.cmb_plan_kind.currentText(),
                scheduled_date=scheduled,
                due_date=due,
                priority=self.cmb_plan_priority.currentText(),
                category=course["category"],
                course_id=course["course_id"],
                duration_minutes=self.spin_plan_duration.value(),
            )
        except ValueError:
            return
        self.ed_plan_title.clear()
        self._planner_due_follows_schedule = True
        self._planner_sync_due_date(self.ed_plan_date.date())
        self._refresh_plan()
        self._refresh_overview()

    def _planner_add_block(self):
        title = self.ed_plan_block_title.text().strip()
        if not title:
            return
        course = self._planner_course_fields(self.cmb_plan_block_course)
        try:
            personal_plan.create_time_block(
                self.base_dir,
                title,
                self.ed_plan_date.date().toString("yyyy-MM-dd"),
                self.spin_plan_block_start.value(),
                duration_minutes=self.spin_plan_block_duration.value(),
                course_id=course["course_id"],
                color=course["color"],
            )
        except ValueError:
            return
        self.ed_plan_block_title.clear()
        self._refresh_plan()

    def _planner_drop_item(self, item_id: str, day_key: str) -> bool:
        item = personal_plan.update_item(self.base_dir, item_id, scheduled_date=day_key)
        if item is None:
            return False
        self._refresh_plan()
        self._refresh_overview()
        return True

    def _planner_selected_id(self) -> str:
        for _label, day_list in self.plan_day_lists.values():
            row = day_list.currentItem()
            if row is not None:
                return str(row.data(Qt.UserRole) or "")
        return ""

    def _planner_study_selected(self):
        """Start a study pour from the selected item/block (minutes get credited)."""
        selected_id = self._planner_selected_id()
        if not selected_id:
            QMessageBox.information(self, "Study", "Select a planner item or focus block first.")
            return
        if selected_id.startswith("block:"):
            session = study_session.start_for_block(self.base_dir, selected_id[6:])
        else:
            session = study_session.start_for_item(self.base_dir, selected_id)
        if session is None:
            return
        self._refresh_plan()

    def _planner_delete_selected(self):
        selected_id = self._planner_selected_id()
        if not selected_id:
            return
        if selected_id.startswith("block:"):
            deleted = personal_plan.delete_time_block(self.base_dir, selected_id[6:])
        else:
            deleted = personal_plan.delete_item(self.base_dir, selected_id)
        if deleted:
            self._refresh_plan()
            self._refresh_overview()

    def _planner_edit_clicked(self, row: QListWidgetItem):
        entry_id = str(row.data(Qt.UserRole) or "")
        if entry_id.startswith("block:"):
            self._planner_edit_block(entry_id[6:])

    def _planner_edit_block(self, block_id: str):
        plan = personal_plan.load_plan(self.base_dir)
        block = next((entry for entry in plan["time_blocks"] if entry.get("id") == block_id), None)
        if block is None:
            return
        dialog = _BlockDialog(self, block, plan["courses"])
        if dialog.exec_() != QDialog.Accepted:
            return
        values = dialog.values()
        if not values["title"]:
            return
        personal_plan.update_time_block(self.base_dir, block_id, **values)
        self._refresh_plan()

    def _planner_course_fields(self, combo: QComboBox) -> dict:
        """Course picker -> the fields create_item/create_time_block want."""
        course_id = combo.currentData() or ""
        for course in personal_plan.load_plan(self.base_dir)["courses"]:
            if course.get("id") == course_id:
                return {
                    "course_id": course_id,
                    "color": course.get("color") or "#c39d63",
                    "category": course.get("name") or "General",
                }
        return {"course_id": "", "color": "#c39d63", "category": "General"}

    def _refresh_plan_courses(self, courses: list):
        if not hasattr(self, "plan_courses_list"):
            return
        self.plan_courses_list.clear()
        for course in courses:
            label = course.get("name", "")
            if course.get("code"):
                label += f" · {course['code']}"
            row = QListWidgetItem(label)
            row.setData(Qt.UserRole, course.get("id", ""))
            if course.get("color"):
                row.setForeground(QColor(course["color"]))
            self.plan_courses_list.addItem(row)
        for combo in (self.cmb_plan_course, self.cmb_plan_block_course):
            keep = combo.currentData() or ""
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("— No course —", "")
            for course in courses:
                combo.addItem(course.get("name", ""), course.get("id", ""))
            index = combo.findData(keep)
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.blockSignals(False)

    def _selected_course(self):
        row = self.plan_courses_list.currentItem()
        course_id = str(row.data(Qt.UserRole) or "") if row is not None else ""
        if not course_id:
            return None
        return next(
            (
                course
                for course in personal_plan.load_plan(self.base_dir)["courses"]
                if course.get("id") == course_id
            ),
            None,
        )

    def _planner_add_course(self):
        dialog = _CourseDialog(self)
        if dialog.exec_() != QDialog.Accepted:
            return
        values = dialog.values()
        if not values["name"]:
            return
        personal_plan.create_course(
            self.base_dir,
            values["name"],
            code=values["code"],
            color=values["color"],
            schedule=values["schedule"],
            credits=values["credits"],
        )
        self._refresh_plan()
        self._refresh_overview()

    def _planner_edit_course(self):
        course = self._selected_course()
        if course is None:
            QMessageBox.information(self, "Courses", "Select a course first.")
            return
        dialog = _CourseDialog(self, course)
        if dialog.exec_() != QDialog.Accepted:
            return
        values = dialog.values()
        if not values["name"]:
            return
        personal_plan.update_course(self.base_dir, course["id"], **values)
        self._refresh_plan()

    def _planner_delete_course(self):
        course = self._selected_course()
        if course is None:
            QMessageBox.information(self, "Courses", "Select a course first.")
            return
        confirm = QMessageBox.question(
            self,
            "Delete course",
            f"Delete “{course.get('name', '')}”?\n\nIts items and time blocks are kept — they are just detached.",
            QMessageBox.Yes | QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        personal_plan.delete_course(self.base_dir, course["id"])
        self._refresh_plan()
        self._refresh_overview()

    def _planner_item_clicked(self, row: QListWidgetItem):
        item_id = row.data(Qt.UserRole)
        if not item_id or str(item_id).startswith("block:"):
            return
        item = personal_plan.load_plan(self.base_dir)
        current = next((entry for entry in item["items"] if entry.get("id") == item_id), None)
        if current is None:
            return
        if row.checkState() == Qt.Checked:
            personal_plan.complete_item(self.base_dir, item_id, True)
        elif current.get("completed"):
            personal_plan.complete_item(self.base_dir, item_id, False)
        self._refresh_plan()
        self._refresh_overview()

    def _edit_plan_settings(self):
        """Term settings for the planner: name plus the dates the weeks are read against."""
        semester = personal_plan.load_plan(self.base_dir).get("semester") or {}
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Semester settings - {app_version.APP_NAME}")
        if hasattr(self, "_dialog_stylesheet"):
            dialog.setStyleSheet(self._dialog_stylesheet())
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Semester name"))
        ed_name = QLineEdit(semester.get("name", ""))
        ed_name.setPlaceholderText("HK1 2026-2027")
        layout.addWidget(ed_name)
        editors = []
        for label, key in (("Start date", "start_date"), ("End date", "end_date")):
            layout.addWidget(QLabel(label))
            editor = QDateEdit(QDate.currentDate())
            editor.setCalendarPopup(True)
            editor.setDisplayFormat("yyyy-MM-dd")
            install_mei_calendar(editor, self.base_dir)
            parsed = QDate.fromString(semester.get(key, ""), "yyyy-MM-dd")
            if parsed.isValid():
                editor.setDate(parsed)
            layout.addWidget(editor)
            editors.append(editor)
        row = QHBoxLayout()
        row.addStretch(1)
        btn_cancel = QPushButton("Cancel")
        btn_save = QPushButton("Save")
        btn_save.setObjectName("TopAccentButton")
        btn_cancel.clicked.connect(dialog.reject)
        btn_save.clicked.connect(dialog.accept)
        row.addWidget(btn_cancel)
        row.addWidget(btn_save)
        layout.addLayout(row)
        if dialog.exec_() != QDialog.Accepted:
            return
        name = ed_name.text().strip()
        if not name:
            QMessageBox.warning(self, "Semester", "Give the semester a name first.")
            return
        personal_plan.update_plan_settings(
            self.base_dir,
            semester={
                "name": name,
                "start_date": editors[0].date().toString("yyyy-MM-dd"),
                "end_date": editors[1].date().toString("yyyy-MM-dd"),
            },
        )
        self._refresh_plan()
        self._flash(f"Semester set — {name}")

    def _refresh_plan(self):
        if not hasattr(self, "plan_day_lists"):
            return
        credited = study_session.credit_pending(self.base_dir)
        week = personal_plan.items_for_week(self.base_dir, self._planner_week_start)
        self._refresh_plan_courses(week["courses"])
        start = QDate.fromString(week["week_start"], "yyyy-MM-dd")
        end = QDate.fromString(week["week_end"], "yyyy-MM-dd")
        if start.year() == end.year() and start.month() == end.month():
            week_range = f"{start.day()} – {end.day()} {start.toString('MMMM yyyy')}"
        elif start.year() == end.year():
            week_range = f"{start.day()} {start.toString('MMM')} – {end.day()} {end.toString('MMM yyyy')}"
        else:
            week_range = f"{start.toString('d MMM yyyy')} – {end.toString('d MMM yyyy')}"
        self.lbl_plan_week.setText(week_range)
        # The term settings are part of the plan store, so the button that opens
        # them also reports them (with no name set it stays a plain invitation).
        semester_name = (personal_plan.load_plan(self.base_dir).get("semester") or {}).get("name", "")
        self.btn_plan_settings.setText(semester_name if semester_name else "Semester")
        completed = sum(1 for item in week["items"] if item.get("completed"))
        planned = len(week["items"])
        blocks = len(week["time_blocks"])
        if not (planned or completed or blocks):
            # Zero is a sentence, not three of them.
            self.lbl_plan_summary.setText("Nothing planned yet.")
        else:
            self.lbl_plan_summary.setText(
                f"{planned} planned item{'s' if planned != 1 else ''} · "
                f"{completed} completed · "
                f"{blocks} focus block{'s' if blocks != 1 else ''}"
            )
        for offset, (day_label, day_list) in self.plan_day_lists.items():
            day = start.addDays(offset)
            day_key = day.toString("yyyy-MM-dd")
            day_label.setText(day.toString("ddd") + "\n" + day.toString("dd MMM"))
            day_list.day_key = day_key
            day_list.clear()
        course_names = {course.get("id"): course.get("name") for course in week["courses"]}
        course_colors = {course.get("id"): course.get("color", "") for course in week["courses"]}
        link_counts: dict[str, int] = {}
        for link in link_service.load_links(self.base_dir):
            for entity_type, entity_id in (
                (link["from_type"], link["from_id"]),
                (link["to_type"], link["to_id"]),
            ):
                if entity_type == "planner_item":
                    link_counts[entity_id] = link_counts.get(entity_id, 0) + 1
        for item in week["items"]:
            day_key = item.get("scheduled_date") or item.get("due_date") or ""
            if not (week["week_start"] <= day_key <= week["week_end"]):
                day_key = item.get("due_date") or item.get("scheduled_date") or ""
            offset = start.daysTo(QDate.fromString(day_key, "yyyy-MM-dd"))
            if offset not in self.plan_day_lists:
                continue
            label = f"[{item.get('kind', 'task')}] {item.get('title', '')}"
            if course_names.get(item.get("course_id")):
                label = "● " + label
            row = QListWidgetItem(label)
            row.setData(Qt.UserRole, item.get("id", ""))
            row.setFlags(row.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
            row.setCheckState(Qt.Checked if item.get("completed") else Qt.Unchecked)
            if course_colors.get(item.get("course_id")):
                row.setForeground(QColor(course_colors[item.get("course_id")]))
            course = course_names.get(item.get("course_id"))
            details = f"{item.get('priority', 'medium')} · {item.get('category', 'General')}"
            if course:
                details += f" · {course}"
            if item.get("due_date"):
                details += f" · due {item['due_date']}"
            if int(item.get("studied_minutes", 0) or 0):
                details += f" · studied {item['studied_minutes']}m"
            if link_counts.get(item.get("id", "")):
                details += f" · 🔗 {link_counts[item['id']]}"
            row.setToolTip(details)
            self.plan_day_lists[offset][1].addItem(row)
        blocks_by_day = {}
        for block in week["time_blocks"]:
            blocks_by_day.setdefault(block.get("date"), []).append(block)
        for day_key, blocks in blocks_by_day.items():
            offset = start.daysTo(QDate.fromString(day_key, "yyyy-MM-dd"))
            if offset not in self.plan_day_lists:
                continue
            day_list = self.plan_day_lists[offset][1]
            for block in blocks:
                row = QListWidgetItem(f"◷ {block.get('title', '')} · {block.get('duration_minutes', 0)}m")
                row.setData(Qt.UserRole, f"block:{block.get('id', '')}")
                row.setFlags(Qt.ItemIsEnabled)
                row.setToolTip("Focus block — double-click to edit")
                if course_colors.get(block.get("course_id")):
                    row.setForeground(QColor(course_colors[block.get("course_id")]))
                day_list.addItem(row)
        # A quiet day still says so: seven tall blank slabs read as a rendering
        # failure rather than a week with room in it.
        for _label, day_list in self.plan_day_lists.values():
            if day_list.count() == 0:
                # A quiet day says so in one short line, never a tall blank
                # slab that reads like a rendering failure.
                day_list.addItem(components.hint_list_item("Nothing planned", "·"))

        active = study_session.active_session(self.base_dir)
        # Only when a pour is live or was just credited does the planner ask the
        # loop what comes next (build_flow reads every store; not a hot-path call).
        hint = ""
        if active["running"] or credited["credited"]:
            action = study_flow.build_flow(self.base_dir).get("next") or {}
            if action and action.get("step") != "study":
                hint = f" · next: {action.get('label', '')}"
        if active["running"]:
            remaining = int(active.get("remaining", 0) or 0)
            clock = f"{remaining // 60}m {remaining % 60:02d}s"
            item = active.get("item") or {}
            target = f" “{item.get('title', '')}”" if item else ""
            self.lbl_plan_study.setText(
                f"▶ Studying{target} — {clock} left · {active['cards_due']} card(s) due{hint}"
            )
        elif credited["credited"]:
            self.lbl_plan_study.setText(
                f"✓ Study credited — {credited['minutes']} min · {credited['cards_due']} card(s) "
                f"due{hint} (open Review with /review)"
            )
        else:
            self.lbl_plan_study.setText("")
