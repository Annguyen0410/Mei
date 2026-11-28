"""Tab, workspace, and sidebar panel mixins for the main window (R4 extraction).

Moved verbatim; ``SearchWindow`` mixes these in, so the public API is unchanged.
"""
import os
import time
import uuid

from litebrowser.browser import new_tab_page
from litebrowser.browser.tab_manager import (
    TAB_GROUP_COLLAPSED_ROLE,
    TAB_GROUP_ROLE,
    TAB_META_ROLE,
    TAB_PINNED_ROLE,
)
from litebrowser.qt import QtCore, QtWidgets

Qt = QtCore.Qt
QUrl = QtCore.QUrl
Qt = QtCore.Qt
QApplication = QtWidgets.QApplication
QInputDialog = QtWidgets.QInputDialog
QMenu = QtWidgets.QMenu
QMessageBox = QtWidgets.QMessageBox
QTreeWidgetItem = QtWidgets.QTreeWidgetItem

from litebrowser.services import (life_service, workspace_manager)
from litebrowser.core import prefs
from litebrowser.ui.personal_support import (_log)


class TabsMixin:
    """Tab/workspace management and the sidebar panels."""

    def get_new_tab_html(self):
        engine = prefs.get_search_engine(self.base_dir)
        # The page must open in the mode the shell is showing right now: with auto
        # day/night on, using the stored name opened a bright daytime speed dial
        # inside a dark window.
        mode = prefs.resolved_auto_theme(self.base_dir)
        accent = prefs.get_accent(self.base_dir)
        # build_new_tab_html re-reads history + bookmarks and formats ~30 KB of
        # HTML per tab open; cache it briefly so rapid tab creation stays snappy.
        cache = getattr(self, "_new_tab_html_cache", None)
        key = (engine, mode, accent)
        now = time.time()
        if cache and cache[0] == key and (now - cache[1]) < 30.0:
            return cache[2]
        html = new_tab_page.build_new_tab_html(
            self.base_dir,
            getattr(self, "app_dir", None),
            engine,
            mode=mode,
            accent=accent,
        )
        self._new_tab_html_cache = (key, now, html)
        return html

    def add_new_tab(self, qurl=None, label="New Tab", is_active=True, is_incognito=False):
        self.tab_manager.add_tab(qurl, label, is_active, is_incognito)
        self._apply_workspace_filter()

    def current_browser(self):
        return self.tab_manager.current_browser()

    def _on_change_tab(self, i):
        self.tab_manager.change_tab(i)

    def _refresh_workspace_combo(self):
        self.workspace_combo.blockSignals(True)
        self.workspace_combo.clear()
        for w in workspace_manager.get_workspaces_list(self.base_dir):
            self.workspace_combo.addItem(w["name"], w["id"])
        idx = self.workspace_combo.findData(self.current_workspace_id)
        if idx >= 0:
            self.workspace_combo.setCurrentIndex(idx)
        self.workspace_combo.blockSignals(False)

    def _on_workspace_changed(self, index):
        if index < 0:
            return
        ws_id = self.workspace_combo.currentData()
        if ws_id is None:
            return
        self.current_workspace_id = ws_id
        workspace_manager.set_current_id(self.base_dir, ws_id)
        self._apply_workspace_filter()

    def focus_tab_filter(self):
        """Open the tab desk and put keyboard focus straight into its filter."""
        if self.sidebar_collapsed:
            self._toggle_sidebar_collapse()
        self._switch_sidebar_panel(0)
        self.tab_filter.setFocus()
        self.tab_filter.selectAll()

    def _tab_url_at(self, index):
        item = self.tab_list.item(index)
        metadata = dict(item.data(TAB_META_ROLE) or {}) if item else {}
        url = metadata.get("url", "")
        browser = self.browsers[index] if 0 <= index < len(self.browsers) else None
        if browser is not None:
            try:
                live_url = browser.url().toString()
                if live_url and live_url != "about:blank":
                    url = live_url
            except Exception as exc:
                _log.debug("live tab URL unreadable: %s", exc)
        return (url or "").strip()

    def copy_workspace_urls(self):
        ws_role = Qt.UserRole + workspace_manager.WORKSPACE_ROLE
        urls = []
        for index in range(self.tab_list.count()):
            item = self.tab_list.item(index)
            if not item or item.data(ws_role) != self.current_workspace_id:
                continue
            url = self._tab_url_at(index)
            if url and url not in ("about:blank", "about:newtab"):
                urls.append(url)
        if not urls:
            QMessageBox.information(self, "Tab Center", "No page URLs in this workspace yet.")
            return
        QApplication.clipboard().setText("\n".join(urls))
        QMessageBox.information(self, "Tab Center", f"Copied {len(urls)} URLs.")

    def close_duplicate_tabs(self):
        """Close duplicate page URLs without touching the active or pinned tab."""
        ws_role = Qt.UserRole + workspace_manager.WORKSPACE_ROLE
        current_row = self.tab_list.currentRow()
        seen = set()
        if current_row >= 0:
            current_url = self._tab_url_at(current_row).split("#", 1)[0].rstrip("/").lower()
            if current_url:
                seen.add(current_url)
        duplicates = []
        for index in range(self.tab_list.count() - 1, -1, -1):
            if index == current_row:
                continue
            item = self.tab_list.item(index)
            if not item or item.data(ws_role) != self.current_workspace_id or item.data(TAB_PINNED_ROLE):
                continue
            normalized = self._tab_url_at(index).split("#", 1)[0].rstrip("/").lower()
            if not normalized or normalized in ("about:blank", "about:newtab"):
                continue
            if normalized in seen:
                duplicates.append(index)
            else:
                seen.add(normalized)
        for index in duplicates:
            self.tab_manager.close_tab(index)
        if duplicates:
            QMessageBox.information(self, "Tab Center", f"Closed {len(duplicates)} duplicate tabs.")
        else:
            QMessageBox.information(self, "Tab Center", "No duplicate URLs found in this workspace.")

    def _queue_tab_filter(self, _text=""):
        """Debounce filter work so a 400-tab workspace stays responsive while typing."""
        if hasattr(self, "_tab_filter_timer"):
            self._tab_filter_timer.start()

    def _tab_matches_filter(self, index, item, query):
        if not query:
            return True
        metadata = dict(item.data(TAB_META_ROLE) or {})
        browser = self.browsers[index] if 0 <= index < len(self.browsers) else None
        hibernated = bool(metadata.get("hibernated"))
        if browser is not None:
            try:
                hibernated = bool(browser.property("hibernated"))
            except Exception as exc:
                _log.debug("tab hibernation flag unreadable for filtering: %s", exc)
        title = (metadata.get("title") or "").lower()
        url = (metadata.get("url") or "").lower()
        widget = item.data(Qt.UserRole)
        if not title and widget:
            try:
                title = widget.text().lower()
            except Exception as exc:
                _log.debug("tab title unreadable for filtering: %s", exc)
        host = self._host_from_url(url)
        haystack = " ".join((title, url, host))
        for term in (part.strip().lower() for part in query.split() if part.strip()):
            if term in ("is:sleeping", "is:hibernated", "sleeping", "hibernated"):
                if not hibernated:
                    return False
            elif term in ("is:active", "active"):
                if hibernated:
                    return False
            elif term in ("is:pinned", "pinned"):
                if not bool(item.data(TAB_PINNED_ROLE)):
                    return False
            elif term.startswith("site:"):
                if term[5:] not in host:
                    return False
            elif term.startswith("group:"):
                if term[6:] not in (metadata.get("group") or "").lower():
                    return False
            elif term not in haystack:
                return False
        return True

    def _apply_tab_list_visibility(self):
        """Apply the current workspace and filter together; never let one undo the other."""
        ws_role = Qt.UserRole + workspace_manager.WORKSPACE_ROLE
        query = self.tab_filter.text().strip().lower() if hasattr(self, "tab_filter") else ""
        current_ws = self.current_workspace_id
        visible_rows = []
        # First pass: workspace + filter, as before.
        for i in range(self.tab_list.count()):
            item = self.tab_list.item(i)
            tab_ws = item.data(ws_role) if item else None
            if tab_ws is None:
                tab_ws = workspace_manager.PRIMARY_WORKSPACE_ID
            visible = bool(item and tab_ws == current_ws and self._tab_matches_filter(i, item, query))
            item.setHidden(not visible)
            if visible:
                visible_rows.append(i)
        # Second pass: folded groups hide their member rows (the currently
        # selected tab of a folded group stays visible — Chrome keeps the
        # active tab on screen too).
        collapsed_members = {}
        for i in visible_rows:
            item = self.tab_list.item(i)
            if item is None:
                continue
            group = item.data(TAB_GROUP_ROLE) or ""
            if group and bool(item.data(TAB_GROUP_COLLAPSED_ROLE)):
                if item is self.tab_list.currentItem():
                    continue  # active member of a folded group stays visible
                collapsed_members.setdefault(group, []).append(i)
        for _group, rows in collapsed_members.items():
            for i in rows:
                self.tab_list.item(i).setHidden(True)
                if i in visible_rows:
                    visible_rows.remove(i)
        current_row = self.tab_list.currentRow()
        if visible_rows and (current_row not in visible_rows):
            # Only auto-switch when the current tab was hidden by a *workspace*
            # change, not by typing in the filter: switching rows loads a whole
            # different page, which is jarring mid-search (v6.4 UX bug).
            if not query:
                self.tab_list.setCurrentRow(visible_rows[0])
        return visible_rows

    def _apply_workspace_filter(self):
        self._apply_tab_list_visibility()
        self.tab_manager.update_tab_count()

    def _switch_sidebar_panel(self, index):
        self.sidebar_stack.setCurrentIndex(index)
        self._lazy_panel_refresh(index)

    def _lazy_panel_refresh(self, panel_index, force=False):
        current = self.sidebar_stack.currentIndex()
        if current == 1 and (force or self.bookmarks_tree.topLevelItemCount() == 0):
            self._load_bookmarks_panel()
        elif current == 2 and (force or self.history_list.count() == 0):
            self._load_history_panel()
        elif current == 3 and (force or self.downloads_list.count() == 0):
            self._load_downloads_panel()
        elif current == 4:
            self._load_reading_list()

    def _load_reading_list(self):
        self.reading_list.clear()
        pages = life_service.load_saved_pages(self.base_dir)
        cont = life_service.continue_reading_page(self.base_dir)
        for p in pages:
            title = (p.get("title") or p.get("url", ""))[:50]
            pct = int(p.get("read_percent", 0) or 0)
            label = f"({pct}%) {title}" if pct else title
            if cont is not None and p.get("url") == cont.get("url"):
                label = "▶ " + label
            # UserRole now carries the clean URL; row text stays display-only.
            self.reading_list.addItem(label)
            self.reading_list.item(self.reading_list.count() - 1).setData(Qt.UserRole, p.get("url", ""))
        if not pages:
            self.reading_list.addItem("No saved pages yet. Use Page menu > Save to reading list.")

    def _on_reading_clicked(self, item):
        url = item.data(Qt.UserRole)
        if url:
            title = (item.text() or url)[:40]
            self.tab_manager.add_tab(QUrl(url), title, is_active=True)
            self._load_reading_list()

    def _add_to_reading_list(self):
        browser = self.current_browser()
        if not browser:
            return
        url = browser.url().toString()
        title = browser.title() or url
        life_service.add_saved_page(self.base_dir, title, url)
        self._load_reading_list()
        self._flash_status("Added to your reading list")

    def _filter_tab_list(self, text=""):
        self._apply_tab_list_visibility()
        self.tab_manager.update_tab_count()

    def _load_bookmarks_panel(self):
        self.bookmarks_tree.clear()
        folders = prefs.load_bookmark_folders(self.base_dir)
        folder_map = {f["id"]: f for f in folders}
        tree_folders = {}
        for f in folders:
            item = QTreeWidgetItem([f.get("name", "Unnamed")])
            item.setData(0, Qt.UserRole, ("folder", f["id"]))
            item.setIcon(0, self.style().standardIcon(type(self.style()).StandardPixmap.SP_DirIcon))
            tree_folders[f["id"]] = item
        for fid, item in tree_folders.items():
            parent_id = folder_map[fid].get("parent_id", "")
            if parent_id and parent_id in tree_folders:
                tree_folders[parent_id].addChild(item)
            else:
                self.bookmarks_tree.addTopLevelItem(item)
        for b in prefs.load_bookmarks(self.base_dir):
            title = (b.get("title") or "")[:40]
            url = (b.get("url") or "")[:60]
            bm_item = QTreeWidgetItem([f"{title}  {url}"])
            bm_item.setData(0, Qt.UserRole, ("bookmark", b.get("url", "")))
            bm_item.setIcon(0, self.style().standardIcon(type(self.style()).StandardPixmap.SP_FileIcon))
            folder_id = b.get("folder_id", "")
            if folder_id and folder_id in tree_folders:
                tree_folders[folder_id].addChild(bm_item)
            else:
                self.bookmarks_tree.addTopLevelItem(bm_item)
        self.bookmarks_tree.expandAll()
        if self.bookmarks_tree.topLevelItemCount() == 0:
            # Empty state instead of a blank panel. The row carries no UserRole
            # data and is not draggable, so the click / context-menu handlers
            # treat it as nothing at all.
            hint = QTreeWidgetItem(["No bookmarks yet — press Ctrl+D on a page to save it."])
            hint.setFlags(Qt.ItemIsEnabled)
            self.bookmarks_tree.addTopLevelItem(hint)

    def _add_bookmark_folder(self):
        name, ok = QInputDialog.getText(self, "Bookmark folder", "Folder name:")
        if ok and name.strip():
            folders = prefs.load_bookmark_folders(self.base_dir)
            fid = "folder_" + uuid.uuid4().hex[:8]
            current_item = self.bookmarks_tree.currentItem()
            parent_id = ""
            if current_item:
                kind, data = current_item.data(0, Qt.UserRole) or ("", "")
                if kind == "folder":
                    parent_id = data
            folders.append({"id": fid, "name": name.strip(), "parent_id": parent_id})
            prefs.save_bookmark_folders(self.base_dir, folders)
            self._load_bookmarks_panel()

    def _show_bookmark_context_menu(self, pos):
        item = self.bookmarks_tree.itemAt(pos)
        menu = QMenu(self)  # parented: inherits the shell theme QSS
        add_folder_action = menu.addAction("+ Add subfolder" if item else "+ Add folder")
        add_bm_action = menu.addAction("+ Add bookmark here")
        menu.addSeparator()
        rename_action = None
        delete_action = None
        if item:
            kind, data = item.data(0, Qt.UserRole) or ("", "")
            if kind == "folder":
                rename_action = menu.addAction("Rename folder")
                delete_action = menu.addAction("Delete folder")
            else:
                delete_action = menu.addAction("Delete bookmark")
        action = menu.exec_(self.bookmarks_tree.viewport().mapToGlobal(pos))
        if action == add_folder_action:
            self._add_bookmark_folder()
        elif action == add_bm_action:
            self.save_bookmark()
        if delete_action and action == delete_action:
            kind, data = item.data(0, Qt.UserRole) or ("", "")
            if kind == "folder":
                folders = [f for f in prefs.load_bookmark_folders(self.base_dir) if f["id"] != data]
                bookmarks = [b for b in prefs.load_bookmarks(self.base_dir) if b.get("folder_id") != data]
                prefs.save_bookmark_folders(self.base_dir, folders)
                prefs.save_bookmarks(self.base_dir, bookmarks)
            else:
                bookmarks = [b for b in prefs.load_bookmarks(self.base_dir) if b.get("url") != data]
                prefs.save_bookmarks(self.base_dir, bookmarks)
            self._load_bookmarks_panel()
        if rename_action and action == rename_action:
            kind, data = item.data(0, Qt.UserRole) or ("", "")
            if kind == "folder":
                name, ok = QInputDialog.getText(self, "Rename", "New name:", text=item.text(0))
                if ok and name.strip():
                    folders = prefs.load_bookmark_folders(self.base_dir)
                    for f in folders:
                        if f["id"] == data:
                            f["name"] = name.strip()
                            break
                    prefs.save_bookmark_folders(self.base_dir, folders)
                    self._load_bookmarks_panel()

    def _load_history_panel(self):
        self.history_list.clear()
        session_state = prefs.session_state_load(self.base_dir)
        for item in session_state.get("recently_closed", [])[:12]:
            if item.get("kind") == "window":
                tabs = item.get("tabs", [])
                if not tabs:
                    continue
                title = item.get("title") or f"Window with {len(tabs)} tabs"
                self.history_list.addItem(f"[Recent] {title}")
                self.history_list.item(self.history_list.count() - 1).setData(Qt.UserRole, item)
                continue
            title = item.get("title") or item.get("url", "")
            url = item.get("url", "")
            if not url:
                continue
            self.history_list.addItem(f"[Recent] {title[:48]}")
            self.history_list.item(self.history_list.count() - 1).setData(Qt.UserRole, item)
        entries = prefs.load_history_entries(self.base_dir)
        entries.sort(key=lambda x: -x[0])
        seen = set()
        for _ts, url in entries[:100]:
            if url in seen or not url.startswith("http"):
                continue
            seen.add(url)
            short = url.replace("https://", "").replace("http://", "")[:55]
            self.history_list.addItem(short)
            self.history_list.item(self.history_list.count() - 1).setData(Qt.UserRole, url)
        if self.history_list.count() == 0:
            # Same empty-state treatment as the reading list, so a fresh profile
            # does not show five blank panels.
            self.history_list.addItem("No history yet — pages you open are listed here.")

    def _load_downloads_panel(self):
        from litebrowser.services import download_mgr
        self.downloads_list.clear()
        for i, d in enumerate(download_mgr.load_list(self.base_dir)):
            self.downloads_list.addItem(f"{d.get('status', '?')}  {d.get('filename', '')[:50]}")
            self.downloads_list.item(self.downloads_list.count() - 1).setData(Qt.UserRole, (i, d.get("path", "")))
        if self.downloads_list.count() == 0:
            self.downloads_list.addItem("No downloads yet — files you save appear here.")

    def _on_bookmark_clicked(self, item):
        kind, data = item.data(0, Qt.UserRole) or ("", "")
        if kind == "bookmark" and data:
            self.tab_manager.add_tab(QUrl(data), item.text(0)[:30], is_active=True)

    def _on_history_clicked(self, item):
        data = item.data(Qt.UserRole)
        if isinstance(data, dict) and data.get("kind") == "window":
            tabs = data.get("tabs", [])
            if not tabs:
                return
            for idx, tab in enumerate(tabs):
                url = tab.get("url", "")
                if not url:
                    continue
                self.tab_manager.add_tab(QUrl(url), tab.get("title") or "Loading...", is_active=(idx == 0), session_data=tab)
            return
        if isinstance(data, dict):
            url = data.get("url", "")
        else:
            url = data
        if url:
            self.tab_manager.add_tab(QUrl(url), item.text()[:30], is_active=True, session_data=(data if isinstance(data, dict) else None))

    def _on_download_clicked(self, item):
        data = item.data(Qt.UserRole)
        if data and isinstance(data, (list, tuple)) and len(data) >= 2:
            path = data[1]
            if path and os.path.exists(path):
                try:
                    os.startfile(path)
                except Exception as exc:
                    _log.warning("could not open the downloaded file: %s", exc)
