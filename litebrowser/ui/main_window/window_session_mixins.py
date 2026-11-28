"""Session, tab-set, and window lifecycle mixins for the main window (R4 extraction).

Moved verbatim; ``SearchWindow`` mixes these in, so the public API is unchanged.
"""
import time

from litebrowser.browser.tab_manager import (
    TAB_GROUP_COLOR_ROLE,
    TAB_GROUP_ROLE,
    TAB_META_ROLE,
    TAB_PINNED_ROLE,
)
from litebrowser.qt import QtCore, QtWidgets

Qt = QtCore.Qt
QTimer = QtCore.QTimer
QUrl = QtCore.QUrl
Qt = QtCore.Qt
QApplication = QtWidgets.QApplication
QInputDialog = QtWidgets.QInputDialog
QMessageBox = QtWidgets.QMessageBox

from litebrowser.services import (tab_sets, workspace_manager)
from litebrowser.core import prefs
from litebrowser.ui.personal_support import (_log)


class SessionMixin:
    """Session persistence, tab sets, and closed-window memory."""

    def _autosave_session(self):
        if getattr(self, "_closing", False):
            self._session_autosave_timer.stop()
            return
        try:
            current = self.current_browser()
            tabs = []
            for i, browser in enumerate(self.browsers):
                payload = self._tab_state_payload(i, browser, current)
                if payload:
                    tabs.append(payload)
            prefs.session_state_save(self.base_dir, {"tabs": tabs}, window_slot=self._session_slot())
        except Exception as exc:
            _log.warning("session auto-save failed: %s", exc)

    def _session_slot(self):
        return self._window_slot_hint if self._window_slot_hint in ("primary", "secondary") else None

    def persist_state(self):
        prefs.session_state_save(self.base_dir, {"tabs": self.get_current_tab_state()}, window_slot=self._session_slot())
        self._auto_save_tab_set()
        return True

    def shutdown(self):
        if self._closing:
            return
        self._closing = True
        for timer in self.findChildren(QTimer):
            timer.stop()
        self._executor.shutdown(wait=False, cancel_futures=True)
        QApplication.instance().removeEventFilter(self)

    def remember_closed_tab(self, metadata):
        if bool((metadata or {}).get("incognito")):
            return
        state = prefs.session_state_load(self.base_dir)
        recently_closed = state.get("recently_closed", [])
        entry = {
            "kind": metadata.get("kind", "tab"),
            "url": metadata.get("url", ""),
            "title": metadata.get("title", ""),
            "icon": metadata.get("icon", ""),
            "hibernated": bool(metadata.get("hibernated", True)),
            "pinned": bool(metadata.get("pinned")),
            "workspace_id": metadata.get("workspace_id") or metadata.get("workspace") or self.current_workspace_id,
        }
        if entry["url"]:
            recently_closed = [item for item in recently_closed if item.get("url") != entry["url"]]
            recently_closed.insert(0, entry)
            state["recently_closed"] = recently_closed[:50]
            prefs.session_state_save(self.base_dir, state)

    def reopen_closed_tab(self):
        """Reopen the most recently closed tab (or window) via Ctrl+Shift+T.

        Consumes the last ``kind == "tab"`` entry in the session's recently-closed
        list so an empty history produces a clear message instead of silently doing
        nothing. Windows (multi-tab) are surfaced through the History panel.
        """
        state = prefs.session_state_load(self.base_dir)
        recently_closed = state.get("recently_closed", [])
        tab_index = next((i for i, e in enumerate(recently_closed) if e.get("kind") == "tab" and e.get("url")), None)
        if tab_index is None:
            QMessageBox.information(self, "Reopen Closed Tab", "No recently closed tab to reopen.")
            return
        entry = recently_closed.pop(tab_index)
        state["recently_closed"] = recently_closed
        prefs.session_state_save(self.base_dir, state)
        url = entry.get("url", "")
        if not url:
            return
        self.tab_manager.add_tab(
            QUrl(url),
            entry.get("title") or "Reopened",
            is_active=True,
            session_data=entry,
        )
        # add_tab already inserts + selects the row; the panel switch re-applies
        # the workspace filter so the restored tab is visible. (There is no
        # ``SearchWindow.refresh`` — the old call here raised AttributeError.)
        self.switch_to_browser_panel()

    def reopen_closed_window(self):
        """Reopen the most recently closed multi-tab window (from session state)."""
        state = prefs.session_state_load(self.base_dir)
        recently_closed = state.get("recently_closed", [])
        window_index = next(
            (i for i, entry in enumerate(recently_closed) if entry.get("kind") == "window" and entry.get("tabs")),
            None,
        )
        if window_index is None:
            QMessageBox.information(self, "Reopen Closed Window", "No recently closed window to reopen.")
            return
        entry = recently_closed.pop(window_index)
        state["recently_closed"] = recently_closed
        prefs.session_state_save(self.base_dir, state)
        tabs = [tab for tab in entry.get("tabs", []) if tab.get("url")]
        if not tabs:
            return
        self.tab_manager.begin_batch()
        try:
            for tab in tabs:
                self.tab_manager.add_tab(
                    QUrl(tab.get("url")),
                    tab.get("title") or "Reopened",
                    is_active=bool(tab.get("active")),
                    session_data=tab,
                )
        finally:
            self.tab_manager.end_batch()
        self.switch_to_browser_panel()

    def remember_closed_window(self, tabs):
        tabs = [dict(tab) for tab in (tabs or []) if tab.get("url")]
        if len(tabs) < 2:
            return
        state = prefs.session_state_load(self.base_dir)
        recently_closed = state.get("recently_closed", [])
        entry = {
            "kind": "window",
            "title": f"Window with {len(tabs)} tabs",
            "tabs": tabs,
        }
        recently_closed.insert(0, entry)
        state["recently_closed"] = recently_closed[:30]
        prefs.session_state_save(self.base_dir, state)

    def _tab_state_payload(self, index, browser, active_browser):
        item = self.tab_list.item(index)
        meta = dict(item.data(TAB_META_ROLE) or {}) if item else {}
        if bool(meta.get("incognito")):
            return None
        if browser is not None:
            try:
                if browser.property("is_incognito") or browser.page().profile().isOffTheRecord():
                    return None
            except Exception:
                # Never persist a page when its private state cannot be verified.
                return None
        url = meta.get("url", "")
        if browser is not None:
            try:
                live_url = browser.url().toString()
                if live_url and live_url != "about:blank":
                    url = live_url
                elif not url:
                    pending = browser.property("pending_url")
                    if pending:
                        url = pending.toString()
            except Exception as exc:
                _log.debug("live tab URL unreadable for session state: %s", exc)
        if not url or url in ("about:blank", "about:newtab"):
            return None
        workspace_id = item.data(Qt.UserRole + workspace_manager.WORKSPACE_ROLE) if item else self.current_workspace_id
        hibernated = bool(meta.get("hibernated"))
        if browser is not None:
            try:
                hibernated = bool(browser.property("hibernated"))
            except Exception as exc:
                _log.debug("tab hibernation flag unreadable for session state: %s", exc)
        return {
            "kind": "tab",
            "url": url,
            "title": meta.get("title") or (browser.title() if browser is not None else "") or url,
            "icon": meta.get("icon", ""),
            "hibernated": hibernated,
            "active": (browser is active_browser),
            "pinned": bool(item.data(TAB_PINNED_ROLE)) if item else False,
            "workspace_id": workspace_id or self.current_workspace_id,
            "group": (item.data(TAB_GROUP_ROLE) or "") if item else "",
            "group_color": (item.data(TAB_GROUP_COLOR_ROLE) or "") if item else "",
        }

    def closeEvent(self, event):
        if self._closing:
            event.accept()
            return
        try:
            tabs = []
            current = self.current_browser()
            for i, browser in enumerate(self.browsers):
                payload = self._tab_state_payload(i, browser, current)
                if payload:
                    tabs.append(payload)
            prefs.session_state_save(self.base_dir, {"tabs": tabs}, window_slot=self._session_slot())
            # "Reopen Closed Window" must not offer the session that is live at
            # app exit (v6.4 recorded it on every quit). Only remember the
            # window when another shell window is still open, i.e. the user
            # closed one of the two browser windows.
            other_visible = 0
            for w in QApplication.topLevelWidgets():
                if w is not self and w.isVisible() and w.inherits("QMainWindow") and w.windowTitle():
                    other_visible += 1
            if other_visible > 0:
                self.remember_closed_window(tabs)
            # Auto snapshot tab set (listtab)
            self._auto_save_tab_set()
        except Exception as exc:
            _log.warning("session state could not be saved on close: %s", exc)
        finally:
            self.shutdown()
            event.accept()

    def get_current_tab_state(self):
        tabs = []
        current = self.current_browser()
        for i, b in enumerate(self.browsers):
            # Incognito pages must never leak into persistent saved collections.
            try:
                if b is not None and b.page().profile().isOffTheRecord():
                    continue
            except Exception:
                # If privacy state cannot be proven, exclude the tab.
                continue
            payload = self._tab_state_payload(i, b, current)
            if payload:
                tabs.append(payload)
        return tabs

    def _auto_save_tab_set(self):
        tabs = self.get_current_tab_state()
        if not tabs:
            return
        title = time.strftime("Search auto %Y-%m-%d %H:%M")
        try:
            tab_sets.add_tab_set(self.base_dir, "search", title, tabs)
        except Exception as exc:
            _log.warning("could not auto-save the search tab set: %s", exc)

    def save_current_tab_set(self):
        tabs = self.get_current_tab_state()
        if not tabs:
            QMessageBox.information(self, "Tab set", "No tabs to save.")
            return
        default = time.strftime("Search manual %Y-%m-%d %H:%M")
        name, ok = QInputDialog.getText(self, "Save Current Tab Set", "Tab set name:", text=default)
        if not ok:
            return
        try:
            tab_sets.add_tab_set(self.base_dir, "search", name or default, tabs)
            QMessageBox.information(self, "Tab set", "Current tab set saved.")
        except Exception as e:
            QMessageBox.warning(self, "Tab set", "Could not save tab set:\n%s" % (str(e),))

    def save_tab_set_named(self, name=None):
        """Save the current workspace's tabs under a name without prompting.
        Used by the ``/save-tabs`` omnibar macro."""
        tabs = self.get_current_tab_state()
        if not tabs:
            QMessageBox.information(self, "Tab set", "No tabs to save.")
            return
        default = time.strftime("Search manual %Y-%m-%d %H:%M")
        title = (name or default).strip() or default
        try:
            tab_sets.add_tab_set(self.base_dir, "search", title, tabs)
            QMessageBox.information(self, "Tab set", f"Saved tab set \"{title}\" ({len(tabs)} tabs).")
        except Exception as e:
            QMessageBox.warning(self, "Tab set", "Could not save tab set:\n%s" % (str(e),))

    def restore_tab_set(self, set_id, mode="merge"):
        """Open a saved tab collection. Tabs reopen in a hibernated state so
        restoring a large research session stays cheap until you select a tab.
        Replace only closes this browser workspace after an explicit UI choice."""
        data = tab_sets.get_tab_set(self.base_dir, set_id)
        if not data:
            QMessageBox.warning(self, "Tab set", "Tab set not found.")
            return
        if data.get("kind") == "workspace":
            tab_sets.set_active_research_workspace(self.base_dir, data["id"])
        tabs = [tab for tab in data.get("tabs", []) if tab.get("url")]
        if not tabs:
            QMessageBox.information(self, "Tab set", "This tab set is empty.")
            return
        if mode == "replace":
            ws_role = Qt.UserRole + workspace_manager.WORKSPACE_ROLE
            rows = [
                i for i in range(self.tab_list.count())
                if self.tab_list.item(i) and self.tab_list.item(i).data(ws_role) == self.current_workspace_id
            ]
            for index in reversed(rows):
                item = self.tab_list.item(index)
                if item and item.data(TAB_PINNED_ROLE):
                    self.tab_manager.set_tab_pinned(index, False)
                self.tab_manager.close_tab(index)
        self.tab_manager.begin_batch()
        try:
            for tab in tabs:
                session_data = dict(tab)
                session_data["workspace_id"] = self.current_workspace_id
                self.tab_manager.add_tab(
                    QUrl(tab.get("url")),
                    tab.get("title") or "Tab",
                    is_active=bool(tab.get("active")),
                    session_data=session_data,
                )
        finally:
            self.tab_manager.end_batch()
        self.switch_to_browser_panel()
        QMessageBox.information(
            self,
            "Tab set",
            "Opened %d tab(s) from \"%s\"." % (len(tabs), data.get("title", "")),
        )

    def group_tabs_by_domain(self):
        """Label every tab in this workspace with a domain-based group.

        The label is stored in tab metadata so it survives hibernation and can
        be filtered with ``group:domain`` in the tab search. Returns a
        ``{group: count}`` mapping.
        """
        from urllib.parse import urlparse
        ws_role = Qt.UserRole + workspace_manager.WORKSPACE_ROLE
        counts = {}
        for i in range(self.tab_list.count()):
            item = self.tab_list.item(i)
            if not item or item.data(ws_role) != self.current_workspace_id:
                continue
            metadata = dict(item.data(TAB_META_ROLE) or {})
            url = metadata.get("url") or ""
            host = ""
            if url.startswith("http"):
                host = (urlparse(url).netloc or "").lower()
                host = host.removeprefix("www.")
            group = host or "ungrouped"
            metadata["group"] = group
            item.setData(TAB_META_ROLE, metadata)
            counts[group] = counts.get(group, 0) + 1
        return counts

    def group_tabs_action(self):
        counts = self.group_tabs_by_domain()
        if not counts:
            QMessageBox.information(self, "Tab groups", "No tabs to group.")
            return
        lines = "\n".join(
            "%s: %d tab(s)" % (domain, count)
            for domain, count in sorted(counts.items(), key=lambda kv: -kv[1])
        )
        QMessageBox.information(
            self,
            "Tab groups",
            "Tabs grouped by domain:\n\n%s\n\nFilter with: group:domain (e.g. group:youtube.com)" % lines,
        )
