"""Omnibar, feature finder and command routing for the app shell (R4 extraction).

Moved verbatim; ``AppShell`` mixes this in, so every caller and patch site
sees the same methods on the same class.
"""
import time

from litebrowser.qt import QtCore, QtWidgets

Qt = QtCore.Qt
QPoint = QtCore.QPoint
QRect = QtCore.QRect
QMessageBox = QtWidgets.QMessageBox

from litebrowser.core import prefs
from litebrowser.core.log import get_logger
from litebrowser.services import life_service, personal_service
from litebrowser.ui import dialogs, theme

_log = get_logger("app_shell")


class OmnibarMixin:
    """What the user types routes through here: palette, feature finder, commands."""

    def _open_omnibar_feature_finder(self):
        """Search-icon click: focus the omnibar and show the full feature list
        so the user can type to filter or pick directly."""
        self.omnibar.setFocus()
        self.omnibar.selectAll()
        self._show_feature_popup(self.omnibar.text().strip())

    def _execute_shell_palette(self, entry: dict):
        """Run a palette result through the normal shell dispatch, so
        password-protected workspaces prompt for the passcode first (via
        switch_workspace) and then enter automatically."""
        kind = entry.get("kind")
        payload = entry.get("payload")
        try:
            if kind == "workspace":
                self.switch_workspace(payload)
            elif kind == "personal_page":
                if self.switch_workspace("personal"):
                    self.personal_page._switch_page(payload)
            elif kind == "site":
                self.switch_workspace("browser")
                self.browser_page.open_bundled_site(payload)
            elif kind == "hub":
                self.switch_workspace("browser")
                self.browser_page.open_project_hub()
            elif kind == "content":
                # A content row is already an ``open_library_item`` payload, so it
                # lands on the note / card / planner row itself.
                self.open_library_item(payload if isinstance(payload, dict) else {})
            elif kind == "action":
                self._run_palette_action(payload or "")
            elif kind == "command":
                cmd = payload or ""
                if cmd.endswith(" ") or cmd.startswith("/agent "):
                    self.omnibar.setText(cmd)
                    self.omnibar.setFocus()
                    self.omnibar.setCursorPosition(len(cmd))
                else:
                    self.omnibar.setText(cmd)
                    self.handle_omnibar()
        except Exception as exc:
            _log.warning("shell palette action failed: %s", exc)

    def _refresh_search_icon(self):
        """Re-paint the omnibar search glyph in the current theme accent."""
        try:
            from litebrowser.ui.icons import search_icon

            accent = theme.palette_tokens(prefs.resolved_auto_theme(self.profile_dir), prefs.get_accent(self.profile_dir))["ACCENT"]
            self._omnibar_search_action.setIcon(search_icon(accent))
        except Exception as exc:
            _log.debug("could not rebuild the search icon: %s", exc)

    def _on_omnibar_text_changed(self, text: str):
        """Typing in the omnibar drives the inline feature finder: every
        letter (not just a few) filters workspaces, personal pages, sites and
        commands. Slash-commands keep the existing QCompleter behaviour."""
        self._update_omnibar_hint(text)
        stripped = (text or "").strip()
        if not stripped or stripped.startswith("/"):
            self._hide_feature_popup()
            return
        self._show_feature_popup(stripped)

    def _on_omnibar_return(self):
        """Enter: if the feature popup is open and a row is selected, jump to
        that feature; otherwise the normal omnibar dispatch (web search /
        commands)."""
        if self._feature_popup.isVisible() and self._feature_popup.currentRow() >= 0:
            self._execute_feature_from_popup()
            return
        self.handle_omnibar()

    def _show_feature_popup(self, query: str):
        q = (query or "").strip().lower()
        feature_entries = self._get_feature_entries() if hasattr(self, "_get_feature_entries") else self._feature_entries
        if not feature_entries:
            self._hide_feature_popup()
            return
        from litebrowser.ui.dialogs.shell_palette import (
            add_feature_row,
            clear_feature_rows,
            search_entries,
        )

        clear_feature_rows(self._feature_popup)
        base = getattr(self, "profile_dir", None) or ""
        # Features first, then your own records: the same box that jumps to a
        # workspace also finds the note, card or deadline you half-remember.
        rows = search_entries(feature_entries, base, q)
        if not rows:
            self._hide_feature_popup()
            return
        visible = rows[:40]
        for entry in visible:
            item = add_feature_row(self._feature_popup, entry, base)
            item.setData(Qt.UserRole, entry)
        self._feature_popup.setCurrentRow(0)
        # Place it under the omnibar, same width, capped height (shell-local
        # coords: this is a plain child widget, not a top-level popup).
        top_left = self.omnibar.mapTo(self, QPoint(0, self.omnibar.height() + 3))
        width = max(320, self.omnibar.width())
        height = min(420, 44 + len(visible) * 34)
        self._feature_popup.setGeometry(QRect(top_left.x(), top_left.y(), width, height))
        if not self._feature_popup.isVisible():
            self._feature_popup.show()
            # Drop the finder into place instead of snapping it open.
            try:
                from litebrowser.ui import motion

                motion.rise(self._feature_popup, 6, transition="standard", base_dir=getattr(self, "profile_dir", None))
            except Exception:
                pass
        self._feature_popup.raise_()

    def _hide_feature_popup(self):
        if getattr(self, "_feature_popup", None) is not None and self._feature_popup.isVisible():
            self._feature_popup.hide()

    def _execute_feature_from_popup(self):
        """Run the highlighted feature row: clear the box (unless it was a
        slash command that still needs an argument) and dispatch through the
        normal shell path, which handles passcode-gated workspaces."""
        row = self._feature_popup.currentRow()
        if row < 0 or row >= self._feature_popup.count():
            self._hide_feature_popup()
            return
        # The entry dict is attached to the item when the row is built, so
        # execution does not depend on re-parsing the visible text.
        item = self._feature_popup.item(row)
        entry = item.data(Qt.UserRole) if item is not None else None
        self._hide_feature_popup()
        if not isinstance(entry, dict):
            return
        if entry.get("kind") != "command":
            self.omnibar.clear()
        self._execute_shell_palette(entry)

    def _update_omnibar_hint(self, text: str):
        parts = (text or "").strip().split(None, 1)
        command = parts[0].lower() if parts else ""
        hint = self._command_hints.get(command)
        if hint:
            self.lbl_status_context.setText(hint)
        elif parts:
            # Only clear when the user is typing a non-command query; keep the
            # last status line otherwise so it does not flicker on every edit.
            self.lbl_status_context.setText("Web search — press Enter")

    def _focus_omnibar(self):
        """Ctrl+K: focus AND select existing text so typing replaces it (the
        v6.4 binding left the caret mid-string with stale text selected)."""
        self.omnibar.setFocus()
        self.omnibar.selectAll()

    def _normalize_omnibar_cmd(self, text: str):
        return text.lower().strip()

    def _match_cmd(self, lowered: str, cmd: str) -> bool:
        """Exact command or command-with-argument; never a prefix of a longer
        command (v6.4: ``/brief`` also matched ``/briefcase``, ``/sync`` ate
        ``/syncfoo``)."""
        return lowered == cmd or lowered.startswith(cmd + " ")

    def handle_omnibar(self):
        try:
            text = (self.omnibar.text() or "").strip()
            if not text:
                return
            self._handle_omnibar_text(text)
        finally:
            # Always clear so the next Enter does not re-run the previous command —
            # otherwise typing ``/task buy milk /task ship report`` fires only once
            # and each following Return keeps re-submitting stale text.
            self.omnibar.clear()

    def _handle_omnibar_text(self, text: str):
        lowered = self._normalize_omnibar_cmd(text)
        private_commands = ("/task", "/note", "/capture", "/board", "/review", "/template", "/cafe", "/agent", "/export")
        if any(self._match_cmd(lowered, cmd) for cmd in private_commands):
            if not self.switch_workspace("personal"):
                return
        if lowered in ("/home", "/browser", "/history", "/ai", "/personal", "/library", "/settings"):
            self.switch_workspace(lowered[1:])
            return
        if lowered in ("/cql", "/cuc-quan-ly", "/cu", "/cuc", "/quanly", "/quan-ly"):
            self.switch_workspace("browser")
            self.browser_page.open_bundled_site("cucquanly")
            return
        if lowered in ("/linklumina", "/link", "/lum"):
            self.switch_workspace("browser")
            self.browser_page.open_bundled_site("linklumina")
            return
        if lowered in ("/mas", "/mahoraga", "/adapt"):
            self.switch_workspace("browser")
            self.browser_page.open_bundled_site("mas")
            return
        if lowered in ("/leaderboard", "/rank", "/world"):
            self.switch_workspace("browser")
            self.browser_page.open_bundled_site("worldleaderboard")
            return
        if lowered in ("/bimat", "/personalfrequency", "/personal-frequency"):
            self.switch_workspace("browser")
            self.browser_page.open_bundled_site("bimat")
            return
        if lowered in ("/boitoan", "/boi-toan", "/fortune"):
            self.switch_workspace("browser")
            self.browser_page.open_bundled_site("boitoan")
            return
        if lowered in ("/hub", "/chain", "/projects"):
            self.switch_workspace("browser")
            self.browser_page.open_project_hub()
            return
        if lowered in ("/guide", "/help"):
            dialogs.show_browser_control_center(self.browser_page)
            return
        if lowered == "/capture":
            self.open_quick_capture()
            return
        if lowered == "/ask" or lowered.startswith("/ask "):
            question = text[4:].strip() or "Summarize my current context"
            self.ask_ai_from_shell(scope="current", question=question)
            return
        if lowered == "/task" or lowered.startswith("/task "):
            title = text[5:].strip() or "Quick task"
            life_service.add_task(self.profile_dir, title)
            self._insight_cache = None
            self.refresh_shell()
            self.switch_workspace("personal")
            return
        if lowered == "/note" or lowered.startswith("/note "):
            raw_note = text[5:].strip()
            category = "General"
            title = raw_note or "Untitled note"
            body = ""
            if "|" in raw_note:
                parts = [part.strip() for part in raw_note.split("|")]
                if len(parts) >= 2:
                    category = parts[0] or "General"
                    title = parts[1] or "Untitled note"
                if len(parts) >= 3:
                    body = parts[2]
            elif "/" in raw_note:
                prefix, suffix = raw_note.split("/", 1)
                if prefix.strip() and suffix.strip():
                    category = prefix.strip()
                    title = suffix.strip()
            note = personal_service.create_note(
                self.profile_dir,
                title,
                body or f"# {title}\n\n",
                category=category,
            )
            self._insight_cache = None
            self.refresh_shell()
            self.switch_workspace("personal")
            self.personal_page.select_note(note["id"])
            return
        if lowered == "/board" or lowered.startswith("/board "):
            title = text[6:].strip() or "Idea board"
            life_service.add_board(self.profile_dir, title)
            self._insight_cache = None
            self.refresh_shell()
            self.switch_workspace("personal")
            return
        if self._match_cmd(lowered, "/brief"):
            from litebrowser.services import brief_service
            brief = brief_service.build_morning_brief(self.profile_dir)
            QMessageBox.information(self, "Morning Brief", brief_service.brief_text(brief))
            self.switch_workspace("home")
            return
        if self._match_cmd(lowered, "/flow"):
            from litebrowser.services import study_flow
            flow = study_flow.build_flow(self.profile_dir)
            lines = [f"{step['title']} — {step['detail']}" for step in flow["steps"]]
            lines.append("")
            lines.append(f"Next — {flow['next']['label']}")
            lines.append(flow["next"]["reason"])
            QMessageBox.information(self, "Study loop", "\n".join(lines))
            self.open_flow_step(flow["next"])
            return
        if lowered == "/agent" or lowered.startswith("/agent "):
            from litebrowser.services import agent_actions
            arg = text[len("/agent"):].strip()
            if arg == "summary" or arg.startswith("summary"):
                browser = self.current_browser_widget()
                tabs = browser.get_current_tab_state()
                note = agent_actions.summarize_tabs_to_note(self.profile_dir, tabs)
                self.switch_workspace("personal")
                self.personal_page.select_note(note["id"])
            elif arg == "tasks" or arg.startswith("tasks"):
                created = agent_actions.extract_tasks_from_text(self.profile_dir, arg[len("tasks"):].strip())
                self.switch_workspace("personal")
                QMessageBox.information(self, "Agent", "Created %d task(s)." % len(created))
            elif arg == "review" or arg.startswith("review"):
                content = agent_actions.weekly_review(self.profile_dir)
                note = personal_service.create_note(
                    self.profile_dir, "Weekly review %s" % time.strftime("%Y-%m-%d"), content, category="AI"
                )
                self.switch_workspace("personal")
                self.personal_page.select_note(note["id"])
            else:
                QMessageBox.information(
                    self, "Agent",
                    "Commands:\n/agent summary — digest open tabs into a note\n/agent tasks <a | b | c> — turn items into tasks\n/agent review — write a weekly review note",
                )
            return
        if self._match_cmd(lowered, "/sync"):
            endpoint = prefs.get_sync_endpoint(self.profile_dir)
            token = prefs.get_sync_token(self.profile_dir)
            # sync_now does two HTTP round-trips (up to ~30 s); never freeze
            # the GUI thread waiting on the network (v6.4 froze the shell).
            self.lbl_status_context.setText("Syncing...")
            self._executor.submit(self._sync_now_worker, self.profile_dir, endpoint, token)
            return
        if self._match_cmd(lowered, "/group-tabs"):
            self.switch_workspace("browser")
            self.browser_page.group_tabs_action()
            return
        if self._match_cmd(lowered, "/save-page"):
            browser = self.current_browser_widget().current_browser()
            if browser:
                life_service.add_saved_page(self.profile_dir, browser.title() or browser.url().toString(), browser.url().toString())
                self._insight_cache = None
                self.refresh_shell()
            return
        if self._match_cmd(lowered, "/freeze"):
            self.switch_workspace("browser")
            self.browser_page.tab_manager.optimize_memory()
            return
        if lowered == "/save-tabs" or lowered.startswith("/save-tabs "):
            name = text[len("/save-tabs"):].strip() or None
            self.switch_workspace("browser")
            self.browser_page.save_tab_set_named(name)
            return
        if lowered == "/summarize" or lowered.startswith("/summarize "):
            browser = self.current_browser_widget().current_browser()
            if not browser:
                return
            if self.insights.isVisible():
                # Insight AI is on: it already reads the whole browser page, so
                # asking for a summary needs no duplicate text grab.
                self.ask_ai_from_shell(scope="current", question="Briefly summarize this webpage.")
                return

            def _summarize_page(page_text):
                body = (page_text or "").strip()
                if not body:
                    QMessageBox.information(self, "Summarize", "No readable text on this page.")
                    return
                self.ask_ai_from_shell(
                    scope="current",
                    question="Briefly summarize this webpage:\n\n" + body[:6000],
                )

            browser.page().toPlainText(_summarize_page)
            return
        if lowered in ("/read", "/reading-list"):
            self.switch_workspace("browser")
            return
        if self._match_cmd(lowered, "/status"):
            from litebrowser.services import focus_service
            status = focus_service.focus_status(self.profile_dir)
            self._announce_focus(status)
            return
        if self._match_cmd(lowered, "/theme"):
            arg = text[len("/theme"):].strip().lower()
            if not arg:
                from litebrowser.ui.theme_art import pick_theme

                chosen = pick_theme(self, self.profile_dir)
                if not chosen:
                    return
                arg = chosen
            if arg in theme.PALETTES:
                prefs.set_shell_theme(self.profile_dir, arg)
                prefs.save_pref(self.profile_dir, "appearance_mode", "palette")
                self._qss_key = None  # force the QSS re-polish
                self.refresh_shell()
                self._flash_status(f"Theme: {theme.theme_display_name(arg)}")
            else:
                grouped = "\n".join(
                    f"{title}: {', '.join(mode for mode in sorted(theme.PALETTES) if theme.theme_group(mode) == group_id)}"
                    for group_id, title, _sub in theme.THEME_GROUPS
                )
                QMessageBox.warning(
                    self,
                    "Themes",
                    f"Unknown theme '{arg}'.\n\n{grouped}\n\nUsage: /theme matcha-day — or /theme with no name to browse.",
                )
            return
        if self._match_cmd(lowered, "/accent"):
            arg = text[len("/accent"):].strip().lower()
            if not arg:
                accents = ", ".join(sorted(theme.ACCENTS.keys()))
                QMessageBox.information(self, "Accents", f"Available accents:\n{accents}\n\nUsage: /accent matcha")
                return
            if theme.valid_accent(arg):
                prefs.set_accent(self.profile_dir, arg)
                self._qss_key = None
                self.refresh_shell()
                self._flash_status(f"Accent: {theme.accent_display_name(arg)}")
            else:
                QMessageBox.warning(self, "Accents", f"Unknown accent '{arg}'.\n\nAvailable: {', '.join(sorted(theme.ACCENTS.keys()))}")
            return
        if self._match_cmd(lowered, "/cafe"):
            from litebrowser.services import focus_service
            self.switch_workspace("personal")
            session = focus_service.focus_status(self.profile_dir)
            if session.get("running"):
                QMessageBox.information(
                    self, "Café Focus",
                    "A pour is running (%d min left). Use /focus N to start fresh, /status to poll." % (session.get("remaining", 0) // 60),
                )
            else:
                QMessageBox.information(
                    self, "Café Focus",
                    "Welcome to the café.\n/focus 25 — start a 25 min pour\n/status — check the timer\nRecent pours: %d" % len(focus_service.focus_journal(self.profile_dir)),
                )
            return
        if self._match_cmd(lowered, "/review"):
            self.switch_workspace("personal")
            self.personal_page._switch_page("review")
            return
        if self._match_cmd(lowered, "/routines"):
            dialogs.show_routines_dialog(self)
            return
        if self._match_cmd(lowered, "/export"):
            dialogs.show_export_dialog(self)
            return
        if self._match_cmd(lowered, "/template"):
            from litebrowser.services import note_templates

            arg = text[len("/template"):].strip().lower()
            if arg in ("daily", "day"):
                note = note_templates.create_daily_note(self.profile_dir)
            elif arg in ("weekly", "review"):
                note = note_templates.create_weekly_review(self.profile_dir)
            else:
                QMessageBox.information(
                    self, "Templates",
                    "Usage: /template daily   — today's plan (tasks, events, top sites)\n"
                    "/template weekly   — last-7-days review",
                )
                return
            self._insight_cache = None
            self.refresh_shell()
            self.switch_workspace("personal")
            self.personal_page.select_note(note["id"])
            return
        if lowered == "/focus" or lowered.startswith("/focus "):
            from litebrowser.services import focus_service
            raw = text[len("/focus"):].strip()
            minutes = 25
            label = ""
            for token in raw.split():
                if token.isdigit():
                    minutes = int(token)
                else:
                    label = (label + " " + token).strip()
            session = focus_service.start_focus(self.profile_dir, minutes=minutes, label=label)
            self._refresh_shield_state()
            self._insight_cache = None
            self.refresh_shell()
            QMessageBox.information(
                self, "Café Focus",
                "Pour started — %d min «%s».\nUse /status to check remaining time." % (minutes, session.get("label", "")),
            )
            return
        if text.startswith(("http://", "https://", "file://")) or (" " not in text and "." in text):
            self.switch_workspace("browser")
            self.browser_page.url_bar.setText(text)
            self.browser_page.navigate()
            return
        self.library_page.refresh(text)
        self.switch_workspace("library")

    def open_library_item(self, data: dict):
        kind = data.get("kind", "")
        if kind == "snapshot":
            self.open_offline_snapshot(data.get("id", ""))
            return
        if kind == "highlight":
            self.open_highlights_dialog()
            return
        if kind == "memory":
            from litebrowser.services import reading_memory_service

            record = reading_memory_service.get_memory_page(self.profile_dir, data.get("id", ""))
            url = (record or {}).get("url") or data.get("url") or ""
            if url:
                self._open_url_in_browser(url)
            return
        if kind == "research_workspace":
            if not self.switch_workspace("browser"):
                return
            self.browser_page.restore_tab_set(data.get("id", ""), mode="merge")
            return
        if kind in ("bookmark", "history", "download", "saved-page", "personal_site"):
            target = data.get("subtitle") or data.get("id") or data.get("target") or ""
            if target.startswith("http") or target.startswith("file://"):
                self.switch_workspace("browser")
                self.browser_page.url_bar.setText(target)
                self.browser_page.navigate()
                return
        if kind == "note":
            if not self.switch_workspace("personal"):
                return
            self.personal_page.select_note(data.get("id", ""))
            return
        if kind in ("task", "event", "board", "board-node"):
            if not self.switch_workspace("personal"):
                return
            self.personal_page.open_life_item(kind, data.get("id", ""))
            return
        if kind in ("planner-item", "planner-block", "planner-course"):
            if not self.switch_workspace("personal"):
                return
            if kind == "planner-item":
                self.personal_page.open_plan_item(data.get("id", ""))
            elif kind == "planner-block":
                self.personal_page.open_plan_block(data.get("id", ""))
            else:
                self.personal_page.open_plan_course(data.get("id", ""))
            return
        if kind == "flashcard":
            if not self.switch_workspace("personal"):
                return
            self.personal_page.open_flashcard(data.get("id", ""))
            return
        subtitle = data.get("subtitle", "")
        if subtitle.startswith("http"):
            self.switch_workspace("browser")
            self.browser_page.url_bar.setText(subtitle)
            self.browser_page.navigate()

    def open_flow_step(self, action: dict):
        """Route one loop recommendation to the surface that can run it.

        The loop names a step; the shell owns the workspace switch, the study
        session start and the note/card selection — the same wiring the Home
        strip, the ``/flow`` command and the brief's "next" line all use.
        """
        action = action if isinstance(action, dict) else {}
        step = action.get("step", "")
        if step == "study" and action.get("start") and action.get("id"):
            from litebrowser.services import personal_plan
            collection = "time_blocks" if action.get("kind") == "planner-block" else "items"
            if not any(row.get("id") == action["id"] for row in personal_plan.load_plan(self.profile_dir)[collection]):
                return
        if not self.switch_workspace("personal"):
            return
        if step == "study" and action.get("start") and action.get("id"):
            from litebrowser.services import study_session
            if action.get("kind") == "planner-block":
                session = study_session.start_for_block(
                    self.profile_dir, action["id"], action.get("minutes") or None
                )
            else:
                session = study_session.start_for_item(
                    self.profile_dir, action["id"], action.get("minutes") or None
                )
            if session is None:
                return
            self._insight_cache = None
            self.personal_page._switch_page("plan")
            self.personal_page.refresh_all()
            self._flash_status(f"Studying “{session.get('label', '')}”")
            return
        if step == "capture" and action.get("kind") == "note":
            self.personal_page.select_note(action.get("id", ""))
            return
        if step == "plan" and action.get("kind") == "task" and action.get("id"):
            # "Plan “Write lab report”" has to mean it: promote the inbox row now,
            # then open the plan on the row it became (the two stay linked).
            from litebrowser.services import study_flow
            item = study_flow.promote_task(self.profile_dir, action["id"])
            self._insight_cache = None
            self.personal_page._switch_page("plan")
            self.personal_page.refresh_all()
            if item is not None:
                self.personal_page.open_plan_item(item["id"])
            title = (item or {}).get("title") or action.get("label", "")
            self._flash_status(f"Planned “{title}”")
            return
        if step == "review":
            self.personal_page._switch_page("review")
            return
        # "plan" (and the running-pour "study" case) live on the planner page.
        self.personal_page._switch_page("plan")
