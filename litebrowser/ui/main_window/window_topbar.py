# Mei - window mixins: the browser toolbar (nav buttons, engine picker, address
# bar, connection pill, page menu) and its collapse behaviour.
#
# Split out of window.py (still ~3900 lines) so the chrome is one reviewable
# unit. SearchWindow inherits this mixin; it only touches attributes SearchWindow
# owns (content_layout, base_dir, embedded, current_browser, ...) and imports
# nothing back from window.py.
#
# Qt comes from the façade (litebrowser.qt) rather than PyQt5 directly, so this
# file stays out of the binding allowlist in tests/test_qt_facade.py.

from litebrowser.qt import QtCore, QtGui, QtWidgets
from litebrowser.core import prefs
from litebrowser.ui import dialogs
from litebrowser.ui.icons import extension_icon, lock_pixmap

Qt = QtCore.Qt
QApplication = QtWidgets.QApplication
QLineEdit = QtWidgets.QLineEdit
QMenu = QtWidgets.QMenu
QPushButton = QtWidgets.QPushButton
QToolButton = QtWidgets.QToolButton
QWidget = QtWidgets.QWidget
QFont = QtGui.QFont
QFrame = QtWidgets.QFrame
QUrl = QtCore.QUrl
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel

# The connection pill shows one of five states. Keeping the labels in one table
# is what lets the widget be sized once from the widest of them (see
# _build_site_pill) instead of resizing itself on every navigation.
SITE_PILL_LABELS = {
    "secure": "🔒 Secure",
    "insecure": "⚠ HTTP",
    "local": "Local",
    "file": "File",
    "search": "Search",
}

# Only two of the five states carry information the address bar does not already
# show. "Local" sat in the toolbar while the page was about:newtab and "Search"
# sat there on every empty tab — a chip that answers a question nobody asked.
# The pill appears when the *connection* has something to say: encrypted, or
# not. The labels stay in the table so the width reservation is unchanged.
SITE_PILL_INFORMATIVE_STATES = ("secure", "insecure")

# state -> (text colour, background) palette keys.
SITE_PILL_COLORS = {
    "secure": ("SUCCESS", "ACCENT_SOFT"),
    "insecure": ("DANGER", "MAIN_BG_ALT"),
    "local": ("TEXT_MUTED", "MAIN_BG_ALT"),
    "file": ("TEXT_MUTED", "MAIN_BG_ALT"),
    "search": ("TEXT_MUTED", "MAIN_BG_ALT"),
}

SITE_PILL_TIPS = {
    "secure": "Connected over HTTPS — traffic to this site is encrypted.",
    "insecure": "Not secure — this page is served over plain HTTP.",
    "local": "An internal Mei / about: page.",
    "file": "A file on this computer.",
    "search": "Type a URL or a search term and press Enter.",
}

# Horizontal room the pill needs besides its text (7px padding each side plus
# slack for the emoji glyphs, which font metrics under-report).
SITE_PILL_SLACK_PX = 20


def site_state_key(url_str: str) -> str:
    """Classify an address for the connection pill.

    Pure and Qt-free so the mapping can be tested without building a window.
    """
    url = (url_str or "").strip().lower()
    if url.startswith("https://"):
        return "secure"
    if url.startswith("http://"):
        return "insecure"
    if url.startswith("about:"):
        return "local"
    if url.startswith("file:"):
        return "file"
    return "search"


class TopBarMixin:
    """Builds the browser toolbar and owns its collapse/expand behaviour."""

    def _build_topbar(self):
        self.topbar = QWidget()
        self.topbar.setObjectName("TopBar")
        self.topbar.setMinimumHeight(40 if self.embedded else 44)
        self.topbar_layout = QHBoxLayout(self.topbar)
        if self.embedded:
            self.topbar_layout.setContentsMargins(4, 3, 4, 3)
            self.topbar_layout.setSpacing(3)
        else:
            self.topbar_layout.setContentsMargins(4, 3, 4, 3)
            self.topbar_layout.setSpacing(2)
        self.btn_back = QToolButton()
        self.btn_back.setObjectName("TopIconButton")
        self.btn_back.setText("←")
        self.btn_back.setToolTip("Back (Alt+Left)")
        # Accessible names: the toolbar buttons are glyph-only (←, →, ↻), which a
        # screen reader would otherwise announce as "left arrow".
        self.btn_back.setAccessibleName("Back")
        self.btn_back.clicked.connect(lambda: self.current_browser().back() if self.current_browser() else None)
        self.btn_forward = QToolButton()
        self.btn_forward.setObjectName("TopIconButton")
        self.btn_forward.setText("→")
        self.btn_forward.setToolTip("Forward (Alt+Right)")
        self.btn_forward.setAccessibleName("Forward")
        self.btn_forward.clicked.connect(lambda: self.current_browser().forward() if self.current_browser() else None)
        self.btn_reload = QToolButton()
        self.btn_reload.setObjectName("TopIconButton")
        self.btn_reload.setText("↻")
        self.btn_reload.setToolTip("Reload (F5)")
        self.btn_reload.setAccessibleName("Reload")
        self.btn_reload.clicked.connect(self._reload_or_stop)
        self.btn_back.setEnabled(False)
        self.btn_forward.setEnabled(False)
        self.topbar_layout.addWidget(self.btn_back)
        self.topbar_layout.addWidget(self.btn_forward)
        self.topbar_layout.addWidget(self.btn_reload)
        self.btn_vpn_hub = QPushButton()
        # A utility, not the toolbar's primary action: the address field owns
        # that emphasis. The quiet chip stays available without pulling the eye.
        self.btn_vpn_hub.setObjectName("ToolbarChip")
        self.btn_vpn_hub.setText("VPN")
        self.btn_vpn_hub.setToolTip("Quick VPN / proxy presets")
        self.btn_vpn_hub.setAccessibleName("VPN and proxy presets")
        self.btn_vpn_hub.clicked.connect(lambda: dialogs.show_vpn_hub(self))
        self.topbar_layout.addWidget(self.btn_vpn_hub)
        self.topbar_layout.addSpacing(4)
        # One address field: the connection pill and the address used to be two
        # separate boxes side by side, which is most of why a 40px toolbar read
        # as a row of unrelated controls.
        self.address_cluster = QFrame()
        self.address_cluster.setObjectName("AddressCluster")
        self.address_cluster.setAccessibleName("Address bar")
        self.address_cluster.setProperty("focused", False)
        cluster_layout = QHBoxLayout(self.address_cluster)
        cluster_layout.setContentsMargins(0, 0, 0, 0)
        cluster_layout.setSpacing(0)
        self._build_site_pill(cluster_layout)
        self.url_bar = QLineEdit()
        self.url_bar.setObjectName("UrlBar")
        # Plain language first: the old placeholder was a developer example
        # ("about:cuc-quan-ly") sitting in the busiest control in the window.
        self.url_bar.setPlaceholderText("Search or enter an address  ·  Ctrl+L")
        self.url_bar.setFont(QFont("Segoe UI", 11))
        self.url_bar.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.url_bar.setMinimumWidth(120)
        self.url_bar.setClearButtonEnabled(False)
        self.url_bar.setToolTip("Type a URL or search and press Enter")
        self.url_bar.setAccessibleName("Search or enter an address")
        self.url_bar.returnPressed.connect(self.navigate)
        from litebrowser.ui.icons import close_icon

        self.url_clear_action = self.url_bar.addAction(
            close_icon(self._toolbar_icon_color()),
            QLineEdit.TrailingPosition,
        )
        self.url_clear_action.setToolTip("Clear the address")
        self.url_clear_action.triggered.connect(self.url_bar.clear)
        self.url_clear_action.setVisible(False)
        self.url_bar.textChanged.connect(lambda _text: self._sync_url_clear_visibility())
        # Chrome standard: middle-click pastes the clipboard and navigates.
        self.url_bar.installEventFilter(self)
        # Clipboard history: track the last 20 text entries (dedup, QoL).
        self._clipboard_history = []
        QApplication.clipboard().dataChanged.connect(self._on_clipboard_changed)
        cluster_layout.addWidget(self.url_bar, 1)
        self.topbar_layout.addWidget(self.address_cluster, 1)
        # A little air separates the address field from the utility actions; the
        # topbar otherwise reads as one long row of equal controls.
        self.topbar_layout.addSpacing(4)
        # Opera GX-style web panels: messenger/media dock beside the page.
        self.btn_panels = QToolButton()
        self.btn_panels.setObjectName("TopIconButton")
        self.btn_panels.setText("◫")
        self.btn_panels.setToolTip("Web panels — Telegram, WhatsApp, Discord, Spotify... (docked beside the page)")
        self.btn_panels.setAccessibleName("Web panels")
        self.btn_panels.clicked.connect(self.show_web_panel_menu)
        self.topbar_layout.addWidget(self.btn_panels)
        self.btn_extensions = QToolButton()
        self.btn_extensions.setObjectName("TopIconButton")
        self.btn_extensions.setText("")
        self.btn_extensions.setIcon(extension_icon(getattr(self, "app_dir", None)))
        self.btn_extensions.setIconSize(QtCore.QSize(18, 18))
        self.btn_extensions.setToolTip("Extensions — local extensions and userscripts")
        self.btn_extensions.setAccessibleName("Extensions")
        self.btn_extensions.clicked.connect(self.show_extensions_dialog)
        self.topbar_layout.addWidget(self.btn_extensions)
        self._build_zoom_label()
        self.btn_ai = QToolButton()
        self.btn_ai.setObjectName("TopIconButton")
        self.btn_ai.setText("AI")
        self.btn_ai.setToolTip("Ask AI about this page")
        self.btn_ai.setAccessibleName("Ask AI about this page")
        self.btn_ai.clicked.connect(self.ask_ai_about_current_page)
        self.topbar_layout.addWidget(self.btn_ai)
        self.btn_page_menu = QToolButton()
        self.btn_page_menu.setObjectName("TopIconButton")
        self.btn_page_menu.setText("\u2022\u2022\u2022")
        self.btn_page_menu.setToolTip("Page actions")
        self.btn_page_menu.setAccessibleName("Page actions")
        self.page_menu = self._build_page_menu()
        self.btn_page_menu.setMenu(self.page_menu)
        self.btn_page_menu.setPopupMode(QToolButton.InstantPopup)
        self.topbar_layout.addWidget(self.btn_page_menu)
        self.topbar_layout.addSpacing(4)
        self.btn_toggle_topbar = QToolButton()
        self.btn_toggle_topbar.setObjectName("TopIconButton")
        self.btn_toggle_topbar.setText("▾")
        self.btn_toggle_topbar.setToolTip("Collapse / expand the toolbar (Ctrl+Shift+B)")
        self.btn_toggle_topbar.setAccessibleName("Collapse or expand the toolbar")
        self.btn_toggle_topbar.clicked.connect(self._toggle_topbar)
        self.topbar_layout.addWidget(self.btn_toggle_topbar)
        self.topbar_layout.setStretchFactor(self.address_cluster, 1)
        self.content_layout.addWidget(self.topbar, 0)
        # Plain-HTTP warning strip: the lock icon alone is easy to miss, so an
        # insecure page also carries a readable warning across the top of the page.
        self.security_warning = QFrame(self)
        self.security_warning.setObjectName("SecurityWarningBar")
        self.security_warning.setAccessibleName("Connection warning")
        warning_layout = QHBoxLayout(self.security_warning)
        warning_layout.setContentsMargins(10, 5, 10, 5)
        warning_layout.setSpacing(6)
        self.lbl_security_warning = QLabel("")
        self.lbl_security_warning.setObjectName("SecurityWarningText")
        self.lbl_security_warning.setWordWrap(True)
        warning_layout.addWidget(self.lbl_security_warning, 1)
        self.security_warning.hide()
        self.content_layout.addWidget(self.security_warning, 0)
        if hasattr(self, "lbl_site_state"):
            self._apply_site_state_pill(self.url_bar.text() if hasattr(self, "url_bar") else "")

    def _reload_or_stop(self):
        browser = self.current_browser()
        if browser is not None:
            if browser.property("mei_loading"):
                browser.stop()
            else:
                browser.reload()

    def sync_navigation(self, browser=None, *, update_history=True):
        browser = browser or self.current_browser()
        if browser is not self.current_browser():
            return
        if browser is None:
            self.btn_back.setEnabled(False)
            self.btn_forward.setEnabled(False)
            self.btn_reload.setEnabled(False)
            return
        if update_history:
            # QWebEngineHistory.canGoBack/canGoForward are synchronous IPC to
            # the renderer (~70 ms on a cold page). During a load the history
            # state cannot change until commit; wait for loadFinished instead
            # of paying two extra round-trips at every tab creation/navigation.
            history = browser.history()
            self.btn_back.setEnabled(history.canGoBack())
            self.btn_forward.setEnabled(history.canGoForward())
        self.btn_reload.setEnabled(True)
        loading = bool(browser.property("mei_loading"))
        self.btn_reload.setText("×" if loading else "↻")
        self.btn_reload.setAccessibleName("Stop loading" if loading else "Reload")
        self.btn_reload.setToolTip("Stop loading (Esc)" if loading else "Reload (F5)")

    def on_load_started(self, browser):
        browser.setProperty("mei_loading", True)
        self.sync_navigation(browser, update_history=False)
        if browser is self.current_browser():
            self.load_progress.setValue(1)
            self.load_progress.show()

    def _build_site_pill(self, cluster_layout):
        """Address-bar connection icon: a green or red lock asset only.

        The old text pill ("🔒 Secure") took a lot of horizontal room for one
        bit of information. The lock now uses our own 64px PNG assets and is
        green on HTTPS, red on plain HTTP; an HTTP page also shows a warning
        strip under the toolbar (see ``_apply_site_state_pill``).
        """
        self.lbl_site_state = QLabel("")
        self.lbl_site_state.setObjectName("SiteLockIcon")
        self.lbl_site_state.setAlignment(Qt.AlignCenter)
        self.lbl_site_state.setFixedSize(22, 22)
        self.lbl_site_state.setToolTip(SITE_PILL_TIPS["search"])
        # The icon leads the address field with a little air, not a box.
        cluster_layout.setContentsMargins(5, 0, 2, 0)
        cluster_layout.addWidget(self.lbl_site_state)
        cluster_layout.setSpacing(2)
        self._site_pill_state = "search"
        self._apply_site_state_pill("")

    def _apply_site_state_pill(self, url_str: str):
        """Update the lock icon and the plain-HTTP warning for ``url_str``.

        Non-web states (about:, file:, empty omnibar) hide the icon entirely —
        a padlock there answers a question nobody asked. HTTPS gets the green
        lock asset; plain HTTP gets the red lock asset plus a visible warning
        strip across the top of the page.
        """
        state = site_state_key(url_str)
        self._site_pill_state = state
        self.lbl_site_state.setProperty("siteState", state)
        pixmap = lock_pixmap(state, 16, getattr(self, "app_dir", None))
        if pixmap.isNull():
            self.lbl_site_state.clear()
        else:
            self.lbl_site_state.setPixmap(pixmap)
        self.lbl_site_state.setAccessibleName(SITE_PILL_LABELS[state])
        self.lbl_site_state.setToolTip(SITE_PILL_TIPS[state])
        self._apply_security_warning(state)
        self._sync_site_pill_visibility()

    def _apply_security_warning(self, state: str):
        """Show the on-screen warning strip only for plain HTTP pages."""
        warning = getattr(self, "security_warning", None)
        if warning is None:
            return
        insecure = state == "insecure"
        if not insecure:
            warning.hide()
            return
        lookup = getattr(self, "_palette_lookup", None)
        danger = "#B23A3A"
        if callable(lookup):
            try:
                danger = str(lookup("DANGER"))
            except Exception:
                danger = "#B23A3A"
        self.lbl_security_warning.setText(
            "Not secure — this page is served over plain HTTP. "
            "Don't enter passwords, payment details, or personal information."
        )
        warning.setStyleSheet(
            "QFrame#SecurityWarningBar { background-color: %s; border: none; }"
            "QLabel#SecurityWarningText { color: #ffffff; font-size: 12px; font-weight: 600; }" % danger
        )
        warning.show()

    def _sync_url_clear_visibility(self, focused=None):
        """One clear "x", shown only while the address field has focus.

        The trailing control used to appear whenever the field held text, so
        every idle window showed a permanently greyed-out "x" beside the URL.
        """
        action = getattr(self, "url_clear_action", None)
        bar = getattr(self, "url_bar", None)
        if action is None or bar is None:
            return
        has_focus = bar.hasFocus() if focused is None else bool(focused)
        action.setVisible(bool(bar.text()) and has_focus)

    def _sync_site_pill_visibility(self):
        """Show the connection pill only where it adds something.

        A hidden control still has to respect the toolbar's own rules: the
        responsive pass hides it in a narrow window, and a collapsed toolbar
        hides everything but its toggle.  Both are re-applied on top of the
        state test instead of being overwritten by it.
        """
        if not hasattr(self, "lbl_site_state"):
            return
        informative = getattr(self, "_site_pill_state", "search") in SITE_PILL_INFORMATIVE_STATES
        # The chip is part of the one rounded address field ("Secure" on the
        # left, URL in the middle), so it stays at every width; only a fully
        # collapsed toolbar hides it with the rest of the chrome.
        self.lbl_site_state.setVisible(
            informative
            and not getattr(self, "_topbar_collapsed", False)
        )

    def _toolbar_icon_color(self) -> str:
        """Palette colour for the toolbar's painted glyphs (clear cross)."""
        lookup = getattr(self, "_palette_lookup", None)
        if callable(lookup):
            try:
                return str(lookup("TEXT_MUTED"))
            except Exception:
                pass
        return "#8a7a66"

    def _refresh_url_clear_icon(self):
        action = getattr(self, "url_clear_action", None)
        if action is None:
            return
        try:
            from litebrowser.ui.icons import close_icon

            action.setIcon(close_icon(self._toolbar_icon_color()))
        except Exception:
            pass

    def refresh_chrome_theme(self):
        """Re-paint the chrome that carries its colours in an inline stylesheet.

        Tab rows, the connection pill and the tab-desk state chips read their
        palette once, when they are built.  With auto day/night on, the resolved
        theme flips at 06:00 and 18:00 — without this, every one of them kept
        yesterday's colours (dark labels on the night desk).
        """
        self._refresh_url_clear_icon()
        if hasattr(self, "lbl_site_state"):
            self._apply_site_state_pill(self.url_bar.text() if hasattr(self, "url_bar") else "")
        manager = getattr(self, "tab_manager", None)
        if manager is not None and hasattr(manager, "refresh_theme"):
            manager.refresh_theme()
        self.refresh_internal_pages_theme()

    def refresh_internal_pages_theme(self):
        """Bring the pages Mei renders itself in line with the shell's theme.

        Two things have to follow the resolved theme rather than the stored one:
        the speed dial (its colours are baked into the HTML when it is generated,
        so switching to night while a new tab is open used to leave a bright page
        inside a dark window) and the forced-dark treatment of web pages.
        """
        for browser in list(getattr(self, "browsers", []) or []):
            if browser is None:
                continue
            try:
                if browser.url().toString() != "about:newtab":
                    continue
                browser.page().setHtml(self.get_new_tab_html(), QUrl("about:newtab"))
            except Exception:
                continue
        sync_dark = getattr(self, "_sync_dark_web_with_theme", None)
        if callable(sync_dark):
            sync_dark()

    def _build_zoom_label(self):
        """Zoom chip: hidden at 100%, shown only once the page is actually zoomed.

        A permanent '100%' is chrome that never carries information; the zoom
        level matters exactly when it differs from the default. Still click-to-reset.
        """
        self.lbl_zoom = QToolButton()
        self.lbl_zoom.setText("100%")
        self.lbl_zoom.setAccessibleName("Reset page zoom")
        self.lbl_zoom.setObjectName("ZoomLabel")
        self.lbl_zoom.setMinimumWidth(42)
        self.lbl_zoom.setMinimumHeight(32)
        self.lbl_zoom.setToolTip("Zoom level — click to reset (Ctrl+0)")
        self.lbl_zoom.setCursor(Qt.PointingHandCursor)
        self.lbl_zoom.clicked.connect(self.zoom_reset)
        self._zoom_at_default = True
        self.lbl_zoom.setVisible(False)
        self.topbar_layout.addWidget(self.lbl_zoom)

    def _set_zoom_label(self, percent: int):
        """Zoom chip carries the zoom level only while it differs from default.

        It used to sit at a permanent "100%", which is chrome that never says
        anything; Chrome shows the indicator only when the page is zoomed. Still
        click-to-reset, and Ctrl+0 / the page menu remain.
        """
        self._zoom_at_default = percent == 100
        self.lbl_zoom.setText(f"{percent}%")
        if not getattr(self, "_topbar_collapsed", False):
            self.lbl_zoom.setVisible(not self._zoom_at_default)

    def _build_page_menu(self):
        # Shortcut text after a tab is drawn in the menu's shortcut column without
        # registering a second shortcut (the real ones are QShortcuts on the
        # window) — discoverability without Qt "ambiguous shortcut" warnings.
        menu = QMenu(self)
        menu.addAction("Home").triggered.connect(self._go_home)
        menu.addAction("Open in incognito tab").triggered.connect(self.open_current_in_incognito)
        menu.addAction("Copy page address").triggered.connect(self._copy_page_address)
        menu.addAction("Bookmark page\tCtrl+D").triggered.connect(lambda: self.save_bookmark(None))
        menu.addAction("Save to reading list").triggered.connect(self._add_to_reading_list)
        menu.addAction("Save selection to SafeVault").triggered.connect(self._save_selection_to_vault)
        menu.addAction("Monitor this page for changes").triggered.connect(self._monitor_current_page)
        menu.addAction("Find in page\tCtrl+F").triggered.connect(self.find_text)
        menu.addAction("Reader mode").triggered.connect(self.toggle_reader_mode)
        menu.addAction("Media mini-player").triggered.connect(self.open_media_mini_player)
        menu.addAction("Open current PDF in system viewer").triggered.connect(self.open_current_pdf_external)
        menu.addSeparator()
        self.act_text_highlight = menu.addAction("✎ Highlight text to copy")
        self.act_text_highlight.setCheckable(True)
        self.act_text_highlight.setToolTip("Select any text to highlight it; a copy bubble appears next to the selection.")
        self.act_text_highlight.setChecked(prefs.get_text_highlight_enabled(self.base_dir))
        self.act_text_highlight.triggered.connect(self.toggle_text_highlight)
        menu.addSeparator()
        menu.addAction("Open externally").triggered.connect(self.open_current_in_external_browser)
        menu.addAction("Site permissions...").triggered.connect(lambda: dialogs.show_permissions_manager(self))
        menu.addAction("Mei Hub (Help & guide)\tF1").triggered.connect(lambda: dialogs.show_browser_control_center(self))
        menu.addAction("Hotkeys...").triggered.connect(lambda: dialogs.show_hotkeys_hub(self))
        menu.addAction("Open accounts.google.com in Chrome / Edge").triggered.connect(
            lambda: self.open_url_in_external_browser("https://accounts.google.com/")
        )
        menu.addSeparator()
        menu.addAction("Zoom in\tCtrl+=").triggered.connect(self.zoom_in)
        menu.addAction("Zoom out\tCtrl+-").triggered.connect(self.zoom_out)
        menu.addAction("Reset zoom\tCtrl+0").triggered.connect(self.zoom_reset)
        menu.addSeparator()
        trans_menu = menu.addMenu("Translate")
        trans_menu.addAction("Translate this page inline").triggered.connect(lambda: self.toggle_inline_translate())
        trans_menu.addAction("Translate selection inline").triggered.connect(lambda: self.translate_selection_inline())
        trans_menu.addAction("Restore original page text").triggered.connect(self.restore_inline_translate)
        trans_menu.addAction("Save page translation to note").triggered.connect(
            lambda: getattr(self, "save_page_translation_to_note", lambda: None)()
        )
        trans_menu.addSeparator()
        trans_menu.addAction("Open Google Translate tab").triggered.connect(lambda: self._translate_page("google"))
        trans_menu.addAction("Open Bing Translate tab").triggered.connect(lambda: self._translate_page("bing"))
        menu.addSeparator()
        self.act_page_disable_webgl = menu.addAction("Lite Rendering (Disable WebGL)")
        self.act_page_disable_webgl.setCheckable(True)
        self.act_page_disable_webgl.triggered.connect(self.toggle_disable_webgl)
        menu.addAction("Developer tools\tF12").triggered.connect(self.show_dev_tools)
        menu.addAction("More browser options").triggered.connect(lambda: self.btn_options.showMenu())
        return menu

    def _toggle_topbar(self):
        self._topbar_collapsed = not getattr(self, "_topbar_collapsed", False)
        self._apply_topbar_collapse()

    def _widget_hidden_by_design(self, widget) -> bool:
        """Controls the chrome hides on purpose, whatever the collapse state is.

        Re-expanding used to call ``setVisible(True)`` on every control, which
        resurrected two buttons the toolbar had deliberately hidden: AI (absent in
        a window without AI actions) and the zoom chip (hidden while the page sits
        at 100%).
        """
        if widget is getattr(self, "btn_ai", None):
            return not getattr(self, "ai_actions_available", False)
        if widget is getattr(self, "lbl_zoom", None):
            return bool(getattr(self, "_zoom_at_default", True))
        return False

    def _apply_topbar_collapse(self):
        """Hide everything in the toolbar except its collapse toggle so the
        page gets the maximum vertical space, then restore it on re-expand."""
        collapsed = getattr(self, "_topbar_collapsed", False)
        if hasattr(self, "btn_toggle_topbar"):
            button = self.btn_toggle_topbar
            button.setText("▲" if collapsed else "▼")
            # Collapsed, the bar is one glyph on a pale strip — as a bare
            # TopIconButton the toggle read as nothing and the expand control
            # "disappeared". While it is the only control left it wears the
            # SidebarCollapse chip look (the same chip the tab desk uses), and
            # the strip is sized to fit it. (No setFixedSize here: a QSS
            # min-width/min-height overrides widget size constraints.)
            button.setObjectName("TopbarExpand" if collapsed else "TopIconButton")
            style = button.style()
            if style is not None:
                style.unpolish(button)
                style.polish(button)
        if not hasattr(self, "topbar_layout"):
            return
        for index in range(self.topbar_layout.count()):
            item = self.topbar_layout.itemAt(index)
            widget = item.widget() if item else None
            if widget is None or widget is self.btn_toggle_topbar:
                continue
            widget.setVisible(not collapsed and not self._widget_hidden_by_design(widget))
        # The connection pill owns a visibility rule of its own (see
        # _sync_site_pill_visibility) — re-run it so the two agree.
        self._sync_site_pill_visibility()
        self.topbar.setMaximumHeight(38 if collapsed else 16777215)
        self.topbar.setMinimumHeight(36 if collapsed else (40 if self.embedded else 44))
        if not collapsed:
            # Re-run the responsive pass so controls this window is simply too
            # narrow for (engine picker, connection pill, page menu) stay hidden
            # instead of blinking back in until the next resize.
            self._apply_responsive_layout()
