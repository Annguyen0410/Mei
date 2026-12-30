# Mei - window mixins: find bar, media mini-player, downloads, password capture.
#
# Extracted from window.py so each concern stays reviewable; the methods only
# touch SearchWindow-owned attributes (browsers, tab_manager, base_dir, ...).

import json

from PyQt5.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSlider,
    QShortcut,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from litebrowser.core.log import get_logger

_log = get_logger("window_tools")



class _FindBar(QFrame):
    """Chrome-style find bar: sticky row with next/prev, match count, Esc to
    close. Replaces the v6.4 modal QInputDialog that reopened on every Ctrl+F.
    Styling comes from the shell QSS (#FindBar) so it follows the theme."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("FindBar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(6)
        self.ed_query = QLineEdit()
        self.ed_query.setPlaceholderText("Find in page")
        self.ed_query.setClearButtonEnabled(True)
        self.ed_query.setFixedWidth(260)
        self.btn_prev = QToolButton()
        self.btn_prev.setText("▲")
        self.btn_prev.setToolTip("Previous match (Shift+F3)")
        self.btn_next = QToolButton()
        self.btn_next.setText("▼")
        self.btn_next.setToolTip("Next match (F3)")
        self.btn_close = QToolButton()
        self.btn_close.setText("✕")
        self.btn_close.setToolTip("Close (Esc)")
        for b in (self.btn_prev, self.btn_next, self.btn_close):
            b.setAutoRaise(True)
            b.setCursor(Qt.PointingHandCursor)
        self.lbl_count = QLabel("")
        self.lbl_count.setObjectName("MutedLabel")
        lay.addWidget(self.ed_query, 1)
        lay.addWidget(self.lbl_count)
        lay.addWidget(self.btn_prev)
        lay.addWidget(self.btn_next)
        lay.addWidget(self.btn_close)
        self.setFixedHeight(36)


class _WorkerRelay(QObject):
    """Queued-call bridge from executor threads to the GUI thread.

    QObjects/QTimers must not be created from worker threads (v6.4 used
    QTimer.singleShot inside future callbacks, which is unsafe); emit the
    callable instead and it runs on the GUI thread via a queued connection.
    """

    run_on_gui = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.run_on_gui.connect(self._exec)

    def post(self, fn):
        self.run_on_gui.emit(fn)

    def _exec(self, fn):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001  the relay must keep serving later calls
            # A swallowed failure here silently drops a whole background task
            # (token refresh, device-code poll) with no trace anywhere.
            _log.warning("background task on the GUI thread failed (%s): %s", type(exc).__name__, exc)


def _media_control_js(action: str, value=None) -> str:
    """Build page JS for the media mini-player (state, play/pause, seek, mute)."""
    act = json.dumps(str(action or "state"))
    val = json.dumps(value)
    return r"""
    (function() {
        'use strict';
        try {
            var action = __ACTION__;
            var value = __VALUE__;
            var els = document.querySelectorAll('video,audio');
            var media = null;
            for (var i = 0; i < els.length; i++) {
                var candidate = els[i];
                if (candidate.readyState > 0 || candidate.currentSrc || candidate.src) { media = candidate; break; }
            }
            if (!media && els.length) media = els[0];
            if (!media) return JSON.stringify({found: false});
            function clamp(n, lo, hi) { return Math.max(lo, Math.min(hi, n)); }
            if (action === 'toggle') {
                if (media.paused) { var p = media.play(); if (p && p.catch) p.catch(function() {}); }
                else { media.pause(); }
            } else if (action === 'back') {
                if (isFinite(media.duration)) media.currentTime = clamp(media.currentTime - 10, 0, media.duration);
            } else if (action === 'fwd') {
                if (isFinite(media.duration)) media.currentTime = clamp(media.currentTime + 10, 0, media.duration);
            } else if (action === 'seek_fraction') {
                if (isFinite(media.duration)) media.currentTime = clamp(Number(value) || 0, 0, 1) * media.duration;
            } else if (action === 'mute') {
                media.muted = !media.muted;
            } else if (action === 'volume') {
                media.volume = clamp(Number(value) || 0, 0, 1);
            }
            return JSON.stringify({
                found: true,
                paused: Boolean(media.paused),
                muted: Boolean(media.muted),
                ended: Boolean(media.ended),
                currentTime: Number(media.currentTime) || 0,
                duration: isFinite(media.duration) ? Number(media.duration) : 0,
                volume: Number(media.volume) || 0,
                title: document.title || location.hostname || 'Media'
            });
        } catch (e) {
            return JSON.stringify({found: false});
        }
    })();
    """.replace("__ACTION__", act).replace("__VALUE__", val)


def _parse_media_state(raw):
    """Parse the JSON state returned by ``_media_control_js``."""
    if isinstance(raw, dict):
        data = raw
    else:
        try:
            data = json.loads(raw or "{}")
        except (TypeError, ValueError):
            data = {}
    if not isinstance(data, dict):
        data = {}
    return {
        "found": bool(data.get("found")),
        "paused": bool(data.get("paused", True)),
        "muted": bool(data.get("muted", False)),
        "ended": bool(data.get("ended", False)),
        "currentTime": float(data.get("currentTime") or 0.0),
        "duration": float(data.get("duration") or 0.0),
        "volume": float(data.get("volume") or 0.0),
        "title": str(data.get("title") or "Media"),
    }


def _format_media_time(seconds: float) -> str:
    total = max(0, int(seconds or 0))
    return f"{total // 60}:{total % 60:02d}"


class MediaMiniPlayer(QWidget):
    """Always-on-top playback control window for the active audio/video tab.

    QtWebEngine 6.140 exposes ``HTMLVideoElement.requestPictureInPicture`` but
    reports ``document.pictureInPictureEnabled === false``, so native video
    PiP cannot be used.  This window provides the practical part: play/pause,
    ±10 s, seek, mute, volume and title controls for the active media tab
    without keeping the tab in front.
    """

    def __init__(self, host):
        super().__init__(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self._host = host
        self._dragging = False
        self.setObjectName("MediaMiniPlayer")
        self.setWindowTitle("Mei media mini-player")
        self.resize(360, 148)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        self.lbl_title = QLabel("Media")
        self.lbl_title.setObjectName("SectionTitle")
        self.lbl_title.setWordWrap(False)
        self.lbl_title.setAccessibleName("Now playing")
        layout.addWidget(self.lbl_title)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.btn_back = QPushButton("−10s")
        self.btn_play = QPushButton("▶")
        self.btn_fwd = QPushButton("+10s")
        self.btn_mute = QPushButton("🔇")
        self.btn_note = QPushButton("Note")
        self.btn_note.setToolTip("Save this media page to Notes with its source link")
        self.btn_close = QPushButton("✕")
        self.btn_back.setAccessibleName("Back 10 seconds")
        self.btn_play.setAccessibleName("Play or pause media")
        self.btn_fwd.setAccessibleName("Forward 10 seconds")
        self.btn_mute.setAccessibleName("Mute or unmute media")
        self.btn_note.setAccessibleName("Save media page to notes")
        self.btn_close.setAccessibleName("Close media mini-player")
        for button in (self.btn_back, self.btn_play, self.btn_fwd, self.btn_mute, self.btn_note, self.btn_close):
            button.setAutoDefault(False)
            row.addWidget(button)
        layout.addLayout(row)
        seek_row = QHBoxLayout()
        seek_row.setSpacing(6)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.setAccessibleName("Playback position")
        self.lbl_time = QLabel("0:00 / 0:00")
        self.lbl_time.setObjectName("MutedLabel")
        seek_row.addWidget(self.slider, 1)
        seek_row.addWidget(self.lbl_time)
        layout.addLayout(seek_row)
        self.btn_back.clicked.connect(lambda: self._host._media_action("back"))
        self.btn_play.clicked.connect(lambda: self._host._media_action("toggle"))
        self.btn_fwd.clicked.connect(lambda: self._host._media_action("fwd"))
        self.btn_mute.clicked.connect(lambda: self._host._media_action("mute"))
        self.btn_note.clicked.connect(self._save_note)
        self.btn_close.clicked.connect(self.close)
        self.slider.sliderPressed.connect(self._on_slider_pressed)
        self.slider.sliderReleased.connect(self._on_slider_released)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()

    def _save_note(self):
        callback = getattr(self._host, "_save_media_note", None)
        if callable(callback):
            callback(self.lbl_title.toolTip() or self.lbl_title.text())

    def _on_slider_pressed(self):
        self._dragging = True

    def _on_slider_released(self):
        self._dragging = False
        self._host._media_action("seek_fraction", self.slider.value() / 1000.0)

    def refresh(self):
        if not self.isVisible():
            return
        try:
            self._host._media_refresh_player(self)
        except Exception as exc:  # noqa: BLE001  closed host during shutdown
            _log.debug("media mini-player refresh failed: %s", exc)

    def update_state(self, raw):
        state = _parse_media_state(raw)
        if not state["found"]:
            self.lbl_title.setText("No active media")
            self.lbl_time.setText("0:00 / 0:00")
            self.btn_play.setText("▶")
            return
        title = state["title"]
        self.lbl_title.setText(title[:60] + ("…" if len(title) > 60 else ""))
        self.lbl_title.setToolTip(title)
        self.btn_play.setText("▶" if state["paused"] else "⏸")
        self.btn_mute.setText("🔇" if state["muted"] else "🔊")
        duration = state["duration"]
        position = state["currentTime"]
        self.lbl_time.setText(
            f"{_format_media_time(position)} / {_format_media_time(duration)}"
        )
        if not self._dragging:
            fraction = (position / duration) if duration > 0 else 0.0
            self.slider.blockSignals(True)
            self.slider.setValue(int(max(0.0, min(1.0, fraction)) * 1000))
            self.slider.blockSignals(False)

    def closeEvent(self, event):
        self._timer.stop()
        super().closeEvent(event)


class WindowToolsMixin:
    """Find-in-page, media mini-player, downloads pipeline, password capture."""

    def _first_audible_browser(self):
        for browser in self.browsers:
            if browser is None:
                continue
            try:
                if browser.page().recentlyAudible():
                    return browser
            except Exception:
                continue
        return None

    def _media_target_browser(self):
        browser = self._first_audible_browser()
        if browser is not None:
            return browser
        last = getattr(self, "_last_media_browser", None)
        try:
            if last is not None and last in getattr(self, "browsers", []):
                return last
        except Exception:
            pass
        getter = getattr(self, "current_browser", None)
        if callable(getter):
            try:
                return getter()
            except Exception:
                return None
        return None

    def _media_action(self, action, value=None):
        browser = self._media_target_browser()
        if browser is None:
            self._flash_status("No media tab is open")
            return

        def _done(raw):
            player = getattr(self, "_media_mini_player", None)
            if player is not None:
                try:
                    player.update_state(raw)
                except Exception as exc:  # noqa: BLE001
                    _log.debug("media mini-player update failed: %s", exc)

        try:
            browser.page().runJavaScript(_media_control_js(action, value), _done)
        except Exception as exc:  # noqa: BLE001  hibernated/dead tab
            _log.debug("media control failed: %s", exc)

    def _media_refresh_player(self, player):
        browser = self._media_target_browser()
        if browser is None:
            player.update_state({"found": False})
            return

        def _done(raw):
            player.update_state(raw)

        try:
            browser.page().runJavaScript(_media_control_js("state"), _done)
        except Exception as exc:  # noqa: BLE001
            _log.debug("media state query failed: %s", exc)
            player.update_state({"found": False})

    def open_media_mini_player(self):
        player = getattr(self, "_media_mini_player", None)
        if player is None:
            player = MediaMiniPlayer(self)
            self._media_mini_player = player
        player.show()
        player.raise_()
        player.activateWindow()
        player.refresh()

    def _save_media_note(self, media_title: str = ""):
        """Save the current media page as a study note with provenance."""
        browser = self._media_target_browser()
        url = ""
        title = str(media_title or "").strip()
        if browser is not None:
            try:
                url = browser.url().toString()
                if not title or title == "Media":
                    title = browser.title() or url
            except Exception:
                pass
        if not title:
            self._flash_status("No media page to save")
            return
        if browser is not None:
            try:
                profile = browser.page().profile()
                if profile is not None and profile.isOffTheRecord():
                    self._flash_status("Private tab — media notes are not saved")
                    return
            except Exception:
                pass
        from litebrowser.core.page_url import page_url_key
        from litebrowser.services import life_service, link_service, personal_service, tab_sets

        lines = [f"# {title}", ""]
        if url:
            lines += [f"Source: {url}", ""]
        try:
            note = personal_service.create_note(
                self.base_dir, f"Media — {title}"[:200], "\n".join(lines), category="Media"
            )
        except (OSError, ValueError, RuntimeError) as exc:
            self._flash_status(f"Could not save media note: {exc}")
            return
        if url:
            try:
                for page in life_service.load_saved_pages(self.base_dir):
                    if page_url_key(page.get("url", "")) == page_url_key(url):
                        link_service.add_link(
                            self.base_dir, "note", str(note.get("id") or ""),
                            "saved_page", str(page.get("id") or ""), label="media_from",
                        )
                        break
            except Exception:
                pass
        try:
            research = tab_sets.get_active_research_workspace(self.base_dir) or {}
            if research.get("id"):
                tab_sets.add_research_reference(self.base_dir, str(research["id"]), "note", str(note.get("id") or ""))
        except Exception:
            pass
        shell = self._host_shell() if hasattr(self, "_host_shell") else None
        if shell is not None and hasattr(shell, "refresh_shell"):
            try:
                shell.refresh_shell()
            except Exception:
                pass
        self._flash_status("Media saved to Notes")

    def on_audible_changed(self, audible: bool, browser=None):
        """Show/hide the mini-player; the flag also drives the row chip."""
        try:
            if browser is not None:
                browser.setProperty("audible", bool(audible))
                if audible:
                    self._last_media_browser = browser
        except Exception as exc:  # noqa: BLE001  the row chip still follows the signal
            _log.debug("could not stamp the audible flag on the tab: %s", exc)
        has_audio = audible or self._first_audible_browser() is not None
        self.btn_media_play.setVisible(has_audio)
        self.btn_media_mute.setVisible(has_audio)
        pip_button = getattr(self, "btn_media_pip", None)
        if pip_button is not None:
            pip_button.setVisible(has_audio)
        if browser is not None:
            self.tab_manager.refresh_row_state_labels()

    def _toggle_media_playback(self):
        browser = self._first_audible_browser()
        if browser is None:
            return
        # Qt5's QWebEnginePage lacks a PlayOrPause action; toggle every media
        # element on the page (works for YouTube/Spotify embeds and players).
        js = (
            "(function(){var els=document.querySelectorAll('video,audio');"
            "if(!els.length)return 'no media';"
            "var any=false;"
            "for(var i=0;i<els.length;i++){var e=els[i];"
            "if(!e.paused){e.pause();any=true;}else if(any){continue;}else{e.play().catch(function(){});any=true;}}"
            "return 'toggled';})()"
        )

        def _done(result):
            self._flash_status("Media play/pause" if result == "toggled" else "No media element found")

        browser.page().runJavaScript(js, _done)

    def _toggle_media_mute(self):
        browser = self._first_audible_browser()
        if browser is None:
            return
        page = browser.page()
        muted = not page.isAudioMuted()
        page.setAudioMuted(muted)
        self.btn_media_mute.setText("🔊" if muted else "🔇")
        self._flash_status("Media muted" if muted else "Media unmuted")


    def find_text(self):
        if not self.current_browser():
            return
        bar = self._ensure_find_bar()
        bar.show()
        bar.raise_()
        bar.ed_query.setFocus()
        bar.ed_query.selectAll()
        self._find_browser = self.current_browser()

    def _ensure_find_bar(self):
        if getattr(self, "_find_bar", None) is None:
            self._find_bar = _FindBar(self)
            lay = self.central_widget.layout()
            lay.addWidget(self._find_bar)
            # Hidden until first use; sits above the web area like Chrome.
            self._find_bar.hide()
            self._find_bar.ed_query.textChanged.connect(self._on_find_text_changed)
            self._find_bar.ed_query.returnPressed.connect(self._find_next)
            self._find_bar.btn_next.clicked.connect(self._find_next)
            self._find_bar.btn_prev.clicked.connect(self._find_prev)
            self._find_bar.btn_close.clicked.connect(self._close_find_bar)
            QShortcut(QKeySequence(Qt.Key_Escape), self._find_bar).activated.connect(self._close_find_bar)
            QShortcut(QKeySequence("F3"), self._find_bar).activated.connect(self._find_next)
            QShortcut(QKeySequence("Shift+F3"), self._find_bar).activated.connect(self._find_prev)
        return self._find_bar

    def _find_next(self):
        bar = getattr(self, "_find_bar", None)
        if bar and bar.isVisible() and self.current_browser():
            self.current_browser().findText(bar.ed_query.text(), self._find_flags_forward())

    def _find_prev(self):
        bar = getattr(self, "_find_bar", None)
        if bar and bar.isVisible() and self.current_browser():
            self.current_browser().findText(bar.ed_query.text(), self._find_flags_backward())

    def _find_flags_forward(self):
        from PyQt5.QtWebEngineWidgets import QWebEnginePage
        return QWebEnginePage.FindFlags() if hasattr(QWebEnginePage, "FindFlags") else 0

    def _find_flags_backward(self):
        from PyQt5.QtWebEngineWidgets import QWebEnginePage
        try:
            return QWebEnginePage.FindFlag.FindBackward
        except AttributeError:
            return QWebEnginePage.FindBackward

    def _on_find_text_changed(self, text):
        browser = self.current_browser()
        if not browser:
            return
        if not text:
            browser.findText("")
            bar = self._find_bar
            if bar:
                bar.lbl_count.setText("")
            return
        browser.findText(text, self._find_flags_forward(), self._on_find_result)

    def _on_find_result(self, result):
        bar = getattr(self, "_find_bar", None)
        if bar is None:
            return
        count, index = result.numberOfMatches(), result.activeMatch()
        bar.lbl_count.setText(f"{index}/{count}" if count else "0/0")

    def _close_find_bar(self):
        bar = getattr(self, "_find_bar", None)
        if bar is not None:
            bar.hide()
            browser = self.current_browser()
            if browser:
                browser.findText("")


    @staticmethod
    def _download_attr(download, name):
        """Read an optional QWebEngineDownload accessor, or ``None``.

        Qt5 and Qt6 differ in which size/MIME accessors exist, and a missing one
        must never stop an accepted download from being recorded.
        """
        method = getattr(download, name, None)
        if not callable(method):
            return None
        try:
            return method()
        except Exception:
            return None

    def _record_download(self, download, path, private=False):
        """Persist a download record — never for a private tab.

        Private browsing promises that its activity is not written to the
        profile.  ``download_mgr.add_download`` also appends an activity-history
        event, so calling it from a private tab persisted the downloaded URL and
        filename in plain JSON.  Private transfers still run; they are simply
        not recorded.
        """
        if private:
            return None
        try:
            from litebrowser.services import download_mgr
            return download_mgr.add_download(
                self.base_dir,
                download.url().toString(),
                path,
                download.suggestedFileName(),
                "downloading",
                mime_type=self._download_attr(download, "mimeType"),
                total_bytes=self._download_attr(download, "totalBytes"),
                received_bytes=self._download_attr(download, "receivedBytes"),
            )
        except Exception:
            return None

    def handle_download_request(self, download, private=False):
        suggested = (download.suggestedFileName() or "").strip()
        suggested_lower = suggested.lower()
        dangerous = (".exe", ".bat", ".cmd", ".scr", ".msi", ".vbs", ".js", ".jar", ".pif", ".com")
        is_risky = suggested_lower.endswith(dangerous)
        msg = QMessageBox(self)
        msg.setWindowTitle("Download request")
        if is_risky:
            msg.setIcon(QMessageBox.Warning)
            msg.setText(f"This page is trying to download a file that can execute:\n{suggested or '(unnamed)'}\n\nOnly accept if you trust the source. Allow download?")
        else:
            msg.setText(f"This page is trying to download a file:\n{suggested or '(unnamed)'}\n\nAllow download?")
        msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        msg.setDefaultButton(QMessageBox.No)
        if msg.exec_() == QMessageBox.Yes:
            path, _ = QFileDialog.getSaveFileName(self, "Save file", suggested or "download")
            if path:
                download.setPath(path)
                download.accept()
                download_id = self._record_download(download, path, private=bool(private))
                # One key per accepted transfer: a private download has no
                # persisted record, so its key must be unique without one.
                tracking_key = download_id if download_id is not None else ("private", id(download))
                persisted = download_id is not None
                # Tab hibernation is paused only while a tracked download is
                # running; the matching decrement is in _finalize_download.
                self._active_download_count = int(getattr(self, "_active_download_count", 0) or 0) + 1
                try:
                    # Qt6 and Qt5 both expose stateChanged; use it as the primary signal so
                    # status always lands even when .finished / .isFinishedChanged are absent.
                    if hasattr(download, "stateChanged"):
                        download.stateChanged.connect(
                            lambda _state=None, key=tracking_key, item=download, keep=persisted: self._finalize_download(key, item, persisted=keep)
                        )
                    if hasattr(download, "finished"):
                        download.finished.connect(
                            lambda key=tracking_key, item=download, keep=persisted: self._finalize_download(key, item, persisted=keep)
                        )
                    elif hasattr(download, "isFinishedChanged"):
                        download.isFinishedChanged.connect(
                            lambda done, key=tracking_key, item=download, keep=persisted: self._finalize_download(key, item, persisted=keep) if done else None
                        )
                except Exception as exc:  # noqa: BLE001  one bad signal must not kill the rest
                    _log.warning("could not wire download finalization signals: %s", exc)
            else:
                download.cancel()
        else:
            download.cancel()

    def _finalize_download(self, download_id, download, persisted=True):
        # stateChanged and finished both fire per download; only the first
        # terminal event may be recorded or statuses get overwritten.
        if not hasattr(self, "_finalized_downloads"):
            self._finalized_downloads = set()
        if download_id in self._finalized_downloads:
            return
        try:
            state = download.state() if hasattr(download, "state") else None
            completed = getattr(download, "DownloadCompleted", None)
            cancelled = getattr(download, "DownloadCancelled", None)
            interrupted = getattr(download, "DownloadInterrupted", None)
            terminal_states = [s for s in (completed, cancelled, interrupted) if s is not None]
            if state is None:
                return  # unknown state — do not mark anything yet
            if terminal_states and state not in terminal_states:
                return  # still requested/in-progress; keep "downloading" status
            status = "completed"
            if cancelled is not None and state == cancelled:
                status = "cancelled"
            elif interrupted is not None and state == interrupted:
                status = "interrupted"
        except Exception:
            return
        # The terminal state is certain now. Record it and release the
        # hibernation pause even if persistence fails: a stuck counter would
        # disable hibernation for the rest of the session.
        self._finalized_downloads.add(download_id)
        try:
            if persisted:
                from litebrowser.services import download_mgr
                download_mgr.update_status(
                    self.base_dir,
                    download_id,
                    status,
                    total_bytes=self._download_attr(download, "totalBytes"),
                    received_bytes=self._download_attr(download, "receivedBytes"),
                )
                self._load_downloads_panel()
            if status == "completed":
                fname = (download.suggestedFileName() or "").strip() or "file"
                self._flash_status(f"✓ Downloaded {fname}")
                shell = self._host_shell()
                if shell is not None and hasattr(shell, "system_notify"):
                    shell.system_notify("Download complete", fname)
            elif status == "interrupted":
                self._flash_status("⚠ Download interrupted")
            elif status == "cancelled":
                self._flash_status("Download cancelled")
        except Exception as exc:  # noqa: BLE001  the counter release in finally still runs
            _log.warning("could not surface the download finalization UI: %s", exc)
        finally:
            self._active_download_count = max(
                0, int(getattr(self, "_active_download_count", 0) or 0) - 1
            )
