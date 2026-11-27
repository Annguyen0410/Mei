"""AI quick-ask wiring for the app shell (R4 extraction from ``app_shell``).

Moved verbatim; ``AppShell`` mixes this in, so every caller and patch site
sees the same methods on the same class.
"""
from litebrowser.services import history_service


class AiAskMixin:
    """The 'Ask AI from anywhere' path: scope selection, context, submission."""

    def _current_ai_scope_label(self):
        names = {
            "home": "Home overview",
            "browser": "Current browser page",
            "history": "History archive",
            "ai": "AI workspace",
            "personal": "Current personal page",
            "library": "Library results",
            "settings": "Settings profile",
        }
        current = next((name for name, index in self.workspace_index.items() if index == self.stack.currentIndex()), "home")
        return names.get(current, "Current workspace")

    def _current_ai_context(self):
        current = next((name for name, index in self.workspace_index.items() if index == self.stack.currentIndex()), "home")
        if current == "browser":
            browser = self.browser_page.current_browser()
            if browser:
                return (
                    "Current browser page",
                    f"Title: {browser.title()}\nURL: {browser.url().toString()}\nWorkspace: Browser",
                )
        if current == "personal":
            note_title = self.personal_page.lbl_note_title.text() if hasattr(self.personal_page, "lbl_note_title") else ""
            note_body = self.personal_page.note_editor.toPlainText()[:2000] if getattr(self.personal_page, "current_note_id", None) else ""
            if note_body.strip():
                return ("Current note", f"Title: {note_title}\n\n{note_body}")
            return ("Personal Hub", "Use Personal Hub context: tasks, notes, boards, calendar, files, and sites.")
        if current == "history":
            return ("History archive", f"Recent activity records: {len(history_service.list_activity(self.profile_dir)[:30])}")
        if current == "library":
            query = self.library_page.ed_search.text().strip()
            return ("Library", f"Current library query: {query}")
        return ("Workspace", f"Current workspace: {current}")

    def ask_ai_from_shell(self, scope: str = "current", question: str | None = None):
        prompt = (question if question is not None else self.ed_ai_quick.text()).strip()
        if not prompt:
            return
        if scope == "global":
            self._submit_ai_ask(prompt, "Whole profile", "")
            return
        context_label, context_text = self._current_ai_context()
        if self.insights.isVisible():
            # Insight AI is on: attach the FULL text of the page currently open
            # in the browser so the assistant can actually read the webpage.
            browser = self.browser_page.current_browser()
            if browser is not None and browser.page() is not None:
                self.lbl_assistant_scope.setText("Context: insights reading the browser page")

                def _on_page_text(text):
                    if self._closing:
                        return
                    page_text = (text or "").strip()
                    label, combined = context_label, context_text
                    if page_text:
                        title = browser.title() or browser.url().toString() or "Current page"
                        combined = (
                            f"{context_text}\n\n"
                            f"[Page open in browser: {title} — {browser.url().toString()} (full text)]\n"
                            f"{page_text[:12000]}"
                        )
                        label = f"{context_label} + browser page"
                    self._submit_ai_ask(prompt, label, combined)

                browser.page().runJavaScript(
                    "(function(){try{return (document.body && document.body.innerText) || '';}catch(e){return '';}})();",
                    _on_page_text,
                )
                return
        self._submit_ai_ask(prompt, context_label, context_text)

    def _submit_ai_ask(self, prompt: str, context_label: str, context_text: str):
        # If the AI workspace is passcode-locked and the user cancels the
        # unlock, the prompt must not be submitted anyway (v6.4 did).
        if not self.switch_workspace("ai"):
            return
        self.ai_page.ask_with_context(prompt, context_label, context_text)
        # Wire the assistant's reply back to the floating preview through the
        # ``query_finished`` signal so we never display a stale ``_last_answer``.
        if not getattr(self, "_ai_preview_wired", False):
            self.ai_page.query_finished.connect(self._on_ai_answer_ready_for_preview)
            self._ai_preview_wired = True

    def _on_ai_answer_ready_for_preview(self, future, _context_label, _provider_label=""):
        if self._closing or self._private_locked or future is not getattr(self.ai_page, "_active_query", None):
            return
        try:
            result = future.result()
        except Exception as exc:
            self.ai_preview.setText("AI request failed: %s" % (exc,))
            return
        answer = (result or {}).get("answer") or "No answer."
        self.ai_preview.setText(answer[:220])
