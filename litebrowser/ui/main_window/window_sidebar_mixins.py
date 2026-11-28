"""Sidebar collapse, navigation, and extension import mixins (R4 extraction).

Moved verbatim; ``SearchWindow`` mixes these in, so the public API is unchanged.
"""
from urllib.parse import parse_qs, urlparse
import os
import subprocess

from litebrowser.services import extension_bridge
from litebrowser.qt import QtCore, QtWidgets

Qt = QtCore.Qt
QAbstractAnimation = QtCore.QAbstractAnimation
QEasingCurve = QtCore.QEasingCurve
QTimer = QtCore.QTimer
QUrl = QtCore.QUrl
QVariantAnimation = QtCore.QVariantAnimation
Qt = QtCore.Qt
QListWidgetItem = QtWidgets.QListWidgetItem
QMessageBox = QtWidgets.QMessageBox

from litebrowser.services import (history_service)
from litebrowser.core import app_paths, prefs
from litebrowser.ui.personal_support import (_log)


class SidebarNavMixin:
    """Sidebar collapse/width management, bundled sites, extension import, engine URLs."""

    def _apply_sidebar_collapse_visibility(self):
        """Thorough collapse: hide the whole tab desk except the expand toggle
        so the web view gets every spare pixel (Opera-GX-style thin rail)."""
        collapsed = bool(getattr(self, "sidebar_collapsed", False))
        width = self.sidebarWidget.width() if hasattr(self, "sidebarWidget") else 0
        if hasattr(self, "lbl_tab_desk"):
            self.lbl_tab_desk.setVisible(not collapsed and width >= 150)
        if hasattr(self, "lbl_tab_count"):
            # Keep the count on the narrow desk too; it becomes "N · Nz" rather
            # than disappearing, because tab state is the desk's core signal.
            self.lbl_tab_count.setVisible(not collapsed and width >= 132)
            render_count = getattr(self, "_render_tab_count", None)
            if callable(render_count):
                render_count()
        if hasattr(self, "workspace_combo"):
            # The workspace switcher used to vanish below 900px; keep that
            # narrow-desk rule so the compact header and tab search keep their
            # room instead of stacking a third control above the list.
            self.workspace_combo.setVisible(self.width() >= 900 and not collapsed)
        for attr in (
            "sidebar_stack",
            "sidebar_footer",
            "btn_panel_tabs",
            "btn_panel_bookmarks",
            "btn_panel_history",
            "btn_panel_downloads",
            "btn_panel_reading",
        ):
            widget = getattr(self, attr, None)
            if widget is not None:
                widget.setVisible(not collapsed)
        if hasattr(self, "btn_collapse_sidebar"):
            # Always keep the expand toggle visible & tappable in the rail.
            self.btn_collapse_sidebar.setVisible(True)

    def _toggle_sidebar_collapse(self):
        self.sidebar_collapsed = not self.sidebar_collapsed
        self.btn_collapse_sidebar.setText("›" if self.sidebar_collapsed else "‹")
        self._apply_collapse_btn_state()
        self._apply_sidebar_collapse_visibility()
        # Swap to snug margins while collapsed so the toggle actually fits in
        # the narrow rail; restore the normal padding when expanding.
        self.sidebar_layout.setContentsMargins(6 if self.sidebar_collapsed else 8, 10, 6 if self.sidebar_collapsed else 8, 10)
        rail = self._collapsed_rail_width()
        end_open = self._sidebar_expanded_nominal_width()
        start_w = max(rail, self.sidebarWidget.width())
        end_w = rail if self.sidebar_collapsed else min(end_open, max(rail + 20, self.main_splitter.width() // 3))

        # CRITICAL: never animate by locking minimumWidth == maximumWidth.
        # That lock is what made the tab desk "vanish" and refuse to resize
        # until an unrelated shell re-layout (profile rail toggle) unlocked it.
        if self._sidebar_anim is not None:
            try:
                self._sidebar_anim.valueChanged.disconnect()
            except (TypeError, RuntimeError) as exc:
                _log.debug("sidebar animation valueChanged already disconnected: %s", exc)
            try:
                self._sidebar_anim.finished.disconnect()
            except (TypeError, RuntimeError) as exc:
                _log.debug("sidebar animation finished already disconnected: %s", exc)
            self._sidebar_anim.stop()
            self._sidebar_anim = None

        self._release_sidebar_width_lock(rail)

        duration_ms = prefs.motion_duration_ms(getattr(self, "base_dir", None), "workspace")
        if duration_ms == 0:
            sw = max(0, self.main_splitter.width())
            if sw > 0:
                self.main_splitter.setSizes([end_w, max(280, sw - end_w)])
            self._sidebar_anim = None
            self._release_sidebar_width_lock(rail)
            self._apply_responsive_layout()
            return

        self._sidebar_anim = QVariantAnimation(self)
        self._sidebar_anim.setDuration(duration_ms)
        self._sidebar_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._sidebar_anim.setStartValue(float(start_w))
        self._sidebar_anim.setEndValue(float(end_w))

        def _on_sidebar_width(v):
            w = max(rail, round(v))
            sw = max(0, self.main_splitter.width())
            if sw > 0:
                self.main_splitter.setSizes([w, max(280, sw - w)])

        def _on_sidebar_finished():
            self._sidebar_anim = None
            self._release_sidebar_width_lock(rail)
            target = rail if self.sidebar_collapsed else max(120, end_w)
            sw = max(0, self.main_splitter.width())
            if sw > 0:
                self.main_splitter.setSizes([target, max(280, sw - target)])
            self._apply_responsive_layout()

        self._sidebar_anim.valueChanged.connect(_on_sidebar_width)
        self._sidebar_anim.finished.connect(_on_sidebar_finished)
        self._sidebar_anim.start()

    def _release_sidebar_width_lock(self, rail=None):
        """Keep min/max in a resizable range (never min == max)."""
        if rail is None:
            rail = self._collapsed_rail_width()
        if self.sidebar_collapsed:
            self.sidebarWidget.setMinimumWidth(rail)
            self.sidebarWidget.setMaximumWidth(800)
        else:
            self.sidebarWidget.setMinimumWidth(120)
            self.sidebarWidget.setMaximumWidth(800)

    def _ensure_sidebar_splitter_healthy(self):
        """Unlock a stuck desk and restore a usable width if needed.

        The historic bug locked minimumWidth == maximumWidth during the
        collapse animation.  Drag then does nothing; a bare divider click can
        look like the workspace tab vanished.  Profile-rail toggles only
        appeared to "fix" it because they forced a parent resize that ran
        _apply_responsive_layout and unlocked max width.
        """
        sidebar = getattr(self, "sidebarWidget", None)
        splitter = getattr(self, "main_splitter", None)
        if sidebar is None or splitter is None:
            return
        anim = getattr(self, "_sidebar_anim", None)
        if anim is not None and anim.state() == QAbstractAnimation.Running:
            return

        rail = self._collapsed_rail_width()
        self._release_sidebar_width_lock(rail)
        sidebar.show()

        sizes = splitter.sizes()
        if len(sizes) < 2:
            return
        total = max(0, sum(sizes))
        if total <= 0:
            total = max(0, splitter.width())
        if total <= 0:
            return

        if getattr(self, "sidebar_collapsed", False):
            if sizes[0] < rail:
                splitter.setSizes([rail, max(280, total - rail)])
            return

        if sizes[0] < 120 or sidebar.width() < 120:
            target = min(self._sidebar_expanded_nominal_width(), max(120, total - 160))
            splitter.setSizes([target, max(0, total - target)])

    def _on_main_splitter_moved(self, _pos, _index):
        """Keep the tab desk resizable; never collapse from a divider event.

        QSplitter emits splitterMoved for layout changes and harmless clicks
        on some Windows styles, so this signal must never collapse an
        expanded sidebar.  The explicit arrow button is the only collapse
        control.
        """
        anim = getattr(self, "_sidebar_anim", None)
        if anim is not None and anim.state() == QAbstractAnimation.Running:
            return
        if not hasattr(self, "sidebarWidget") or not hasattr(self, "sidebar_layout"):
            return

        # Always unlock first — a stuck min==max is why drag felt broken.
        if self.sidebarWidget.maximumWidth() <= self.sidebarWidget.minimumWidth() + 1:
            self._ensure_sidebar_splitter_healthy()
            return

        rail = self._collapsed_rail_width()
        width = self.sidebarWidget.width()
        if not getattr(self, "sidebar_collapsed", False):
            if width < 120 or self.sidebarWidget.isHidden():
                self._ensure_sidebar_splitter_healthy()
            return
        if width <= rail + 14:
            return
        # User pulled the rail open: restore the full tab desk at once.
        self.sidebar_collapsed = False
        self.btn_collapse_sidebar.setText("‹")
        self._apply_collapse_btn_state()
        self.sidebar_layout.setContentsMargins(8, 10, 8, 10)
        self._apply_sidebar_collapse_visibility()
        self._release_sidebar_width_lock(rail)
        self._apply_responsive_layout()

    def _queue_expanded_sidebar_recovery(self):
        """Restore an expanded desk after a nested splitter squeezes it out."""
        if getattr(self, "_sidebar_recovery_queued", False):
            return
        self._sidebar_recovery_queued = True

        def _recover():
            self._sidebar_recovery_queued = False
            self._ensure_sidebar_splitter_healthy()

        QTimer.singleShot(0, _recover)

    def _apply_collapse_btn_state(self):
        """Repaint the ‹/› toggle for its current state: when collapsed it is
        the only thing on the rail, so it gets a filled accent look that is
        impossible to miss ("did the sidebar disappear?" -> no, tap the ›)."""
        btn = getattr(self, "btn_collapse_sidebar", None)
        if btn is None:
            return
        collapsed = bool(getattr(self, "sidebar_collapsed", False))
        btn.setProperty("collapsed", collapsed)
        btn.setAccessibleName("Expand tab desk" if collapsed else "Collapse tab desk")
        btn.setToolTip("Expand the tab desk" if collapsed else "Collapse the tab desk")
        style = btn.style()
        style.unpolish(btn)
        style.polish(btn)
        btn.update()

    def open_cuc_quan_ly_support_page(self):
        self.open_bundled_site("cucquanly")

    def open_bundled_site(self, key: str):
        """Open one of the six chained apps by stable key.

        Prefer the local bundled copy for offline apps, but use the deployed
        URL when a packaged build does not contain that app locally.
        """
        site = next((item for item in app_paths.bundled_sites(getattr(self, "app_dir", None)) if item["key"] == key), None)
        url = (site or {}).get("url") or (site or {}).get("remote")
        if not url:
            QMessageBox.warning(
                self,
                "Project Hub",
                "App '%s' not found locally or online.\n"
                "Place the app folder next to the exe or check its deployed URL." % key,
            )
            return
        self.url_bar.setText(url)
        browser = self.current_browser()
        if browser:
            browser.setUrl(QUrl(url))

    def open_project_hub(self):
        """Open the shared Project Hub landing page (fallback: the new-tab hub)."""
        url = app_paths.project_hub_url(getattr(self, "app_dir", None))
        if url:
            self.url_bar.setText(url)
            browser = self.current_browser()
            if browser:
                browser.setUrl(QUrl(url))
            return
        if self.current_browser():
            self.current_browser().page().setHtml(self.get_new_tab_html(), QUrl("about:newtab"))

    def navigate(self):
        raw = (self.url_bar.text() or "").strip()
        if not raw:
            return
        if raw.lower() in ("newtab", "about:newtab"):
            if self.current_browser():
                self.current_browser().page().setHtml(self.get_new_tab_html(), QUrl("about:newtab"))
            return
        if raw.lower() in ("about:hub", "hub", "about:chain", "chain"):
            self.open_project_hub()
            return
        low = raw.strip().lower()
        if low in ("about:cuc-quan-ly", "cuc-quan-ly", "cql", "cu:", "cu", "cuc", "quanly", "quan-ly"):
            self.open_bundled_site("cucquanly")
            return
        if low in ("about:linklumina", "linklumina", "lum:", "lumina"):
            self.open_bundled_site("linklumina")
            return
        if low in ("about:mas", "mas", "mahoraga", "mahoraga-adapt-system", "adapt-system"):
            self.open_bundled_site("mas")
            return
        if low in ("about:leaderboard", "about:world-leaderboard", "leaderboard", "world-leaderboard", "worldleaderboard"):
            self.open_bundled_site("worldleaderboard")
            return
        if low in ("about:bimat", "bimat", "personalfrequency", "personal-frequency"):
            self.open_bundled_site("bimat")
            return
        if low in ("about:boitoan", "boitoan", "boi-toan", "fortune"):
            self.open_bundled_site("boitoan")
            return
        engine = self.search_engine.currentText()
        url = raw
        if not (raw.startswith("http://") or raw.startswith("https://") or raw.startswith("file://")):
            if "." not in raw or " " in raw:
                url = self._engine_search_url(engine, raw)
            else:
                url = QUrl.fromUserInput(raw).toString()
        if self.current_browser():
            self.current_browser().setUrl(QUrl(url))
            self._maybe_import_from_url(url, show_feedback=True)

    def _check_bootstrap_import_payload(self):
        browser = self.current_browser()
        if not browser:
            return
        url = browser.url().toString()
        if not url:
            pending = browser.property("pending_url")
            if pending:
                url = pending.toString()
        self._maybe_import_from_url(url, show_feedback=False)

    def _maybe_import_from_url(self, value: str, show_feedback: bool = False):
        text = (value or "").strip()
        if not text or "importBatchData=" not in text:
            return False
        try:
            parsed = urlparse(text)
            params = parse_qs(parsed.query or "")
            encoded = (params.get("importBatchData") or [""])[0]
            if not encoded:
                return False
            batch = extension_bridge.import_from_encoded_query(self.base_dir, encoded)
        except Exception as exc:
            if show_feedback:
                QMessageBox.warning(self, "Extension import", f"Could not decode importBatchData.\n{exc}")
            return False
        if show_feedback:
            QMessageBox.information(
                self,
                "Extension import",
                f"Received {batch.get('tab_count', 0)} tabs from {batch.get('source_label', 'extension')}.",
            )
        return True

    def _format_extension_batch_label(self, batch):
        source = batch.get("source_browser") or "extension"
        label = batch.get("source_label") or f"Window {batch.get('window_id', '?')}"
        count = int(batch.get("tab_count") or len(batch.get("tabs") or []))
        imported = "Imported" if batch.get("imported_at") else "Stored"
        return f"[{source}] {label} | {count} tab | {imported}"

    def _refresh_extension_import_list(self, widget):
        widget.clear()
        for batch in extension_bridge.load_batches(self.base_dir):
            item = QListWidgetItem(self._format_extension_batch_label(batch))
            item.setData(Qt.UserRole, batch)
            widget.addItem(item)

    def _import_extension_batch_into_tabs(self, batch):
        tabs = batch.get("tabs") or []
        if not tabs:
            QMessageBox.information(self, "Extension import", "This batch has no tabs.")
            return 0
        imported = 0
        active_index = next((idx for idx, tab in enumerate(tabs) if tab.get("active")), 0)
        for idx, tab in enumerate(tabs):
            url = tab.get("url") or ""
            if not url:
                continue
            self.tab_manager.add_tab(
                QUrl(url),
                tab.get("title") or "Imported tab",
                is_active=(idx == active_index and imported == 0),
                session_data={
                    "url": url,
                    "title": tab.get("title") or url,
                    "pinned": bool(tab.get("pinned")),
                    "active": idx == active_index,
                    "workspace_id": self.current_workspace_id,
                },
            )
            imported += 1
        if imported:
            extension_bridge.mark_batch_imported(self.base_dir, batch.get("id", ""))
            self._apply_workspace_filter()
        return imported

    def _engine_home_url(self, engine_name: str) -> str:
        return prefs.search_engine_home_url(engine_name)

    def _engine_search_url(self, engine_name: str, query: str) -> str:
        return prefs.search_engine_query_url(engine_name, query)

    def _looks_like_search_query(self, text: str) -> bool:
        value = (text or "").strip()
        if not value:
            return False
        lowered = value.lower()
        if lowered.startswith(("http://", "https://", "file://", "about:")):
            return False
        return "." not in value or " " in value

    def _on_search_engine_changed(self, index):
        if index < 0:
            return
        # Persist the user's choice so every window and future session uses it.
        try:
            prefs.set_search_engine(self.base_dir, self.search_engine.currentText())
        except Exception as exc:
            _log.warning("could not persist the search-engine preference: %s", exc)
        # v6.5 UX: merely switching engines must not navigate the tab the user
        # is reading (v6.4 re-ran the last query and could yank them away).
        # The next new tab / search picks the new engine automatically.
        browser = self.current_browser()
        if browser is not None:
            current_url = browser.url().toString()
            if current_url in ("", "about:blank"):
                browser.setUrl(QUrl(self._engine_home_url(self.search_engine.currentText())))

    def save_bookmark(self, folder_id=None):
        browser = self.current_browser()
        if not browser:
            return
        url = browser.url().toString()
        title = browser.title()
        bookmarks = prefs.load_bookmarks(self.base_dir)
        # Guard against malformed entries (v6.4 raised KeyError on one).
        if any((b or {}).get("url") == url for b in bookmarks):
            self._flash_status("This page is already in your Bookmarks")
            return
        if folder_id is None:
            current_item = self.bookmarks_tree.currentItem()
            if current_item:
                data = current_item.data(0, Qt.UserRole)
                kind, data = data if isinstance(data, tuple) and len(data) == 2 else ("", data)
                if kind == "folder":
                    folder_id = data
        bookmarks.append({"title": title, "url": url, "folder_id": folder_id or ""})
        prefs.save_bookmarks(self.base_dir, bookmarks)
        history_service.log_event(self.base_dir, "bookmark", title or url, url, {"url": url})
        self._load_bookmarks_panel()
        self._flash_status("Page saved to Bookmarks")

    def open_current_in_external_browser(self):
        browser = self.current_browser()
        if not browser:
            return
        url = browser.url().toString()
        self.open_url_in_external_browser(url)

    def open_url_in_external_browser(self, url):
        if not url.startswith("http"):
            return
        browser_candidates = [
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
        ]
        for browser_path in browser_candidates:
            if os.path.exists(browser_path):
                try:
                    subprocess.Popen([browser_path, url])
                    return
                except Exception as exc:
                    _log.warning("could not open the URL in an external browser: %s", exc)
        try:
            os.startfile(url)
        except Exception:
            QMessageBox.warning(self, "Open externally", "Could not launch Chrome, Edge, or the default browser.")
