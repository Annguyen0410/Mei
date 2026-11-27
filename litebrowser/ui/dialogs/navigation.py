"""Dialog helpers for browser and shell."""
import os
import time

from PyQt5.QtCore import Qt, QTimer, QUrl
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
)

from litebrowser.core import prefs
from litebrowser.core.log import get_logger
from litebrowser.ui.dialogs.common import (
    _stylesheet,
    dialog_footer,
    ghost_button,
    icon_button,
    primary_button,
)


def show_workspace_dialog(parent):
    from litebrowser.services import workspace_manager
    base_dir = parent.base_dir
    dialog = QDialog(parent)
    dialog.setWindowTitle("Manage Workspaces")
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    list_widget = QListWidget()
    for w in workspace_manager.get_workspaces_list(base_dir):
        list_widget.addItem("%s (%s)" % (w["name"], w["id"]))
    layout.addWidget(list_widget)

    def add_ws():
        name, ok = QInputDialog.getText(dialog, "New workspace", "Workspace name:")
        if ok and name.strip():
            workspace_manager.add_workspace(base_dir, name.strip())
            list_widget.clear()
            for w in workspace_manager.get_workspaces_list(base_dir):
                list_widget.addItem("%s (%s)" % (w["name"], w["id"]))
            if hasattr(parent, "_refresh_workspace_combo"):
                parent._refresh_workspace_combo()
    def remove_ws():
        row = list_widget.currentRow()
        if row < 0:
            return
        wlist = workspace_manager.get_workspaces_list(base_dir)
        if row >= len(wlist):
            return
        w = wlist[row]
        if w["id"] in (workspace_manager.PRIMARY_WORKSPACE_ID, workspace_manager.SECONDARY_WORKSPACE_ID, "default"):
            QMessageBox.information(dialog, "Workspace", "Cannot delete the Default workspace.")
            return
        if QMessageBox.Yes != QMessageBox.question(dialog, "Delete?", "Delete workspace \"%s\"?" % w["name"], QMessageBox.Yes | QMessageBox.No, QMessageBox.No):
            return
        workspace_manager.remove_workspace(base_dir, w["id"])
        list_widget.takeItem(row)
        parent.current_workspace_id = workspace_manager.get_current_id(base_dir)
        if hasattr(parent, "_refresh_workspace_combo"):
            parent._refresh_workspace_combo()
        if hasattr(parent, "_apply_workspace_filter"):
            parent._apply_workspace_filter()
    def rename_ws():
        row = list_widget.currentRow()
        wlist = workspace_manager.get_workspaces_list(base_dir)
        if row < 0 or row >= len(wlist):
            return
        target = wlist[row]
        name, ok = QInputDialog.getText(
            dialog, "Rename workspace", "Workspace name:", text=target.get("name", "")
        )
        if not ok or not (name or "").strip():
            return
        if not workspace_manager.rename_workspace(base_dir, target["id"], name.strip()):
            return
        list_widget.item(row).setText("%s (%s)" % (name.strip(), target["id"]))
        # The combo and the tab filter both render these names, so both need a nudge.
        if hasattr(parent, "_refresh_workspace_combo"):
            parent._refresh_workspace_combo()
        if hasattr(parent, "_apply_workspace_filter"):
            parent._apply_workspace_filter()

    # Adding is the action; renaming and removing act on one selected row, so
    # double-click renames and the menu owns the rest.
    btn_add = primary_button("Add workspace")
    btn_add.clicked.connect(add_ws)
    list_widget.itemDoubleClicked.connect(lambda _item: rename_ws())
    dialog_footer(
        layout,
        primary=btn_add,
        menu=(
            ("Rename the selected workspace…", rename_ws),
            (None, None),
            ("🗑  Remove the selected workspace", remove_ws),
        ),
    )
    dialog.exec_()


def show_quick_switcher(parent):
    from PyQt5.QtGui import QKeySequence
    from PyQt5.QtWidgets import QShortcut
    base_dir = parent.base_dir
    dialog = QDialog(parent)
    dialog.setWindowTitle("Command Palette & Quick Switcher — Ctrl+Shift+K")
    dialog.setMinimumSize(500, 400)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    search_edit = QLineEdit()
    search_edit.setPlaceholderText("Search commands (⚡), tabs, bookmarks, history...")
    search_edit.setMinimumHeight(36)
    layout.addWidget(search_edit)
    list_widget = QListWidget()
    layout.addWidget(list_widget)
    results = []

    # Slash-command registry (single source of truth in core.commands): the
    # palette generates entries — argument-taking commands get a trailing
    # space so accepting one prefills the omnibar. The linked-site commands used
    # to be appended by hand here, which is exactly the drift the registry exists
    # to prevent.
    from litebrowser.core.commands import COMMANDS as _REGISTRY

    COMMANDS = tuple((cmd.completion(), cmd.description) for cmd in _REGISTRY)

    def build_results():
        q = search_edit.text().strip().lower()
        results.clear()
        list_widget.clear()
        # Commands first: typing '/' or any query matches both names and
        # descriptions, so the palette doubles as a command launcher.
        if q:
            for cmd, desc in COMMANDS:
                if q in cmd.lower() or q in desc.lower():
                    results.append(("command", None, f"{cmd} — {desc}", cmd))
        if hasattr(parent, "tab_manager") and hasattr(parent, "browsers"):
            for i in range(len(parent.browsers)):
                item = parent.tab_list.item(i) if i < parent.tab_list.count() else None
                if item and item.isHidden():
                    continue
                b = parent.browsers[i]
                title = b.title() or "Tab"
                url = b.url().toString()
                if not q or q in title.lower() or q in url.lower():
                    results.append(("tab", i, title, url))
        for bm in prefs.load_bookmarks(base_dir):
            title = bm.get("title", "") or bm.get("url", "")
            url = bm.get("url", "")
            if not q or q in title.lower() or q in url.lower():
                results.append(("bookmark", None, title, url))
        entries = prefs.load_history_entries(base_dir)
        entries.sort(key=lambda x: -x[0])
        seen = set()
        for _ts, url in entries[:80]:
            if url in seen or not url.startswith("http"):
                continue
            seen.add(url)
            short = url.replace("https://", "").replace("http://", "")[:50]
            if not q or q in url.lower() or q in short.lower():
                results.append(("history", None, short, url))
        for kind, _idx, title, url in results[:50]:
            if kind == "command":
                list_widget.addItem("⚡ %s" % (title[:70],))
            elif kind == "tab":
                list_widget.addItem("📑 %s" % (title[:60] or url[:40]))
            elif kind == "bookmark":
                list_widget.addItem("⭐ %s" % (title[:60] or url[:40]))
            else:
                list_widget.addItem("🕐 %s" % (title[:60] or url[:40]))
        if results:
            list_widget.setCurrentRow(0)

    def on_accept():
        row = list_widget.currentRow()
        if row < 0 or row >= len(results):
            dialog.accept()
            return
        r = results[row]
        kind, idx, title, url = r[0], r[1], r[2], r[3]
        dialog.accept()
        if kind == "command":
            # Commands that take an argument prefill the omnibar and wait for
            # the user's input; self-contained commands run immediately.
            if url.endswith(" ") or url.startswith("/agent "):
                parent.omnibar.setText(url)
                parent.omnibar.setFocus()
                parent.omnibar.setCursorPosition(len(url))
                return
            parent.omnibar.setText(url)
            parent.handle_omnibar()
            return
        if kind == "tab" and idx is not None:
            parent.tab_list.setCurrentRow(idx)
            return
        if url:
            parent.tab_manager.add_tab(QUrl(url), (title or url)[:40], is_active=True)

    # Debounce the rebuild: build_results parses the entire history file;
    # v6.4 did that on every keystroke.
    debounce = QTimer(dialog)
    debounce.setSingleShot(True)
    debounce.setInterval(200)
    debounce.timeout.connect(build_results)
    search_edit.textChanged.connect(lambda _t: debounce.start())
    list_widget.itemDoubleClicked.connect(on_accept)
    QShortcut(QKeySequence(Qt.Key_Return), dialog).activated.connect(on_accept)
    QShortcut(QKeySequence(Qt.Key_Enter), dialog).activated.connect(on_accept)
    build_results()
    search_edit.setFocus()
    dialog.exec_()


def show_routines_dialog(parent):
    """Create/remove daily routines: time + weekdays + omnibar/URL actions."""
    from litebrowser.services import routines_service

    base_dir = parent.base_dir
    dialog = QDialog(parent)
    dialog.setWindowTitle("Routines — automate your café")
    dialog.resize(600, 480)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(
        "Actions starting with / run as omnibar commands (e.g. /template daily); "
        "anything URL-like opens a background tab. Days: 0=Mon .. 6=Sun."
    ))
    list_widget = QListWidget()
    layout.addWidget(list_widget, 1)

    def refresh():
        list_widget.clear()
        routines = routines_service.load_routines(base_dir)
        if not routines:
            hint = QListWidgetItem("No routines yet — add one below (e.g. 07:30 · Mon-Fri · /template daily)")
            hint.setFlags(Qt.NoItemFlags)
            list_widget.addItem(hint)
            return
        for r in routines:
            days = ",".join(str(d) for d in r["days"]) or "every day"
            mark = "☑" if r["enabled"] else "☐"
            list_widget.addItem(f"{mark} {r['time']} · {r['name']} · [{days}] · {' | '.join(r['actions'])}")
            list_widget.item(list_widget.count() - 1).setData(Qt.UserRole, r["id"])

    def add_routine():
        name, ok = QInputDialog.getText(dialog, "New routine", "Name:")
        if not ok or not name.strip():
            return
        clock, ok = QInputDialog.getText(dialog, "Time", "Fire at (HH:MM):", text="07:30")
        if not ok:
            return
        days, ok = QInputDialog.getText(dialog, "Days", "Weekdays (0=Mon..6=Sun, comma-separated, empty = daily):", text="0,1,2,3,4")
        if not ok:
            return
        actions, ok = QInputDialog.getText(dialog, "Actions", "Actions separated by | (e.g. /template daily | school.edu):")
        if not ok:
            return
        day_list = [int(d) for d in days.replace(" ", "").split(",") if d.isdigit()]
        routines_service.add_routine(base_dir, name, clock, day_list, [a.strip() for a in actions.split("|")])
        refresh()

    def remove_routine():
        item = list_widget.currentItem()
        if not item or not item.data(Qt.UserRole):
            return
        routines_service.delete_routine(base_dir, item.data(Qt.UserRole))
        refresh()

    btn_add = primary_button("Add routine")
    btn_add.clicked.connect(add_routine)
    dialog_footer(
        layout,
        primary=btn_add,
        menu=(("🗑  Remove the selected routine", remove_routine),),
        close=dialog.accept,
    )
    refresh()
    dialog.exec_()


def show_export_dialog(parent):
    """Export center: notes -> Markdown zip or static HTML mini-site."""
    from litebrowser.services import export_service

    base_dir = parent.base_dir
    dialog = QDialog(parent)
    dialog.setWindowTitle("Export center")
    dialog.resize(480, 240)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    info = QLabel(
        "Bundle your SafeVault notes to share or archive.\n"
        "Both formats include every category; HTML is styled with your theme."
    )
    info.setObjectName("MutedLabel")
    info.setWordWrap(True)
    layout.addWidget(info)
    # The two formats are one verb with a choice of file type, not two actions
    # of equal weight: Markdown leads, HTML sits beside it.
    btn_md = primary_button("Export Markdown bundle (.zip)")
    btn_html = ghost_button("Export HTML mini-site (.zip)")
    dialog_footer(layout, primary=btn_md, secondary=(btn_html,), close=dialog.accept)

    def _do(kind: str):
        default = os.path.join(base_dir, f"mei-export-{kind}-{time.strftime('%Y%m%d')}.zip")
        path, _ = QFileDialog.getSaveFileName(dialog, "Export notes", default, "Zip (*.zip)")
        if not path:
            return
        try:
            if kind == "md":
                count = export_service.export_notes_md_zip(base_dir, path)
            else:
                count = export_service.export_notes_html(base_dir, path)
        except Exception as exc:
            QMessageBox.warning(dialog, "Export", f"Export failed: {exc}")
            return
        QMessageBox.information(dialog, "Export", f"Exported {count} notes to:\n{path}")

    btn_md.clicked.connect(lambda: _do("md"))
    btn_html.clicked.connect(lambda: _do("html"))
    dialog.exec_()


def show_feeds_dialog(parent):
    """RSS mini-reader: add/remove feeds, fetch on demand, open items in tabs."""
    from litebrowser.services import rss_service

    base_dir = parent.base_dir
    dialog = QDialog(parent)
    dialog.setWindowTitle("Feeds — read in the café")
    dialog.resize(620, 500)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    add_row = QHBoxLayout()
    ed_feed = QLineEdit()
    ed_feed.setPlaceholderText("Paste a feed or site URL (RSS/Atom)...")
    btn_add = ghost_button("Subscribe", "Start following this feed")
    add_row.addWidget(ed_feed, 1)
    add_row.addWidget(btn_add)
    layout.addLayout(add_row)
    list_widget = QListWidget()
    layout.addWidget(list_widget, 1)
    # Opening an article is the reason to be here; refreshing is a glyph next
    # to it and unsubscribing belongs to the feed row, so it lives in the menu.
    btn_refresh = icon_button("↻", "Fetch every subscribed feed now")
    btn_open = primary_button("Open selected")

    def refresh():
        list_widget.clear()
        feeds = rss_service.load_feeds(base_dir)
        if not feeds:
            hint = QListWidgetItem("No feeds yet — paste a URL above and Subscribe.")
            hint.setFlags(Qt.NoItemFlags)
            list_widget.addItem(hint)
            return
        for feed in feeds:
            head = QListWidgetItem(f"📰 {feed.get('title') or feed['url']}")
            head.setData(Qt.UserRole, ("feed", feed["url"]))
            head.setBackground(head.background())  # keep default
            list_widget.addItem(head)
            for item in feed.get("items", [])[:12]:
                row_item = QListWidgetItem("   " + (item.get("title") or "(untitled)"))
                row_item.setToolTip(item.get("summary", ""))
                row_item.setData(Qt.UserRole, ("item", item.get("url", "")))
                list_widget.addItem(row_item)

    def on_add():
        url = ed_feed.text().strip()
        if not url:
            return
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        rss_service.add_feed(base_dir, url)
        ed_feed.clear()
        refresh()
        btn_refresh.click()

    def on_refresh():
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for feed in rss_service.load_feeds(base_dir):
                rss_service.refresh_feed(base_dir, feed["url"])
        finally:
            QApplication.restoreOverrideCursor()
        refresh()

    def on_open():
        item = list_widget.currentItem()
        if not item:
            return
        kind, url = item.data(Qt.UserRole) or ("", "")
        if kind == "item" and url:
            parent.tab_manager.add_tab(QUrl(url), item.text().strip()[:40], is_active=True)
        elif kind == "feed":
            parent.tab_manager.add_tab(QUrl(url), "Feed source", is_active=True)

    def on_remove():
        item = list_widget.currentItem()
        if not item:
            return
        kind, url = item.data(Qt.UserRole) or ("", "")
        if kind == "feed" and url:
            rss_service.remove_feed(base_dir, url)
            refresh()

    btn_add.clicked.connect(on_add)
    ed_feed.returnPressed.connect(on_add)
    btn_refresh.clicked.connect(on_refresh)
    btn_open.clicked.connect(on_open)
    list_widget.itemDoubleClicked.connect(lambda _i: on_open())
    dialog_footer(
        layout,
        primary=btn_open,
        secondary=(btn_refresh,),
        menu=(("🗑  Unsubscribe from the selected feed", on_remove),),
        default=False,  # Enter in the URL field must subscribe, not open
    )
    refresh()
    dialog.exec_()


def show_downloads_dialog(parent):
    from litebrowser.services import download_mgr
    base_dir = parent.base_dir
    dialog = QDialog(parent)
    dialog.setWindowTitle("Downloads")
    dialog.resize(560, 400)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    list_widget = QListWidget()
    layout.addWidget(list_widget)

    def _selected_download():
        row = list_widget.currentRow()
        if row < 0:
            return None
        download_id = list_widget.item(row).data(Qt.UserRole)
        for item in download_mgr.load_list(base_dir):
            if isinstance(item, dict) and item.get("id") == download_id:
                return item
        return None

    def open_file():
        entry = _selected_download()
        if entry is None:
            return
        path = entry.get("path")
        if path and os.path.exists(path):
            try:
                os.startfile(path)
            except Exception:
                QMessageBox.warning(dialog, "Error", "Could not open the file.")
        else:
            QMessageBox.information(dialog, "Downloads", "The file does not exist or the path is invalid.")

    def open_folder():
        entry = _selected_download()
        if entry is None:
            return
        path = entry.get("path")
        if path:
            folder = os.path.dirname(path)
            if os.path.isdir(folder):
                try:
                    os.startfile(folder)
                except Exception:
                    QMessageBox.warning(dialog, "Error", "Could not open the folder.")
            else:
                try:
                    os.startfile(download_mgr.get_download_dir(base_dir))
                except Exception as exc:  # noqa: BLE001  shell open is platform-dependent
                    get_logger("navigation").warning("could not open the downloads folder: %s", exc)

    def remove_item():
        row = list_widget.currentRow()
        if row < 0:
            return
        download_id = list_widget.item(row).data(Qt.UserRole)
        download_mgr.remove_download(base_dir, download_id)
        refresh()

    def refresh():
        list_widget.clear()
        items = download_mgr.load_list(base_dir)
        if not items:
            list_widget.addItem("No downloads yet. Files you download will appear here.")
            list_widget.setEnabled(False)
            return
        list_widget.setEnabled(True)
        for d in items:
            fname = d.get("filename", d.get("path", ""))
            status = (d.get("status") or "?").lower()
            list_widget.addItem("%s — %s" % (status.title(), fname))
            list_widget.item(list_widget.count() - 1).setData(Qt.UserRole, d.get("id"))

    def open_selected():
        open_file()

    refresh()
    list_widget.itemDoubleClicked.connect(lambda _item: open_selected())
    btn_open_file = primary_button("Open file")
    btn_open_file.clicked.connect(open_file)
    dialog_footer(
        layout,
        primary=btn_open_file,
        menu=(
            ("Reveal the file in its folder", open_folder),
            (None, None),
            ("🗑  Remove from the list", remove_item),
        ),
    )
    dialog.exec_()

