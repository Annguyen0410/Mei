"""Inline AI context, page capture, and vault selection (R4 extraction).

Moved verbatim; ``SearchWindow`` mixes these in, so the public API is unchanged.
"""
import time

from litebrowser.qt import QtWidgets

QApplication = QtWidgets.QApplication
QDialog = QtWidgets.QDialog
QFileDialog = QtWidgets.QFileDialog
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QTextEdit = QtWidgets.QTextEdit
QVBoxLayout = QtWidgets.QVBoxLayout

from litebrowser.services import (page_monitor, personal_service)


class AiContextMixin:
    """Ask-AI / inline AI, page capture, text extraction, vault selection."""

    def ask_ai_about_current_page(self):
        browser = self.current_browser()
        if not browser:
            return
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
