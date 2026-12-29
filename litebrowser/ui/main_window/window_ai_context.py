"""Inline AI context, page capture, and vault selection (R4 extraction).

Moved verbatim; ``SearchWindow`` mixes these in, so the public API is unchanged.
"""
import json
import time

from litebrowser.browser.tab_manager import TAB_META_ROLE
from litebrowser.qt import QtCore, QtWidgets

QApplication = QtWidgets.QApplication
QDialog = QtWidgets.QDialog
QFileDialog = QtWidgets.QFileDialog
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QTextEdit = QtWidgets.QTextEdit
QVBoxLayout = QtWidgets.QVBoxLayout
QTimer = QtCore.QTimer
QUrl = QtCore.QUrl

from litebrowser.services import (
    browser_digest_service,
    page_monitor,
    personal_service,
    reading_memory_service,
)
from litebrowser.ui.personal_support import _log

_COPILOT_STUDY_JS = (
    "(function(){try{"
    "if(document.querySelectorAll('input[type=\"password\"]').length){"
    "return JSON.stringify({text:'',selection:''});}"
    "var t=((document.body&&document.body.innerText)||'').replace(/\\s+/g,' ').trim().slice(0,20000);"
    "var s=window.getSelection?window.getSelection().toString():'';"
    "return JSON.stringify({text:t,selection:s});"
    "}catch(e){return JSON.stringify({});}})()"
)


class AiContextMixin:
    """Ask-AI / inline AI, page capture, text extraction, vault selection."""

    def ask_ai_about_current_page(self):
        browser = self.current_browser()
        if not browser:
            return
        if not self.ai_dock.isVisible():
            self.toggle_ai_sidebar()
        if not self.inline_ai_input.text().strip():
            self.inline_ai_input.setText("What can you see on this page?")
        self._run_inline_ai()

    def _run_inline_ai(self):
        browser = self.current_browser()
        if not browser:
            return
        shell = self._host_shell()
        if not shell or not hasattr(shell, "ask_ai_from_shell"):
            return
        question = (self.inline_ai_input.text() or "").strip() or "What can you see on this page?"
        self._inline_last_question = question
        self.inline_ai_answer.setPlainText("Reading the visible page and asking AI...")
        # Wire the answer back through the AIWorkspace signal so the inline panel
        # does not depend on a stale, synchronously-read ``_last_answer``.
        # Connect at most once: PyQt adds a new connection on every connect(),
        # so repeated asks would let an older answer overwrite the newest one.
        if not getattr(self, "_inline_ai_wired", False):
            shell.ai_page.query_finished.connect(self._on_inline_ai_answer)
            self._inline_ai_wired = True
        browser.page().runJavaScript(
            "(function(){var text=(document.body && document.body.innerText)||''; return text.slice(0,5000);})();",
            lambda text: self._handle_inline_ai_context(shell, browser, question, text or ""),
        )

    def _on_inline_ai_answer(self, future, _context_label, _provider_label=""):
        if self._closing:
            return
        try:
            result = future.result()
        except Exception as exc:
            self.inline_ai_answer.setPlainText("AI request failed: %s" % (exc,))
            return
        answer = (result or {}).get("answer") or "No answer returned."
        question = getattr(self, "_inline_last_question", "")
        self.inline_ai_answer.setPlainText(
            (f"Q: {question}\n\n" if question else "") + answer
        )

    def _handle_inline_ai_context(self, shell, browser, question: str, page_text: str):
        if self._closing:
            return
        title = browser.title() or browser.url().toString() or "Current page"
        url = browser.url().toString()
        context = f"Title: {title}\nURL: {url}\n\nVisible page text:\n{page_text[:5000]}"
        shell.ed_ai_quick.setText(question)
        shell.ai_page.ask_with_context(question, "Current browser page", context)

    def capture_page_as_note(self):
        browser = self.current_browser()
        if not browser:
            return
        url = browser.url().toString()
        title = browser.title() or url or "Web note"
        note = personal_service.create_note(self.base_dir, title[:60], "# " + title + "\n\nURL: " + url + "\n\n")
        QMessageBox.information(self, "Personal", "Created new note: " + note["title"])

    def capture_screenshot(self):
        browser = self.current_browser()
        if not browser:
            return
        file_path, _ = QFileDialog.getSaveFileName(self, "Save Web Image", "", "PNG Files (*.png);;JPEG Files (*.jpg)")
        if file_path:
            browser.grab().save(file_path)
            QMessageBox.information(self, "Screenshot", f"Web page screenshot saved to:\n{file_path}")

    def _host_shell(self):
        current = self.parent()
        while current is not None:
            if hasattr(current, "switch_workspace") and hasattr(current, "ai_page"):
                return current
            current = current.parent()
        win = self.window()
        if hasattr(win, "switch_workspace") and hasattr(win, "ai_page"):
            return win
        return None

    def extract_text(self):
        browser = self.current_browser()
        if not browser:
            return
        def process_text(text):
            dialog = QDialog(self)
            dialog.setWindowTitle("Extract Text")
            dialog.resize(720, 520)
            dialog.setStyleSheet(self._dialog_stylesheet())
            layout = QVBoxLayout(dialog)
            text_edit = QTextEdit()
            text_edit.setPlainText(text)
            layout.addWidget(text_edit)
            btn_copy = QPushButton("Copy All")
            btn_copy.clicked.connect(lambda: [QApplication.clipboard().setText(text_edit.toPlainText()), QMessageBox.information(dialog, "Copy", "Copied to clipboard.")])
            layout.addWidget(btn_copy)
            dialog.exec_()
        browser.page().toPlainText(process_text)

    def _monitor_current_page(self):
        browser = self.current_browser()
        if not browser:
            return
        url = browser.url().toString()
        if not url.startswith("http"):
            self._flash_status("Monitor needs a real http(s) page")
            return

        try:
            monitor = page_monitor.add_monitor(self.base_dir, url, browser.title() or url)
        except page_monitor.MonitorError as exc:
            self._flash_status(f"Not watching that page — {exc}")
            return
        shell = self._host_shell()
        if not monitor:
            self._flash_status("That page is already in the watch list")
            return
        if shell is not None and hasattr(shell, "system_notify"):
            shell.system_notify("Watching page 👀", "You'll get a toast when it changes (checked ~every 15 min).")

    def _save_selection_to_vault(self):
        """Save the highlighted page text into SafeVault as a dated clipping.

        Clippings live in one rolling 'Clippings' note per day, so studying a
        topic keeps its sources (title + URL) attached to every excerpt."""
        browser = self.current_browser()
        if not browser:
            return

        def _grab_selection(selected):
            text = (selected or "").strip()
            if not text:
                self._flash_status("Select some text on the page first")
                return
            title = browser.title() or browser.url().toString() or "Untitled page"
            url = browser.url().toString()
            day = time.strftime("%Y-%m-%d")
            note_title = f"Clippings — {day}"
            excerpt = f"> {text.replace(chr(10), chr(10) + '> ')}\n\n— [{title}]({url}) · {time.strftime('%H:%M')}\n\n---\n\n"
            from litebrowser.services import personal_service
            existing = [
                n for n in personal_service.list_notes(self.base_dir, note_title)
                if n["title"] == note_title and n.get("category") == "Clippings"
            ]
            if existing:
                note = personal_service.read_note(self.base_dir, existing[0]["id"])
                personal_service.update_note(
                    self.base_dir, existing[0]["id"],
                    (note["content"] if note else "") + "\n\n" + excerpt,
                )
            else:
                personal_service.create_note(self.base_dir, note_title, "# " + note_title + "\n\n" + excerpt, category="Clippings")
            self._flash_status("Clipped to SafeVault ✓")

        browser.page().runJavaScript(
            "(function(){var s=window.getSelection&&window.getSelection();"
            "return s?s.toString():'';})();",
            _grab_selection,
        )

    # -- Mei Copilot sidebar actions ---------------------------------------
    def _notify_shell_changed(self):
        shell = self._host_shell()
        refresh = getattr(shell, "refresh_shell", None)
        if callable(refresh):
            try:
                refresh()
            except Exception as exc:  # noqa: BLE001 - a refresh must not break the browser
                _log.debug("could not refresh the shell after a Copilot action: %s", exc)

    def _refresh_copilot_status(self):
        try:
            self._refresh_copilot_status_impl()
        except Exception as exc:  # noqa: BLE001 - status label must never abort the GUI
            _log.debug("could not refresh Copilot status: %s", exc)

    def _refresh_copilot_status_impl(self):
        label = getattr(self, "lbl_copilot_memory", None)
        if label is None:
            return
        browser = self.current_browser()
        try:
            enabled = reading_memory_service.is_memory_enabled(self.base_dir)
        except Exception:
            enabled = True
        if browser is None:
            label.setText(
                "Local memory is on — open a page to remember it."
                if enabled
                else "Local memory is paused."
            )
            return
        if self._browser_is_private(browser):
            label.setText("Private tab — nothing is saved to memory, notes, or digests.")
            return
        try:
            url = browser.url().toString()
        except Exception:
            url = ""
        if not enabled:
            label.setText("Local memory is paused. Pages are not remembered until you turn it back on.")
            return
        record = None
        if reading_memory_service.is_rememberable_url(url):
            try:
                record = reading_memory_service.find_memory_for_url(self.base_dir, url)
            except Exception:
                record = None
        if record is not None:
            label.setText(
                f"In local memory ✓ ({int(record.get('visit_count') or 1)}×, "
                f"{int(record.get('word_count') or 0)} words) — search it from Memory."
            )
        elif url.startswith(("http://", "https://")):
            label.setText("Local memory is on — this page is saved once it finishes loading.")
        else:
            label.setText("Local memory is on — open a web page to remember it.")

    def _copilot_key_points(self):
        browser = self.current_browser()
        if browser is None:
            return
        try:
            title = browser.title() or browser.url().toString() or "Web page"
            url = browser.url().toString()
        except Exception:
            self._flash_status("No readable page to distill")
            return
        private = self._browser_is_private(browser)
        self.inline_ai_answer.setPlainText("Reading this page and extracting key points...")

        def done(raw):
            if getattr(self, "_closing", False):
                return
            text = raw.strip() if isinstance(raw, str) else ""
            if not text:
                self.inline_ai_answer.setPlainText(
                    "No readable text was found on this page. Login or password pages are skipped."
                )
                self._flash_status("No readable text to distill")
                return
            markdown = browser_digest_service.page_digest_markdown(title, url, text)
            if private:
                self.inline_ai_answer.setPlainText(
                    markdown[:12000] + "\n\nPrivate tab — key points are shown here only; no note was saved."
                )
                self._flash_status("Private tab — key points not saved")
                return
            try:
                note = browser_digest_service.save_page_digest_note(self.base_dir, title, url, text)
            except Exception as exc:  # noqa: BLE001 - display the failure clearly
                self.inline_ai_answer.setPlainText(markdown[:12000] + f"\n\nCould not save note: {exc}")
                self._flash_status("Could not save key points note")
                return
            self.inline_ai_answer.setPlainText(
                markdown[:12000]
                + f"\n\nSaved to Notes → {note.get('category', 'Clippings')} · {note.get('title', '')}"
            )
            self._flash_status("Saved key points note ✓")
            self._notify_shell_changed()

        try:
            browser.page().runJavaScript(reading_memory_service.MEMORY_CAPTURE_JS, done)
        except Exception as exc:  # noqa: BLE001 - page without a live renderer
            self.inline_ai_answer.setPlainText(f"Could not read this page: {exc}")

    def _on_copilot_study_applied(self, _result=None):
        self._flash_status("Study material added ✓")
        self._notify_shell_changed()

    def _copilot_study(self):
        browser = self.current_browser()
        if browser is None:
            return
        if self._browser_is_private(browser):
            self.inline_ai_answer.setPlainText(
                "Private tab — study material is not generated or saved from private tabs."
            )
            self._flash_status("Private tab — Study Builder is not saved")
            return
        try:
            title = browser.title() or browser.url().toString() or "Current page"
            url = browser.url().toString()
        except Exception:
            title, url = "Current page", ""
        self.inline_ai_answer.setPlainText("Reading this page for Study Builder...")

        def done(raw):
            if getattr(self, "_closing", False):
                return
            data = {}
            if isinstance(raw, dict):
                data = raw
            elif isinstance(raw, str):
                try:
                    data = json.loads(raw)
                except (TypeError, ValueError):
                    data = {}
            text = str(data.get("text") or "")
            selection = str(data.get("selection") or "")
            if not text and not selection:
                self.inline_ai_answer.setPlainText(
                    "No readable text was captured. Password pages are skipped; try selecting text or paste it in Study Builder."
                )
                return
            from litebrowser.ui.dialogs.study_builder_dialog import StudyBuilderDialog

            source = {
                "page_title": title,
                "page_url": url,
                "page_text": text,
                "selection": selection,
            }
            dialog = StudyBuilderDialog(
                self.base_dir,
                source=source,
                parent=self,
                on_applied=self._on_copilot_study_applied,
            )
            dialog.exec_()
            if self.inline_ai_answer.toPlainText().startswith("Reading this page for Study Builder"):
                self.inline_ai_answer.setPlainText("Study Builder closed. Nothing is saved until you approve items.")

        try:
            browser.page().runJavaScript(_COPILOT_STUDY_JS, done)
        except Exception as exc:  # noqa: BLE001 - page without a live renderer
            self.inline_ai_answer.setPlainText(f"Could not read this page: {exc}")

    def _copilot_agent(self):
        from litebrowser.ui.browser_agent_controller import BrowserAgentController
        from litebrowser.ui.dialogs.browser_agent_dialog import BrowserAgentDialog

        controller = BrowserAgentController(self.base_dir, self, parent=self)
        dialog = BrowserAgentDialog(self.base_dir, controller, self)
        dialog.exec_()
        self._notify_shell_changed()

    def _copilot_digest_tabs(self):
        from litebrowser.ui.dialogs.tab_digest_dialog import TabDigestDialog

        manager = getattr(self, "tab_manager", None)
        browsers = list(getattr(manager, "browsers", []) or [])
        tab_list = getattr(manager, "tab_list", None)
        tabs = []
        for row, browser in enumerate(browsers):
            item = tab_list.item(row) if tab_list is not None and row < tab_list.count() else None
            meta = dict(item.data(TAB_META_ROLE) or {}) if item is not None else {}
            if meta.get("hibernated") or browser is None:
                continue
            try:
                url = meta.get("url") or browser.url().toString()
                title = meta.get("title") or browser.title() or url or "Untitled tab"
            except Exception:
                url = meta.get("url") or ""
                title = meta.get("title") or "Untitled tab"
            if not url:
                continue
            private = bool(meta.get("incognito")) or self._browser_is_private(browser)
            tabs.append({"title": title, "url": url, "browser": browser, "private": private})
        if not tabs:
            self._flash_status("Open a few web tabs first, then build a digest")
            return
        dialog = TabDigestDialog(
            self.base_dir,
            tabs=tabs,
            parent=self,
            on_saved=lambda _note: self._notify_shell_changed(),
        )
        dialog.exec_()

    def _copilot_save_offline(self):
        saved = self.save_current_page_offline()
        if saved:
            self.inline_ai_answer.setPlainText(
                "Saving offline snapshot... it will appear in Library → Pages and Search → Offline snapshots."
            )

    def _open_memory_url(self, url: str):
        target = str(url or "").strip()
        if not target:
            return
        manager = getattr(self, "tab_manager", None)
        if manager is not None and hasattr(manager, "add_tab"):
            manager.add_tab(QUrl(target), "Reading memory", is_active=True)
            self._flash_status("Opened remembered page")

    def _on_memory_changed(self):
        self._refresh_copilot_status()
        self._notify_shell_changed()

    def _copilot_open_memory(self):
        from litebrowser.ui.dialogs.memory_dialog import MemoryDialog

        dialog = MemoryDialog(
            self.base_dir,
            self,
            on_open_url=self._open_memory_url,
            on_changed=self._on_memory_changed,
        )
        dialog.exec_()
        self._refresh_copilot_status()

    def _schedule_memory_capture(self, browser=None):
        target = browser if browser is not None else self.current_browser()
        if target is None:
            return
        if self._browser_is_private(target):
            self._refresh_copilot_status()
            return
        if not reading_memory_service.is_memory_enabled(self.base_dir):
            self._refresh_copilot_status()
            return
        try:
            url = target.url().toString()
            title = target.title() or url
        except Exception:
            return
        if not reading_memory_service.is_rememberable_url(url):
            self._refresh_copilot_status()
            return
        timer = getattr(self, "_memory_capture_timer", None)
        if timer is None:
            parent = self if isinstance(self, QtCore.QObject) else None
            timer = QTimer(parent)
            timer.setSingleShot(True)
            timer.timeout.connect(self._capture_memory_now)
            self._memory_capture_timer = timer
        self._memory_pending = (target, url, title)
        timer.start(2200)

    def _capture_memory_now(self):
        pending = getattr(self, "_memory_pending", None)
        self._memory_pending = None
        if not pending or getattr(self, "_closing", False):
            return
        target, url, title = pending
        if self._browser_is_private(target):
            return
        try:
            if target.url().toString() != url:
                return
        except Exception:
            return
        if not reading_memory_service.is_rememberable_url(url):
            return

        def done(raw):
            if getattr(self, "_closing", False):
                return
            try:
                if target.url().toString() != url:
                    return
                private = self._browser_is_private(target)
            except Exception:
                return
            if not isinstance(raw, str) or not raw.strip():
                self._refresh_copilot_status()
                return
            try:
                record = reading_memory_service.remember_page(
                    self.base_dir, url, title, raw, private=private
                )
            except Exception as exc:  # noqa: BLE001 - storage failure must not abort the GUI
                _log.debug("could not remember the current page: %s", exc)
                self._refresh_copilot_status()
                return
            if record is not None:
                self._refresh_copilot_status()
                shell = self._host_shell()
                library = getattr(shell, "library_page", None)
                if library is not None and library.isVisible() and hasattr(library, "refresh"):
                    try:
                        library.refresh()
                    except Exception as exc:  # noqa: BLE001 - background indexing must not break browsing
                        _log.debug("could not refresh the Library after remembering a page: %s", exc)

        try:
            target.page().runJavaScript(reading_memory_service.MEMORY_CAPTURE_JS, done)
        except Exception:
            self._refresh_copilot_status()
