"""AppShell: the master window that hosts every Mei workspace.

The shell is the outer frame of the app — a left navigation rail, a top bar
with the omnibar (search box + slash commands + the inline feature finder),
an insights panel, and a QStackedWidget of workspaces (Home, Browser,
History, AI, Personal, Library, Settings).

Everything a user types in the omnibar routes through :meth:`handle_omnibar`;
the inline feature finder (:meth:`_show_feature_popup`) turns plain letters
into live feature results without opening a separate dialog.
"""
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from PyQt5.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer, QVariantAnimation, QEasingCurve, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (
    QApplication,
    QCompleter,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QShortcut,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from litebrowser.core import app_paths, app_version, prefs
from litebrowser.core.log import get_logger

_log = get_logger("app_shell")
from litebrowser.services import (
    backup_scheduler,
    life_service,
    personal_service,
    security,
    workspace_manager,
)
from litebrowser.ui import components, theme, win_titlebar
from litebrowser.ui.ai_window import AIWindow
from litebrowser.ui.app_shell_monitors import PageMonitorMixin
from litebrowser.ui.app_shell_omnibar import OmnibarMixin
from litebrowser.ui.app_shell_ai import AiAskMixin
from litebrowser.ui.app_shell_routines import RoutinesMixin
from litebrowser.ui.app_shell_state import WindowStateMixin
from litebrowser.ui.app_shell_sync import SyncMixin
from litebrowser.ui.app_shell_update import UpdateHandlingMixin
from litebrowser.ui.main_window import SearchWindow
from litebrowser.ui.personal_window import PersonalWindow
from litebrowser.ui.shell.pages import (
    HistoryPage,
    HomeDashboardPage,
    LibraryPage,
    SettingsPage,
    _format_ts,
)

_WORKSPACE_LABELS = {
    "home": "Home",
    "browser": "Browser",
    "history": "History",
    "ai": "Ask AI",
    "personal": "Personal",
    "library": "Library",
    "settings": "Settings",
}


def _workspace_display_name(name: str) -> str:
    """Human label for a workspace key (never expose the raw ``ai`` key)."""
    return _WORKSPACE_LABELS.get(name, name.replace("_", " ").strip().title() or "Workspace")


def _set_stylesheet_if_changed(widget, qss: str) -> bool:
    """Apply QSS only when the widget does not already carry that exact sheet.

    Re-applying the same ~46 KB main sheet forces Qt to reparse it and
    repolish the whole subtree. During startup every page was repolished even
    though child pages with no own sheet already inherit the shell's sheet.
    """
    if widget.styleSheet() == qss:
        return False
    widget.setStyleSheet(qss)
    return True


class _PageSlideReceiver(QObject):
    """Applies one workspace slide-in step to its page; parented to the shell
    so it lives exactly as long as the animation that calls it."""

    def __init__(self, shell, page, dx, dy):
        super().__init__(shell)
        self._page = page
        self._dx = float(dx)
        self._dy = float(dy)
        try:
            self._rect = shell.stack.contentsRect()
        except (AttributeError, RuntimeError):
            self._rect = None

    def apply(self, value):
        if self._rect is None:
            return
        try:
            t = float(value)
            self._page.setGeometry(
                self._rect.adjusted(int(round(self._dx * t)), int(round(self._dy * t)), 0, 0)
            )
        except (RuntimeError, TypeError, ValueError):
            pass


class AppShell(UpdateHandlingMixin, PageMonitorMixin, WindowStateMixin, AiAskMixin, RoutinesMixin, SyncMixin, OmnibarMixin, QMainWindow):
    update_checked = pyqtSignal(object, bool)
    update_progress = pyqtSignal(int, int)
    update_downloaded = pyqtSignal(object, object)
    sync_finished = pyqtSignal(bool, str)
    monitor_checked = pyqtSignal(object)
    scheduled_backup_done = pyqtSignal(object)
    background_done = pyqtSignal(object, object)

    def __init__(self, profile_dir: str, app_dir: str = None, window_slot: str = "primary", browser_workspace_id: str | None = None):
        super().__init__()
        self._closing = False
        self._private_locked = False
        self.profile_dir = prefs.ensure_profile_layout(profile_dir)
        # The shared dialogs (routines, export, privacy centre…) were written for
        # SearchWindow and read `parent.base_dir`; /routines and /export hand them
        # this shell, which used to raise AttributeError from inside a slot and
        # take the process down with it. Same folder, one name.
        self.base_dir = self.profile_dir
        self.app_dir = app_dir or app_paths.project_root()
        self.window_slot = window_slot
        self.browser_workspace_id = browser_workspace_id or workspace_manager.PRIMARY_WORKSPACE_ID
        self._unlocked_spaces = set()
        security.on_lock(self.profile_dir, self._relock_private_spaces)
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="shell")
        self._folder_auto_sync_running = False
        self._folder_auto_sync_timer = QTimer(self)
        self._folder_auto_sync_timer.timeout.connect(self._auto_folder_sync)
        self._configure_folder_auto_sync()
        self._update_check_running = False
        self._update_install_running = False
        self._pending_update_info = None
        self.update_status_text = f"Installed version: {app_version.APP_VERSION}"
        self._insight_cache = None
        self._insight_cache_time = 0
        self._insights_user_toggled = False
        self.update_checked.connect(self._finish_update_check)
        self.update_progress.connect(self._on_update_progress)
        self.update_downloaded.connect(self._finish_downloaded_update)
        self.sync_finished.connect(self._show_sync_result)
        self.monitor_checked.connect(self._on_monitor_checked)
        self.scheduled_backup_done.connect(self._finish_scheduled_backup)
        self.background_done.connect(self._deliver_background_result)
        title_suffix = "Workspace 1" if self.window_slot == "primary" else "Workspace 2"
        # Brand comes from core/product.py: the taskbar used to spell out a name
        # the exe, installer and data folder did not share.
        self.setWindowTitle(f"{app_version.APP_NAME} - {title_suffix}")
        from litebrowser.ui.icons import app_icon

        _icon = app_icon(self.app_dir)
        if not _icon.isNull():
            self.setWindowIcon(_icon)
        self.resize(1560, 940)
        self.setMinimumSize(760, 560)
        win_titlebar.apply_dark_titlebar(self, enabled=True)

        root = QWidget()
        root.setObjectName("ShellRoot")
        self.setCentralWidget(root)
        shell_layout = QVBoxLayout(root)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)
        self._rail_collapsed = False
        self._topbar_collapsed = False
        self._workspace_order = {}
        self._workspace_slide_animations = {}
        self._page_slide_animation = None

        # ---------- App top bar: brand + omnibar + actions ----------
        top_bar = QWidget()
        top_bar.setObjectName("ShellTopBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(24, 14, 24, 14)
        top_layout.setSpacing(18)

        # Identity, not a logo lockup: a serif monogram, the name, and the house
        # line in clay.  It sits once, in the top-left corner of the desk.
        brand_wrap = QWidget()
        brand_wrap.setObjectName("BrandWrap")
        brand_layout = QHBoxLayout(brand_wrap)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(9)
        brand_glyph = QLabel()
        brand_glyph.setObjectName("BrandGlyph")
        brand_glyph.setFixedSize(34, 34)
        brand_glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.brand_glyph = brand_glyph
        from litebrowser.ui.icons import brand_pixmap

        _brand_pix = brand_pixmap(self.app_dir, dark=False, size=34)
        if not _brand_pix.isNull():
            brand_glyph.setPixmap(_brand_pix)
        brand_layout.addWidget(brand_glyph)
        brand_text = QVBoxLayout()
        brand_text.setContentsMargins(0, 0, 0, 0)
        brand_text.setSpacing(0)
        brand_name = QLabel("Mei")
        brand_name.setObjectName("BrandName")
        brand_text.addWidget(brand_name)
        brand_sub = QLabel("The Quiet Place")
        brand_sub.setObjectName("BrandSub")
        brand_text.addWidget(brand_sub)
        brand_layout.addLayout(brand_text)
        top_layout.addWidget(brand_wrap)

        self.omnibar = QLineEdit()
        self.omnibar.setObjectName("ShellOmnibar")
        self.omnibar.setPlaceholderText("Search, jump, or run a command   ·   /capture   /note   /task")
        # Generated from core.commands: the autocomplete used to be a hand-written
        # list that had drifted six commands behind the registry (/accent,
        # /export, /review, /routines, /template, /theme) with no test able to
        # tell. Adding a command is now a registry edit only.
        from litebrowser.core.commands import completions as _command_completions

        self._omnibar_completer = QCompleter(_command_completions(), self)
        self._omnibar_completer.setCaseSensitivity(Qt.CaseInsensitive)
        self._omnibar_completer.setFilterMode(Qt.MatchStartsWith)
        self.omnibar.setCompleter(self._omnibar_completer)
        # Leading search action: custom-drawn magnifier that follows the
        # active theme accent. Clicking it focuses the box and opens the
        # feature list; typing alone also opens the list (see
        # _on_omnibar_text_changed), so the icon is a shortcut, not a gate.
        from litebrowser.ui.icons import search_icon

        self._omnibar_search_action = self.omnibar.addAction(search_icon("#9ca3af"), QLineEdit.LeadingPosition)
        self._refresh_search_icon()
        self._omnibar_search_action.setToolTip("Search app features — start typing in the search box")
        self._omnibar_search_action.triggered.connect(self._open_omnibar_feature_finder)
        # Inline feature finder: typing any letters in the omnibar drops a
        # live list of matching workspaces / personal pages / sites / commands
        # right under the box; Enter or a click jumps to the feature.
        # The registry is assembled lazily: building it scans bundled sites and
        # commands, which delayed every shell's startup for a popup most users
        # do not open during the first second.
        self._feature_entries = None
        # A plain child overlay (NOT Qt.Popup — that grabs the keyboard and
        # steals typing focus from the omnibar). Outside clicks are closed via
        # the app-level event filter below.
        self._feature_popup = QListWidget(self)
        self._feature_popup.setObjectName("FeaturePopupList")
        self._feature_popup.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._feature_popup.setUniformItemSizes(True)
        self._feature_popup.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._feature_popup.itemClicked.connect(lambda _item: self._execute_feature_from_popup())
        self._feature_popup.setFocusPolicy(Qt.NoFocus)
        # A child widget created before the window shows becomes visible with
        # it: without this hide the empty popup sat at (0, 0), covering the "M"
        # brand mark, until the first outside click dismissed it.
        self._feature_popup.hide()
        self.omnibar.installEventFilter(self)
        # Installed after first paint in _deferred_init: an application-wide
        # filter sees every Qt event, and ~18k construction-time events per
        # shell were paying a Python call each in startup profiling.
        self._app_filter_installed = False
        top_layout.addWidget(self.omnibar, 1)

        # Keyboard-first shell: Ctrl+K jumps to the omnibar, Ctrl+1..7 switch
        # straight to a workspace without touching the mouse.
        QShortcut(QKeySequence("Ctrl+K"), self).activated.connect(self._focus_omnibar)
        QShortcut(QKeySequence("Ctrl+Shift+P"), self).activated.connect(self.open_command_palette)
        QShortcut(QKeySequence("F10"), self).activated.connect(self.toggle_focus_mode)
        _workspace_order = ["home", "browser", "history", "ai", "personal", "library", "settings"]
        for _index, _name in enumerate(_workspace_order, start=1):
            _shortcut = QShortcut(QKeySequence("Ctrl+%d" % _index), self)
            _shortcut.activated.connect(lambda _n=_name: self.switch_workspace(_n))

        # One front door for every tool: numbered sections + searchable help.
        self.btn_hub = QPushButton("☰  Hub")
        self.btn_hub.setObjectName("QuietButton")
        self.btn_hub.setAccessibleName("Mei Hub")
        self.btn_hub.setToolTip("Mei Hub — every browser tool in one place (F1)")
        self.btn_hub.clicked.connect(self.open_mei_hub)
        top_layout.addWidget(self.btn_hub)

        # Quiet verbs: the two global actions read as ink on paper, not as
        # filled dashboard buttons competing with the workspace.
        self.btn_sync = QPushButton("↻  Snapshot")
        self.btn_sync.setObjectName("QuietButton")
        self.btn_sync.setAccessibleName("Save a local snapshot")
        self.btn_sync.setToolTip("Save a local snapshot of your profile state (tasks/notes/boards) to disk.")
        self.btn_insights = QPushButton("✦  Insights")
        self.btn_insights.setObjectName("QuietButton")
        self.btn_insights.setAccessibleName("Toggle the insights companion")
        self.btn_insights.setToolTip("Show or hide the contextual companion rail")
        top_layout.addWidget(self.btn_sync)
        top_layout.addWidget(self.btn_insights)
        self.btn_toggle_topbar = QPushButton("▾")
        self.btn_toggle_topbar.setObjectName("TopIconButton")
        self.btn_toggle_topbar.setToolTip("Collapse / expand the top bar")
        self.btn_toggle_topbar.clicked.connect(self._toggle_topbar)
        top_layout.addWidget(self.btn_toggle_topbar)
        self._top_bar = top_bar
        shell_layout.addWidget(top_bar)
        # One warning surface for every unavailable store.  It deliberately sits
        # above the workspace: a corrupt task store must not make Home look like
        # a user with no tasks.
        self.storage_banner = components.StorageHealthBanner(self)
        shell_layout.addWidget(self.storage_banner)
        self._storage_health_timer = QTimer(self)
        self._storage_health_timer.setInterval(30_000)
        self._storage_health_timer.timeout.connect(self.storage_banner.refresh)
        self._storage_health_timer.start()
        self._backup_scheduler = backup_scheduler.BackupScheduler(self.profile_dir)
        self._backup_timer = QTimer(self)
        self._backup_timer.setInterval(30 * 60 * 1000)
        self._backup_timer.timeout.connect(self._maybe_scheduled_backup)
        self._backup_timer.start()
        QTimer.singleShot(5000, self._maybe_scheduled_backup)

        # Omnibar hints come from the shared registry (core.commands) — both the
        # description and the example, so hints cannot drift from the palette or
        # the docs.
        from litebrowser.core.commands import hints as _command_hints

        self._command_hints = _command_hints()

        self.split = QSplitter(Qt.Horizontal)
        shell_layout.addWidget(self.split, 1)

        rail = QWidget()
        rail.setObjectName("LeftRail")
        # A quiet café menu: no repeat of the brand, no heavy dividing slab.
        # The rail is allowed to shrink to its compact width instead of being
        # propped open by a long label's minimum size hint.
        rail.setMinimumWidth(0)
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(12, 18, 12, 18)
        rail_layout.setSpacing(6)
        rail_header = QHBoxLayout()
        rail_header.setSpacing(6)
        profile_name = os.path.basename(self.profile_dir)
        rail_header.addStretch(1)
        self.btn_rail_toggle = QPushButton("«")
        self.btn_rail_toggle.setObjectName("NavToggle")
        self.btn_rail_toggle.setToolTip("Collapse / expand the navigation rail")
        rail_header.addWidget(self.btn_rail_toggle)
        rail_layout.addLayout(rail_header)
        self.rail_meta = QLabel(f"Profile: {profile_name}")
        self.rail_meta.setObjectName("RailProfile")
        self.rail_meta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.rail_meta.setToolTip(f"Active profile: {profile_name}")
        rail_layout.addWidget(self.rail_meta)
        rail_layout.addSpacing(6)
        self.nav_buttons = {}
        self.rail_section_labels = []
        nav_sections = (
            (
                "START",
                (
                    ("home", "Home", "◧"),
                    ("browser", "Browser", "↗"),
                    ("history", "History", "◷"),
                ),
            ),
            (
                "MAKE & KEEP",
                (
                    ("ai", "Ask AI", "✦"),
                    ("personal", "Personal", "◍"),
                    ("library", "Library", "▤"),
                ),
            ),
            ("SETUP", (("settings", "Settings", "⚙"),)),
        )
        for section_name, section_items in nav_sections:
            section_label = QLabel(section_name)
            section_label.setObjectName("RailSectionLabel")
            # Kept in the widget tree for accessibility/theme hooks, but the
            # menu reads cleaner as seven calm rows without uppercase rules.
            section_label.setVisible(False)
            self.rail_section_labels.append(section_label)
            rail_layout.addWidget(section_label)
            for key, label, glyph in section_items:
                button = components.nav_button(label, glyph)
                button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                button.setMinimumWidth(0)
                button.clicked.connect(lambda checked, item=key: self.switch_workspace(item))
                self.nav_buttons[key] = button
                rail_layout.addWidget(button)
        # The rail ends at the last navigation item: account/sync state lives in
        # the status strip at the bottom of the window, where it has room for one
        # readable line instead of a two-line box wedged under the nav.
        rail_layout.addStretch(1)
        self._rail = rail
        # The active item's brass 2px marker lives on the rail (not on the
        # buttons), so it can slide between rows with 160ms easing.
        self._rail_indicator = QFrame(rail)
        self._rail_indicator.setObjectName("RailIndicator")
        self._rail_indicator.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._rail_indicator.hide()
        self.split.addWidget(rail)
        self.split.setHandleWidth(1)

        center_wrap = QWidget()
        center_layout = QVBoxLayout(center_wrap)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(0)
        self.stack = QStackedWidget()
        center_layout.addWidget(self.stack, 1)

        self.status_strip = QWidget()
        self.status_strip.setObjectName("StatusStrip")
        status_layout = QHBoxLayout(self.status_strip)
        status_layout.setContentsMargins(20, 4, 20, 6)
        status_layout.setSpacing(10)
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("StatusPill")
        self.lbl_status.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_status_context = QLabel("")
        self.lbl_status_context.setObjectName("MutedLabel")
        status_layout.addWidget(self.lbl_status)
        status_layout.addWidget(self.lbl_status_context)
        status_layout.addStretch(1)
        # Right side: the profile's sync state. It used to repeat the theme name
        # that the left pill already shows, so the theme+accent pair now appears
        # once (left) and the snapshot/account state once (right).
        self.lbl_sync_pill = QLabel("")
        self.lbl_sync_pill.setObjectName("MutedLabel")
        self.lbl_sync_pill.setToolTip(
            "Local snapshot state for this profile — ↻ Snapshot flushes pending changes to disk."
        )
        status_layout.addWidget(self.lbl_sync_pill)
        center_layout.addWidget(self.status_strip)
        self.split.addWidget(center_wrap)

        self.insights = QFrame()
        self.insights.setObjectName("InsightPanel")
        insights_layout = QVBoxLayout(self.insights)
        insights_layout.setContentsMargins(16, 18, 16, 18)
        insights_layout.setSpacing(10)
        # The companion rail opens like a page margin: a mark, a serif title and
        # the day's quiet facts — not a second dashboard of cards.
        insights_layout.addWidget(components.eyebrow("Companion"))
        insights_title = QLabel("At the table")
        insights_title.setObjectName("DeskTitle")
        insights_layout.addWidget(insights_title)
        self.insight_list = QListWidget()
        self.insight_list.setObjectName("CafeList")
        insights_layout.addWidget(self.insight_list, 1)
        sleeping_card = QFrame()
        sleeping_card.setObjectName("SectionCard")
        sleeping_layout = QVBoxLayout(sleeping_card)
        sleeping_layout.setContentsMargins(10, 10, 10, 10)
        sleeping_layout.setSpacing(4)
        sleeping_layout.addWidget(components.section_header("Sleeping tabs", "Set aside to rest"))
        self.sleeping_tabs_list = QListWidget()
        self.sleeping_tabs_list.setObjectName("CafeList")
        sleeping_layout.addWidget(self.sleeping_tabs_list)
        insights_layout.addWidget(sleeping_card)
        assistant_card = QFrame()
        assistant_card.setObjectName("SectionCard")
        assistant_layout = QVBoxLayout(assistant_card)
        assistant_layout.setContentsMargins(10, 10, 10, 10)
        assistant_layout.setSpacing(5)
        assistant_layout.addWidget(components.section_header("Reading nook", "Ask with context"))
        self.lbl_assistant_scope = QLabel("Context: current workspace")
        self.lbl_assistant_scope.setObjectName("MutedLabel")
        assistant_layout.addWidget(self.lbl_assistant_scope)
        self.ed_ai_quick = QLineEdit()
        self.ed_ai_quick.setPlaceholderText("Ask AI from anywhere...")
        assistant_layout.addWidget(self.ed_ai_quick)
        quick_row = QHBoxLayout()
        self.btn_ai_current = QPushButton("Ask here")
        self.btn_ai_global = QPushButton("Whole profile")
        quick_row.addWidget(self.btn_ai_current)
        quick_row.addWidget(self.btn_ai_global)
        assistant_layout.addLayout(quick_row)
        self.ai_preview = QLabel("Assistant replies will open in AI Workspace.")
        self.ai_preview.setWordWrap(True)
        self.ai_preview.setObjectName("MutedLabel")
        assistant_layout.addWidget(self.ai_preview)
        insights_layout.addWidget(assistant_card)
        self.split.addWidget(self.insights)
        # Collapsible(True) let a 0-width setSizes entry permanently collapse
        # the Insights pane - un-draggable afterwards (pre-1.0 layout bug).
        self.split.setChildrenCollapsible(False)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        self.split.setStretchFactor(2, 0)
        self.split.setSizes([165, 1160, 235])

        # Focus mode paints one tiny escape hatch over the workspace so the
        # keyboard-only shortcut still has a mouse counterpart; every other
        # shell surface (top bar, rail, status strip, companion rail, browser
        # chrome) disappears while focus mode is active.
        self.btn_focus_exit = QPushButton("Exit focus · F10", self)
        self.btn_focus_exit.setObjectName("FocusExitPill")
        self.btn_focus_exit.setToolTip("Leave Focus mode (F10 or Esc)")
        self.btn_focus_exit.setAccessibleName("Exit focus mode")
        self.btn_focus_exit.clicked.connect(self.toggle_focus_mode)
        self.btn_focus_exit.hide()
        self._focus_mode = False
        self._focus_restore = {}

        self.home_page = HomeDashboardPage(self)
        self.browser_page = SearchWindow(
            self.profile_dir, app_dir=self.app_dir, embedded=True, window_slot=self.window_slot
        )
        self.browser_page.set_workspace_id(self.browser_workspace_id, persist=False)
        self.history_page = HistoryPage(self)
        self.ai_page = AIWindow(
            self.profile_dir, app_dir=self.app_dir, embedded=True, inherit_shell_qss=True
        )
        self.personal_page = PersonalWindow(
            self.profile_dir,
            app_dir=self.app_dir,
            embedded=True,
            inherit_shell_qss=True,
            on_open_url=self._open_url_in_browser,
        )
        self.library_page = LibraryPage(self)
        self.settings_page = SettingsPage(self)
        self.settings_page.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.browser_page)
        self.stack.addWidget(self.history_page)
        self.stack.addWidget(self.ai_page)
        self.stack.addWidget(self.personal_page)
        self.stack.addWidget(self.library_page)
        self.stack.addWidget(self.settings_page)
        self.workspace_index = {
            "home": 0,
            "browser": 1,
            "history": 2,
            "ai": 3,
            "personal": 4,
            "library": 5,
            "settings": 6,
        }

        self.omnibar.returnPressed.connect(self._on_omnibar_return)
        self.omnibar.textChanged.connect(self._on_omnibar_text_changed)
        self.btn_sync.clicked.connect(self._run_sync_now)
        self.btn_insights.clicked.connect(self.toggle_insights)
        self.btn_rail_toggle.clicked.connect(self._toggle_rail)
        self.btn_ai_current.clicked.connect(lambda: self.ask_ai_from_shell(scope="current"))
        self.btn_ai_global.clicked.connect(lambda: self.ask_ai_from_shell(scope="global"))
        self.ed_ai_quick.returnPressed.connect(lambda: self.ask_ai_from_shell(scope="current"))

        self._restore_window_state()
        # First-run experience: if there is no persisted session, land on the
        # Home dashboard so users see the hub. Restored sessions already open
        # tabs in the Browser workspace conceptually — keep them on Browser.
        has_persisted_tabs = bool(prefs.session_state_load(self.profile_dir).get("tabs"))
        self.switch_workspace("browser" if has_persisted_tabs else "home")
        # Both app windows need the shared stylesheet immediately.  Previously
        # only the primary workspace ran this deferred pass, leaving the second
        # window looking like an unstyled collection of default Qt controls.
        QTimer.singleShot(50, self._deferred_init)
        self._refresh_search_icon()

    def _dialog_stylesheet(self):
        """Themed QSS for modal dialogs spawned from the shell (command
        palette, prompts, etc.). Mirrors SearchWindow._dialog_stylesheet."""
        return theme.dialog_qss(prefs.resolved_auto_theme(self.profile_dir), prefs.get_accent(self.profile_dir))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_focus_exit()

    def _position_focus_exit(self):
        pill = getattr(self, "btn_focus_exit", None)
        if pill is None or not pill.isVisible():
            return
        x = max(12, self.width() - pill.width() - 18)
        pill.move(x, 16)
        pill.raise_()

    def open_mei_hub(self):
        """Open Mei Hub: all browser tools in numbered sections plus help."""
        from litebrowser.ui import dialogs

        dialogs.show_browser_control_center(self)

    def _get_feature_entries(self):
        """Build (once) the palette/omnibar feature registry on first use."""
        entries = getattr(self, "_feature_entries", None)
        if entries is None:
            from litebrowser.ui.dialogs.shell_palette import _build_entries

            entries = _build_entries(self)
            self._feature_entries = entries
        return entries

    def open_command_palette(self):
        """Open the full searchable command palette (Ctrl+Shift+P)."""
        from litebrowser.ui.dialogs.command_palette import CommandPaletteDialog

        self._hide_feature_popup()
        dialog = CommandPaletteDialog(
            self,
            base_dir=self.profile_dir,
            entries=self._get_feature_entries(),
            on_execute=self._execute_shell_palette,
        )
        dialog.exec_()
        return dialog

    def _run_palette_action(self, action: str):
        """Dispatch one shell-level quick action from the palette registry."""
        from litebrowser.ui import dialogs

        if action == "focus-mode":
            self.toggle_focus_mode()
        elif action == "toggle-rail":
            self._toggle_rail()
        elif action == "toggle-insights":
            self.toggle_insights()
        elif action == "quick-capture":
            self.open_quick_capture()
        elif action == "memory":
            self.open_memory_dialog()
        elif action == "highlights":
            self.open_highlights_dialog()
        elif action == "study-builder":
            if self.switch_workspace("browser"):
                self.browser_page._copilot_study()
        elif action == "digest-tabs":
            if self.switch_workspace("browser"):
                self.browser_page._copilot_digest_tabs()
        elif action == "open-settings":
            self.switch_workspace("settings")
        elif action == "hotkeys":
            dialogs.show_hotkeys_hub(self)
        elif action == "help":
            dialogs.show_browser_control_center(self)

    def toggle_focus_mode(self):
        """Lean Focus mode (F10/Esc): hide the shell chrome and browser chrome
        while keeping the workspace usable; restores the exact previous state."""
        if getattr(self, "_closing", False):
            return
        entering = not getattr(self, "_focus_mode", False)
        chrome = (
            getattr(self, "_top_bar", None),
            getattr(self, "_rail", None),
            getattr(self, "insights", None),
            getattr(self, "status_strip", None),
        )
        browser_page = getattr(self, "browser_page", None)
        if entering:
            self._focus_restore = {
                "chrome": [(widget, bool(widget.isVisible())) for widget in chrome if widget is not None],
                "browser_zen": bool(getattr(browser_page, "_zen_mode", False)),
            }
            self._hide_feature_popup()
            for widget, _visible in self._focus_restore["chrome"]:
                widget.setVisible(False)
            self._last_shell_layout_key = None
            self._apply_compact_shell_layout()
            if browser_page is not None and hasattr(browser_page, "set_zen_mode"):
                browser_page.set_zen_mode(True, announce=False)
            self._focus_mode = True
            pill = getattr(self, "btn_focus_exit", None)
            if pill is not None:
                pill.adjustSize()
                pill.show()
                self._position_focus_exit()
                from litebrowser.ui import motion

                motion.rise(pill, 6, transition="dialog", base_dir=self.profile_dir)
                motion.pulse_property(pill, "pulse", base_dir=self.profile_dir)
                pill.raise_()
            self._flash_status("Focus mode — F10 or Esc to exit")
            return

        self._focus_mode = False
        restore = self._focus_restore or {}
        for widget, visible in restore.get("chrome", []):
            try:
                widget.setVisible(bool(visible))
            except RuntimeError:
                pass
        self._last_shell_layout_key = None
        self._apply_compact_shell_layout()
        if browser_page is not None and hasattr(browser_page, "set_zen_mode"):
            if not restore.get("browser_zen", False):
                browser_page.set_zen_mode(False, announce=False)
        pill = getattr(self, "btn_focus_exit", None)
        if pill is not None:
            pill.hide()
        self._flash_status("Focus mode off")

    def eventFilter(self, obj, ev):
        # This filter is installed application-wide, so it sees every event in
        # both shells. Check the cheap event type first instead of querying
        # QApplication.instance()/widget visibility for every paint and timer
        # event (hundreds of thousands during startup).
        event_type = ev.type()
        if event_type == QEvent.Type.Quit:
            if obj is QApplication.instance():
                windows = [window for window in QApplication.topLevelWidgets() if isinstance(window, AppShell) and not window._closing]
                if not all(window.persist_state() for window in windows):
                    return True
        elif event_type == QEvent.Type.KeyPress:
            if (
                getattr(self, "_focus_mode", False)
                and ev.key() == Qt.Key.Key_Escape
                and QApplication.activeModalWidget() is None
            ):
                target = obj if isinstance(obj, QWidget) else None
                if target is None or target.window() is self:
                    self.toggle_focus_mode()
                    return True
            # Arrow keys / Esc steer the inline feature popup while it is open.
            popup = getattr(self, "_feature_popup", None)
            if obj is getattr(self, "omnibar", None) and popup is not None and popup.isVisible():
                key = ev.key()
                if key == Qt.Key_Down:
                    popup.setCurrentRow(min(popup.count() - 1, popup.currentRow() + 1))
                    return True
                if key == Qt.Key_Up:
                    popup.setCurrentRow(max(0, popup.currentRow() - 1))
                    return True
                if key == Qt.Key_Escape:
                    self._hide_feature_popup()
                    return True
        elif event_type == QEvent.Type.MouseButtonPress:
            # Outside click (anywhere but the popup or the omnibar) closes it,
            # mimicking the Qt.Popup dismissal without stealing keyboard focus.
            popup = getattr(self, "_feature_popup", None)
            if obj is not self and isinstance(obj, QWidget) and popup is not None and popup.isVisible():
                if obj is popup or obj is self.omnibar or popup.isAncestorOf(obj):
                    return False
                self._hide_feature_popup()
        return super().eventFilter(obj, ev)

    def _announce_focus(self, status: dict):
        """Show the running focus timer state in the status strip."""
        if status.get("running"):
            remaining = int(status.get("remaining", 0))
            mm, ss = divmod(remaining, 60)
            self.lbl_status.setText("Focus: %02d:%02d left — %s" % (mm, ss, status.get("session", {}).get("label", "")))
        else:
            self.lbl_status.setText("No focus session running. Try /focus 25")

    def toggle_insights(self):
        self._insights_user_toggled = True
        self.insights.setVisible(not self.insights.isVisible())
        if self.insights.isVisible():
            theme.animate_entrance(self.insights)
        self._apply_compact_shell_layout()

    def _toggle_rail(self):
        self._rail_collapsed = not getattr(self, "_rail_collapsed", False)
        self._animate_rail_toggle()

    def _rail_label_widgets(self):
        widgets = [button for button in (getattr(self, "nav_buttons", {}) or {}).values()]
        widgets.extend(getattr(self, "rail_section_labels", []) or [])
        meta = getattr(self, "rail_meta", None)
        if meta is not None:
            widgets.append(meta)
        return widgets

    def _set_rail_labels_hidden(self, hidden: bool):
        """Glyph-only rail: section labels and profile line go, nav text drops
        back to the bare glyph so the width slide never shows clipped words."""
        labels = {
            "home": ("Home", "◧"),
            "browser": ("Browser", "↗"),
            "history": ("History", "◷"),
            "ai": ("Ask AI", "✦"),
            "personal": ("Personal", "◍"),
            "library": ("Library", "▤"),
            "settings": ("Settings", "⚙"),
        }
        for key, button in (getattr(self, "nav_buttons", {}) or {}).items():
            name, glyph = labels.get(key, (key, "◆"))
            button.setText(glyph if hidden else glyph + "   " + name)
        for label in (getattr(self, "rail_section_labels", []) or []):
            label.setVisible(not hidden)
        meta = getattr(self, "rail_meta", None)
        if meta is not None:
            meta.setVisible(not hidden)

    def _fade_rail_labels_in(self):
        """Fade the rail's text in via painted alpha (a colour ramp on the
        widgets' own stylesheets — never a QGraphicsOpacityEffect)."""
        widgets = self._rail_label_widgets()
        if not widgets:
            return
        try:
            if prefs.reduced_motion_enabled(self.profile_dir):
                for widget in widgets:
                    widget.clearStyleSheet()
                return
            duration = max(1, int(prefs.motion_duration_ms(self.profile_dir, "standard")))
        except Exception:
            duration = 160
        try:
            from litebrowser.core import theme_data

            mode = prefs.resolved_auto_theme(self.profile_dir) if self.profile_dir else theme_data.DEFAULT_THEME
            pal = theme_data._palette(mode, prefs.get_accent(self.profile_dir) if self.profile_dir else None)
            text = str(pal.get("TEXT", "#2C241B"))
        except Exception:
            text = "#2C241B"
        hex_text = text.lstrip("#")
        try:
            red, green, blue = int(hex_text[0:2], 16), int(hex_text[2:4], 16), int(hex_text[4:6], 16)
        except Exception:
            red, green, blue = 44, 36, 27
        for widget in widgets:
            widget.setStyleSheet("color: rgba(%d, %d, %d, 0);" % (red, green, blue))
        animation = QVariantAnimation(self)
        animation.setDuration(duration)
        animation.setEasingCurve(QEasingCurve.Type.OutQuad)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)

        def _on_value(alpha):
            style = "color: rgba(%d, %d, %d, %s);" % (red, green, blue, round(float(alpha), 3))
            for widget in widgets:
                try:
                    widget.setStyleSheet(style)
                except RuntimeError:
                    pass  # widget deleted mid-fade: never abort the app

        def _on_finished():
            for widget in widgets:
                try:
                    widget.clearStyleSheet()
                except RuntimeError:
                    pass

        animation.valueChanged.connect(_on_value)
        animation.finished.connect(_on_finished)
        self._rail_label_animation = animation
        animation.start()

    def _animate_rail_toggle(self):
        """Collapse/expand the rail: the width slides over 180ms (the "dialog"
        motion token); on expansion the labels fade in at the end of the slide."""
        split = getattr(self, "split", None)
        expanding = not getattr(self, "_rail_collapsed", False)
        duration = 0
        try:
            if not prefs.reduced_motion_enabled(self.profile_dir):
                duration = int(prefs.motion_duration_ms(self.profile_dir, "dialog"))
        except Exception:
            duration = 0
        start_sizes = list(split.sizes()) if split is not None else []
        if expanding and duration > 0:
            # Glyph-only during the slide; the names arrive after the width.
            self._set_rail_labels_hidden(True)
        self._apply_compact_shell_layout()
        end_sizes = list(split.sizes()) if split is not None else []
        if (
            split is None
            or duration <= 0
            or len(start_sizes) != len(end_sizes)
            or start_sizes == end_sizes
        ):
            self._sync_rail_indicator(animate=False)
            return
        if expanding:
            split.setSizes(start_sizes)
        animation = QVariantAnimation(self)
        animation.setDuration(duration)
        animation.setEasingCurve(QEasingCurve.Type.InOutQuad)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)

        def _on_value(t):
            factor = float(t)
            split.setSizes(
                [int(s + (e - s) * factor) for s, e in zip(start_sizes, end_sizes)]
            )

        def _on_finished():
            split.setSizes(end_sizes)
            if expanding:
                self._set_rail_labels_hidden(False)
                self._fade_rail_labels_in()
            self._sync_rail_indicator(animate=False)

        animation.valueChanged.connect(_on_value)
        animation.finished.connect(_on_finished)
        self._rail_animation = animation
        animation.start()

    def _sync_rail_indicator(self, animate: bool = False):
        """Place the brass marker on the active row, sliding when asked."""
        indicator = getattr(self, "_rail_indicator", None)
        rail = getattr(self, "_rail", None)
        if indicator is None or rail is None:
            return
        button = (getattr(self, "nav_buttons", {}) or {}).get(getattr(self, "_active_workspace", ""))
        if button is None or not button.isVisible():
            indicator.hide()
            return
        top_left = button.mapTo(rail, QPoint(0, 0))
        target = QRect(top_left.x() + 2, top_left.y() + 9, 3, max(12, button.height() - 18))
        duration = 0
        try:
            if not prefs.reduced_motion_enabled(self.profile_dir):
                duration = int(prefs.motion_duration_ms(self.profile_dir, "standard"))
        except Exception:
            duration = 0
        if animate and duration > 0 and indicator.isVisible():
            animation = QVariantAnimation(self)
            animation.setDuration(duration)
            animation.setEasingCurve(QEasingCurve.Type.InOutQuad)
            animation.setStartValue(QRect(indicator.geometry()))
            animation.setEndValue(QRect(target))
            animation.valueChanged.connect(indicator.setGeometry)
            self._rail_indicator_animation = animation
            animation.start()
        else:
            indicator.setGeometry(target)
        indicator.show()
        indicator.raise_()

    def _toggle_topbar(self):
        self._topbar_collapsed = not getattr(self, "_topbar_collapsed", False)
        self._apply_topbar_collapse()

    def _apply_topbar_collapse(self):
        """Hide every top-bar widget except the collapse toggle, then restore.

        Collapsed, the bar is a slim strip with the expand chip sitting at the
        right edge (same chip size as the expanded toggle) instead of stretching
        the button across the window and clipping it.  Expanded, the bar returns
        to the compact single-row height it has on first launch.
        """
        collapsed = getattr(self, "_topbar_collapsed", False)
        button = getattr(self, "btn_toggle_topbar", None)
        if button is not None:
            button.setText("▴" if collapsed else "▾")
            button.setObjectName("TopbarExpand" if collapsed else "TopIconButton")
            style = button.style()
            if style is not None:
                style.unpolish(button)
                style.polish(button)
        top_bar = getattr(self, "_top_bar", None)
        if top_bar is None:
            return
        layout = top_bar.layout()
        for index in range(layout.count()):
            item = layout.itemAt(index)
            widget = item.widget() if item else None
            if widget is not None and widget is not button:
                widget.setVisible(not collapsed)
        if button is not None:
            layout.setAlignment(
                button,
                (Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if collapsed
                else Qt.AlignmentFlag(0),
            )
            button.setMaximumWidth(56 if collapsed else 16777215)
        # The collapsed strip needs tight vertical margins so the 26px chip fits.
        layout.setContentsMargins(24, 4, 24, 4) if collapsed else layout.setContentsMargins(24, 14, 24, 14)
        if collapsed:
            top_bar.setMinimumHeight(36)
            top_bar.setMaximumHeight(36)
        else:
            top_bar.setMinimumHeight(0)
            top_bar.setMaximumHeight(16777215)
        # Re-apply the control metrics: while collapsed the toggle keeps its
        # compact chip height instead of inheriting the 40px omnibar height.
        self._apply_compact_shell_layout()

    def refresh_shell(self, force_deep: bool = False):
        # Distraction Shield follows the focus session; refresh_shell runs on
        # every command + the auto-theme tick, so the shield flips within ~5 min.
        self._refresh_shield_state()
        # Auto theme: the café flips day/night palettes with the clock when on.
        theme_name = prefs.resolved_auto_theme(self.profile_dir)
        # Re-polishing 8 top-level widgets reparses a ~790-line QSS sheet and
        # repaints every child. Only do it when the theme/accent actually
        # changed (v6.4 did it for every omnibar command — visible lag).
        accent = prefs.get_accent(self.profile_dir)
        qss_key = (theme_name, accent)
        if force_deep or qss_key != getattr(self, "_qss_key", None):
            self._qss_key = qss_key
            self._refresh_search_icon()
            palette = theme.palette(theme_name, accent, self.profile_dir)
            self._apply_brand_logo(not theme._is_light_color(palette["MAIN_BG"]))
            qss = theme.main_qss(theme_name, accent)
            # Set the sheet once on the shell: Qt cascades it to child pages.
            # Only children that carry their own explicit sheet (SearchWindow,
            # or a stale sheet left by a future page) need an explicit update.
            _set_stylesheet_if_changed(self, qss)
            for widget in (
                self.home_page,
                self.browser_page,
                self.history_page,
                self.ai_page,
                self.personal_page,
                self.library_page,
                self.settings_page,
            ):
                if widget.styleSheet():
                    _set_stylesheet_if_changed(widget, qss)
            # Popups are separate top-levels: keep the tray menu on-theme.
            tray = getattr(self, "tray", None)
            if tray is not None and tray.contextMenu() is not None:
                _set_stylesheet_if_changed(tray.contextMenu(), qss)
            # The browser chrome paints part of itself with inline styles (tab
            # rows, connection pill), which a stylesheet re-apply does not reach.
            browser_page = getattr(self, "browser_page", None)
            if browser_page is not None and hasattr(browser_page, "refresh_chrome_theme"):
                browser_page.refresh_chrome_theme()
            self.personal_page._refresh_calendar()
            # Profile-wide appearance applies to every open workspace window.
            for peer in QApplication.topLevelWidgets():
                if isinstance(peer, AppShell) and peer is not self and peer.profile_dir == self.profile_dir and not peer._closing and getattr(peer, "_qss_key", None) != qss_key:
                    peer.refresh_shell()
        self.home_page.refresh()
        self.history_page.refresh()
        self.library_page.refresh(self.library_page.ed_search.text().strip())
        self.settings_page.refresh()
        account = life_service.load_sync_account(self.profile_dir)
        sync_state = life_service.load_sync_state(self.profile_dir)
        pending = int(sync_state.get("pending_changes", 0) or 0)
        status = account.get("display_name") or "Offline-ready"
        self.lbl_status.setText(self._theme_status_text())
        self.lbl_status_context.setText(f"Last sync: {_format_ts(int(sync_state.get('last_sync_at', 0) or 0))}")
        self.lbl_sync_pill.setText(f"{status} · {pending} pending" if pending else status)
        self._refresh_insights()
        self._apply_compact_shell_layout()
        if self.stack.currentIndex() == self.workspace_index["personal"]:
            self.personal_page.refresh_all()

    def _sync_auto_theme_timer(self):
        """Start/stop the auto-theme watcher to match the saved preference."""
        if prefs.get_auto_theme(self.profile_dir) or prefs.get_pref(self.profile_dir, "appearance_mode", "palette") == "system":
            if getattr(self, "_auto_theme_timer", None) is None:
                self._auto_theme_timer = QTimer(self)
                self._auto_theme_timer.timeout.connect(self._check_appearance_change)
            self._auto_theme_timer.setInterval(2000 if prefs.get_pref(self.profile_dir, "appearance_mode", "palette") == "system" else 5 * 60 * 1000)
            self._auto_theme_timer.start()
        elif getattr(self, "_auto_theme_timer", None) is not None:
            self._auto_theme_timer.stop()
        self.refresh_shell()

    def _check_appearance_change(self):
        # Poll only the small preference/OS state, not every list and draft.
        key = (prefs.resolved_auto_theme(self.profile_dir), prefs.get_accent(self.profile_dir))
        if key != getattr(self, "_qss_key", None):
            self.refresh_shell()

    def _deferred_init(self):
        self.refresh_shell()
        self._refresh_taskbar_icon()
        # Every visible string is selectable/copyable: labels highlight with
        # the mouse, buttons get a right-click "Copy text" menu. Deferred until
        # after the first paint: walking hundreds of labels found at startup
        # cost ~70ms per shell before a single window was visible.
        from litebrowser.ui.textselect import enable_text_selection

        enable_text_selection(self)
        if not getattr(self, "_closing", False) and not getattr(self, "_app_filter_installed", False):
            QApplication.instance().installEventFilter(self)
            self._app_filter_installed = True
        if self.window_slot == "primary":
            QTimer.singleShot(1500, self._startup_update_check)
            # First-run wizard: once per profile, skippable at every step.
            if not prefs.get_pref(self.profile_dir, "onboarding_done", False):
                QTimer.singleShot(900, lambda: self._safe_onboarding())
            self._init_tray()
            self._init_break_reminders()
            self._init_study_reminder()
            self._init_routines_timer()
            self._init_page_monitor()

    def _apply_brand_logo(self, dark):
        """Swap the top-bar cup mark, window icon and tray icon for the theme.

        The illustrated logo has a cream-tile light cut-out and an espresso-tile
        dark cut-out.  It follows the profile's resolved light/dark theme in the
        shell, on the window/taskbar icon and in the tray.
        """
        from litebrowser.ui.icons import app_icon, brand_pixmap, refresh_taskbar_icon

        dark = bool(dark)
        previous = getattr(self, "_brand_dark", None)
        self._brand_dark = dark
        glyph = getattr(self, "brand_glyph", None)
        if glyph is not None:
            pix = brand_pixmap(getattr(self, "app_dir", None), dark=dark, size=34)
            if not pix.isNull():
                glyph.setPixmap(pix)
        icon = app_icon(getattr(self, "app_dir", None), dark=dark)
        if not icon.isNull():
            self.setWindowIcon(icon)
            app = QApplication.instance()
            if app is not None:
                app.setWindowIcon(icon)
            tray = getattr(self, "tray", None)
            if tray is not None:
                try:
                    tray.setIcon(icon)
                except (AttributeError, RuntimeError, TypeError):
                    pass
        if (
            previous is not None
            and previous != dark
            and getattr(self, "_taskbar_icon_refreshed", False)
        ):
            refresh_taskbar_icon(self, getattr(self, "app_dir", None), dark=dark)

    def _refresh_taskbar_icon(self):
        """Re-publish the Mei app icon after the initial shell refresh.

        Explorer can query WM_GETICON while the first stylesheet polish is
        still blocking the UI thread and cache Qt's generic fallback. Once the
        refresh settles, send fresh HICONs so the taskbar button shows Mei.
        """
        if getattr(self, "_taskbar_icon_refreshed", False):
            return
        self._taskbar_icon_refreshed = True
        from litebrowser.ui.icons import refresh_taskbar_icon

        if getattr(self, "_brand_dark", False):
            refresh_taskbar_icon(self, getattr(self, "app_dir", None), dark=True)
        else:
            refresh_taskbar_icon(self, getattr(self, "app_dir", None))

    def _init_tray(self):
        """System tray (primary shell only): quick actions + native toasts."""
        try:
            from PyQt5.QtWidgets import QSystemTrayIcon

            if not QSystemTrayIcon.isSystemTrayAvailable():
                return
            from litebrowser.ui.tray import MeiTray

            self.tray = MeiTray(self)
        except Exception:
            self.tray = None
        self._init_global_hotkey()

    def _init_global_hotkey(self):
        """Ctrl+Alt+M anywhere in Windows opens the quick-note overlay.

        Uses RegisterHotKey via ctypes; if the OS refuses (already taken,
        restricted session) we degrade to tray-only — no crash, no nag."""
        if not sys.platform.startswith("win"):
            return
        try:
            import ctypes
            import ctypes.wintypes

            self._hotkey_msg_id = 0xB00B  # app-local WM_HOTKEY identifier
            MOD_CONTROL, MOD_ALT = 0x0002, 0x0001
            if not ctypes.windll.user32.RegisterHotKey(None, self._hotkey_msg_id, MOD_CONTROL | MOD_ALT, ord("M")):
                self._hotkey_msg_id = None
                return
            # Poll-based check is heavier than a nativeEventFilter, but ctypes
            # callbacks into a Qt app need a message window; a 1s PeekMessage
            # loop on a timer thread is the pragmatic free route.
            self._hotkey_timer = QTimer(self)
            self._hotkey_timer.setInterval(400)

            def _poll():
                # Guard every tick: an exception escaping a Qt slot can abort
                # the whole process (PyQt5 default excepthook policy).
                try:
                    msg = ctypes.wintypes.MSG()
                    while ctypes.windll.user32.PeekMessageW(
                        ctypes.byref(msg), None, 0x0312, 0x0312, 0x0001
                    ):  # PM_REMOVE, WM_HOTKEY range
                        if msg.message == 0x0312 and msg.wParam == self._hotkey_msg_id:
                            self._open_quick_note_overlay()
                except Exception:
                    self._hotkey_timer.stop()

            self._hotkey_timer.timeout.connect(_poll)
            self._hotkey_timer.start()
        except Exception:
            self._hotkey_msg_id = None

    def _open_quick_note_overlay(self):
        """Global Quick Capture overlay (Ctrl+Alt+M) — note, task, link, or card."""
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.open_quick_capture()

    def show_toast(self, message: str):
        """Small bottom-of-window confirmation (paper pill, sage dot, 3s).

        The passcode flow confirms through this instead of a modal box; the
        toast itself is shared chrome in ``litebrowser.ui.notices``.
        """
        from litebrowser.ui.notices import show_toast

        show_toast(self, message)

    def system_notify(self, title: str, message: str):
        """Native toast via the tray when available; in-app toast otherwise."""
        tray = getattr(self, "tray", None)
        if tray is not None and tray.isVisible():
            tray.notify(title, message)
        else:
            self._flash_status(f"{title} — {message}")

    def run_in_background(self, work, on_done=None):
        """Run blocking work (network, disk sweeps) off the GUI thread.

        ``on_done`` is invoked back on the GUI thread with the finished future,
        which is the only safe way for a page to touch widgets from work that
        had to leave the main thread (Google sign-in, token refresh, sync).
        """
        future = self._executor.submit(work)
        if on_done is not None:
            future.add_done_callback(lambda done: self.background_done.emit(done, on_done))
        return future

    def _deliver_background_result(self, future, callback):
        if self._closing:
            return
        try:
            callback(future)
        except Exception as exc:  # a page callback must never kill the shell
            from litebrowser.core.log import get_logger

            get_logger("app_shell").debug("background callback failed: %s", exc)

    def _safe_onboarding(self):
        try:
            from litebrowser.ui.onboarding import show_onboarding

            show_onboarding(self)
        except Exception as exc:
            _log.warning("onboarding dialog failed to open: %s", exc)
        # Auto theme watch: refresh_shell re-evaluates resolved_auto_theme; a
        # cheap no-op when the palette is unchanged (signature-keyed re-polish).
        self._sync_auto_theme_timer()

    def _refresh_insights(self):
        if self._private_locked or security.has_passcode(self.profile_dir) and not (security.is_unlocked(self.profile_dir) or self._unlocked_spaces):
            self.insight_list.clear()
            self.insight_list.addItem("Unlock Personal to see your private workspace")
            self.ai_preview.clear()
            self._insight_cache = None
            return
        now = time.time()
        if self._insight_cache and (now - self._insight_cache_time) < 10:
            cached_snap, cached_texts = self._insight_cache
            self.insight_list.clear()
            for text in cached_texts:
                self.insight_list.addItem(text)
            self.sleeping_tabs_list.clear()
            self.lbl_assistant_scope.setText(f"Context: {self._current_ai_scope_label()}")
            return
        self.insight_list.clear()
        try:
            snapshot = life_service.get_dashboard_snapshot(self.profile_dir)
        except Exception:
            snapshot = {"tasks_pending": 0, "events_upcoming": [], "saved_pages_total": 0}
        suggestions = [
            f"{snapshot['tasks_pending']} pending tasks",
            f"{len(snapshot['events_upcoming'])} upcoming events",
            f"{snapshot['saved_pages_total']} saved pages",
            "/task <title> to create a task",
            "/note <cat>/<title> to create a note",
            "/ask <question> for AI help",
            "/guide for walkthrough",
        ]
        # Insight AI on: surface the page currently open in the browser so the
        # user sees the assistant can read it (its full text is attached to
        # every /ask while the insights panel is visible).
        if self.insights.isVisible():
            browser = self.browser_page.current_browser()
            if browser is not None:
                url = browser.url().toString()
                if url and url not in ("about:blank", "about:newtab"):
                    title = browser.title() or url
                    suggestions.insert(0, f"Reading browser: {title}")
                    suggestions.insert(1, f"Full page text ready for AI · {url[:56]}")
        for text in suggestions:
            self.insight_list.addItem(text)
        self._insight_cache = (snapshot, suggestions)
        self._insight_cache_time = now
        self.sleeping_tabs_list.clear()
        self.lbl_assistant_scope.setText(f"Context: {self._current_ai_scope_label()}")

    def set_sleeping_tabs(self, titles):
        self.sleeping_tabs_list.clear()
        titles = list(titles or [])
        if not titles:
            self.sleeping_tabs_list.addItem("No sleeping tabs")
            return
        for title in titles[:12]:
            self.sleeping_tabs_list.addItem(title)

    def _relock_private_spaces(self):
        self._unlocked_spaces.clear()
        self._private_locked = True
        if not hasattr(self, "stack"):
            return
        # Save pending local edits before hiding private views in every window.
        self.personal_page._flush_note_edits()
        if self.stack.currentWidget() in (self.personal_page, self.ai_page, self.library_page):
            self.switch_workspace("home")
        self.insights.hide()
        self.ai_preview.clear()
        self._insight_cache = None
        self.ai_page.relock()
        self.home_page.refresh()
        self.history_page.refresh()

    def switch_workspace(self, name: str) -> bool:
        if name not in self.workspace_index:
            # Unknown workspace names must not raise inside a UI slot.
            return False
        # Never leave the inline feature list floating over another screen.
        self._hide_feature_popup()
        current_name = next((key for key, index in self.workspace_index.items() if index == self.stack.currentIndex()), "")
        if current_name in ("ai", "personal", "library") and name != current_name and not security.is_unlocked(self.profile_dir):
            self._unlocked_spaces.discard(current_name)
        workspace_label = _workspace_display_name(name)
        if name in ("ai", "personal", "library") and name not in self._unlocked_spaces:
            if not security.ensure_unlocked(self, self.profile_dir, title=f"Open {workspace_label}"):
                return False
            self._unlocked_spaces.add(name)
            self._private_locked = False
            self.ai_page._privacy_locked = False
            self.home_page.refresh()
        previous = self.stack.currentIndex()
        self.stack.setCurrentIndex(self.workspace_index[name])
        self._active_workspace = name
        for key, button in self.nav_buttons.items():
            button.setChecked(key == name)
        self._sync_rail_indicator(animate=True)
        self.lbl_status.setText(f"Workspace: {workspace_label}")
        if name == "library":
            self.library_page.refresh(self.library_page.ed_search.text().strip())
        if name == "history":
            self.history_page.refresh()
        if name == "settings":
            self.settings_page.refresh()
        if name == "personal":
            self.personal_page.refresh_all()
        if name == "browser":
            # Keep browsing full-width on first launch, but respect the user's
            # explicit "✦ Insights" toggle (insight AI reads the browser page).
            if not getattr(self, "_insights_user_toggled", False):
                self.insights.hide()
        elif self.width() < 1180:
            self.insights.hide()
        # The insights list reflects the current workspace + browser page, so
        # drop the cache on every workspace switch and rebuild it when visible.
        self._insight_cache = None
        if self.insights.isVisible():
            self._refresh_insights()
        if previous != self.stack.currentIndex() and name != "browser":  # #[c] avoid compositing a QWebEngine surface.
            theme.animate_entrance(self.stack.currentWidget())
            self._animate_workspace_change(name, current_name)
        self._apply_compact_shell_layout()
        return True

    def _animate_workspace_change(self, name: str, previous_name: str = ""):
        """Modern page transition without touching the composited browser:
        the incoming page slides in from the direction of travel (never an
        opacity effect), the status line reveals with a short character
        reveal and the pill pulses once, and an open insights rail pulses so
        the new workspace's facts read as fresh. Honours Reduce motion."""
        from litebrowser.ui import motion

        page = self.stack.currentWidget()
        if page is not None and name != "browser":
            direction = self._workspace_direction(previous_name, name)
            self._slide_page_in(page, direction)
        if not motion.allowed(self.profile_dir):
            self.lbl_status.setText(f"Workspace: {_workspace_display_name(name)}")
            return
        if not getattr(self, "_status_reveal_running", False):
            self.lbl_status.setText(f"Workspace: {_workspace_display_name(name)}")
            motion.pulse_property(self.lbl_status, "pulse", base_dir=self.profile_dir)
        if getattr(self, "insights", None) is not None and self.insights.isVisible():
            motion.pulse_property(self.insights, "pulse", base_dir=self.profile_dir)

    def _workspace_direction(self, previous_name: str, name: str) -> int:
        """+1 when the new workspace sits to the right of the old one in the
        rail, -1 when to the left (0 for the same or an unknown pair)."""
        order = getattr(self, "_workspace_order", None)
        if not order:
            keys = [key for key in getattr(self, "workspace_index", {}) or {}]
            order = {key: index for index, key in enumerate(keys)}
            self._workspace_order = order
        if previous_name not in order or name not in order:
            return 0
        return 1 if order[name] > order[previous_name] else -1

    def _stop_page_slide(self, page=None):
        animations = getattr(self, "_workspace_slide_animations", None)
        if animations is None:
            animations = {}
            self._workspace_slide_animations = animations
        if page is not None:
            anim = animations.pop(page, None)
            if anim is not None:
                try:
                    anim.stop()
                except RuntimeError:
                    pass
            self._settle_page(page)
            return
        for anim in list(animations.values()):
            try:
                anim.stop()
            except RuntimeError:
                pass
        animations.clear()

    def _slide_page_in(self, page, direction: int = 0):
        """Slide the incoming workspace in: 14px horizontally from the side
        of travel plus a 6px rise, settling on the stack's contents rect.
        Pages are frame containers (the composited browser page is excluded
        by the caller), so moving the widget briefly is safe. A single
        receiver object owns the timing so frequent switches never leave
        Python closures on C++-owned animations."""
        from litebrowser.ui import motion

        if page is None or self.stack is None:
            return
        self._stop_page_slide(page)
        span = motion.duration(self.profile_dir, "standard")
        if span <= 0:
            self._settle_page(page)
            return
        offset_x = float(direction) * 14.0
        # Keep only the newest flight: stop and drop every older page first.
        for other in list(self._workspace_slide_animations):
            if other is not page:
                self._stop_page_slide(other)
        animation = QVariantAnimation(self)
        animation.setDuration(max(110, int(span) + 60))
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.setStartValue(1.0)
        animation.setEndValue(0.0)

        # The value receiver is a small QObject parented to the stack so the
        # callback lives as long as the animation (a bare closure referenced
        # only by a C++-owned signal made PyQt treat it as destroyed).
        receiver = _PageSlideReceiver(self, page, offset_x, 6.0)
        animation.valueChanged.connect(receiver.apply)
        animation.finished.connect(self._finish_page_slide)
        animation.finished.connect(animation.deleteLater)
        self._workspace_slide_animations[page] = animation
        receivers = getattr(self, "_page_slide_receivers", None)
        if receivers is None:
            receivers = []
            self._page_slide_receivers = receivers
        receivers.append(receiver)
        animation.start()

    def _finish_page_slide(self):
        sender = self.sender()
        animations = getattr(self, "_workspace_slide_animations", None)
        if animations:
            for page, anim in list(animations.items()):
                if anim is sender:
                    animations.pop(page, None)
                    self._settle_page(page)
                    break
        receivers = getattr(self, "_page_slide_receivers", None)
        if receivers:
            for rec in list(receivers):
                try:
                    rec.deleteLater()
                except RuntimeError:
                    pass
            receivers.clear()

    def _settle_page(self, page):
        try:
            if self.stack is not None and page is not None:
                page.setGeometry(self.stack.contentsRect())
        except RuntimeError:
            pass

    def current_browser_widget(self):
        return self.browser_page

    def quick_task_dialog(self):
        title = self.omnibar.text().strip() or "Quick task"
        if title.startswith("/task"):
            title = title[5:].strip() or "Quick task"
        life_service.add_task(self.profile_dir, title)
        self.refresh_shell()
        self.switch_workspace("personal")
        QMessageBox.information(self, "Task", f"Created task: {title}")

    def _quick_capture_context(self) -> dict:
        """Read optional page context without carrying private-tab data across."""
        from litebrowser.services import tab_sets

        research = tab_sets.get_active_research_workspace(self.profile_dir)
        research_title = research.get("title", "") if research else ""
        browser = self.browser_page.current_browser()
        if browser is None:
            return {"research_workspace_title": research_title} if research_title else {}
        try:
            profile = browser.page().profile()
            if profile is None or profile.isOffTheRecord():
                return {"private": True}
            return {
                "title": browser.title() or "",
                "url": browser.url().toString() or "",
                "selected_text": browser.selectedText() or "",
                "research_workspace_title": research_title,
            }
        except (AttributeError, RuntimeError):
            # If privacy state cannot be verified, do not attach page contents.
            return {"private": True}

    def open_quick_capture(self):
        """Open the review-first capture flow and save through existing stores."""
        from litebrowser.ui.dialogs.quick_capture import QuickCaptureDialog

        dialog = QuickCaptureDialog(self.profile_dir, self._quick_capture_context(), self)
        if dialog.exec() != QDialog.Accepted:
            return
        if dialog.capture_payload:
            self._save_quick_capture_payload(dialog.capture_payload)

    def _open_quick_capture_context(self, context: dict):
        """Open the capture dialog with a context supplied by a page bubble."""
        from litebrowser.ui.dialogs.quick_capture import QuickCaptureDialog

        dialog = QuickCaptureDialog(self.profile_dir, context if isinstance(context, dict) else {}, self)
        if dialog.exec() != QDialog.Accepted:
            return
        if dialog.capture_payload:
            self._save_quick_capture_payload(dialog.capture_payload)

    def _save_quick_capture_payload(self, payload: dict):
        from litebrowser.services import flashcard_service, tab_sets

        if not isinstance(payload, dict):
            return
        kind = payload.get("kind")
        if kind not in ("note", "task", "link", "flashcard"):
            return
        research = tab_sets.get_active_research_workspace(self.profile_dir)
        reference_type = {"note": "note", "task": "task", "link": "saved_page", "flashcard": "flashcard"}.get(kind)
        reference_id = ""
        source_url = str(payload.get("source_url") or "").strip()
        source_title = str(payload.get("source_title") or "").strip()
        source_line = f"\n\nSource: {source_title or source_url}" + (f" - {source_url}" if source_title and source_url else "")
        try:
            if kind == "note":
                content = payload["content"] or f"# {payload['title']}\n\n"
                if source_url and source_url not in content:
                    content = content.rstrip() + source_line
                item = personal_service.create_note(
                    self.profile_dir,
                    payload["title"],
                    content,
                    category=payload.get("category") or "General",
                )
                reference_id = str(item.get("id") or "")
                if source_url:
                    from litebrowser.core.page_url import page_url_key
                    from litebrowser.services import link_service

                    key = page_url_key(source_url)
                    for page in life_service.load_saved_pages(self.profile_dir):
                        if page_url_key(page.get("url", "")) == key:
                            link_service.add_link(self.profile_dir, "note", reference_id, "saved_page", str(page.get("id") or ""), label="captured_from")
                            break
                self.refresh_shell()
                if self.switch_workspace("personal"):
                    self.personal_page.select_note(item["id"])
            elif kind == "task":
                notes = payload.get("notes") or ""
                if source_url and source_url not in notes:
                    notes = (notes.rstrip() + source_line).strip()
                item = life_service.add_task(self.profile_dir, payload["title"], notes=notes or None)
                reference_id = str(item.get("id") or "")
                self.refresh_shell()
                if self.switch_workspace("personal"):
                    self.personal_page._switch_page("tasks")
            elif kind == "link":
                item = life_service.add_saved_page(self.profile_dir, payload["title"], payload["url"])
                reference_id = str(item.get("id") or "")
                self.refresh_shell()
                self.switch_workspace("library")
            else:
                card = flashcard_service.new_card(payload["front"], payload["back"])
                card["source_url"] = source_url
                card["source_title"] = source_title
                card["source_kind"] = "quick_capture"
                added = flashcard_service.add_cards(self.profile_dir, [card])
                item = added[0] if added else card
                reference_id = str(item.get("id") or "")
                self.refresh_shell()
                if self.switch_workspace("personal"):
                    self.personal_page._switch_page("review")
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, "Quick capture", f"The capture could not be saved:\n{exc}")
            return
        if research and reference_type and reference_id:
            try:
                linked = tab_sets.add_research_reference(
                    self.profile_dir, research["id"], reference_type, reference_id
                )
            except (OSError, ValueError, RuntimeError):
                linked = False
            if not linked:
                QMessageBox.warning(
                    self,
                    "Quick capture",
                    f"The {kind} was saved, but could not be linked to research workspace “{research['title']}”.",
                )
            else:
                self.refresh_shell()
        self._insight_cache = None
        self._flash_status(f"Saved {kind}")

    def open_highlights_dialog(self):
        """Open the persistent highlights & annotations review window."""
        from litebrowser.ui.dialogs.highlights_dialog import HighlightsDialog

        dialog = HighlightsDialog(
            self.profile_dir,
            self,
            on_open_url=self._open_url_in_browser,
            on_changed=self.refresh_shell,
        )
        dialog.exec_()

    def open_memory_dialog(self):
        """Open the local Reading Memory manager (search, forget, opt out)."""
        from litebrowser.ui.dialogs.memory_dialog import MemoryDialog

        dialog = MemoryDialog(
            self.profile_dir,
            self,
            on_open_url=self._open_url_in_browser,
            on_changed=self.refresh_shell,
        )
        dialog.exec_()

    def open_study_pack_dialog(self):
        """Open selective .meipack export / preview / merge import."""
        from litebrowser.ui.dialogs.study_pack_dialog import StudyPackDialog

        dialog = StudyPackDialog(self.profile_dir, self, on_imported=self.refresh_shell)
        dialog.exec_()

    def _open_url_in_browser(self, url: str):
        if not url:
            return
        if not self.switch_workspace("browser"):
            return
        self.browser_page.url_bar.setText(str(url))
        self.browser_page.navigate()

    def open_offline_snapshot(self, snapshot_id: str) -> bool:
        """Open a saved offline HTML snapshot in the browser workspace."""
        if not snapshot_id:
            return False
        if not self.switch_workspace("browser"):
            return False
        return bool(self.browser_page.open_offline_snapshot(snapshot_id))

    def _theme_status_text(self) -> str:
        """Theme + accent in one indicator — they belong together and the pair
        used to be printed twice (left pill and right side of the status strip)."""
        return f"● {prefs.resolved_auto_theme(self.profile_dir)} · {prefs.get_accent(self.profile_dir)}"

    def _refresh_shield_state(self):
        """Push the current shield (focus running / always-on) into every
        TrackingBlocker instance in this shell."""
        for page in (self.browser_page,):
            for interceptor in [getattr(page, "interceptor", None)] + list(getattr(page, "_incognito_interceptors", []) or []):
                if interceptor is not None:
                    try:
                        interceptor._reload_shield_state()
                    except Exception as exc:
                        _log.warning("could not refresh the distraction-shield state: %s", exc)

    def _flash_status(self, message: str):
        """Transient status-line feedback (mirrors SearchWindow's toast but
        lands in the shell's status strip instead). The line reveals with a
        short decelerating character reveal and the pill pulses once."""
        from litebrowser.ui import motion

        full = f"● {message}"
        if getattr(self, "_status_restore_timer", None) is None:
            self._status_restore_timer = QTimer(self)
            self._status_restore_timer.setSingleShot(True)
            self._status_restore_timer.timeout.connect(lambda: self.lbl_status.setText(self._theme_status_text()))
            self._status_reveal_timer = QTimer(self)
            self._status_reveal_timer.setInterval(16)
            self._status_reveal_timer.timeout.connect(self._step_status_reveal)
        self._status_restore_timer.start(3000)
        reveal_ms = motion.duration(self.profile_dir, "standard")
        if reveal_ms <= 0:
            self._status_reveal_timer.stop()
            self._status_reveal_running = False
            self.lbl_status.setText(full)
            return
        self._status_reveal_text = full
        self._status_reveal_elapsed = 0
        self._status_reveal_running = True
        self.lbl_status.setText(full[:1])
        motion.pulse_property(self.lbl_status, "pulse", base_dir=self.profile_dir)
        self._status_reveal_timer.start()

    def _step_status_reveal(self):
        if not getattr(self, "_status_reveal_running", False):
            getattr(self, "_status_reveal_timer", None) and self._status_reveal_timer.stop()
            return
        from litebrowser.ui import motion

        self._status_reveal_elapsed = int(getattr(self, "_status_reveal_elapsed", 0)) + 16
        text = motion.reveal_step(self._status_reveal_text, self._status_reveal_elapsed, base_dir=self.profile_dir)
        if self._status_reveal_elapsed >= motion.duration(self.profile_dir, "standard") or text == self._status_reveal_text:
            self._status_reveal_timer.stop()
            self._status_reveal_running = False
            self.lbl_status.setText(self._status_reveal_text)
            return
        self.lbl_status.setText(text)

    def persist_state(self) -> bool:
        if not self.personal_page.persist_state():
            return False
        try:
            self.browser_page.persist_state()
            self.ai_page._auto_save_set()
            self._save_window_state()
        except OSError as exc:
            QMessageBox.warning(self, "Save before closing", f"Close was canceled to protect your session: {exc}")
            return False
        return True

    def shutdown(self):
        if self._closing:
            return
        self._closing = True
        for timer in self.findChildren(QTimer):
            timer.stop()
        self.browser_page.shutdown()
        self.ai_page.shutdown()
        self.personal_page.shutdown()
        if getattr(self, "_app_filter_installed", False):
            QApplication.instance().removeEventFilter(self)
            self._app_filter_installed = False
        if getattr(self, "_hotkey_msg_id", None) is not None:
            try:
                import ctypes
                ctypes.windll.user32.UnregisterHotKey(None, self._hotkey_msg_id)
            except (AttributeError, OSError) as exc:
                _log.debug("could not unregister the global hotkey at shutdown: %s", exc)
        self._executor.shutdown(wait=False, cancel_futures=True)

    def quit_application(self):
        """Preflight every open shell before closing any of them."""
        windows = [window for window in QApplication.topLevelWidgets() if isinstance(window, AppShell) and not window._closing]
        if not all(window.persist_state() for window in windows):
            return False
        for window in windows:
            window.close()
        return True

    def closeEvent(self, event):
        if self._closing:
            event.accept()
            return
        # Embedded child windows do not receive closeEvent when their parent
        # closes. Persist them explicitly, without recursive widget closes.
        if not self.persist_state():
            event.ignore()
            return
        self.shutdown()
        # Hide the tray icon promptly so quitting does not leave a ghost entry.
        tray = getattr(self, "tray", None)
        if tray is not None:
            try:
                tray.hide()
            except Exception as exc:
                _log.debug("could not hide the tray icon at close: %s", exc)
        event.accept()
