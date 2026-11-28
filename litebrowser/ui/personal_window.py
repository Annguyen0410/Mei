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
    QUrl,
)
from PyQt5.QtGui import (
    QFont,
    QIcon,
)
from PyQt5.QtWebEngineWidgets import (
    QWebEnginePage as _PersonalWebEnginePage,
)
from PyQt5.QtWebEngineWidgets import (
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineView,
)
from PyQt5.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from litebrowser.browser.browser_page import (
    BrowserPage,
    build_text_highlight_js,
    ensure_chrome_compat_script,
    ensure_text_highlight_script,
)
from litebrowser.qt import QtWidgets

QGridLayout = QtWidgets.QGridLayout

from litebrowser.core import app_paths, app_version, prefs
from litebrowser.services import (
    life_service,
    personal_plan,
    personal_service,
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
from PyQt5.QtWidgets import QDialog  # noqa: F401  monkeypatch surface kept for tests
from litebrowser.ui.personal_boards import BoardsPageMixin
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
    BoardSettingsHost,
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







































class PersonalWindow(NotesWatcherMixin, OverviewPageMixin, NotesPageMixin, ReviewPageMixin, PlannerPageMixin, TasksPageMixin, CalendarPageMixin, BoardsPageMixin, QMainWindow):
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
        search_row.addWidget(self.ed_file_search, 1)
        search_row.addWidget(self.btn_file_refresh)
        l.addLayout(search_row)
        self.lbl_root = QLabel("")
        self.lbl_root.setObjectName("MutedLabel")
        l.addWidget(self.lbl_root)
        self.files_list = QListWidget()
        self.files_list.setObjectName("CafeList")
        self.files_list.itemDoubleClicked.connect(self._open_file_item)
        l.addWidget(self.files_list, 1)
        self.ed_file_search.textChanged.connect(self._schedule_files_refresh)
        self.btn_file_refresh.clicked.connect(self._refresh_files)
        self._files_search_timer = QTimer(self)
        self._files_search_timer.setSingleShot(True)
        self._files_search_timer.setInterval(250)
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
        self.lbl_root.setText("Root: " + (root if root else "(not set)"))
        self.files_list.clear()
        for entry in personal_service.list_root_entries(self.base_dir, query):
            label = ("[DIR] " if entry["kind"] == "dir" else "[FILE] ") + entry["name"]
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, entry["path"])
            self.files_list.addItem(item)

    def _open_file_item(self, item: QListWidgetItem):
        path = item.data(Qt.UserRole)
        if path:
            try:
                os.startfile(path)
            except Exception:
                QMessageBox.information(self, "Files", "Cannot open:\n" + str(path))

    def _build_sites_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(12, 10, 12, 12)
        l.setSpacing(6)
        self.sites_header = components.page_header("Sites", "Quick links and site preview")
        l.addWidget(self.sites_header)

        top_bar = QWidget()
        row = QHBoxLayout(top_bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.btn_add_site = QPushButton("Add site")
        self.btn_remove_site = QPushButton("Delete site")
        self.btn_open_site = QPushButton("Open in Browser")
        self.btn_site_ai = QPushButton("Ask AI")
        self.btn_bundled_sites = QPushButton("Include bundled sites")
        self.btn_bundled_sites.setCheckable(True)
        self.btn_bundled_sites.setChecked(prefs.get_show_bundled_sites(self.base_dir))
        self.btn_bundled_sites.setToolTip(
            "Show the bundled project sites (Management Hub, PersonalFrequency, …) alongside your own. "
            "Off = only sites you added yourself."
        )
        self.chk_site_preview = QCheckBox("Live preview")
        self.chk_site_preview.setToolTip("Render the selected site here (off = instant, no background load)")
        self.chk_site_preview.setChecked(False)
        row.addWidget(self.btn_add_site)
        row.addWidget(self.btn_remove_site)
        row.addWidget(self.btn_open_site)
        row.addWidget(self.btn_site_ai)
        row.addStretch(1)
        l.addWidget(top_bar)
        preview_options = QHBoxLayout()
        preview_options.addWidget(self.btn_bundled_sites)
        preview_options.addWidget(self.chk_site_preview)
        preview_options.addStretch(1)
        l.addLayout(preview_options)
        self._sites_top_bar = top_bar

        self.lbl_sites_summary = QLabel("Personal sites stay separate from shared browser bookmarks.")
        self.lbl_sites_summary.setObjectName("MutedLabel")
        l.addWidget(self.lbl_sites_summary)

        split = QSplitter(Qt.Horizontal)
        left_card = QFrame()
        left_card.setObjectName("SectionCard")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(10, 10, 10, 10)
        left_layout.setSpacing(5)
        left_layout.addWidget(QLabel("Saved personal sites"))
        self.sites_list = QListWidget()
        self.sites_list.setObjectName("CafeList")
        self.sites_list.currentItemChanged.connect(self._preview_site_selection)
        self.sites_list.itemDoubleClicked.connect(self._open_site_item)
        left_layout.addWidget(self.sites_list, 1)
        split.addWidget(left_card)
        self._sites_left_card = left_card

        right_card = QFrame()
        right_card.setObjectName("SectionCard")
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(10, 10, 10, 10)
        right_layout.setSpacing(5)
        title_row = QHBoxLayout()
        self.lbl_site_title = QLabel("Site preview")
        self.lbl_site_title.setObjectName("SectionTitle")
        title_row.addWidget(self.lbl_site_title)
        title_row.addStretch(1)
        self.btn_full_preview = QPushButton("Full preview")
        self.btn_full_preview.setCheckable(True)
        self.btn_full_preview.setToolTip("Expand the preview: hide the toolbars and site list")
        title_row.addWidget(self.btn_full_preview)
        right_layout.addLayout(title_row)
        self.lbl_site_url = QLabel("Select a site to preview it here.")
        self.lbl_site_url.setObjectName("MutedLabel")
        self.lbl_site_url.setWordWrap(True)
        right_layout.addWidget(self.lbl_site_url)
        self.site_preview_stack = QStackedWidget()
        placeholder = QWidget()
        placeholder_layout = QVBoxLayout(placeholder)
        placeholder_layout.setContentsMargins(12, 12, 12, 12)
        placeholder_layout.setSpacing(6)
        self.lbl_site_placeholder_title = QLabel("No site selected")
        self.lbl_site_placeholder_title.setFont(QFont("Georgia", 18, QFont.Bold))
        self.lbl_site_placeholder_detail = QLabel("Choose a saved personal site on the left to preview it, or open it directly in Browser.")
        self.lbl_site_placeholder_detail.setWordWrap(True)
        self.lbl_site_placeholder_detail.setObjectName("MutedLabel")
        placeholder_layout.addStretch(1)
        placeholder_layout.addWidget(self.lbl_site_placeholder_title)
        placeholder_layout.addWidget(self.lbl_site_placeholder_detail)
        placeholder_layout.addStretch(1)
        self.site_preview_stack.addWidget(placeholder)
        # The WebEngine view is built lazily on first use: constructing it at
        # window startup spawned a Chromium renderer even for users who never
        # open the Sites page (v6.4 memory/startup cost).
        self.site_view = None
        self._placeholder_index = self.site_preview_stack.indexOf(placeholder)
        right_layout.addWidget(self.site_preview_stack, 1)
        self._site_loaded_url = ""
        split.addWidget(right_card)
        split.setChildrenCollapsible(True)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([220, 960])
        l.addWidget(split, 1)
        self._sites_splitter = split

        self.btn_add_site.clicked.connect(self._add_site)
        self.btn_remove_site.clicked.connect(self._remove_site)
        self.btn_open_site.clicked.connect(self._open_selected_site_in_browser)
        self.btn_site_ai.clicked.connect(self._ask_ai_about_site)
        self.btn_bundled_sites.toggled.connect(self._on_bundled_sites_toggled)
        self.chk_site_preview.toggled.connect(self._on_site_preview_toggled)
        self.btn_full_preview.toggled.connect(self._on_full_preview_toggled)
        if not self.embedded:
            self.btn_site_ai.hide()
        return w

    def _ensure_site_view(self):
        """Build the WebEngine preview on first use (lazy)."""
        if getattr(self, "site_view", None) is None:
            self.site_view = self._build_site_view()
            self.site_preview_stack.addWidget(self.site_view)
        return self.site_view

    def _bundled_site_urls(self) -> set:
        """URLs the app seeds itself (bundled local + deployed chain)."""
        urls = set()
        for site in app_paths.bundled_sites(self.app_dir) + app_paths.chain_remote_sites(self.app_dir):
            url = (site.get("url") or "").strip()
            if url:
                urls.add(url)
        return urls

    def _refresh_sites(self):
        sites = prefs.get_personal_sites(self.base_dir)
        if not prefs.get_show_bundled_sites(self.base_dir):
            bundled = self._bundled_site_urls()
            sites = [s for s in sites if (s.get("url") or "").strip() not in bundled]
        current_url = ""
        if self.sites_list.currentItem():
            current_url = self.sites_list.currentItem().data(Qt.UserRole) or ""
        self.sites_list.blockSignals(True)
        self.sites_list.clear()
        for site in sites:
            item = QListWidgetItem(site.get("title") or site.get("url") or "")
            item.setData(Qt.UserRole, site.get("url") or "")
            self.sites_list.addItem(item)
        self.sites_list.blockSignals(False)
        self.lbl_sites_summary.setText(f"{len(sites)} personal sites · select one to preview or double-click to open in Browser.")
        if not sites:
            if prefs.get_show_bundled_sites(self.base_dir):
                self._set_site_placeholder("No personal sites yet", "Add a site to keep your private study, work, or life spaces separate from normal browser bookmarks.")
            else:
                self._set_site_placeholder(
                    "No personal sites yet",
                    "No personal sites added yet. Choose Add site, or enable \"Include bundled sites\" to browse the project apps.",
                )
            return
        for index in range(self.sites_list.count()):
            item = self.sites_list.item(index)
            if item.data(Qt.UserRole) == current_url:
                self.sites_list.setCurrentItem(item)
                return
        self.sites_list.setCurrentRow(0)

    def _on_bundled_sites_toggled(self, checked: bool):
        """Persist the bundled-sites choice and re-render the list.

        Bundled entries are project shortcuts the app seeds itself (e.g. the
        linked web apps); the toggle only filters what is *displayed* — the
        entries stay in prefs untouched, so nothing the user added is ever
        removed."""
        prefs.set_show_bundled_sites(self.base_dir, bool(checked))
        self._refresh_sites()

    def _add_site(self):
        url, ok = QInputDialog.getText(self, "Add site", "URL:")
        if not ok or not (url or "").strip():
            return
        normalized_url = QUrl.fromUserInput(url.strip()).toString()
        if not normalized_url:
            QMessageBox.warning(self, "Sites", "The URL is not valid.")
            return
        title, _ = QInputDialog.getText(self, "Add site", "Display title:")
        display_title = (title or "").strip() or (QUrl(normalized_url).host() or normalized_url)
        prefs.add_personal_site(self.base_dir, normalized_url, display_title)
        self._refresh_sites()

    def _remove_site(self):
        item = self.sites_list.currentItem()
        if not item:
            return
        if QMessageBox.question(self, "Personal sites", "Remove this site from your list?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        prefs.remove_personal_site(self.base_dir, item.data(Qt.UserRole) or "")
        self._refresh_sites()

    def _build_site_view(self) -> QWebEngineView:
        """Site preview that piggybacks on the main browser profile when possible.

        Sharing the profile gives us cookies/cache/the Chrome-shape JS shim for
        free, which removes most of the perceived lag from picking a saved site
        like Cuc Quan Ly: pages stay warm in the same renderer, and a re-click
        on the same URL becomes a no-op instead of a fresh disk reload.
        """
        view = QWebEngineView()
        host_profile = self._host_browser_profile()
        if host_profile is not None:
            try:
                ensure_chrome_compat_script(host_profile)
                page = BrowserPage(host_profile, view, base_dir=self.base_dir)
                view.setPage(page)
            except Exception as exc:
                _log.warning("could not build the site preview page policy: %s", exc)
        settings = view.settings()
        try:
            # This view shares the main browsing profile, so these two lines used
            # to rewrite the *browser's* policy (Qt settings live on the profile,
            # not the view). Match the browser instead: local files may not read
            # other local files, and remote access for local content is defended
            # before load by BrowserPage.acceptNavigationRequest.
            settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, False)
            settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
            settings.setAttribute(QWebEngineSettings.ScrollAnimatorEnabled, True)
            settings.setAttribute(QWebEngineSettings.ShowScrollBars, True)
            try:
                settings.setAttribute(QWebEngineSettings.Accelerated2dCanvasEnabled, True)
            except AttributeError as exc:
                _log.debug("site view 2D canvas setting unavailable: %s", exc)
            try:
                settings.setAttribute(QWebEngineSettings.WebGLEnabled, True)
            except AttributeError as exc:
                _log.debug("site view WebGL setting unavailable: %s", exc)
            try:
                settings.setAttribute(QWebEngineSettings.PlaybackRequiresUserGesture, True)
            except AttributeError as exc:
                _log.debug("site view playback-gesture setting unavailable: %s", exc)
            try:
                settings.setAttribute(QWebEngineSettings.DnsPrefetchEnabled, True)
            except AttributeError as exc:
                _log.debug("site view DNS-prefetch setting unavailable: %s", exc)
        except Exception as exc:
            _log.debug("site view settings object lacks the attribute: %s", exc)
        # Highlight-text-to-copy on the embedded preview too: install the
        # profile script so every future load in this view gets the helper,
        # then re-run it after each finished load in case this view runs on
        # its own (standalone) profile.
        try:
            page_profile = view.page().profile() if view.page() else None
            if page_profile is not None:
                ensure_text_highlight_script(page_profile, prefs.get_text_highlight_enabled(self.base_dir), self.base_dir)
        except Exception as exc:
            _log.warning("could not install the site-preview page scripts: %s", exc)
        view.loadFinished.connect(self._on_site_view_loaded)
        view.setZoomFactor(0.95)
        return view

    def _on_site_view_loaded(self, ok: bool):
        """Re-apply the highlight-to-copy helper after each preview load."""
        if not ok:
            return
        try:
            if not prefs.get_text_highlight_enabled(self.base_dir):
                return
            if self.site_view.page() is None:
                return
            self.site_view.page().runJavaScript(build_text_highlight_js(True))
        except Exception as exc:
            _log.debug("could not arm text highlight on the site preview: %s", exc)

    def _host_browser_profile(self):
        """Return the main browser's QWebEngineProfile, or None if running standalone."""
        shell = self._host_shell()
        if shell is None:
            return None
        candidates = (
            getattr(shell, "browser_page", None),
            getattr(shell, "browser_window", None),
            getattr(shell, "main_window", None),
            shell,
        )
        for owner in candidates:
            if owner is None:
                continue
            profile = getattr(owner, "profile", None)
            if isinstance(profile, QWebEngineProfile):
                return profile
        return None

    def _update_site_preview_activity(self, active: bool) -> None:
        """Stop the embedded preview when the Sites page is hidden so it does
        not keep timers/animations/network running in the background."""
        if not hasattr(self, "site_preview_stack"):
            return
        if getattr(self, "site_view", None) is None:
            return  # lazy view not built yet — nothing to pause
        page = self.site_view.page()
        if active:
            if not getattr(self, "_site_preview_on", False):
                return
            cached = self._site_loaded_url or ""
            if cached and self.site_preview_stack.currentWidget() is self.site_view:
                if not (page and page.url().toString() == cached):
                    self.site_view.setUrl(QUrl(cached))
            return
        try:
            if page is not None:
                # "Stop" alone leaves loaded JS timers running in the background
                # (v6.4 claimed the preview "stops consuming CPU" but did not).
                # Navigating to about:blank actually unloads the site.
                page.triggerAction(_PersonalWebEnginePage.Stop)
                page.setUrl(QUrl("about:blank"))
        except Exception as exc:
            _log.debug("could not stop the site preview page: %s", exc)

    def _preview_site_selection(self, current, _previous):
        if not current:
            self._set_site_placeholder("No site selected", "Choose a saved personal site to preview it here.")
            self._site_loaded_url = ""
            return
        url = (current.data(Qt.UserRole) or "").strip()
        title = current.text().strip() or "Personal site"
        self.lbl_site_title.setText(title)
        self.lbl_site_url.setText(url or "(empty url)")
        if not url:
            self._site_loaded_url = ""
            return
        if not self._site_preview_on:
            # Lazy preview: navigating the list must never spin up a heavy
            # WebEngine renderer (LinkLumina runs WebGL + hundreds of KB of JS).
            # Show a cheap placeholder until the user opts into a live preview.
            self._show_site_placeholder(
                "Preview paused",
                "Tick 'Live preview' to render the site here, or click 'Open in Browser' to open it as a full tab.",
            )
            return
        site_view = self._ensure_site_view()
        self.site_preview_stack.setCurrentWidget(site_view)
        if url == self._site_loaded_url:
            page = site_view.page()
            if page and page.url().toString() == url:
                return
        self._site_loaded_url = url
        site_view.setUrl(QUrl(url))

    def _set_site_placeholder(self, title: str, detail: str):
        self.lbl_site_title.setText("Site preview")
        self.lbl_site_url.setText(detail)
        self.lbl_site_placeholder_title.setText(title)
        self.lbl_site_placeholder_detail.setText(detail)
        self.site_preview_stack.setCurrentIndex(0)

    def _show_site_placeholder(self, title: str, detail: str):
        """Show the lightweight placeholder without overwriting title/URL labels."""
        self.lbl_site_placeholder_title.setText(title)
        self.lbl_site_placeholder_detail.setText(detail)
        self.site_preview_stack.setCurrentIndex(0)

    def _on_site_preview_toggled(self, checked: bool):
        self._site_preview_on = bool(checked)
        if checked:
            item = self.sites_list.currentItem()
            if item is not None:
                self._preview_site_selection(item, None)
        else:
            self._stop_preview()

    def _on_full_preview_toggled(self, checked: bool):
        """Expand the preview to the full Sites area (collapse toolbars + list)."""
        checked = bool(checked)
        for widget in (
            getattr(self, "_sites_top_bar", None),
            self.lbl_sites_summary,
            getattr(self, "sites_header", None),
        ):
            if widget is not None:
                widget.setVisible(not checked)
        if hasattr(self, "_sites_left_card"):
            self._sites_left_card.setVisible(not checked)
        self.btn_full_preview.setText("Exit full" if checked else "Full preview")
        if checked:
            # Full preview implies the user actually wants to see the site.
            if not self.chk_site_preview.isChecked():
                self.chk_site_preview.setChecked(True)
            if hasattr(self, "_sites_splitter"):
                self._sites_splitter.setSizes([0, 1200])
        elif hasattr(self, "_sites_splitter"):
            self._sites_splitter.setSizes([220, 960])

    def _stop_preview(self):
        """Unload the embedded renderer so a heavy local app stops using CPU/GPU."""
        self._site_loaded_url = ""
        try:
            if getattr(self, "site_view", None) is not None:
                page = self.site_view.page()
                if page is not None:
                    page.triggerAction(_PersonalWebEnginePage.Stop)
                    self.site_view.setUrl(QUrl("about:blank"))
        except Exception as exc:
            _log.debug("could not stop the site preview on demand: %s", exc)
        self._show_site_placeholder(
            "Preview paused",
            "The embedded preview is unloaded to save resources. Tick 'Live preview' to load it again.",
        )

    def _open_site_item(self, item: QListWidgetItem):
        url = item.data(Qt.UserRole) or ""
        if url:
            self._open_url_in_browser(url)

    def _open_selected_site_in_browser(self):
        item = self.sites_list.currentItem()
        if item:
            self._open_url_in_browser(item.data(Qt.UserRole) or "")

    def _ask_ai_about_site(self):
        item = self.sites_list.currentItem()
        if not item:
            QMessageBox.information(self, "AI", "Select a site first.")
            return
        shell = self._host_shell()
        if not shell or not hasattr(shell, "ai_page"):
            QMessageBox.information(self, "AI", "Open Personal Hub inside the main shell to use the assistant.")
            return
        url = (item.data(Qt.UserRole) or "").strip()
        title = (item.text() or url or "Personal site").strip()
        if not url:
            QMessageBox.information(self, "AI", "This site has no URL to read.")
            return
        question = f"What is this personal site for and how should I use it: {title}"
        self._site_ai_shell = shell
        self._site_ai_question = question
        self._site_ai_meta = (title, url)
        self._site_preview_was_on_before_ai = bool(self._site_preview_on)
        already_loaded = ""
        try:
            already_loaded = self._ensure_site_view().page().url().toString()
        except Exception as exc:
            _log.debug("could not read the current site-preview URL: %s", exc)
        if already_loaded == url:
            # Site is already rendered in the preview — read it straight away.
            self._on_site_ai_load_finished(True)
            return
        # Load the site in the embedded preview (even when Live preview is off)
        # and read its real content so the assistant answers from the page,
        # not just from the saved URL.
        self._site_preview_on = True
        site_view = self._ensure_site_view()
        self.site_preview_stack.setCurrentWidget(site_view)
        self._site_loaded_url = url
        try:
            site_view.loadFinished.disconnect(self._on_site_ai_load_finished)
        except Exception as exc:
            _log.debug("site AI loadFinished handler already disconnected: %s", exc)
        site_view.loadFinished.connect(self._on_site_ai_load_finished)
        site_view.setUrl(QUrl(url))

    def _on_site_ai_load_finished(self, _ok: bool):
        try:
            self._ensure_site_view().loadFinished.disconnect(self._on_site_ai_load_finished)
        except Exception as exc:
            _log.debug("site AI loadFinished handler already disconnected: %s", exc)
        shell = getattr(self, "_site_ai_shell", None)
        if not shell or not hasattr(shell, "ai_page"):
            return
        title, url = getattr(self, "_site_ai_meta", ("", ""))
        question = getattr(self, "_site_ai_question", "") or f"What is this personal site for and how should I use it: {title}"

        def _grab(page_text):
            body = (page_text or "").strip()
            context = f"Title: {title}\nURL: {url}\n\nSite content:\n{body[:8000]}"
            shell.ed_ai_quick.setText(question)
            shell.ai_page.ask_with_context(question, f"Personal site: {title}", context)
            shell.switch_workspace("ai")
            # If Live preview was off, unload the temporary preview again so a
            # heavy site does not keep running in the background.
            was_on = bool(getattr(self, "_site_preview_was_on_before_ai", True))
            if not was_on:
                self._stop_preview()
            self._site_preview_on = was_on

        try:
            self._ensure_site_view().page().toPlainText(_grab)
        except Exception:
            _grab("")

    def _open_url_in_browser(self, url: str):
        if not url:
            return
        shell = self._host_shell()
        if shell is not None:
            shell.switch_workspace("browser")
            shell.browser_page.url_bar.setText(url)
            shell.browser_page.navigate()
            return
        site_view = self._ensure_site_view()
        self.site_preview_stack.setCurrentWidget(site_view)
        site_view.setUrl(QUrl(url))

    def _host_shell(self):
        current = self.parent()
        while current is not None:
            if hasattr(current, "switch_workspace") and hasattr(current, "browser_page"):
                return current
            current = current.parent()
        win = self.window()
        if hasattr(win, "switch_workspace") and hasattr(win, "browser_page"):
            return win
        return None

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




