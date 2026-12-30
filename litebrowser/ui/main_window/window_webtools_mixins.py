"""Web-page tools: proxy, cookies, zoom, reader mode, dark web, print (R4 extraction).

Moved verbatim; ``SearchWindow`` mixes these in, so the public API is unchanged.
"""
import json
import os
from urllib.parse import quote_plus

from litebrowser.browser.browser_page import build_text_highlight_js, ensure_text_highlight_script
from litebrowser.browser.tab_manager import TAB_META_ROLE
from litebrowser.qt import QtCore, QtWidgets, QtNetwork, QtPrintSupport, QtWebEngineCore, QtWebEngineWidgets

QUrl = QtCore.QUrl
QDialog = QtWidgets.QDialog
QFileDialog = QtWidgets.QFileDialog
QMainWindow = QtWidgets.QMainWindow
QMessageBox = QtWidgets.QMessageBox

from litebrowser.services import life_service, link_service, translation_service
from litebrowser.core import prefs
from litebrowser.ui import dialogs, theme, vault_ui
from litebrowser.ui.personal_support import (_log)
QNetworkProxy = QtNetwork.QNetworkProxy
QPrintDialog = QtPrintSupport.QPrintDialog
QPrinter = QtPrintSupport.QPrinter
QWebEngineView = getattr(QtWebEngineWidgets, "QWebEngineView", None) or QtWebEngineWidgets.QWebEngineView


def _split_edge_whitespace(text: str) -> tuple[str, str, str]:
    """Split ``" Hello "`` into ``(" ", "Hello", " ")`` without losing spacing."""
    value = str(text or "")
    core = value.strip()
    if not core:
        return value, "", ""
    lead_len = len(value) - len(value.lstrip())
    trail_len = len(value) - len(value.rstrip())
    end = len(value) - trail_len if trail_len else len(value)
    return value[:lead_len], value[lead_len:end], value[end:]


class WebToolsMixin:
    """Proxy/cookie policy, zoom, reader mode, dark web, print/PDF, dialogs."""

    def _apply_saved_proxy(self):
        path = prefs.proxy_config_path(self.base_dir)
        if not os.path.exists(path):
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if cfg.get("enabled", False):
                self._set_proxy_from_config(cfg, prompt_restart=False)
        except Exception as exc:
            _log.warning("could not read the proxy configuration; proxy settings not applied: %s", exc)

    def _set_proxy_from_config(self, cfg, prompt_restart: bool = True):
        """Apply a proxy to BOTH Qt's QNetworkAccessManager and (via env var) the
        next QtWebEngine launch. WebEngine reads --proxy-server only at startup,
        so live page loads keep the previous proxy until the user restarts."""
        host = (cfg.get("host") or "").strip()
        port = int(cfg.get("port") or 0)
        valid = bool(host) and 0 < port < 65536
        proxy_type = QNetworkProxy.HttpProxy if cfg.get("type", "http").lower() == "http" else QNetworkProxy.Socks5Proxy
        if valid:
            proxy = QNetworkProxy(proxy_type, host, port)
            if cfg.get("user"):
                proxy.setUser(cfg["user"])
            if cfg.get("password"):
                proxy.setPassword(cfg["password"])
            QNetworkProxy.setApplicationProxy(proxy)
        else:
            # Never install a half-configured proxy (empty host/port) — that
            # would silently break every QNetworkAccessManager request.
            QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.NoProxy))

        scheme = "socks5" if (cfg.get("type") or "http").lower().startswith("socks") else "http"
        if valid:
            from urllib.parse import quote
            user = (cfg.get("user") or "").strip()
            password = (cfg.get("password") or "").strip()
            auth = ""
            if user:
                auth = quote(user, safe="") + (":" + quote(password, safe="") if password else "") + "@"
            flag = "--proxy-server=%s://%s%s:%d" % (scheme, auth, host, port)
            existing = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").strip()
            existing = " ".join(tok for tok in existing.split() if not tok.startswith("--proxy-server="))
            os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (existing + " " + flag).strip()
            if prompt_restart:
                QMessageBox.information(
                    self,
                    "VPN / Proxy",
                    "Proxy saved for Mei.\n\n"
                    "Important: QtWebEngine only reads proxy settings at startup.\n"
                    "Close and reopen Mei for all web tabs to go through the proxy.",
                )

    def _load_block_third_party_cookies_pref(self):
        self.act_block_3p_cookies.setChecked(prefs.get_block_third_party_cookies(self.base_dir))
        self._apply_cookie_policy(show_message=False)

    def _load_dark_web_pref(self):
        # effective, not the stored flag: until the user flips this item the value
        # follows the shell's light/dark mode (see prefs.effective_force_dark_web),
        # so the checkbox has to show what pages are actually getting.
        self.act_dark_mode.setChecked(prefs.effective_force_dark_web(self.base_dir))

    def _third_party_cookie_filter(self):
        """The cookie filter installed while third-party blocking is on.

        Sign-in hosts stay exempt so OAuth and embedded login flows keep working;
        everything else is decided by the engine's own third-party flag.
        """

        def cookie_filter(req):
            first_party_url = ""
            try:
                first_party = req.firstPartyUrl()
                if first_party:
                    first_party_url = first_party.toString().lower()
            except Exception:
                first_party_url = ""
            if self.is_compatibility_host(first_party_url):
                return True
            third_party = getattr(req, "thirdParty", False)
            if callable(third_party):
                try:
                    third_party = third_party()
                except Exception:
                    third_party = False
            return not bool(third_party)

        return cookie_filter

    def _apply_cookie_policy(self, show_message=True):
        """Apply the cookie policy to every profile this window owns.

        It used to be installed on ``self.profile`` only, so private/incognito
        profiles kept storing third-party cookies while the setting said they
        were blocked. A new profile created later now gets the same filter the
        moment it exists.
        """
        if hasattr(self, "act_block_3p_cookies"):
            checked = bool(self.act_block_3p_cookies.isChecked())
        else:
            checked = prefs.get_block_third_party_cookies(self.base_dir)
        # Qt has no ``unsetCookieFilter``: refusing everything is wrong, so a
        # pass-through is installed instead (the v6.4 approach, kept).
        self._cookie_filter = self._third_party_cookie_filter() if checked else (lambda _req: True)
        profiles = [getattr(self, "profile", None)] + list(getattr(self, "_incognito_profiles", []) or [])
        filtered = 0
        for profile in profiles:
            if profile is None:
                continue
            try:
                store = profile.cookieStore()
            except Exception:
                continue
            if not hasattr(store, "setCookieFilter"):
                continue
            store.setCookieFilter(self._cookie_filter)
            filtered += 1
        if not show_message:
            return
        if not filtered:
            self._flash_status("Preference saved — this Qt build cannot filter cookies")
        elif checked:
            self._flash_status("Third-party cookies blocked for this profile")
        else:
            self._flash_status("Third-party cookie blocking turned off")

    def toggle_block_third_party_cookies(self):
        checked = self.act_block_3p_cookies.isChecked()
        prefs.set_block_third_party_cookies(self.base_dir, checked)
        self._apply_cookie_policy(show_message=True)

    def update_zoom_label(self):
        browser = self.current_browser()
        if browser:
            # Rendering rule lives with the chip itself (TopBarMixin).
            self._set_zoom_label(round(browser.zoomFactor() * 100))

    def zoom_in(self):
        browser = self.current_browser()
        if browser:
            factor = round(min(browser.zoomFactor() + 0.1, 3.0), 2)
            browser.setZoomFactor(factor)
            self._remember_current_zoom(factor)
            self.update_zoom_label()

    def zoom_out(self):
        browser = self.current_browser()
        if browser:
            factor = round(max(browser.zoomFactor() - 0.1, 0.3), 2)
            browser.setZoomFactor(factor)
            self._remember_current_zoom(factor)
            self.update_zoom_label()

    def zoom_reset(self):
        browser = self.current_browser()
        if browser:
            host = (browser.url().host() or "").lower()
            browser.setZoomFactor(1.0)
            prefs.set_site_zoom(self.base_dir, host, None)
            self.update_zoom_label()

    def _remember_current_zoom(self, factor):
        browser = self.current_browser()
        if browser:
            host = (browser.url().host() or "").lower()
            if host:
                prefs.set_site_zoom(self.base_dir, host, factor)

    def _translate_page(self, service="google"):
        browser = self.current_browser()
        if not browser:
            return
        url = browser.url().toString()
        if not url or not url.startswith("http"):
            QMessageBox.information(self, "Translate", "Could not translate this page.")
            return
        if service == "google":
            self.tab_manager.add_tab(QUrl(f"https://translate.google.com/translate?sl=auto&tl=en&u={quote_plus(url)}"), "Google Translate", is_active=True)
        elif service == "bing":
            self.tab_manager.add_tab(QUrl(f"https://www.bing.com/translator?ref=This&text=&from=auto&to=en&url={quote_plus(url)}"), "Bing Translate", is_active=True)

    def _ensure_inline_translate_consent(self, browser):
        """Inline translation sends visible text to Google; ask once per profile."""
        try:
            if prefs.get_inline_translate_ack(self.base_dir):
                return True
        except Exception:
            pass
        answer = QMessageBox.question(
            self,
            "Translate text online",
            "Inline translation sends the selected page text or selection to "
            "Google Translate (translate.googleapis.com) over HTTPS.\n\n"
            "Mei keeps the original text so you can restore it. Continue?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return False
        try:
            if not self._browser_is_private(browser):
                prefs.set_inline_translate_ack(self.base_dir, True)
        except Exception as exc:
            _log.debug("could not persist inline-translate consent: %s", exc)
        return True

    def _run_translate_job(self, work, on_ok):
        """Run a translation call off the GUI thread and deliver its result."""
        def _finish(future):
            try:
                result = future.result()
            except Exception as exc:  # noqa: BLE001  network/parse errors are shown to the user
                _log.warning("inline translation failed: %s", exc)
                try:
                    self._flash_status(f"Translation failed: {str(exc)[:120]}")
                except Exception:
                    pass
                return
            try:
                on_ok(result)
            except Exception as exc:  # noqa: BLE001  DOM/script errors stay in the UI
                _log.warning("could not apply translation result: %s", exc)

        executor = getattr(self, "_executor", None)
        relay = getattr(self, "_worker_relay", None)
        if executor is None:
            class _Immediate:
                def __init__(self, value=None, error=None):
                    self._value = value
                    self._error = error
                def result(self):
                    if self._error is not None:
                        raise self._error
                    return self._value
                def add_done_callback(self, callback):
                    try:
                        callback(self)
                    except Exception as exc:  # noqa: BLE001  isolated fallback path
                        _log.debug("translation fallback callback failed: %s", exc)
            try:
                _finish(_Immediate(value=work()))
            except Exception as exc:  # noqa: BLE001  handled by _finish when wrapped
                _finish(_Immediate(error=exc))
            return
        future = executor.submit(work)
        if relay is not None:
            future.add_done_callback(lambda done: relay.post(lambda: _finish(done)))
        else:
            future.add_done_callback(_finish)

    def _apply_inline_translation(self, browser, items, cores, translations):
        """Apply ``lookup[core]`` translations to tagged DOM text nodes."""
        from litebrowser.browser.browser_page import build_inline_translate_apply_js

        lookup = dict(zip(cores, translations))
        mapping = {}
        pairs = []
        seen_pairs = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            node_id = str(item.get("id") or "")
            if not node_id:
                continue
            lead, core, trail = _split_edge_whitespace(item.get("text") or "")
            if not core or core not in lookup:
                continue
            mapping[node_id] = lead + str(lookup[core]) + trail
            if core not in seen_pairs:
                seen_pairs.add(core)
                pairs.append([core, str(lookup[core])])
        try:
            browser.setProperty("translate_pairs", json.dumps(pairs, ensure_ascii=False))
        except Exception:
            pass
        if not mapping:
            try:
                self._flash_status("Nothing to translate on this page")
            except Exception:
                pass
            return mapping

        def _done(changed):
            try:
                browser.setProperty("translate_active", bool(changed))
            except Exception:
                pass
            try:
                if changed:
                    self._flash_status(f"Translated {int(changed)} text blocks — Page menu › Translate to restore")
                else:
                    self._flash_status("Page text changed before translation could be applied")
            except Exception:
                pass

        browser.page().runJavaScript(build_inline_translate_apply_js(mapping), _done)
        return mapping

    def toggle_inline_translate(self, target=None):
        """Translate the current page's visible text nodes in place (opt-in)."""
        browser = self.current_browser()
        if not browser:
            return
        if bool(browser.property("translate_active")):
            self.restore_inline_translate()
            return
        target = str(target or prefs.get_translate_target_language(self.base_dir) or "en")
        if not self._ensure_inline_translate_consent(browser):
            return
        try:
            url = browser.url().toString()
        except Exception:
            url = ""
        if not url.startswith(("http://", "https://", "file://")):
            self._flash_status("Inline translation works on web pages")
            return
        from litebrowser.browser.browser_page import build_inline_translate_collect_js

        def _on_items(raw):
            try:
                items = json.loads(raw) if isinstance(raw, str) else (raw or [])
            except Exception:
                items = []
            items = [
                item for item in items
                if isinstance(item, dict) and str(item.get("text") or "").strip()
            ]
            if not items:
                self._flash_status("No visible page text to translate")
                return
            cores = []
            seen = set()
            for item in items:
                _lead, core, _trail = _split_edge_whitespace(item.get("text") or "")
                if core and core not in seen:
                    seen.add(core)
                    cores.append(core)
            if not cores:
                self._flash_status("No visible page text to translate")
                return
            self._flash_status("Translating page text…")
            self._run_translate_job(
                lambda: translation_service.translate_batch(cores, target, "auto"),
                lambda translations: self._apply_inline_translation(
                    browser, items, cores, translations
                ),
            )

        browser.page().runJavaScript(build_inline_translate_collect_js(), _on_items)

    def restore_inline_translate(self):
        browser = self.current_browser()
        if not browser:
            return
        from litebrowser.browser.browser_page import build_inline_translate_restore_js

        def _done(changed):
            try:
                browser.setProperty("translate_active", False)
                browser.setProperty("translate_pairs", "")
            except Exception:
                pass
            self._flash_status(
                "Original page text restored" if changed else "No translated page text to restore"
            )

        browser.page().runJavaScript(build_inline_translate_restore_js(), _done)

    def _save_translation_note(self, title: str, url: str, original: str, translated: str, body_html: str = "") -> bool:
        """Create one provenance-bearing note from a translation result."""
        from litebrowser.core.page_url import page_url_key
        from litebrowser.services import life_service, personal_service, tab_sets

        clean_title = (title or "Page").strip()[:160]
        url = str(url or "").strip()
        if not translated.strip():
            return False
        note_title = f"Translation — {clean_title}"[:200]
        lines = ["# " + clean_title, ""]
        if original.strip():
            lines += ["> " + original.strip().replace("\n", "\n> "), ""]
        lines += ["## Translated", "", translated.strip(), ""]
        if url:
            lines += [f"Source: {clean_title}  ", url, ""]
        if body_html:
            lines += [body_html, ""]
        try:
            note = personal_service.create_note(
                self.base_dir, note_title, "\n".join(lines).rstrip() + "\n", category="Translations"
            )
        except (OSError, ValueError, RuntimeError) as exc:
            self._flash_status(f"Could not save translation note: {exc}")
            return False
        if url:
            try:
                for page in life_service.load_saved_pages(self.base_dir):
                    if page_url_key(page.get("url", "")) == page_url_key(url):
                        link_service.add_link(
                            self.base_dir, "note", str(note.get("id") or ""),
                            "saved_page", str(page.get("id") or ""), label="translated_from",
                        )
                        break
            except Exception as exc:  # noqa: BLE001 - link is best-effort provenance
                _log.debug("could not link translation note to saved page: %s", exc)
        try:
            research = tab_sets.get_active_research_workspace(self.base_dir) or {}
            if research.get("id"):
                tab_sets.add_research_reference(self.base_dir, str(research["id"]), "note", str(note.get("id") or ""))
        except Exception:
            pass
        shell = self._host_shell()
        if shell is not None:
            page = getattr(shell, "personal_page", None)
            if page is not None and hasattr(page, "refresh_all"):
                try:
                    page.refresh_all()
                except Exception:
                    pass
            if hasattr(shell, "refresh_shell"):
                try:
                    shell.refresh_shell()
                except Exception:
                    pass
        self._flash_status("Translation saved to Notes")
        return True

    def save_page_translation_to_note(self):
        """Save the active inline page translation as a linked note."""
        browser = self.current_browser()
        if browser is None:
            self._flash_status("No page to save")
            return
        if self._browser_is_private(browser):
            self._flash_status("Private tab — translations are not saved")
            return
        raw = ""
        try:
            raw = str(browser.property("translate_pairs") or "")
        except Exception:
            raw = ""
        try:
            pairs = json.loads(raw) if raw else []
        except Exception:
            pairs = []
        if not isinstance(pairs, list) or not pairs:
            self._flash_status("Translate the page first, then save it to a note")
            return
        try:
            url = browser.url().toString()
            title = browser.title() or url
        except Exception:
            url, title = "", ""
        original_lines = []
        translated_lines = []
        for pair in pairs[:200]:
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                original_lines.append(str(pair[0]))
                translated_lines.append(str(pair[1]))
        self._save_translation_note(
            title, url,
            " ".join(original_lines)[:4000],
            "\n\n".join(translated_lines)[:20000],
        )

    def translate_selection_inline(self, target=None):
        """Translate the current selection and show a dismissible bubble."""
        browser = self.current_browser()
        if not browser:
            return
        target = str(target or prefs.get_translate_target_language(self.base_dir) or "en")
        if not self._ensure_inline_translate_consent(browser):
            return
        try:
            url = browser.url().toString()
        except Exception:
            url = ""
        if not url.startswith(("http://", "https://", "file://")):
            self._flash_status("Select text on a web page to translate it")
            return
        from litebrowser.browser.browser_page import (
            build_selection_translate_bubble_js,
            build_selection_translate_collect_js,
        )

        def _on_selection(raw):
            try:
                data = json.loads(raw) if isinstance(raw, str) else (raw or {})
            except Exception:
                data = {}
            text = str(data.get("text") or "").strip()
            if not text:
                self._flash_status("Select some text first")
                return
            self._flash_status("Translating selection…")

            def _apply(translated):
                js = build_selection_translate_bubble_js(text, translated)
                browser.page().runJavaScript(js, lambda _result: self._flash_status("Selection translated"))
                try:
                    self._flash_status("Selection translated")
                except Exception:
                    pass

            self._run_translate_job(
                lambda: translation_service.translate_text(text, target, "auto"),
                _apply,
            )

        browser.page().runJavaScript(build_selection_translate_collect_js(), _on_selection)

    def set_html_fullscreen(self, entering):
        """Mirror an in-page fullscreen request on the native window."""
        entering = bool(entering)
        if entering:
            if not hasattr(self, "_pre_html_fullscreen_state"):
                self._pre_html_fullscreen_state = (self.isFullScreen(), self.isMaximized())
            self.showFullScreen()
            return
        previous = getattr(self, "_pre_html_fullscreen_state", None)
        try:
            del self._pre_html_fullscreen_state
        except Exception:
            pass
        if previous is None:
            return
        was_fullscreen, was_maximized = previous
        if was_fullscreen:
            self.showFullScreen()
        elif was_maximized:
            self.showMaximized()
        else:
            self.showNormal()

    def open_current_pdf_external(self):
        """Open a PDF page/local file in the system PDF viewer."""
        browser = self.current_browser()
        if not browser:
            return
        url = browser.url()
        try:
            path = url.toLocalFile()
        except Exception:
            path = ""
        is_pdf = False
        lower_url = (url.toString() or "").lower().split("?", 1)[0].split("#", 1)[0]
        if path:
            is_pdf = path.lower().endswith(".pdf")
        else:
            is_pdf = lower_url.endswith(".pdf")
        if not is_pdf:
            self._flash_status("Current page is not a PDF")
            return
        from litebrowser.qt import QtGui

        desktop = QtGui.QDesktopServices
        if path:
            desktop.openUrl(QUrl.fromLocalFile(path))
        else:
            desktop.openUrl(url)

    def toggle_reader_mode(self):
        browser = self.current_browser()
        if not browser:
            return
        # Reader palette follows the shell theme (v6.4 forced a dark scheme
        # even in light themes, then dark-forced sites double-inverted).
        p = theme.palette()
        bg, fg = p["MAIN_BG"], p["TEXT"]
        active = not bool(browser.property("reader_active"))
        try:
            from litebrowser.browser.browser_page import build_reader_mode_js

            browser.page().runJavaScript(build_reader_mode_js(active, bg, fg))
            browser.setProperty("reader_active", active)
        except Exception as exc:  # noqa: BLE001  reader mode is advisory
            _log.debug("could not toggle reader mode: %s", exc)
            return
        self._flash_status(
            "Reader mode on — press the shortcut again to restore the page"
            if active
            else "Reader mode off"
        )

    def toggle_text_highlight(self, checked=None):
        """Enable/disable the highlight-text-to-copy helper on every open page.

        The profile-level script covers all future loads (tabs + embedded
        previews); the per-page JS pass updates pages that are already open.
        """
        if checked is None:
            checked = bool(self.act_text_highlight.isChecked())
        checked = bool(checked)
        prefs.set_text_highlight_enabled(self.base_dir, checked)
        try:
            ensure_text_highlight_script(self.profile, checked, self.base_dir)
        except Exception as exc:
            _log.warning("could not toggle the text-highlight script: %s", exc)
        js = build_text_highlight_js(checked)
        for browser in self.browsers:
            if browser is not None and browser.page():
                try:
                    browser.page().runJavaScript(js)
                except Exception as exc:
                    _log.debug("could not run the text-highlight update script on the page: %s", exc)

    def show_dev_tools(self):
        if not self.current_browser():
            return
        # Reuse the existing devtools window: v6.4 stacked a fresh orphan
        # window (holding a whole renderer view) on every F12 press.
        existing = getattr(self, "_dev_windows", None)
        if existing:
            dev_window = existing[-1]
            if dev_window.isVisible():
                dev_window.raise_()
                dev_window.activateWindow()
                return
            dev_window.close()
            self._dev_windows.remove(dev_window)
        dev_view = QWebEngineView()
        self.current_browser().page().setDevToolsPage(dev_view.page())
        dev_window = QMainWindow(self)
        dev_window.setWindowTitle("Developer Tools - F12")
        dev_window.resize(800, 600)
        dev_window.setCentralWidget(dev_view)
        if not hasattr(self, "_dev_windows"):
            self._dev_windows = []
        self._dev_windows.append(dev_window)
        dev_window.destroyed.connect(lambda *_: self._dev_windows.remove(dev_window) if dev_window in self._dev_windows else None)
        dev_window.show()

    def toggle_dark_web(self):
        """User flipped "Force Dark Mode on Web": store the explicit choice."""
        self._apply_dark_web(self.act_dark_mode.isChecked(), persist=True)

    def _apply_dark_web(self, enabled: bool, persist: bool = True):
        """Install/remove the forced-dark script and apply it to the open tabs.

        ``persist=False`` is the automatic path (the theme flipped): it must not
        write the pref, or the very first day/night flip would freeze the
        follow-the-theme behaviour into an explicit value.
        """
        if persist:
            prefs.set_force_dark_web(self.base_dir, enabled)
        if hasattr(self, "act_dark_mode") and self.act_dark_mode.isChecked() != bool(enabled):
            self.act_dark_mode.setChecked(bool(enabled))
        try:
            from litebrowser.browser.browser_page import ensure_forced_dark_script
            ensure_forced_dark_script(self.profile, enabled, self.base_dir)
        except Exception as exc:
            _log.warning("could not apply the forced-dark script: %s", exc)
        js = self._dark_mode_js(enabled)
        for browser in self.browsers:
            if browser is not None and browser.page():
                browser.page().runJavaScript(js)

    def _sync_dark_web_with_theme(self):
        """Keep web pages in step with the shell's light/dark mode.

        Only acts while the user has not made an explicit choice, and never
        persists — see _apply_dark_web. When forced-dark is active it also
        re-applies after a palette change so open tabs pick up the new
        night-colour tokens (the checked state alone does not change).
        """
        act = getattr(self, "act_dark_mode", None)
        if act is None:
            return
        enabled = prefs.effective_force_dark_web(self.base_dir)
        if act.isChecked() == enabled and not enabled:
            return
        self._apply_dark_web(enabled, persist=False)

    def show_history_dialog(self):
        dialogs.show_history_dialog(self)

    def switch_to_browser_panel(self):
        try:
            self._switch_sidebar_panel(0)
            self._apply_workspace_filter()
        except Exception as exc:
            _log.debug("could not switch to the browser panel: %s", exc)

    def _cycle_tab_next(self):
        self._cycle_tab(1)

    def _cycle_tab_prev(self):
        self._cycle_tab(-1)

    def _cycle_tab(self, direction):
        """Move keyboard focus to the next/previous visible tab in this workspace."""
        count = self.tab_list.count()
        if count == 0:
            return
        rows = [i for i in range(count) if not self.tab_list.item(i).isHidden()]
        if not rows:
            return
        current = self.tab_list.currentRow()
        try:
            position = rows.index(current)
        except ValueError:
            position = -1 if direction > 0 else 0
        target = rows[(position + direction) % len(rows)]
        self.tab_list.setCurrentRow(target)

    def refresh_insight_summary(self):
        host = self._host_shell()
        if host is None or not hasattr(host, "set_sleeping_tabs"):
            return
        sleeping = []
        for i, browser in enumerate(self.browsers):
            item = self.tab_list.item(i)
            meta = dict(item.data(TAB_META_ROLE) or {}) if item else {}
            hibernated = bool(meta.get("hibernated"))
            if browser is not None:
                try:
                    hibernated = bool(browser.property("hibernated"))
                except Exception as exc:
                    _log.debug("tab state unreadable for the insight summary: %s", exc)
            if hibernated:
                sleeping.append(meta.get("title") or meta.get("url") or f"Tab {i+1}")
        host.set_sleeping_tabs(sleeping)

    def show_bookmarks_dialog(self):
        dialogs.show_bookmarks_dialog(self)

    def show_extensions_dialog(self):
        dialogs.show_extensions_dialog(self)

    def show_vault(self):
        vault_ui.show_vault_dialog(self, prefs.vault_path(self.base_dir), self._dialog_stylesheet)

    def show_downloads_dialog(self):
        dialogs.show_downloads_dialog(self)

    def print_page(self):
        browser = self.current_browser()
        if not browser:
            return
        printer = QPrinter(QPrinter.HighResolution)
        dlg = QPrintDialog(printer, self)
        if dlg.exec_() == QDialog.Accepted:
            def on_print_finished(ok):
                # Qt5's QWebEnginePage.printFinished(bool) — the old handler
                # declared (path, ok) and would TypeError if it ever fired.
                self._flash_status("Sent to the printer" if ok else "Print failed")

            page = browser.page()
            if hasattr(page, "print"):
                try:
                    page.print(printer, on_print_finished)
                    return
                except TypeError as exc:
                    _log.warning("could not start printing the page: %s", exc)
            # Qt 6.8+ removed QWebEnginePage.print(): fall back to PDF-then-print
            # so the feature never breaks under the PyQt6 shim.
            if hasattr(page, "printToPdf"):
                tmp_path = os.path.join(prefs.favicon_cache_dir(self.base_dir), "_print_preview.pdf")
                page.pdfPrintingFinished.connect(lambda _path, ok: self._flash_status("PDF saved — open it to print") if ok else None)
                page.printToPdf(tmp_path)
                self._flash_status("Printing to PDF fallback...")
                return
            self._flash_status("Printing is not available for this page")

    def save_page_pdf(self):
        browser = self.current_browser()
        if not browser:
            return
        file_path, _ = QFileDialog.getSaveFileName(self, "Save PDF", "", "PDF Files (*.pdf)")
        if not file_path:
            return
        if not file_path.endswith(".pdf"):
            file_path += ".pdf"
        page = browser.page()
        page.pdfPrintingFinished.connect(
            lambda path, ok: self._flash_status("PDF saved: " + os.path.basename(path or file_path)) if ok else self._flash_status("PDF export failed")
        )
        page.printToPdf(file_path)
        self._flash_status("Generating PDF...")

    def save_page_mhtml(self):
        """Save the active page as a single-file MHTML archive (Qt 6.8+ API)."""
        browser = self.current_browser()
        if not browser:
            return
        page = browser.page()
        if page is None or not hasattr(page, "save"):
            self._flash_status("Saving as MHTML is not available in this engine build")
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Save Page as MHTML", "", "MHTML Archive (*.mhtml *.mht)"
        )
        if not file_path:
            return
        if not file_path.lower().endswith((".mhtml", ".mht")):
            file_path += ".mhtml"
        save_format = None
        try:
            request_cls = getattr(QtWebEngineCore, "QWebEngineDownloadRequest", None)
            save_format = getattr(request_cls, "MimeHtmlSaveFormat", None)
        except Exception:
            save_format = None
        try:
            if save_format is not None:
                page.save(file_path, save_format)
            else:
                page.save(file_path)
            self._flash_status("Saved MHTML: " + os.path.basename(file_path))
        except Exception as exc:  # noqa: BLE001  surface engine save errors instead of crashing
            _log.warning("MHTML save failed: %s", exc)
            self._flash_status("Could not save the page as MHTML")

    def save_current_page_to_library(self):
        browser = self.current_browser()
        if not browser:
            return
        url = browser.url().toString()
        if not url or url in ("about:blank", "about:newtab"):
            return
        title = browser.title() or url
        life_service.add_saved_page(self.base_dir, title, url)
        shell = self._host_shell()
        if shell and hasattr(shell, "refresh_shell"):
            shell.refresh_shell()
        QMessageBox.information(self, "Library", "Current page saved to Library.")

    # -- persistent highlights, selection bubble, offline snapshots, reading --
    def _browser_is_private(self, browser=None):
        target = browser or self.current_browser()
        if target is None:
            return False
        try:
            profile = target.page().profile()
            return bool(profile is not None and profile.isOffTheRecord())
        except Exception:
            return False

    def _apply_page_highlights(self, browser=None):
        from litebrowser.services import highlight_service

        target = browser or self.current_browser()
        if target is None or self._browser_is_private(target):
            return
        try:
            url = target.url().toString()
        except Exception:
            return
        if not url.startswith(("http://", "https://", "file://")):
            return
        try:
            items = highlight_service.highlights_for_url(self.base_dir, url)
        except Exception as exc:
            _log.debug("could not read saved highlights: %s", exc)
            items = []
        try:
            target.page().runJavaScript(highlight_service.build_page_highlights_js(items))
        except Exception as exc:
            _log.debug("could not paint saved highlights: %s", exc)

    def _offer_drm_handoff(self, url="", title="", reason=""):
        """Tell the reader DRM/codec media cannot play here and offer Chrome/Edge."""
        browser = None
        try:
            browser = self.current_browser()
        except Exception:
            browser = None
        if not url and browser is not None:
            try:
                url = browser.url().toString()
            except Exception:
                url = ""
        if not url:
            try:
                url = str(getattr(self, "last_url", "") or "")
            except Exception:
                url = ""
        url = str(url or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            return
        notified = getattr(self, "_drm_notified_urls", None)
        if notified is None:
            notified = set()
            self._drm_notified_urls = notified
        if url in notified:
            return
        notified.add(url)
        codec_only = str(reason or "").lower() == "codec-media-error"
        try:
            self._flash_status(
                "DRM/codec media can't play in Mei — Page menu › Open externally"
            )
        except Exception:
            pass
        if codec_only:
            detail = (
                "This page's video/audio failed with a codec or media-source error "
                "(for example H.264/AAC, which this engine build lacks).\n\n"
                "Mei cannot bundle Widevine or proprietary codecs. Open this page in "
                "Chrome or Edge?"
            )
        else:
            detail = (
                "This page uses DRM-protected media (Widevine/EME) or a codec Mei's "
                "engine cannot play.\n\n"
                "Mei cannot bundle Widevine. Open this page in Chrome or Edge?"
            )
        answer = QMessageBox.question(
            self,
            "Protected media",
            detail,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if answer == QMessageBox.Yes:
            try:
                self.open_url_in_external_browser(url)
            except Exception as exc:
                _log.debug("could not open the DRM page externally: %s", exc)

    def _handle_extension_storage_message(self, target):
        """Persist one bounded chrome.storage.local write from a page.

        The page token is attached to the BrowserPage object and only exists
        in the isolated world; a forged URL from page script fails the check.
        Private tabs never write extension storage.
        """
        from litebrowser.services import extension_runtime

        sender = None
        try:
            sender = self.sender() if callable(getattr(self, "sender", None)) else None
        except Exception:
            sender = None
        if sender is None:
            return False
        try:
            profile = sender.profile() if hasattr(sender, "profile") else None
            if profile is not None and profile.isOffTheRecord():
                return False
        except Exception:
            pass
        token = str(getattr(sender, "_mei_ext_token", "") or "")
        ext_path = getattr(self, "ext_path", "")
        if not token or not ext_path:
            return False
        try:
            ok = extension_runtime.handle_storage_message(ext_path, target, token)
        except Exception as exc:  # noqa: BLE001  storage errors stay local to the page
            _log.debug("extension storage message failed: %s", exc)
            return False
        if ok:
            try:
                from urllib.parse import parse_qs, urlparse

                request_op = (parse_qs(urlparse(str(target)).query).get("op") or [""])[0]
                if request_op in ("dnr", "rulesets"):
                    invalidate = getattr(self, "invalidate_extension_cache", None)
                    if callable(invalidate):
                        invalidate()
            except Exception as exc:  # noqa: BLE001  refresh failure must not undo the write
                _log.debug("extension DNR cache refresh failed: %s", exc)
        return ok

    def _on_page_capture_action(self, target):
        """Handle Copy/Highlight/Note/Card/Task from the in-page selection bubble."""
        from litebrowser.services import highlight_service, tab_sets

        if str(target or "").startswith("mei-capture://ext-storage"):
            self._handle_extension_storage_message(target)
            return

        parsed = highlight_service.parse_capture_action(target)
        if not parsed or not parsed.get("text"):
            return
        if parsed.get("action") == "drm":
            self._offer_drm_handoff(
                parsed.get("url", ""), parsed.get("title", ""), parsed.get("reason", "")
            )
            return
        sender = None
        sender_getter = getattr(self, "sender", None)
        if callable(sender_getter):
            try:
                sender = sender_getter()
            except Exception:
                sender = None
        private = False
        try:
            if sender is not None and hasattr(sender, "profile"):
                profile = sender.profile()
                private = bool(profile is not None and profile.isOffTheRecord())
        except Exception:
            private = False
        browser = self.current_browser()
        if not private:
            private = self._browser_is_private(browser)
        if private:
            self._flash_status("Private tab — highlights and captures are not saved")
            return
        url = parsed.get("url") or ""
        title = parsed.get("title") or ""
        if browser is not None:
            try:
                if not url:
                    url = browser.url().toString()
                if not title:
                    title = browser.title() or url
            except Exception:
                pass
        action = parsed.get("action", "")
        text = parsed.get("text", "")
        if action == "translate":
            translated = parsed.get("translated", "")
            if not translated:
                self._flash_status("Nothing to save from this translation")
                return
            self._save_translation_note(title, url, text, translated)
            return
        if action in ("highlight", "desk"):
            research = tab_sets.get_active_research_workspace(self.base_dir) or {}
            active_desk = str(research.get("title") or "").strip()
            desk_name = active_desk or ("Desk" if action == "desk" else "")
            try:
                saved_highlight = highlight_service.add_highlight(
                    self.base_dir,
                    url,
                    title or url or "Highlight",
                    text,
                    desk=desk_name,
                    desk_id=str(research.get("id") or ""),
                    tags=["desk"] if action == "desk" else None,
                )
                if research.get("id") and saved_highlight.get("id"):
                    tab_sets.add_research_reference(
                        self.base_dir, str(research["id"]), "highlight", str(saved_highlight["id"])
                    )
            except (OSError, ValueError, RuntimeError) as exc:
                self._flash_status(f"Could not save highlight: {exc}")
                return
            self._flash_status(f"Saved to {desk_name}" if action == "desk" else "Highlight saved")
            self._apply_page_highlights(browser)
            shell = self._host_shell()
            if shell is not None and hasattr(shell, "refresh_shell"):
                try:
                    shell.refresh_shell()
                except Exception:
                    pass
            return
        kind = {"note": "note", "card": "flashcard", "task": "task"}.get(action)
        if not kind:
            return
        research = tab_sets.get_active_research_workspace(self.base_dir) or {}
        context = {
            "title": title,
            "url": url,
            "selected_text": text,
            "initial_kind": kind,
            "research_workspace_title": str(research.get("title") or ""),
        }
        shell = self._host_shell()
        if shell is not None and hasattr(shell, "_open_quick_capture_context"):
            shell._open_quick_capture_context(context)
            return
        # Standalone window without a shell: still keep the capture useful.
        try:
            if kind == "note":
                from litebrowser.services import personal_service

                personal_service.create_note(
                    self.base_dir,
                    (title or "Highlight")[:80],
                    f"> {text}\n\nSource: {title or url}\n{url}".strip(),
                    category="Highlights",
                )
                self._flash_status("Highlight saved as a note")
            elif kind == "task":
                life_service.add_task(self.base_dir, text[:120], notes=(title or url))
                self._flash_status("Task created")
            else:
                from litebrowser.services import flashcard_service

                card = flashcard_service.new_card(text[:500], f"Recalled from: {title or url}")
                card["source_url"] = url
                card["source_title"] = title
                flashcard_service.add_cards(self.base_dir, [card])
                self._flash_status("Flashcard created")
        except (OSError, ValueError, RuntimeError) as exc:
            self._flash_status(f"Could not save capture: {exc}")

    def save_current_page_offline(self):
        """Save a self-contained HTML snapshot of the active page to the profile."""
        from litebrowser.services import offline_snapshot_service

        browser = self.current_browser()
        if browser is None:
            self._flash_status("No page to save offline")
            return False
        if self._browser_is_private(browser):
            self._flash_status("Private tab — offline snapshots are not saved")
            return False
        try:
            url = browser.url().toString()
            title = browser.title() or url
        except Exception:
            self._flash_status("No page to save offline")
            return False
        if not url.startswith(("http://", "https://")):
            self._flash_status("Only web pages can be saved offline")
            return False
        self._flash_status("Saving offline snapshot...")
        script = (
            "(function(){try{return JSON.stringify({html:document.documentElement.outerHTML,"
            "text:((document.body&&document.body.innerText)||'').slice(0,500000)});}"
            "catch(e){return JSON.stringify({});}})()"
        )

        def done(raw):
            try:
                if isinstance(raw, dict):
                    data = raw
                elif isinstance(raw, str):
                    data = json.loads(raw)
                else:
                    data = {}
                html = str(data.get("html") or "")
                if not html.strip():
                    raise ValueError("The page returned no HTML")
                record = offline_snapshot_service.attach_snapshot(
                    self.base_dir, url, title, html, str(data.get("text") or "")
                )
                self._flash_status("Offline snapshot saved")
                shell = self._host_shell()
                if shell is not None and hasattr(shell, "refresh_shell"):
                    try:
                        shell.refresh_shell()
                    except Exception:
                        pass
                return record
            except Exception as exc:  # noqa: BLE001 - report through the toast
                _log.warning("offline snapshot failed: %s", exc)
                self._flash_status(f"Offline snapshot failed: {exc}")
                return None

        try:
            browser.page().runJavaScript(script, done)
        except Exception as exc:
            self._flash_status(f"Offline snapshot failed: {exc}")
            return False
        return True

    def open_offline_snapshot(self, snapshot_id):
        """Open a saved offline snapshot in a new browser tab."""
        from litebrowser.services import offline_snapshot_service

        record = offline_snapshot_service.get_snapshot(self.base_dir, snapshot_id)
        html = offline_snapshot_service.read_snapshot_html(self.base_dir, snapshot_id)
        if not record or not html:
            self._flash_status("Offline snapshot is missing")
            return False
        self.add_new_tab(qurl="about:blank", label=record.get("title") or "Offline snapshot", is_active=True)
        browser = self.current_browser()
        if browser is None:
            return False
        browser.setHtml(html, QUrl(record.get("url") or ""))
        self._flash_status("Opened offline snapshot")
        return True

    def _ensure_reading_progress_timer(self):
        timer = getattr(self, "_reading_progress_timer", None)
        if timer is None:
            timer = QtCore.QTimer(self if isinstance(self, QtCore.QObject) else None)
            timer.setInterval(4000)
            timer.timeout.connect(self._track_reading_progress)
            self._reading_progress_timer = timer
            timer.start()
        elif not timer.isActive():
            timer.start()

    def _track_reading_progress(self, browser=None):
        if getattr(self, "_closing", False):
            return
        browser = browser if browser is not None else self.current_browser()
        if browser is None or self._browser_is_private(browser):
            return
        try:
            url = browser.url().toString()
        except Exception:
            return
        if not url.startswith(("http://", "https://")):
            return
        try:
            pages = life_service.load_saved_pages(self.base_dir)
        except Exception:
            return
        saved = next((page for page in pages if page.get("url") == url), None)
        if saved is None:
            return
        try:
            old = int(saved.get("read_percent", 0) or 0)
        except (TypeError, ValueError, OverflowError):
            old = 0
        script = (
            "(function(){try{var d=document.documentElement;"
            "var h=Math.max(document.body?document.body.scrollHeight:0,d.scrollHeight||0,1);"
            "var top=window.scrollY||d.scrollTop||0;var view=window.innerHeight||d.clientHeight||1;"
            "return Math.max(0,Math.min(100,Math.round(((top+view)*100)/h)));}catch(e){return null;}})()"
        )

        def done(value):
            try:
                percent = max(0, min(100, int(round(float(value)))))
            except (TypeError, ValueError, OverflowError):
                return
            if abs(percent - old) < 2 and not (percent >= 99 and old < 99):
                return
            try:
                life_service.set_reading_progress(self.base_dir, url, percent)
            except Exception as exc:
                _log.debug("could not store reading progress: %s", exc)

        try:
            browser.page().runJavaScript(script, done)
        except Exception as exc:
            _log.debug("could not read reading progress: %s", exc)
