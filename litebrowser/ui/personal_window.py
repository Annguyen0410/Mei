"""PersonalWindow: the Personal Hub workspace.

Nine pages (Overview, Weekly Plan, Notes, Tasks, Review, Calendar, Boards, Files, Sites)
sit in a QStackedWidget behind a navigation rail. The rail lives in a
QSplitter so it can be dragged wider/narrower AND collapsed with one click on
the divider (the same feel as the browser sidebar divider).

The Review page is a browsable flashcard deck (SM-2 scheduling); the Sites
page can show user-added sites only, or also the bundled project apps
(``Include bundled sites`` toggle, persisted in prefs).
"""
import os
import time

from PyQt5.QtCore import (
    QEvent,
    Qt,
    QTimer,
)
from PyQt5.QtGui import (
    QIcon,
)
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from litebrowser.qt import QtWidgets

QGridLayout = QtWidgets.QGridLayout

from litebrowser.core import app_paths, app_version, prefs
from litebrowser.services import (
    life_service,
    personal_plan,
    tab_sets,
)
from litebrowser.ui import components, theme, win_titlebar
from litebrowser.ui.personal_watcher import NotesWatcherMixin
from litebrowser.ui.personal_overview import OverviewPageMixin
from litebrowser.ui.personal_notes import NotesPageMixin
from litebrowser.ui.personal_review import ReviewPageMixin
from litebrowser.ui.personal_planner import PlannerPageMixin
from litebrowser.ui.personal_tasks import TasksPageMixin
from litebrowser.ui.personal_calendar import CalendarPageMixin
from PyQt5.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox  # noqa: F401  monkeypatch surface kept for tests (class patches + reads)
from litebrowser.ui.personal_boards import BoardsPageMixin
from litebrowser.ui.personal_files import FilesPageMixin
from litebrowser.ui.personal_sites import SitesPageMixin
from litebrowser.ui.personal_support import (  # noqa: F401  facade re-exports
    MAX_NOTE_WATCH_DIRS,
    NEURAL_GRAPH_MAX_NOTES,
    NOTE_FONT_DEFAULT,
    NOTE_FONT_SIZES,
    NOTE_ID_ROLE,
    NOTE_MEASURE_MAX,
    _board_row_payload,
    _color_dot,
    _count_label,
    _friendly_age,
    _format_ts,
    _log,
    _note_preview,
    _note_row_payload,
    _note_word_count,
    _repolish,
    stats_text,
)
from litebrowser.ui.personal_widgets import (  # noqa: F401  facade re-exports
    BOARD_ROW_ROLE,
    NOTE_ROW_ROLE,
    WIKILINK_RE,
    BoardRowDelegate,
    CategoryDropList,
    EdgeItem,
    FlowLayout,
    MeiNotesList,
    NeuralGraphWidget,
    NoteRowDelegate,
    PlannerDayList,
    StickyCardItem,
    WikiLinkHighlighter,
    _BlockDialog,
    _CourseDialog,
    _MinuteTimeSpin,
    _is_dark_palette,
    _option_is_selected,
    _text_width,
)


















# Writing sizes in CSS pixels, matching the textSize rules in the stylesheet so
# the Tools row control actually moves the editor (see _apply_note_font_size).

# The note id stays on Qt.UserRole (drag-reorder, deep links and the category
# drop target all read it); the rendered row payload travels beside it.
# Same split for boards: the id stays on UserRole for deep links and tests,
# the rendered row payload travels beside it.
# Reading measure: a comfortable line of prose, in pixels.







































class PersonalWindow(NotesWatcherMixin, OverviewPageMixin, NotesPageMixin, ReviewPageMixin, PlannerPageMixin, TasksPageMixin, CalendarPageMixin, BoardsPageMixin, FilesPageMixin, SitesPageMixin, QMainWindow):
    def __init__(self, base_dir: str, app_dir: str = None, embedded: bool = False):
        super().__init__()
        self.base_dir = prefs.ensure_profile_layout(base_dir)
        self.profile_dir = self.base_dir
        self.app_dir = app_dir or app_paths.project_root()
        self.embedded = embedded
        self.current_note_id = None
        self.current_note_category = "General"
        self._note_title = ""
        self._note_dirty = False
        self._suppress_note_dirty = False
        self.current_board_id = None
        self._site_preview_on = False
        self._nav_collapsed = False
        self._drag_note_ids = []
        self._current_note_image_path = ""
        self._note_find_matches = []
        self.setWindowTitle(f"Personal Hub - {app_version.APP_NAME}")
        self.setWindowIcon(QIcon(os.path.join(self.app_dir, "icon.png")))
        self.resize(1160, 760)
        self.setMinimumSize(0 if embedded else 900, 0 if embedded else 620)
        if not self.embedded:
            win_titlebar.apply_dark_titlebar(self, enabled=True)

        root = QWidget()
        root.setObjectName("PersonalWorkspace")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        nav = QWidget()
        nav.setObjectName("LeftRail")
        nav_layout = QVBoxLayout(nav)
        nav_layout.setContentsMargins(8, 10, 8, 10)
        nav_layout.setSpacing(3)
        self.btn_nav_toggle = QPushButton("≪")
        self.btn_nav_toggle.setCheckable(True)
        self.btn_nav_toggle.setToolTip("Collapse / expand the sidebar")
        self.btn_nav_toggle.setObjectName("NavToggle")
        nav_layout.addWidget(self.btn_nav_toggle, 0, Qt.AlignRight)
        # The rail names the room without spending a hero block on it: one
        # serif line, one muted hint, then the shelf of pages.
        self.nav_header = QWidget()
        self.nav_header.setObjectName("RailBrandWrap")
        nav_head_layout = QVBoxLayout(self.nav_header)
        nav_head_layout.setContentsMargins(8, 0, 6, 4)
        nav_head_layout.setSpacing(0)
        nav_title = QLabel("Personal")
        nav_title.setObjectName("RailBrand")
        nav_head_layout.addWidget(nav_title)
        nav_hint = QLabel("Notes, plan, cards, calendar")
        nav_hint.setObjectName("RailProfile")
        nav_hint.setWordWrap(True)
        nav_head_layout.addWidget(nav_hint)
        nav_layout.addWidget(self.nav_header)
        self.nav_buttons = {}
        for key, label, glyph in (
            ("overview", "Overview", "◧"),
            ("notes", "Notes", "✎"),
            ("plan", "Weekly Plan", "▦"),
            ("tasks", "Tasks", "✓"),
            ("review", "Review", "⇄"),
            ("calendar", "Calendar", "◷"),
            ("boards", "Boards", "◌"),
            ("files", "Files", "▤"),
            ("sites", "Sites", "↗"),
        ):
            button = components.nav_button(label, glyph)
            button.clicked.connect(lambda checked, item=key: self._switch_page(item))
            self.nav_buttons[key] = button
            nav_layout.addWidget(button)
        nav_layout.addStretch(1)
        # Session controls are housekeeping, not destinations: quiet links at
        # the foot of the shelf instead of two filled buttons.
        self.btn_save_set = QPushButton("Save session")
        self.btn_save_set.setObjectName("QuietButton")
        self.btn_save_set.setToolTip("Save the current Personal session state")
        self.btn_set_root = QPushButton("Set root…")
        self.btn_set_root.setObjectName("QuietButton")
        self.btn_set_root.setToolTip("Choose the folder that stores personal data")
        nav_layout.addWidget(self.btn_save_set)
        nav_layout.addWidget(self.btn_set_root)
        # The nav rail lives in a splitter so it is both resizable by dragging
        # the divider and collapsible (click the divider, or the « button).
        # The stack ignores horizontal size hints on purpose: the Boards/Notes
        # pages hint ~1340px wide, which otherwise locks the divider shut (the
        # stack would refuse to shrink and the rail could never widen).
        self.nav_splitter = QSplitter(Qt.Horizontal)
        self.nav_splitter.setChildrenCollapsible(False)
        self.nav_splitter.setHandleWidth(8)
        layout.addWidget(self.nav_splitter)
        self.nav_splitter.addWidget(nav)
        self.btn_nav_toggle.toggled.connect(self._toggle_nav_collapse)

        self.stack = QStackedWidget()
        # Ignore the pages' (large) horizontal minimum hints — the boards/notes
        # pages hint ~1340px, which otherwise locks the divider: the nav could
        # never widen because the stack refused to shrink. Content pages stay
        # fully usable; they scroll/compact like they already do when the
        # window is narrow.
        self.stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        # The Personal Hub hosts Notes, Plan, Tasks, Review, Calendar and Boards.
        # A damaged JSON store must not look like an empty page in any of them.
        self._content_wrap = QWidget()
        _content_layout = QVBoxLayout(self._content_wrap)
        _content_layout.setContentsMargins(0, 0, 0, 0)
        _content_layout.setSpacing(0)
        self.page_store_notice = components.PageStoreNotice(
            self,
            (
                "tasks.json",
                "calendar.json",
                "boards.json",
                "saved_pages.json",
                "personal_plan.json",
                "flashcards.json",
                "bookmarks.json",
                "entity_links.json",
                "tab_sets.json",
                "workspaces.json",
                "workspace.json",
                "routines.json",
                "feeds.json",
                "monitors.json",
            ),
        )
        _content_layout.addWidget(self.page_store_notice)
        _content_layout.addWidget(self.stack, 1)
        self.nav_splitter.addWidget(self._content_wrap)
        self.nav_splitter.setStretchFactor(0, 0)
        self.nav_splitter.setStretchFactor(1, 1)
        self.nav_splitter.setCollapsible(0, False)
        self.nav_splitter.setCollapsible(1, False)
        self._nav_split_press = None
        _nav_handle = self.nav_splitter.handle(1)
        if _nav_handle is not None:
            _nav_handle.installEventFilter(self)
        self.page_order = {}
        for key, widget in (
            ("overview", self._build_overview_page()),
            ("notes", self._build_notes_page()),
            ("plan", self._build_plan_page()),
            ("tasks", self._build_tasks_page()),
            ("review", self._build_review_page()),
            ("calendar", self._build_calendar_page()),
            ("boards", self._build_boards_page()),
            ("files", self._build_files_page()),
            ("sites", self._build_sites_page()),
        ):
            self.page_order[key] = self.stack.count()
            self.stack.addWidget(widget)

        self.btn_set_root.clicked.connect(self._choose_root)
        self.btn_save_set.clicked.connect(self.save_current_set)
        self.setStyleSheet(theme.main_qss(prefs.resolved_auto_theme(self.base_dir), prefs.get_accent(self.base_dir)))
        self._switch_page("overview")
        self.refresh_all()
        self._apply_compact_layout()
        self._setup_notes_fs_watcher()
        # Every visible string is selectable/copyable: labels highlight with
        # the mouse, buttons get a right-click "Copy text" menu.
        from litebrowser.ui.textselect import enable_text_selection

        enable_text_selection(self)






    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = max(0, self.width())
        bucket = 600 if width < 600 else 820 if width < 820 else 980 if width < 980 else 1220 if width < 1220 else 1 << 30
        if bucket != getattr(self, "_compact_bucket", None):
            self._compact_bucket = bucket
            self._apply_compact_layout()

    def _apply_compact_layout(self):
        width = max(0, self.width())
        if hasattr(self, "_boards_splitter"):
            self._boards_splitter.setSizes([160 if width < 980 else 210, max(240, width - 340)])
        if hasattr(self, "categories_list"):
            self.categories_list.setVisible(width >= 680)
            self._categories_hint.setVisible(width >= 680)
        if hasattr(self, "_notes_splitter"):
            orientation = Qt.Vertical if width < 680 else Qt.Horizontal
            if self._notes_splitter.orientation() != orientation:
                self._notes_splitter.setOrientation(orientation)
                self._notes_splitter.setSizes([100, 400] if width < 680 else [220, 620])
        if hasattr(self, "_editor_layout"):
            self._apply_notes_measure()
        if getattr(self, "_nav_collapsed", False):
            nav = self.findChild(QWidget, "LeftRail")
            if nav:
                nav.setMinimumWidth(56)
                nav.setMaximumWidth(320)
            sw = max(0, width)
            if sw > 0:
                self.nav_splitter.setSizes([56, max(240, sw - 56)])
            for button in getattr(self, "nav_buttons", {}).values():
                button.setVisible(True)
                button.setText(button.property("navGlyph") or "◇")
                button.setToolTip(button.property("navLabel") or "")
                self._set_icon_only(button, True)
                button.setMinimumHeight(34)
                button.setMaximumHeight(40)
            self.btn_save_set.setVisible(False)
            self.btn_set_root.setVisible(False)
            self.nav_header.setVisible(False)
            self.btn_nav_toggle.setVisible(True)
            return
        self.nav_header.setVisible(width >= 820)
        compact = width < 1220
        narrow = width < 980
        tiny = width < 820
        xtiny = width < 600
        # The rail keeps its labels down to the narrowest desktop width: two
        # unlabelled icon columns side by side read as a broken layout, not as
        # a compact one.  Only phone-sized panes fall back to glyphs.
        default_w = 64 if xtiny else 132 if tiny else 138 if narrow else 146 if compact else 162
        nav = self.findChild(QWidget, "LeftRail")
        if nav:
            # Never lock min == max: the divider must stay draggable (dragging
            # is how users resize the bar; a fixed-width lock made it look
            # stuck in earlier builds). Only re-anchor when out of range.
            nav.setMinimumWidth(56)
            nav.setMaximumWidth(320)
            current = nav.width()
            sw = max(0, width)
            nav_bucket = 600 if xtiny else 820 if tiny else 980 if narrow else 1220 if compact else 1 << 30
            changed_bucket = nav_bucket != getattr(self, "_nav_size_bucket", None)
            self._nav_size_bucket = nav_bucket
            if changed_bucket or current < 56 or current > 320:
                if sw > 0:
                    self.nav_splitter.setSizes([default_w, max(300, sw - default_w)])
        self.btn_save_set.setVisible(not tiny)
        self.btn_set_root.setVisible(not tiny)
        if hasattr(self, "nav_buttons"):
            for key, button in self.nav_buttons.items():
                button.setVisible(True)
                labels = {
                    "overview": ("Overview", "◧"),
                    "notes": ("Notes", "✎"),
                    "plan": ("Weekly Plan", "▦"),
                    "tasks": ("Tasks", "✓"),
                    "calendar": ("Calendar", "◷"),
                    "boards": ("Boards", "◌"),
                    "files": ("Files", "▦"),
                    "sites": ("Sites", "↗"),
                    "review": ("Review", "⇄"),
                }
                label, glyph = labels.get(key, (key.title(), "◇"))
                icon_only = xtiny
                button.setText(glyph if icon_only else f"{glyph}  {label}")
                button.setToolTip(label)
                self._set_icon_only(button, icon_only)
                button.setMinimumHeight(34)
                button.setMaximumHeight(40)

    @staticmethod
    def _set_icon_only(button, icon_only: bool):
        """Keep the QSS in step with a glyph-only rail button."""
        if bool(button.property("iconOnly")) == bool(icon_only):
            return
        button.setProperty("iconOnly", bool(icon_only))
        style = button.style()
        if style is not None:
            style.unpolish(button)
            style.polish(button)
        button.update()

    def _toggle_nav_collapse(self, checked: bool):
        self._nav_collapsed = bool(checked)
        self.btn_nav_toggle.setText("≫" if checked else "≪")
        self._apply_compact_layout()
        if not checked:
            # Coming out of the 46px rail: explicitly re-open to a usable
            # width (the expanded branch only re-anchors out-of-range widths,
            # and 46 is exactly the rail minimum so it would stay stuck).
            width = max(0, self.width())
            default_w = 98 if width < 820 else 112 if width < 980 else 126 if width < 1220 else 150
            sw = max(0, width)
            if sw > 0:
                self.nav_splitter.setSizes([default_w, max(300, sw - default_w)])

    def eventFilter(self, obj, ev):
        # Writing column: its width decides the editor's measure, and it is the
        # splitter/layout that actually knows the final size (a window resize
        # reaches _apply_compact_layout before the splitter settles).
        if obj is getattr(self, "_writing_column", None):
            if ev.type() == QEvent.Type.Resize:
                QTimer.singleShot(0, self._apply_notes_measure)
            return super().eventFilter(obj, ev)
        # Divider between the nav rail and the content: drag to resize, bare
        # click (or double-click) to collapse/expand — same feel as the
        # browser sidebar divider.
        handle = self.nav_splitter.handle(1) if hasattr(self, "nav_splitter") else None
        if handle is not None and obj is handle:
            et = ev.type()
            if et == QEvent.Type.MouseButtonPress and ev.button() == Qt.LeftButton:
                self._nav_split_press = (ev.pos(), list(self.nav_splitter.sizes()), False)
            elif et == QEvent.Type.MouseButtonDblClick and ev.button() == Qt.LeftButton:
                self._nav_split_press = (ev.pos(), list(self.nav_splitter.sizes()), True)
            elif et in (QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick):
                press = getattr(self, "_nav_split_press", None)
                self._nav_split_press = None
                if press is not None and ev.button() == Qt.LeftButton:
                    press_pos, press_sizes, was_dbl = press
                    moved = (ev.pos() - press_pos).manhattanLength()
                    if moved < 4 and not was_dbl:
                        # Bare click: keep the pre-click widths, then toggle.
                        self.nav_splitter.setSizes(press_sizes)
                        self.btn_nav_toggle.setChecked(not self._nav_collapsed)
            return False
        return super().eventFilter(obj, ev)

    def _switch_page(self, key: str):
        if key not in self.page_order:
            return
        if self.stack.currentIndex() == self.page_order.get("notes") and key != "notes" and not self._flush_note_edits():
            return
        previous = self.stack.currentIndex()
        self.stack.setCurrentIndex(self.page_order[key])
        for name, button in self.nav_buttons.items():
            button.setChecked(name == key)
        # Pause the embedded site preview when leaving the Sites tab so it
        # stops consuming CPU / network in the background; reload the cached
        # URL when returning so the user sees the same site instantly.
        self._update_site_preview_activity(key == "sites")
        # The planner's quick-add row lands on today whenever the Plan page is
        # opened fresh (see PlannerMixin._reset_planner_form_dates).
        if key == "plan" and hasattr(self, "_reset_planner_form_dates"):
            self._reset_planner_form_dates()
        # Refresh the review queue when entering the Review page.
        if key == "review" and getattr(self, "lbl_review_stats", None) is not None:
            self._refresh_review()
        # The neural graph repaints at 20 FPS; stop the timer when the Notes
        # page is hidden (v6.4 kept animating behind every other page).
        if hasattr(self, "neural_graph") and hasattr(self, "chk_neural_graph"):
            self.neural_graph.set_animation_running(key == "notes" and self.chk_neural_graph.isChecked())
        if previous != self.stack.currentIndex() and key != "sites":  # #[c] keep WebEngine preview out of QWidget compositing.
            theme.animate_entrance(self.stack.currentWidget())

    def refresh_all(self):
        if hasattr(self, "page_store_notice"):
            self.page_store_notice.refresh()
        now = time.time()
        if hasattr(self, "_last_refresh") and (now - self._last_refresh) < 2.0:
            return
        self._last_refresh = now
        self._refresh_overview()
        self._refresh_notes()
        self._refresh_tasks()
        self._refresh_calendar()
        self._refresh_boards()
        self._refresh_files()
        self._refresh_sites()
        if getattr(self, "lbl_review_stats", None) is not None:
            self._refresh_review()
            # Nav badge: due-count on the Review button so the queue is
            # visible without opening the page.
            from litebrowser.services import flashcard_service

            due = flashcard_service.stats(self.base_dir)["due"]
            btn = self.nav_buttons.get("review")
            if btn is not None:
                base_label = "Review"
                btn.setText("⇄" if self._nav_collapsed or self.width() < 820 else f"⇄  Review ({due})" if due else f"⇄  {base_label}")
                btn.setToolTip(f"Review · {due} cards due")

































































































    def _dialog_stylesheet(self):
        """Themed QSS for dialogs opened from the Personal workspace."""
        return theme.dialog_qss(prefs.resolved_auto_theme(self.base_dir), prefs.get_accent(self.base_dir))

























































    def open_plan_item(self, item_id: str):
        """Open the Weekly Plan on an item's week and highlight its row."""
        plan = personal_plan.load_plan(self.base_dir)
        target = next((item for item in plan["items"] if item.get("id") == item_id), None)
        if target is None:
            return
        anchor = target.get("scheduled_date") or target.get("due_date") or ""
        if anchor:
            self._planner_week_start = personal_plan.week_key(anchor)
        self._switch_page("plan")
        self._refresh_plan()
        for _label, day_list in self.plan_day_lists.values():
            for index in range(day_list.count()):
                row = day_list.item(index)
                if str(row.data(Qt.UserRole) or "") == item_id:
                    day_list.setCurrentItem(row)
                    day_list.scrollToItem(row)
                    return

    def open_plan_block(self, block_id: str):
        """Open the Weekly Plan on a time block's week and highlight it."""
        plan = personal_plan.load_plan(self.base_dir)
        target = next((block for block in plan["time_blocks"] if block.get("id") == block_id), None)
        if target is None:
            return
        anchor = target.get("date") or ""
        if anchor:
            self._planner_week_start = personal_plan.week_key(anchor)
        self._switch_page("plan")
        self._refresh_plan()
        tag = f"block:{block_id}"
        for _label, day_list in self.plan_day_lists.values():
            for index in range(day_list.count()):
                row = day_list.item(index)
                if str(row.data(Qt.UserRole) or "") == tag:
                    day_list.setCurrentItem(row)
                    day_list.scrollToItem(row)
                    return

    def open_plan_course(self, course_id: str):
        """Open the Weekly Plan on a course row (row list ships with the course UI)."""
        self._switch_page("plan")
        course_list = getattr(self, "plan_courses_list", None)
        if course_list is None:
            return
        for index in range(course_list.count()):
            row = course_list.item(index)
            if str(row.data(Qt.UserRole) or "") == course_id:
                course_list.setCurrentItem(row)
                course_list.scrollToItem(row)
                return

    def open_flashcard(self, card_id: str):
        """Open Review focused on one card, switching to the full deck if needed."""
        self._switch_page("review")
        if getattr(self, "_deck_mode", "due") != "all":
            self._set_review_mode("all")
        deck = getattr(self, "_deck", None) or []
        for index, card in enumerate(deck):
            if card.get("id") == card_id:
                self._deck_pos = index
                self._show_current_card()
                return

    def open_life_item(self, kind: str, item_id: str):
        if kind == "task":
            self._switch_page("tasks")
            for index in range(self.tasks_list.count()):
                item = self.tasks_list.item(index)
                if item.data(Qt.UserRole) == item_id:
                    self.tasks_list.setCurrentItem(item)
                    break
            return
        if kind == "event":
            self._switch_page("calendar")
            self.select_event(item_id)
            return
        if kind in ("board", "board-node"):
            self._switch_page("boards")
            target_board_id = item_id
            if kind == "board-node":
                # Resolve the node's parent board; v6.4 used the node id itself
                # and could never match any board.
                target_board_id = self._find_board_for_node(item_id) or self.current_board_id
            if not any(self.boards_list.item(i).data(Qt.UserRole) == target_board_id for i in range(self.boards_list.count())):
                self._refresh_boards()
            for index in range(self.boards_list.count()):
                item = self.boards_list.item(index)
                if item.data(Qt.UserRole) == target_board_id:
                    if self.boards_list.currentItem() is not item:
                        self.boards_list.setCurrentItem(item)
                    else:
                        self._load_selected_board(item, None)  # force scene rebuild
                    return

    def _find_board_for_node(self, node_id: str) -> str:
        for board in life_service.load_boards(self.base_dir):
            for node in board.get("nodes", []) or []:
                if isinstance(node, dict) and node.get("id") == node_id:
                    return board.get("id", "")
        return ""

    def get_current_state(self):
        tabs = []
        for idx, site in enumerate(prefs.get_personal_sites(self.base_dir)):
            url = (site.get("url") or "").strip()
            if url:
                tabs.append({"url": url, "active": idx == 0})
        return tabs

    def _auto_save_set(self):
        tabs = self.get_current_state()
        if tabs:
            tab_sets.add_tab_set(self.base_dir, "personal", time.strftime("Personal auto %Y-%m-%d %H:%M"), tabs)

    def save_current_set(self):
        tabs = self.get_current_state()
        if not tabs:
            QMessageBox.information(self, "Personal", "No personal sites to save yet.")
            return
        default = time.strftime("Personal manual %Y-%m-%d %H:%M")
        name, ok = QInputDialog.getText(self, "Save Personal session", "Session name:", text=default)
        if not ok:
            return
        tab_sets.add_tab_set(self.base_dir, "personal", name or default, tabs)
        QMessageBox.information(self, "Personal", "Current personal session saved.")

    def persist_state(self) -> bool:
        save_errors = []
        try:
            if not self._flush_note_edits():
                save_errors.append("the open note could not be saved")
        except Exception as exc:
            save_errors.append(f"note save failed: {exc}")
        try:
            if not self._save_current_board_positions(notify=False):
                save_errors.append("the open board could not be saved")
        except Exception as exc:
            save_errors.append(f"board save failed: {exc}")
        try:
            self._auto_save_set()
        except Exception as exc:
            _log.warning("could not persist the personal-window state: %s", exc)
        if save_errors:
            QMessageBox.warning(
                self,
                "Personal Hub",
                "Close was canceled to protect your edits:\n- " + "\n- ".join(save_errors),
            )
            return False
        return True

    def shutdown(self):
        for timer in self.findChildren(QTimer):
            timer.stop()

    def closeEvent(self, event):
        if not self.persist_state():
            event.ignore()
            return
        self.shutdown()
        event.accept()




