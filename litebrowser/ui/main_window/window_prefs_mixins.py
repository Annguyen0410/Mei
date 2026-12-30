"""Preference toggles, performance tools, and theming mixins (R4 extraction).

Moved verbatim; ``SearchWindow`` mixes these in, so the public API is unchanged.
"""
from litebrowser.browser import adblock
from litebrowser.browser.browser_page import ensure_webgl_disable_script
from litebrowser.qt import QtCore, QtGui, QtWidgets, QtWebEngineCore, QtWebEngineWidgets

Qt = QtCore.Qt
QTimer = QtCore.QTimer
QUrl = QtCore.QUrl
Qt = QtCore.Qt
QColor = QtGui.QColor
QDesktopServices = QtGui.QDesktopServices
QPainter = QtGui.QPainter
QPen = QtGui.QPen
QApplication = QtWidgets.QApplication
QComboBox = QtWidgets.QComboBox
QDialog = QtWidgets.QDialog
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QListWidget = QtWidgets.QListWidget
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QSpinBox = QtWidgets.QSpinBox
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.core import app_paths, prefs
from litebrowser.ui import theme
from litebrowser.ui.personal_support import (_log)


MEMORY_SAVER_RSS_THRESHOLD_MB = 800
_RSS_DLL_CACHE = None


def _process_rss_mb():
    """Current process working-set size in MB (Windows), or None if unknown."""
    global _RSS_DLL_CACHE
    try:
        import ctypes
        from ctypes import wintypes

        if _RSS_DLL_CACHE is None:
            _RSS_DLL_CACHE = (ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi"))

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel32, psapi = _RSS_DLL_CACHE
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        handle = kernel32.GetCurrentProcess()
        ok = psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
        if ok:
            return int(counters.WorkingSetSize // (1024 * 1024))
    except Exception as exc:
        _log.debug("could not read process RSS via ctypes: %s", exc)
    return None

QWebEngineSettings = getattr(QtWebEngineWidgets, "QWebEngineSettings", None) or QtWebEngineCore.QWebEngineSettings


class PerfPrefsMixin:
    """Preference toggles, dynamic background, performance dashboard, clipboard."""

    def apply_styles(self):
        theme_name = prefs.resolved_auto_theme(self.base_dir)
        accent = prefs.get_accent(self.base_dir)
        qss = theme.main_qss(theme_name, accent)
        self.btn_collapse_sidebar.setStyleSheet(theme.collapse_btn_qss(theme_name, accent))
        self.setStyleSheet(qss)
        # Chrome that carries inline colours (tab rows, connection pill) does not
        # come back through the stylesheet above — re-resolve it explicitly.
        self.refresh_chrome_theme()
        self._apply_collapse_btn_state()
        # Override the app-wide 3px divider only for the sidebar splitter so
        # the collapse/expand rail has a handle that is easy to grab.
        try:
            self.main_splitter.setStyleSheet("QSplitter::handle { width: 8px; }")
        except Exception as exc:
            _log.debug("could not style the main splitter: %s", exc)
        self._apply_dynamic_background_overlay()

    def _load_ui_dynamic_background_pref(self):
        self.act_dynamic_bg.blockSignals(True)
        self.act_dynamic_bg.setChecked(prefs.get_ui_dynamic_background(self.base_dir))
        self.act_dynamic_bg.blockSignals(False)
        if self.act_dynamic_bg.isChecked() and not self._dynamic_bg_timer.isActive():
            self._dynamic_bg_timer.start(7200)

    def _load_data_saver_pref(self):
        if not hasattr(self, "act_data_saver"):
            return
        self.act_data_saver.blockSignals(True)
        self.act_data_saver.setChecked(prefs.get_browser_data_saver(self.base_dir))
        self.act_data_saver.blockSignals(False)

    def toggle_data_saver(self):
        enabled = bool(self.act_data_saver.isChecked())
        prefs.set_browser_data_saver(self.base_dir, enabled)
        profiles = [self.profile] + list(getattr(self, "_incognito_profiles", [])) + list(
            getattr(self, "_trusted_site_profiles", {}).values()
        )
        seen = set()
        for profile in profiles:
            if profile is None or id(profile) in seen:
                continue
            seen.add(id(profile))
            try:
                profile.settings().setAttribute(QWebEngineSettings.AutoLoadImages, not enabled)
            except Exception as exc:
                _log.warning("could not apply the data-saver image setting: %s", exc)

    def _load_disable_webgl_pref(self):
        value = prefs.get_disable_webgl(self.base_dir)
        for act in (getattr(self, "act_disable_webgl", None), getattr(self, "act_page_disable_webgl", None)):
            if act is None:
                continue
            act.blockSignals(True)
            act.setChecked(value)
            act.blockSignals(False)

    def toggle_disable_webgl(self, checked=None):
        # Qt passes the new checked state of the triggering action; fall back to
        # the sidebar action's state when invoked programmatically.
        if checked is None:
            checked = bool(getattr(self, "act_disable_webgl", None) and self.act_disable_webgl.isChecked())
        enabled = bool(checked)
        prefs.set_disable_webgl(self.base_dir, enabled)
        # Keep both menu actions in sync.
        for act in (getattr(self, "act_disable_webgl", None), getattr(self, "act_page_disable_webgl", None)):
            if act is None:
                continue
            act.blockSignals(True)
            act.setChecked(enabled)
            act.blockSignals(False)
        profiles = [self.profile] + list(getattr(self, "_incognito_profiles", [])) + list(
            getattr(self, "_trusted_site_profiles", {}).values()
        )
        seen = set()
        for profile in profiles:
            if profile is None or id(profile) in seen:
                continue
            seen.add(id(profile))
            try:
                profile.settings().setAttribute(QWebEngineSettings.WebGLEnabled, not enabled)
                # Runtime toggling also needs the page-level shim: WebGLEnabled is
                # only read at renderer creation, but this script kills the WebGL
                # entry points on every page and works immediately after reload.
                ensure_webgl_disable_script(profile, enabled)
            except Exception as exc:
                _log.warning("could not apply the WebGL-disable profile setting: %s", exc)
        # Apply to every open tab too (profile defaults don't affect live views),
        # then reload the current page so the change is visible right away.
        for browser in list(getattr(self, "browsers", []) or []):
            if browser is None:
                continue
            try:
                browser.settings().setAttribute(QWebEngineSettings.WebGLEnabled, not enabled)
            except Exception as exc:
                _log.warning("could not apply the WebGL-disable tab setting: %s", exc)
        current = self.current_browser()
        if current is not None:
            try:
                current.reload()
            except Exception as exc:
                _log.debug("could not reload the tab after the WebGL toggle: %s", exc)

    def _load_defer_background_pref(self):
        if not hasattr(self, "act_defer_background"):
            return
        self.act_defer_background.blockSignals(True)
        self.act_defer_background.setChecked(prefs.get_defer_background_tabs(self.base_dir))
        self.act_defer_background.blockSignals(False)

    def toggle_defer_background(self):
        enabled = bool(self.act_defer_background.isChecked())
        prefs.set_defer_background_tabs(self.base_dir, enabled)
        # Existing open tabs are unaffected; the setting governs tabs opened from
        # now on. Freeze the current background tabs immediately if turned on so
        # the choice has an instant effect.
        if enabled:
            self.tab_manager.optimize_memory(notify=False)

    def _refresh_adblock_subscriptions_async(self):
        if not prefs.get_adblock_subscriptions(self.base_dir):
            return

        def _run():
            try:
                adblock.fetch_and_update_subscriptions(self.base_dir)
                return True
            except Exception:
                return False

        def _done(future):
            try:
                if future.result() and getattr(self, "interceptor", None) is not None:
                    self.interceptor.reload_filter_file()
            except Exception as exc:
                _log.debug("filter subscription reload callback failed: %s", exc)

        future = self._executor.submit(_run)
        future.add_done_callback(lambda f: self._worker_relay.post(lambda: _done(f)))

    def _refresh_adblock_now(self):
        def _run():
            try:
                adblock.fetch_and_update_subscriptions(self.base_dir)
                return True
            except Exception:
                return False

        def _done(future):
            try:
                ok = bool(future.result())
            except Exception:
                ok = False
            if getattr(self, "interceptor", None) is not None:
                self.interceptor.reload_filter_file()
            QMessageBox.information(
                self,
                "Adblock",
                "Ad-blocking filters updated." if ok else "No filter subscriptions, or the update failed.",
            )

        future = self._executor.submit(_run)
        future.add_done_callback(lambda f: self._worker_relay.post(lambda: _done(f)))

    def _auto_memory_saver_tick(self):
        """Chrome-style memory saver: freeze background tabs when RAM runs hot."""
        rss = _process_rss_mb()
        if rss is None or rss < MEMORY_SAVER_RSS_THRESHOLD_MB:
            return
        self.tab_manager.optimize_memory(notify=False)

    def _drain_open_requests(self):
        """Open URLs requested by the Android bridge and refresh after ingests."""
        try:
            from litebrowser.services import bridge_events, open_request

            requests = open_request.drain_open_requests(self.base_dir)
            events = bridge_events.drain_events(self.base_dir)
        except Exception:
            return
        for req in requests:
            url = str(req.get("url") or "").strip()
            if not url.startswith(("http://", "https://", "file://")):
                continue
            label = str(req.get("label") or "").strip() or url
            try:
                self.add_new_tab(QUrl(url), label, is_active=True)
            except Exception as exc:
                _log.warning("could not open the queued external request in a tab: %s", exc)
        if events:
            refresh = getattr(self, "refresh_shell", None)
            if callable(refresh):
                try:
                    refresh()
                except Exception as exc:  # noqa: BLE001 - a bridge refresh must not crash the timer
                    _log.debug("could not refresh shell after bridge change: %s", exc)
            flash = getattr(self, "_flash_status", None)
            if callable(flash):
                imported = sum(int(event.get("tab_count") or 0) for event in events)
                message = f"Bridge updated · {len(events)} change(s)"
                if imported:
                    message += f" · {imported} tab(s) imported"
                try:
                    flash(message)
                except Exception:
                    pass

    def _live_sleeping_counts(self):
        live = 0
        sleeping = 0
        for browser in self.browsers:
            if browser is None or browser.property("hibernated"):
                sleeping += 1
            else:
                live += 1
        return live, sleeping

    def show_performance_dashboard(self):
        """GX-style control center: live RAM graph, live-tab limiter and one
        click freeze — the resource cockpit Mei's hibernation engine already
        has the machinery for."""
        from litebrowser.ui import theme as _th

        pal = _th._palette(prefs.resolved_auto_theme(self.base_dir), prefs.get_accent(self.base_dir))
        dlg = QDialog(self)
        dlg.setWindowTitle("Mei Control Center")
        dlg.resize(520, 420)
        layout = QVBoxLayout(dlg)
        title = QLabel("⚡ Control Center")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        # --- Live RAM mini graph (custom paint, no deps) ---
        class _RamGraph(QWidget):
            def __init__(self, _parent=None):
                super().__init__()
                self.samples = []
                self.limit_mb = MEMORY_SAVER_RSS_THRESHOLD_MB
                self.setMinimumHeight(90)

            def add(self, mb):
                self.samples.append(max(0.0, float(mb or 0)))
                self.samples = self.samples[-60:]
                self.update()

            def paintEvent(self, _event):
                painter = QPainter(self)
                w, h = self.width(), self.height()
                painter.fillRect(self.rect(), QColor(pal["MAIN_BG_ALT"]))
                peak = max([self.limit_mb] + self.samples or [self.limit_mb]) * 1.15 or 1.0
                line_y = int(h - (self.limit_mb / peak) * h)
                painter.setPen(QPen(QColor(pal["DANGER"]), 1, Qt.DashLine))
                painter.drawLine(0, line_y, w, line_y)
                if len(self.samples) >= 2:
                    painter.setPen(QPen(QColor(pal["ACCENT"]), 2))
                    step = w / max(1, len(self.samples) - 1)
                    prev = None
                    for idx, mb in enumerate(self.samples):
                        y = int(h - (mb / peak) * h)
                        x = int(idx * step)
                        if prev is not None:
                            painter.drawLine(prev[0], prev[1], x, y)
                        prev = (x, y)
                painter.setPen(QColor(pal["TEXT_MUTED"]))
                painter.drawText(8, 14, f"Process RAM · limit {self.limit_mb} MB")
                if self.samples:
                    painter.drawText(8, h - 8, f"now: {self.samples[-1]:.0f} MB")
                painter.end()

        ram_graph = _RamGraph(dlg)
        ram_graph.setObjectName("SectionCard")
        layout.addWidget(ram_graph, 1)
        lbl_tabs = QLabel("")
        lbl_ram = QLabel("")
        lbl_heap = QLabel("Current tab JS heap: measuring…")
        layout.addWidget(lbl_ram)
        layout.addWidget(lbl_tabs)
        layout.addWidget(lbl_heap)

        # --- Live-tab limiter (real effect: auto_hibernate_threshold) ---
        limit_row = QHBoxLayout()
        limit_lbl = QLabel("")
        limit_combo = QComboBox()
        for label, value in (("6 tabs (default)", 6), ("8 tabs", 8), ("10 tabs", 10), ("14 tabs", 14), ("Unlimited", 99)):
            limit_combo.addItem(label, value)
        current_limit = prefs.get_max_live_tabs(self.base_dir)

        def _apply_limit(index):
            value = limit_combo.itemData(index)
            if value is None:
                return
            try:
                prefs.set_max_live_tabs(self.base_dir, int(value))
                limit_lbl.setText(f"Max live tabs: {value}" if value < 90 else "Max live tabs: unlimited")
                # Background tabs over the new limit hibernate on the next tick;
                # also enforce immediately for instant feedback.
                self.tab_manager._enforce_background_hibernation(active_index=self.tab_list.currentRow())
            except Exception as exc:
                _log.warning("could not persist the max-live-tabs preference: %s", exc)

        try:
            limit_combo.setCurrentIndex(max(0, limit_combo.findData(current_limit)))
        except Exception as exc:
            _log.debug("could not select the current live-tab limit in the dashboard: %s", exc)
        limit_combo.currentIndexChanged.connect(_apply_limit)
        limit_row.addWidget(QLabel("Max live tabs:"))
        limit_row.addWidget(limit_combo, 1)
        limit_lbl.setText(f"Max live tabs: {current_limit}")
        limit_row.addWidget(limit_lbl)
        layout.addLayout(limit_row)

        chk_adaptive = QtWidgets.QCheckBox("Adaptive live-tab limit (scale the limit with current RAM)")
        chk_adaptive.setChecked(prefs.get_adaptive_hibernation(self.base_dir))
        chk_adaptive.setToolTip(
            "Trims the live-tab limit under memory pressure and allows two extra live tabs when RAM is low. "
            "Unlimited stays unlimited."
        )

        def _apply_adaptive(checked):
            try:
                prefs.set_adaptive_hibernation(self.base_dir, bool(checked))
                self.tab_manager._enforce_background_hibernation(active_index=self.tab_list.currentRow())
            except Exception as exc:
                _log.warning("could not persist adaptive hibernation: %s", exc)

        chk_adaptive.toggled.connect(_apply_adaptive)
        layout.addWidget(chk_adaptive)

        # --- RAM-saver threshold ---
        thresh_row = QHBoxLayout()
        thresh_spin = QSpinBox()
        thresh_spin.setRange(200, 8000)
        thresh_spin.setSingleStep(50)
        thresh_spin.setSuffix(" MB")
        thresh_spin.setValue(MEMORY_SAVER_RSS_THRESHOLD_MB)

        def _apply_threshold(v):
            global MEMORY_SAVER_RSS_THRESHOLD_MB
            MEMORY_SAVER_RSS_THRESHOLD_MB = int(v)

        thresh_spin.valueChanged.connect(_apply_threshold)
        thresh_row.addWidget(QLabel("Auto-freeze when RAM exceeds:"))
        thresh_row.addWidget(thresh_spin)
        thresh_row.addStretch(1)
        layout.addLayout(thresh_row)

        def _on_heap(value):
            try:
                val = float(value)
                if val >= 0:
                    lbl_heap.setText(f"Current tab JS heap: {val:.1f} MB")
                else:
                    lbl_heap.setText("Current tab JS heap: unavailable")
            except Exception:
                lbl_heap.setText("Current tab JS heap: unavailable")

        def refresh():
            rss = _process_rss_mb()
            live, sleeping = self._live_sleeping_counts()
            if rss is not None:
                lbl_ram.setText(
                    f"Process RAM: {rss} MB (Memory Saver activates above {MEMORY_SAVER_RSS_THRESHOLD_MB} MB)"
                )
                ram_graph.add(rss)
            else:
                lbl_ram.setText("Process RAM: unavailable on this operating system")
            lbl_tabs.setText(f"Tab: {live} live · {sleeping} sleeping")
            lbl_heap.setText("Current tab JS heap: measuring…")
            current = self.current_browser()
            if current is not None:
                current.page().runJavaScript(
                    "(function(){try{return (performance&&performance.memory)?(performance.memory.usedJSHeapSize/1048576):-1;}catch(e){return -1;}})();",
                    _on_heap,
                )

        refresh()
        graph_timer = QTimer(dlg)
        graph_timer.timeout.connect(refresh)
        graph_timer.start(1000)
        row = QHBoxLayout()
        btn_refresh = QPushButton("Measure again")
        btn_refresh.clicked.connect(refresh)
        btn_freeze = QPushButton("Freeze all background tabs")
        btn_freeze.clicked.connect(lambda: (self.tab_manager.optimize_memory(notify=False), refresh()))
        row.addWidget(btn_refresh)
        row.addWidget(btn_freeze)
        layout.addLayout(row)
        dlg.exec_()

    def _tick_dynamic_background(self):
        self._dynamic_bg_phase += 1
        self._apply_dynamic_background_overlay()

    def _apply_dynamic_background_overlay(self):
        if not getattr(self, "act_dynamic_bg", None) or not self.act_dynamic_bg.isChecked():
            if hasattr(self, "central_widget"):
                self.central_widget.setStyleSheet("")
            return
        # A setStyleSheet with a new string re-polishes the whole widget tree
        # (sidebar + tabs + content). Skip the churn when the window is hidden
        # or minimized so background windows cost nothing.
        if not self.isVisible() or self.windowState() & (Qt.WindowMinimized | Qt.WindowMaximized) == Qt.WindowMinimized:
            return
        # resolved_auto_theme, not get_shell_theme: the dynamic background has to
        # paint the palette the shell is actually showing, or the gradient goes
        # light behind a night window (same root cause as the light chart cards).
        theme_name = prefs.resolved_auto_theme(self.base_dir)
        self.central_widget.setStyleSheet(
            theme.dynamic_main_widget_css(theme_name, self._dynamic_bg_phase, prefs.get_accent(self.base_dir))
        )

    def toggle_ui_dynamic_background(self):
        on = self.act_dynamic_bg.isChecked()
        prefs.set_ui_dynamic_background(self.base_dir, on)
        if on:
            if not self._dynamic_bg_timer.isActive():
                self._dynamic_bg_timer.start(7200)
        else:
            self._dynamic_bg_timer.stop()
            self.central_widget.setStyleSheet("")
        self.apply_styles()

    def open_linklumina_archive_folder(self):
        path = app_paths.linklumina_archive_dir(getattr(self, "app_dir", None))
        app_paths.ensure_linklumina_user_layout(getattr(self, "app_dir", None))
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _maybe_local_workspace_perf_hints(self, browser):
        url = (browser.url().toString() or "").lower()
        if not url.startswith("file:"):
            return
        if "/link/" not in url and "cucquanly" not in url and "c%E1%BB%A5c" not in url:
            return
        browser.page().runJavaScript(
            "(function(){try{document.documentElement.style.textRendering='optimizeSpeed';}catch(e){}})();"
        )

    def _dialog_stylesheet(self):
        return theme.dialog_qss(prefs.resolved_auto_theme(self.base_dir), prefs.get_accent(self.base_dir))

    def _palette_lookup(self, key):
        from litebrowser.ui import theme as _th
        return _th._palette(prefs.resolved_auto_theme(self.base_dir), prefs.get_accent(self.base_dir))[key]

    def _on_clipboard_changed(self):
        text = QApplication.clipboard().text().strip()
        if not text or len(text) > 4000:
            return
        if self._clipboard_history and self._clipboard_history[0] == text:
            return
        if text in self._clipboard_history:
            self._clipboard_history.remove(text)
        self._clipboard_history.insert(0, text)
        self._clipboard_history = self._clipboard_history[:20]

    def show_clipboard_history(self):
        """Ctrl+Shift+V: pick one of the last 20 clipboard entries; it goes
        back to the clipboard and (URLs) can paste&go right away."""
        entries = list(getattr(self, "_clipboard_history", []))
        if not entries:
            self._flash_status("Clipboard history is empty")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Clipboard history — Ctrl+Shift+V")
        dialog.resize(520, 420)
        dialog.setStyleSheet(self._dialog_stylesheet())
        layout = QVBoxLayout(dialog)
        list_widget = QListWidget()
        for text in entries:
            list_widget.addItem(text.splitlines()[0][:90] if text.splitlines() else "(empty)")
        layout.addWidget(list_widget, 1)
        hint = QLabel("Pick an entry → it returns to the clipboard. URLs offer paste & go.")
        hint.setObjectName("MutedLabel")
        layout.addWidget(hint)
        row = QHBoxLayout()
        btn_paste = QPushButton("Paste into page")
        btn_paste.setObjectName("TopAccentButton")
        btn_close = QPushButton("Close")
        row.addStretch(1)
        row.addWidget(btn_paste)
        row.addWidget(btn_close)
        layout.addLayout(row)

        def _restore():
            row_ = list_widget.currentRow()
            if row_ < 0:
                return
            text = entries[row_]
            QApplication.clipboard().setText(text)
            dialog.accept()
            if "://" in text and " " not in text:
                self.url_bar.setText(text)
                self.navigate()
            else:
                self._flash_status("Clipboard restored")

        btn_paste.clicked.connect(_restore)
        list_widget.itemDoubleClicked.connect(lambda _i: _restore())
        btn_close.clicked.connect(dialog.accept)
        dialog.exec_()
