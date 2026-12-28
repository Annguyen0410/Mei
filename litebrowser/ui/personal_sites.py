"""Sites page for the personal window (R4 extraction).

Moved verbatim; ``PersonalWindow`` mixes this in, so the public API is unchanged.
"""
from litebrowser.browser.browser_page import (
    BrowserPage,
    build_text_highlight_js,
    ensure_chrome_compat_script,
    ensure_text_highlight_script,
)
from litebrowser.qt import QtCore, QtGui, QtWidgets, QtWebEngineCore, QtWebEngineWidgets

Qt = QtCore.Qt
QUrl = QtCore.QUrl
Qt = QtCore.Qt
QFont = QtGui.QFont
QCheckBox = QtWidgets.QCheckBox
QFrame = QtWidgets.QFrame
QHBoxLayout = QtWidgets.QHBoxLayout
QInputDialog = QtWidgets.QInputDialog
QLabel = QtWidgets.QLabel
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QSplitter = QtWidgets.QSplitter
QStackedWidget = QtWidgets.QStackedWidget
QSizePolicy = QtWidgets.QSizePolicy
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.core import app_paths, prefs
from litebrowser.ui import components
from litebrowser.ui.personal_support import (_log)
QWebEngineView = QtWebEngineWidgets.QWebEngineView
# PyQt6 moved these to QtWebEngineCore; the facade carries both modules.
QWebEngineProfile = getattr(QtWebEngineWidgets, "QWebEngineProfile", None) or QtWebEngineCore.QWebEngineProfile
QWebEngineSettings = getattr(QtWebEngineWidgets, "QWebEngineSettings", None) or QtWebEngineCore.QWebEngineSettings
_PersonalWebEnginePage = getattr(QtWebEngineWidgets, "QWebEnginePage", None) or QtWebEngineCore.QWebEnginePage


class SitesPageMixin:
    """The sites page: pinned web pages with an embedded preview."""

    def _build_sites_page(self):
        from litebrowser.ui.personal_widgets import SiteRowDelegate

        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(24, 18, 24, 22)
        l.setSpacing(12)

        top_bar = QWidget()
        top_bar.setObjectName("SitesTopBar")
        row = QHBoxLayout(top_bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.btn_add_site = QPushButton("Add site")
        self.btn_add_site.setObjectName("PrimaryButton")
        self.btn_add_site.setToolTip("Add a site to the quick list")
        self.btn_remove_site = QPushButton("Delete")
        self.btn_remove_site.setObjectName("QuietButton")
        # Verbs that need a selection wait for one.
        self.btn_remove_site.setEnabled(False)
        self.btn_open_site = QPushButton("Open in browser")
        self.btn_open_site.setObjectName("GhostButton")
        self.btn_open_site.setToolTip("Open the selected site as a full browser tab")
        self.btn_open_site.setEnabled(False)
        self.btn_site_ai = QPushButton("Ask AI")
        self.btn_site_ai.setObjectName("QuietButton")
        self.btn_site_ai.setToolTip("Ask the assistant about the selected site")
        row.addWidget(self.btn_open_site)
        row.addWidget(self.btn_site_ai)
        row.addWidget(self.btn_remove_site)
        row.addStretch(1)
        self.sites_header = components.page_header(
            "Sites",
            "Your own shortcuts, kept apart from browser bookmarks.",
            kicker="Quick links",
            trailing=top_bar,
        )
        # Header actions read: the filled verb last (far right).
        row.addWidget(self.btn_add_site)
        l.addWidget(self.sites_header)
        self._sites_top_bar = top_bar

        options_row = QHBoxLayout()
        options_row.setContentsMargins(0, 0, 0, 0)
        options_row.setSpacing(16)
        self.btn_bundled_sites = QCheckBox("Include bundled sites")
        self.btn_bundled_sites.setCheckable(True)
        self.btn_bundled_sites.setChecked(prefs.get_show_bundled_sites(self.base_dir))
        self.btn_bundled_sites.setToolTip(
            "Show the bundled project sites (Management Hub, PersonalFrequency, …) alongside your own. "
            "Off = only sites you added yourself."
        )
        self.chk_site_preview = QCheckBox("Live preview")
        self.chk_site_preview.setToolTip("Render the selected site here (off = instant, no background load)")
        self.chk_site_preview.setChecked(False)
        self.lbl_sites_summary = QLabel("Personal sites stay separate from shared browser bookmarks.")
        self.lbl_sites_summary.setObjectName("MutedLabel")
        options_row.addWidget(self.btn_bundled_sites)
        options_row.addWidget(self.chk_site_preview)
        options_row.addWidget(self.lbl_sites_summary, 1)
        self._sites_options_row = QWidget()
        self._sites_options_row.setLayout(options_row)
        l.addWidget(self._sites_options_row)

        self._sites_empty = components.empty_state(
            "No personal sites yet",
            "Add a site, or include the bundled project apps to browse them here.",
            kind="window",
        )
        self._sites_empty.hide()
        l.addWidget(self._sites_empty, 1)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(10)
        left_card = QFrame()
        left_card.setObjectName("SitesLeftPane")
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(4)
        left_layout.addWidget(components.eyebrow("Saved personal sites"))
        self.sites_list = QListWidget()
        self.sites_list.setObjectName("SiteList")
        self.sites_list.setItemDelegate(SiteRowDelegate(self.sites_list, base_dir=self.base_dir))
        self.sites_list.setMouseTracking(True)
        self.sites_list.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.sites_list.setMinimumWidth(190)
        self.sites_list.currentItemChanged.connect(self._preview_site_selection)
        self.sites_list.itemDoubleClicked.connect(self._open_site_item)
        left_layout.addWidget(self.sites_list, 1)
        split.addWidget(left_card)
        self._sites_left_card = left_card

        right_card = QFrame()
        right_card.setObjectName("SitesPreviewPane")
        right_layout = QVBoxLayout(right_card)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        chrome = QFrame()
        chrome.setObjectName("SiteChromeStrip")
        chrome_row = QHBoxLayout(chrome)
        chrome_row.setContentsMargins(12, 7, 8, 7)
        chrome_row.setSpacing(8)
        self.lbl_site_title = QLabel("Site preview")
        self.lbl_site_title.setObjectName("SectionTitle")
        chrome_row.addWidget(self.lbl_site_title)
        self.lbl_site_url = QLabel("Select a site to preview it here.")
        self.lbl_site_url.setObjectName("MutedLabel")
        self.lbl_site_url.setWordWrap(False)
        url_policy = getattr(QSizePolicy, "Ignored", None) or getattr(QSizePolicy.Policy, "Ignored", None)
        self.lbl_site_url.setSizePolicy(url_policy, QSizePolicy.Preferred)
        chrome_row.addWidget(self.lbl_site_url, 1)
        self.btn_full_preview = QPushButton("Full preview")
        self.btn_full_preview.setObjectName("QuietButton")
        self.btn_full_preview.setCheckable(True)
        self.btn_full_preview.setToolTip("Expand the preview: hide the toolbars and site list")
        chrome_row.addWidget(self.btn_full_preview)
        right_layout.addWidget(chrome)
        self.site_preview_stack = QStackedWidget()
        placeholder = QWidget()
        placeholder.setObjectName("PreviewPlaceholder")
        placeholder_layout = QVBoxLayout(placeholder)
        placeholder_layout.setContentsMargins(24, 24, 24, 24)
        placeholder_layout.setSpacing(8)
        placeholder_art = QLabel()
        placeholder_art.setObjectName("EmptyArt")
        placeholder_art.setAlignment(Qt.AlignCenter)
        placeholder_art.setPixmap(components.illustration("window", 76))
        placeholder_layout.addStretch(1)
        placeholder_layout.addWidget(placeholder_art, 0, Qt.AlignHCenter)
        self.lbl_site_placeholder_title = QLabel("No site selected")
        self.lbl_site_placeholder_title.setFont(
            components._font(19, components.WEIGHT_DEMI, components.DISPLAY_FAMILY)
        )
        self.lbl_site_placeholder_title.setAlignment(Qt.AlignCenter)
        placeholder_layout.addWidget(self.lbl_site_placeholder_title)
        self.lbl_site_placeholder_detail = QLabel("Choose a saved personal site on the left to preview it, or open it directly in Browser.")
        self.lbl_site_placeholder_detail.setWordWrap(True)
        self.lbl_site_placeholder_detail.setObjectName("EmptyHint")
        self.lbl_site_placeholder_detail.setAlignment(Qt.AlignCenter)
        self.lbl_site_placeholder_detail.setFixedWidth(360)
        placeholder_layout.addWidget(self.lbl_site_placeholder_detail, 0, Qt.AlignHCenter)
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
        from litebrowser.ui.personal_widgets import SITE_ROW_ROLE

        self.sites_list.blockSignals(True)
        self.sites_list.clear()
        for site in sites:
            url = (site.get("url") or "").strip()
            title = site.get("title") or url
            host = QUrl(url).host() or url
            item = QListWidgetItem("")
            item.setData(Qt.UserRole, url)
            item.setData(SITE_ROW_ROLE, {"title": title, "host": host})
            role = getattr(Qt, "AccessibleTextRole", getattr(Qt, "AccessibleText", 11))
            item.setData(role, title)
            item.setToolTip(f"{title} — {url}" if url else title)
            self.sites_list.addItem(item)
        self.sites_list.blockSignals(False)
        self.lbl_sites_summary.setText(
            f"{len(sites)} personal site{'s' if len(sites) != 1 else ''}"
            + (" · double-click to open in Browser." if sites else "")
        )
        has_sites = bool(sites)
        self._sites_empty.setVisible(not has_sites)
        self._sites_splitter.setVisible(has_sites)
        self.chk_site_preview.setVisible(has_sites)
        self.lbl_sites_summary.setVisible(has_sites)
        self.btn_full_preview.setEnabled(has_sites and self.sites_list.currentItem() is not None)
        if not sites:
            self.btn_remove_site.setEnabled(False)
            self.btn_open_site.setEnabled(False)
            self._set_site_placeholder(
                "No personal sites yet",
                "Add a site, or include the bundled project apps to browse them here.",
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
        self.btn_remove_site.setEnabled(current is not None)
        self.btn_open_site.setEnabled(current is not None)
        if hasattr(self, "btn_full_preview"):
            self.btn_full_preview.setEnabled(current is not None)
        if not current:
            self._set_site_placeholder("No site selected", "Choose a saved personal site to preview it here.")
            self._site_loaded_url = ""
            return
        from litebrowser.ui.personal_widgets import SITE_ROW_ROLE

        url = (current.data(Qt.UserRole) or "").strip()
        payload = current.data(SITE_ROW_ROLE) or {}
        title = (payload.get("title") if isinstance(payload, dict) else "") or current.text().strip() or "Personal site"
        self.lbl_site_title.setText(title)
        host = (payload.get("host") if isinstance(payload, dict) else "") or QUrl(url).host() or url
        self.lbl_site_url.setText(host or "(empty url)")
        self.lbl_site_url.setToolTip(url or "")
        if not url:
            self._site_loaded_url = ""
            return
        if not self._site_preview_on:
            # Lazy preview: navigating the list must never spin up a heavy
            # WebEngine renderer (LinkLumina runs WebGL + hundreds of KB of JS).
            # Show a cheap placeholder until the user opts into a live preview.
            self._show_site_placeholder(
                "Preview paused",
                "Tick Live preview to load the site here, or open it in Browser as a full tab.",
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
        # The detail explains the state once, in the placeholder; the chrome
        # strip does not repeat it.
        self.lbl_site_url.setText("")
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
            getattr(self, "_sites_options_row", None),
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
