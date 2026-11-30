"""Navigation actions, page-load lifecycle, and login helpers (R4 extraction).

Moved verbatim; ``SearchWindow`` mixes these in, so the public API is unchanged.
"""
import json
import os
import subprocess
import sys

from litebrowser.browser import extension_patterns
from litebrowser.browser.tab_manager import TAB_WIDGET_ROLE
from litebrowser.qt import QtCore, QtWidgets, QtWebEngineCore, QtWebEngineWidgets

Qt = QtCore.Qt
QEvent = QtCore.QEvent
_Qt = QtCore.Qt
QTimer = QtCore.QTimer
QUrl = QtCore.QUrl
Qt = QtCore.Qt
QApplication = QtWidgets.QApplication
QLabel = QtWidgets.QLabel
QMessageBox = QtWidgets.QMessageBox

from litebrowser.services import (history_service, life_service)
from litebrowser.core import app_paths, prefs
from litebrowser.ui import dialogs
from litebrowser.ui.personal_support import (_log)
QWebEnginePage = getattr(QtWebEngineWidgets, "QWebEnginePage", None) or QtWebEngineCore.QWebEnginePage


class NavLifecycleMixin:
    """Address bar, navigation actions, load lifecycle, and page scripts."""

    def eventFilter(self, obj, ev):
        # Middle-click on the URL bar: paste & go (browser standard).

        # Workspace divider: resize by drag only. A bare click (or nested
        # layout settling that looks like a click) must never leave the tab
        # desk stuck at a locked/narrow width.
        splitter = getattr(self, "main_splitter", None)
        handle = splitter.handle(1) if splitter is not None else None
        if handle is not None and obj is handle:
            et = ev.type()
            if et == QEvent.Type.MouseButtonPress and ev.button() == _Qt.LeftButton:
                self._sidebar_split_press = (ev.pos(), list(splitter.sizes()))
            elif et in (QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick):
                press = getattr(self, "_sidebar_split_press", None)
                self._sidebar_split_press = None
                if press is not None and ev.button() == _Qt.LeftButton:
                    press_pos, press_sizes = press
                    moved = (ev.pos() - press_pos).manhattanLength()
                    if moved < 4 and press_sizes:
                        # Click without drag: keep the pre-click widths.
                        splitter.setSizes(press_sizes)
                    self._ensure_sidebar_splitter_healthy()
            return False
        if obj is getattr(self, "url_bar", None) and ev.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            # The address field and the connection pill share one rounded frame
            # (see TopBarMixin._build_topbar), so focus is shown on the frame —
            # otherwise the "where am I" signal would be a border inside a border.
            self._set_address_cluster_focus(ev.type() == QEvent.Type.FocusIn)
        if obj is getattr(self, "url_bar", None) and ev.type() == QEvent.Type.MouseButtonRelease:
            if ev.button() == _Qt.MiddleButton:
                clipboard = QApplication.clipboard().text().strip()
                if clipboard:
                    self.url_bar.setText(clipboard)
                    self.navigate()
                    self._flash_status("Pasted & navigated")
                ev.accept()
                return True
        # Middle-click a bookmark / history / reading row: open in a new tab.
        if ev.type() == QEvent.Type.MouseButtonRelease and ev.button() == _Qt.MiddleButton:
            if obj is getattr(self, "bookmarks_tree", None).viewport():
                item = self.bookmarks_tree.itemAt(ev.pos())
                if item is not None:
                    self._open_bookmark_in_new_tab(item)
                    ev.accept()
                    return True
            elif obj is getattr(self, "history_list", None).viewport():
                item = self.history_list.itemAt(ev.pos())
                if item is not None and item.text() != "No history yet...":
                    self.tab_manager.add_tab(QUrl(item.text()), item.text()[:40], is_active=False)
                    self._flash_status("Opened history page in a background tab")
                    ev.accept()
                    return True
            elif obj is getattr(self, "reading_list", None).viewport():
                item = self.reading_list.itemAt(ev.pos())
                if item is not None and item.data(Qt.UserRole):
                    self.tab_manager.add_tab(QUrl(item.data(Qt.UserRole)), item.text()[:40], is_active=False)
                    self._flash_status("Opened reading page in a background tab")
                    ev.accept()
                    return True
        return super().eventFilter(obj, ev)

    def _set_address_cluster_focus(self, focused: bool):
        """Mirror address-field focus onto the frame that draws the border."""
        cluster = getattr(self, "address_cluster", None)
        if cluster is None:
            return
        if bool(cluster.property("focused")) == bool(focused):
            return
        cluster.setProperty("focused", bool(focused))
        style = cluster.style()
        style.unpolish(cluster)
        style.polish(cluster)
        cluster.update()
        # The clear "x" follows the field's focus: visible only while the
        # address is being edited, gone the moment focus leaves.
        sync = getattr(self, "_sync_url_clear_visibility", None)
        if callable(sync):
            sync(bool(focused))

    def _open_bookmark_in_new_tab(self, item):
        data = item.data(0, Qt.UserRole)
        kind, url = data if isinstance(data, tuple) and len(data) == 2 else ("", data)
        if kind == "folder" or not url:
            return
        title = item.text(0) or url[:40]
        self.tab_manager.add_tab(QUrl(url), title[:40], is_active=False)
        self._flash_status("Opened bookmark in a background tab")

    def smart_restart(self, reason: str = ""):
        """Relaunch Mei without losing the session.

        The 5-minute autosave and closeEvent already persist tabs; setting the
        restart marker tells the launcher this exit is intentional so it comes
        straight back up. Used by VPN connect/disconnect and profile switching
        (Chromium reads proxy flags only at process start)."""
        try:
            os.environ["MEI_SMART_RESTART"] = "1"
            if reason:
                os.environ["MEI_RESTART_REASON"] = reason
            # Persist every shell, including a note edited in the other
            # window. Do not hand off the profile while old writers are alive.
            for window in QApplication.topLevelWidgets():
                if hasattr(window, "persist_state") and not window.persist_state():
                    os.environ.pop("MEI_SMART_RESTART", None)
                    os.environ.pop("MEI_RESTART_REASON", None)
                    return
        except OSError:
            os.environ.pop("MEI_SMART_RESTART", None)
            os.environ.pop("MEI_RESTART_REASON", None)
            QMessageBox.warning(self, "Restart", "Your data could not be saved. Restart was canceled.")
            return
        try:
            if getattr(sys, "frozen", False):
                args = [sys.executable]
            else:
                args = [sys.executable, os.path.join(app_paths.project_root(), "browser.py")]
            # The replacement waits for our lifetime lock at startup. Releasing
            # it here allowed two WebEngines/writers into the profile at once.
            # Inherit the environment so MEI_SMART_RESTART / MEI_RESTART_REASON
            # reach the new instance (Popen copies os.environ by default).
            subprocess.Popen(args, close_fds=True)
        except Exception:
            os.environ.pop("MEI_SMART_RESTART", None)
            os.environ.pop("MEI_RESTART_REASON", None)
            QMessageBox.warning(self, "Restart", "Could not relaunch Mei automatically. Please start it again manually.")
            return
        QApplication.instance().quit()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def open_current_in_incognito(self):
        browser = self.current_browser()
        if browser is None:
            return
        url = browser.url().toString()
        if url.startswith("http"):
            self.add_new_tab(QUrl(url), browser.title() or "Incognito", is_active=True, is_incognito=True)
            self._flash_status("Opened in incognito")

    def _copy_page_address(self):
        browser = self.current_browser()
        if browser is None:
            return
        url = browser.url().toString()
        if url:
            QApplication.clipboard().setText(url)
            self._flash_status("Page address copied")

    def hard_reload(self):
        browser = self.current_browser()
        if browser is None:
            return
        try:
            browser.page().triggerAction(QWebEnginePage.ReloadAndBypassCache)
        except Exception:
            browser.reload()
        self._flash_status("Hard reload — cache bypassed")

    def toggle_zen_mode(self):
        """Zen mode: hide every chrome surface (sidebar, toolbar, shells)
        so the page fills the window — reading/presenting without clutter.
        Toggle again (or Esc) to restore exactly what was visible."""
        if getattr(self, "_zen_mode", False):
            self._zen_mode = False
            # Restore prior visibilities captured on entry.
            vis = getattr(self, "_zen_restore", {}) or {}
            self.sidebarWidget.setVisible(vis.get("sidebar", True))
            self.topbar.setVisible(vis.get("topbar", True))
            if getattr(self, "load_progress", None) is not None:
                self.load_progress.setVisible(vis.get("progress", False))
            if self.inline_ai_panel.isVisible() is False and vis.get("panel_split", True):
                pass  # panel_dock manages itself via its own toggle
            self._apply_responsive_layout()
            self._flash_status("Zen mode off")
            return
        self._zen_mode = True
        self._zen_restore = {
            "sidebar": self.sidebarWidget.isVisible(),
            "topbar": self.topbar.isVisible(),
            "progress": getattr(self, "load_progress", None) is not None and self.load_progress.isVisible(),
        }
        self.sidebarWidget.hide()
        self.topbar.hide()
        self._flash_status("Zen mode — Ctrl+Shift+Z to exit")

    def on_link_hovered(self, url, browser=None):
        """Chrome-style bottom-left strip: the link target while hovering."""
        if browser is not None and browser is not self.current_browser():
            return
        preview = getattr(self, "link_preview", None)
        if preview is None:
            return
        url = (url or "").strip()
        if not url:
            preview.hide()
            return
        preview.setText(url[:160])
        preview.adjustSize()
        preview.move(8, self.content_widget.height() - preview.height() - 4)
        preview.show()
        preview.raise_()

    def _track_reading_progress(self, browser):
        """Record scroll % for pages saved to the reading list (auto, silent)."""
        url = browser.url().toString()
        if not url or not url.startswith("http"):
            return
        known = any(p.get("url") == url for p in life_service.load_saved_pages(self.base_dir))
        if not known:
            return

        def _store(pct):
            try:
                life_service.set_reading_progress(self.base_dir, url, pct)
            except Exception as exc:
                _log.warning("could not store the reading progress: %s", exc)

        browser.page().runJavaScript(
            "(function(){var d=document.documentElement;"
            "var max=d.scrollHeight-d.clientHeight;if(max<=0)return 0;"
            "return Math.round((d.scrollTop||0)/max*100);})();",
            _store,
        )

    def on_load_progress(self, progress, browser=None):
        """Drive the thin load bar from the *current* tab only."""
        if browser is not None and browser is not self.current_browser():
            return
        try:
            value = int(progress or 0)
        except (TypeError, ValueError):
            value = 0
        if value >= 100 or value <= 0:
            self.load_progress.hide()
            return
        self.load_progress.setValue(value)
        self.load_progress.show()
        self.load_progress.raise_()

    def show_toast(self, message: str):
        """Small bottom-of-window confirmation (paper pill, sage dot, 3s).

        Mirrors AppShell.show_toast so the passcode flow can confirm on any
        window without a modal box.
        """
        from litebrowser.ui.notices import show_toast

        show_toast(self, message)

    def _flash_status(self, message: str):
        """Non-modal toast: transient feedback without dialog spam (v6.4 used
        a modal QMessageBox for routine actions like mute/auto-reload).
        Styling comes from the shell QSS (#ToastLabel) so it follows the theme."""
        if getattr(self, "_toast_label", None) is None:
            self._toast_label = QLabel(self.central_widget)
            self._toast_label.setObjectName("ToastLabel")
            self._toast_label.hide()
            self._toast_timer = QTimer(self)
            self._toast_timer.setSingleShot(True)
            self._toast_timer.timeout.connect(self._toast_label.hide)
        toast = self._toast_label
        toast.setText(message)
        toast.adjustSize()
        margin = 24
        x = self.central_widget.width() - toast.width() - margin
        y = self.central_widget.height() - toast.height() - margin
        toast.move(max(margin, x), max(margin, y))
        toast.raise_()
        toast.show()
        self._toast_timer.start(2200)

    def _saved_login_offer(self, browser):
        """URL this tab may offer a saved login for, or "" — reads no secret.

        Only the boundary checks run here: feature enabled, crypto available and
        an origin autofill may ever write to (https, or http on loopback).
        Nothing is decrypted, so arming the offer per page load can neither leak
        a credential nor prompt for the master password unasked.
        """
        if not browser:
            return ""
        if not prefs.get_password_manager_enabled(self.base_dir):
            return ""
        if not prefs.get_autofill_passwords(self.base_dir):
            return ""
        from litebrowser.services import password_manager
        if not password_manager.HAS_CRYPTO:
            return ""
        url_str = browser.url().toString()
        return url_str if password_manager.autofill_allowed(url_str) else ""

    def _offer_save_credential(self, page, cred):
        """Advisory offer when the isolated-world bridge captures a login (R6).

        The user confirms every save; the failure mode is "no prompt", never a
        silent write. The captured values go to the dialog and the encrypted
        vault only.
        """
        from litebrowser.ui.dialogs.profiles_privacy import show_save_credential_offer

        show_save_credential_offer(self, cred)

    def _arm_saved_login_hint(self, browser):
        """Remember whether *browser* has a saved login to offer, and say so."""
        offer = self._saved_login_offer(browser)
        browser.setProperty("mei_autofill_url", offer)
        if offer and browser is self.current_browser():
            # Deliberately says "check", not "available": nothing was decrypted
            # yet, so promising a saved login here would be a guess.
            self._flash_status("Press Ctrl+Shift+L to check saved logins")

    def fill_saved_login(self):
        """Fill the current tab's saved login after an explicit user gesture.

        The offer armed at load time is re-validated against the document in
        front of the user now, because a redirect between the load and the
        keypress would otherwise receive the secret.
        """
        from litebrowser.core.log import get_logger
        from litebrowser.services import password_manager
        browser = self.current_browser()
        if not browser:
            return
        expected = browser.property("mei_autofill_url") or ""
        url_now = browser.url().toString()
        if not expected or not password_manager.same_origin(expected, url_now):
            browser.setProperty("mei_autofill_url", "")
            self._flash_status("Saved login: this page changed, nothing was filled")
            return
        master = getattr(self, "_master_password", None)
        if master is None:
            master = dialogs.ask_master_password(self)
            if master is not None:
                self._master_password = master
        if not master:
            return
        try:
            cred = password_manager.credentials_for_autofill(self.base_dir, url_now, master)
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            # A broken vault or KDF must not disappear the way a bare ``pass``
            # did (F-32): leave the type in the log, never the credentials.
            get_logger("window").warning("autofill skipped: %s", type(exc).__name__)
            return
        if not cred:
            self._flash_status("No saved login for this site")
            return
        browser.page().runJavaScript(
            password_manager.build_autofill_script(cred["username"], cred["password"], url_now)
        )

    def update_urlbar(self, q, browser=None):
        if browser != self.current_browser():
            return
        url_str = q.toString()
        self.sync_navigation(browser)
        self.url_bar.setText(url_str)
        self.url_bar.setCursorPosition(0)
        if hasattr(self, "lbl_site_state"):
            # Glyph + tinted pill: security state readable at a glance (see
            # TopBarMixin._apply_site_state_pill).
            self._apply_site_state_pill(url_str)
        tt = url_str if url_str else "URL or search..."
        if url_str.startswith("http://") and not url_str.startswith("https://"):
            tt += "\n\nWarning: unencrypted connection (HTTP)."
        self.url_bar.setToolTip(tt)

    def record_history(self, qurl, browser=None):
        url_str = qurl.toString()
        if url_str.startswith("http"):
            prefs.append_history_entry(self.base_dir, url_str)
            # Attribute the visit to the tab that actually navigated; v6.4 read
            # the *current* tab's title, so background-tab redirects were logged
            # under whatever page the user was viewing.
            title = ""
            if browser is not None:
                try:
                    title = browser.title()
                except Exception:
                    title = ""
            if not title:
                try:
                    current = self.current_browser()
                    title = current.title() if current is not None else ""
                except Exception:
                    title = ""
            history_service.log_event(self.base_dir, "browser-visit", title or url_str, url_str, {"url": url_str})

    def _extension_cache_signature(self):
        """Fingerprint of Extensions/ so edits invalidate the cache by themselves.

        The cache used to live until the app restarted: editing a user script or
        toggling it in extensions.json changed nothing for already-open tabs.
        """
        entries = []
        try:
            for file_name in sorted(os.listdir(self.ext_path)):
                if not file_name.endswith(".js") and file_name != "extensions.json":
                    continue
                try:
                    entries.append((file_name, os.path.getmtime(os.path.join(self.ext_path, file_name))))
                except OSError:
                    continue
        except OSError:
            return ()
        return tuple(entries)

    def _get_cached_user_extension_scripts(self):
        signature = self._extension_cache_signature()
        cached = self._user_extension_scripts_cache
        if cached is not None and cached[0] == signature:
            return cached[1]
        scripts = []
        try:
            ext_conf_file = os.path.join(self.ext_path, "extensions.json")
            ext_config = {}
            if os.path.exists(ext_conf_file):
                with open(ext_conf_file, "r", encoding="utf-8") as f:
                    ext_config = json.load(f)
            ext_dir = self.ext_path
            for file_name in sorted(os.listdir(ext_dir)):
                if file_name.endswith(".js") and ext_config.get(file_name, False):
                    fpath = os.path.join(ext_dir, file_name)
                    with open(fpath, "r", encoding="utf-8") as f:
                        source = f.read()
                    matches, excludes, name = extension_patterns.parse_user_script_metadata(source)
                    scripts.append({
                        "name": name or file_name,
                        "source": source,
                        "matches": matches,
                        "excludes": excludes,
                    })
        except Exception as e:
            print("Extension load error:", e)
        self._user_extension_scripts_cache = (signature, scripts)
        return scripts

    def invalidate_extension_cache(self):
        """Drop the cached user scripts; the next page load re-reads Extensions/.

        The cache already re-reads when the folder/config changes, but the
        extension dialogs call this explicitly so a toggle or import takes effect
        on the spot instead of waiting for the file mtime to settle.
        """
        self._user_extension_scripts_cache = None

    def on_load_finished(self, ok, browser):
        browser.setProperty("mei_loading", False)
        self.sync_navigation(browser)
        if browser is self.current_browser():
            self.load_progress.hide()
            if not ok and browser.url().scheme() in ("http", "https"):
                self._flash_status("Page did not finish loading · reload to retry")
        if not ok:
            return
        host = (browser.url().host() or "").lower()
        saved_zoom = prefs.get_site_zoom(self.base_dir, host)
        if saved_zoom:
            browser.setZoomFactor(float(saved_zoom))
        preserve_native_ui = self._should_preserve_site_native_ui(browser.url())
        js_queue = []
        if not preserve_native_ui:
            js_queue.append(self._browser_compat_patch_js())
        if self.act_dark_mode.isChecked():
            js_queue.append(self._dark_mode_js(True))
        if not preserve_native_ui:
            page_url = browser.url().toString()
            js_queue.extend(
                ext["source"]
                for ext in self._get_cached_user_extension_scripts()
                if extension_patterns.script_matches(page_url, ext["matches"], ext["excludes"])
            )
        for js in js_queue:
            browser.page().runJavaScript(js)
        # Loading a page never releases a vault secret on its own (F-40): the
        # load path only records that a saved login may apply here, and the fill
        # itself waits for Ctrl+Shift+L (``fill_saved_login``). Injecting on
        # loadFinished handed the secret to whatever the tab had navigated to by
        # the time the script ran, and asked for the master password without the
        # user having asked for anything.
        self._arm_saved_login_hint(browser)
        # The save-password prompt was fed by the removed sessionStorage
        # handoff; nothing reads captured credentials any more (ADR-0006).
        host_l = (browser.url().host() or "").lower()
        on_accounts_google = host_l == "accounts.google.com" or host_l.endswith(".accounts.google.com")
        if self.is_compatibility_host(browser.url()) or on_accounts_google:
            title_now = (browser.title() or "").lower()
            url_now = browser.url().toString().lower()
            hay = title_now + " " + url_now
            bot_tokens = ("security verification", "verify you are human", "captcha", "challenge")
            google_block_tokens = (
                "not be secure",
                "couldn't sign you",
                "couldnt sign you",
                "try using a different browser",
                "browser or app may not be secure",
            )
            # Once per host per session: repeated redirects/loads must not nag
            # the user with the same modal every time (v6.4 did).
            if not hasattr(self, "_compat_notified_hosts"):
                self._compat_notified_hosts = set()
            already_notified = host_l in self._compat_notified_hosts
            if any(token in hay for token in bot_tokens):
                if not already_notified:
                    self._compat_notified_hosts.add(host_l)
                    self._flash_status("Anti-bot verification: use Page menu > Open externally")
            elif on_accounts_google and any(token in hay for token in google_block_tokens):
                if not already_notified:
                    self._compat_notified_hosts.add(host_l)
                    QMessageBox.information(
                        self,
                        "Google sign-in",
                        "Google often blocks sign-in inside embedded browsers (Qt WebEngine).\n\n"
                        "Use the page menu (Page) > Open externally to sign in with Chrome or Edge, "
                        "then use Mei for everything else if you prefer.",
                    )

                    if QMessageBox.question(
                        self,
                        "Open externally",
                        "Mei cannot complete Google sign-in here.\n\nOpen this page in Chrome or Edge now?",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.Yes,
                    ) == QMessageBox.Yes:
                        self.open_url_in_external_browser(browser.url().toString())
        self._maybe_local_workspace_perf_hints(browser)
        self._track_reading_progress(browser)

    def _browser_compat_patch_js(self):
        return """
        (function() {
            var host = (location.hostname || '').toLowerCase();
            var href = (location.href || '').toLowerCase();
            if (
                host.indexOf('accounts.google.com') >= 0 ||
                host.indexOf('claude.ai') >= 0 ||
                host.indexOf('chatgpt.com') >= 0 ||
                host.indexOf('copilot.microsoft.com') >= 0 ||
                host.indexOf('gemini.google.com') >= 0 ||
                host.indexOf('perplexity.ai') >= 0 ||
                href.indexOf('security verification') >= 0 ||
                href.indexOf('captcha') >= 0 ||
                href.indexOf('challenge') >= 0
            ) {
                return;
            }
            function upgrade(value) {
                if (!value || typeof value !== 'string') return value;
                if (value.indexOf('http://img.youtube.com/') === 0) return value.replace('http://', 'https://');
                if (value.indexOf('http://www.youtube.com/') === 0) return value.replace('http://', 'https://');
                return value;
            }
            ['img', 'source', 'iframe'].forEach(function(tag) {
                document.querySelectorAll(tag).forEach(function(el) {
                    ['src', 'data-src', 'data-thumb'].forEach(function(attr) {
                        if (el.hasAttribute(attr)) {
                            var next = upgrade(el.getAttribute(attr));
                            if (next !== el.getAttribute(attr)) {
                                el.setAttribute(attr, next);
                                if (attr === 'src') el.src = next;
                            }
                        }
                    });
                });
            });
        })();
        """

    def _dark_mode_js(self, enabled):
        if enabled:
            return """
            (function() {
                var host = (location.hostname || '').toLowerCase();
                var href = (location.href || '').toLowerCase();
                if (
                    host.indexOf('claude.ai') >= 0 ||
                    host.indexOf('chatgpt.com') >= 0 ||
                    host.indexOf('copilot.microsoft.com') >= 0 ||
                    host.indexOf('gemini.google.com') >= 0 ||
                    host.indexOf('perplexity.ai') >= 0 ||
                    host.indexOf('google.') >= 0 ||
                    host.indexOf('youtube.') >= 0 ||
                    host.indexOf('bing.') >= 0 ||
                    href.indexOf('security verification') >= 0 ||
                    href.indexOf('captcha') >= 0 ||
                    href.indexOf('challenge') >= 0
                ) {
                    var old = document.getElementById('lite-dark-mode');
                    if (old) old.remove();
                    return;
                }
                if (!document.getElementById('lite-dark-mode')) {
                    var style = document.createElement('style');
                    style.id = 'lite-dark-mode';
                    style.type = 'text/css';
                    style.innerHTML = 'html, body { background: #16110d !important; color: #eadfcd !important; } body { filter: none !important; } img, video, iframe, canvas, svg, picture { filter: none !important; }';
                    document.head.appendChild(style);
                }
            })();
            """
        return "var el = document.getElementById('lite-dark-mode'); if (el) el.parentNode.removeChild(el);"

    def _update_audio_indicators(self):
        """Mark playing tabs with a 🔊 badge in the state slot.

        v6.4 prefixed the tab title with '[Sound] ' (persisting into saved
        sessions and reading a role nothing set); the state column is the
        right home — Pin/Zz live there too."""
        changed = False
        for i in range(len(self.browsers)):
            browser = self.browsers[i]
            if browser is None:
                continue
            item = self.tab_list.item(i)
            if not item:
                continue
            widget = item.data(TAB_WIDGET_ROLE)
            if not widget:
                continue
            try:
                page = browser.page()
                if not page or not hasattr(page, "recentlyAudible"):
                    continue
                audible = bool(page.recentlyAudible())
                # Clean any legacy '[Sound] ' prefix left in titles by old builds.
                text = widget.lbl_title.text()
                if text.startswith("[Sound] "):
                    widget.lbl_title.setText(text.removeprefix("[Sound] "))
                if bool(browser.property("audible")) != audible:
                    browser.setProperty("audible", audible)
                    changed = True
            except Exception as exc:
                _log.debug("audio indicator state unreadable for a tab: %s", exc)
        if changed:
            self.tab_manager.refresh_row_state_labels()

    def _go_home(self):
        _, home_url = prefs.get_startup_prefs(self.base_dir)
        url = home_url or "https://google.com"
        if self.current_browser():
            self.current_browser().setUrl(QUrl(url))

    def focus_url_bar(self):
        self.url_bar.setFocus()
        self.url_bar.selectAll()
