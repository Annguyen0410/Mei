"""Dialog helpers for browser and shell."""
import json
import os
import re
import shutil
import time

from PyQt5.QtCore import Qt, QUrl
from PyQt5.QtNetwork import QNetworkProxy
from litebrowser.core.log import get_logger
from PyQt5.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from litebrowser.core import prefs, time_utils
from litebrowser.services import (
    extension_runtime,
    life_service,
    personal_service,
    tab_sets,
    userscript_service,
)
from litebrowser.ui.dialogs.common import (
    _stylesheet,
    danger_button,
    dialog_footer,
    ghost_button,
    icon_button,
    primary_button,
)


def show_vpn_dialog(parent):
    base_dir = parent.base_dir
    dialog = QDialog(parent)
    dialog.setWindowTitle("VPN / Proxy")
    dialog.setGeometry(parent.x() + 200, parent.y() + 150, 420, 320)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    layout.setAlignment(Qt.AlignCenter)
    form = QWidget()
    form_layout = QGridLayout(form)
    form_layout.setSpacing(12)
    lbl_type = QLabel("Type:")
    type_combo = QComboBox()
    type_combo.addItems(["HTTP", "SOCKS5"])
    form_layout.addWidget(lbl_type, 0, 0)
    form_layout.addWidget(type_combo, 0, 1)
    lbl_host = QLabel("Host:")
    host_input = QLineEdit()
    host_input.setPlaceholderText("127.0.0.1")
    form_layout.addWidget(lbl_host, 1, 0)
    form_layout.addWidget(host_input, 1, 1)
    lbl_port = QLabel("Port:")
    port_input = QLineEdit()
    port_input.setPlaceholderText("1080")
    form_layout.addWidget(lbl_port, 2, 0)
    form_layout.addWidget(port_input, 2, 1)
    lbl_user = QLabel("User (optional):")
    user_input = QLineEdit()
    user_input.setPlaceholderText("Leave blank if not needed")
    form_layout.addWidget(lbl_user, 3, 0)
    form_layout.addWidget(user_input, 3, 1)
    lbl_pass = QLabel("Password (optional):")
    pass_input = QLineEdit()
    pass_input.setPlaceholderText("Leave blank if not needed")
    pass_input.setEchoMode(QLineEdit.Password)
    form_layout.addWidget(lbl_pass, 4, 0)
    form_layout.addWidget(pass_input, 4, 1)
    lbl_pac = QLabel("PAC URL (optional):")
    pac_input = QLineEdit()
    pac_input.setPlaceholderText("https://example.com/proxy.pac — overrides host/port")
    form_layout.addWidget(lbl_pac, 5, 0)
    form_layout.addWidget(pac_input, 5, 1)
    layout.addWidget(form, alignment=Qt.AlignCenter)
    _cfg = prefs.get_proxy_config(base_dir)
    if _cfg:
        type_combo.setCurrentIndex(1 if str(_cfg.get("type", "")).upper() == "SOCKS5" else 0)
        host_input.setText(str(_cfg.get("host", "")))
        port_input.setText(str(_cfg.get("port", "")))
        user_input.setText(str(_cfg.get("user") or ""))
        pass_input.setText(str(_cfg.get("password") or ""))
        pac_input.setText(str(_cfg.get("pac_url") or ""))
    # Same three outcomes as before (1 = enable, 2 = disable, 0 = cancel), now
    # with one filled verb instead of three identical boxes.
    btn_apply = primary_button("Enable proxy")
    btn_apply.clicked.connect(lambda: dialog.done(1))
    btn_off = ghost_button("Disable proxy")
    btn_off.clicked.connect(lambda: dialog.done(2))
    dialog_footer(layout, primary=btn_apply, secondary=(btn_off,), close_label="Cancel")
    result = dialog.exec_()
    host = host_input.text().strip()
    port = port_input.text().strip()
    if result == 1:
        if not host:
            QMessageBox.warning(parent, "VPN / Proxy", "Please enter a proxy host.")
            return
        if not port.isdigit():
            QMessageBox.warning(parent, "VPN / Proxy", "Port must be an integer (1–65535).")
            return
        port_n = int(port)
        if port_n < 1 or port_n > 65535:
            QMessageBox.warning(parent, "VPN / Proxy", "Invalid port.")
            return
        # Normalize: HttpProxy only accepts "http", not "HTTP" from the combo; after .lower() -> "http" is fine; SOCKS5 -> "socks5"
        raw_type = type_combo.currentText().strip().upper()
        norm_type = "socks5" if raw_type.startswith("SOCKS") else "http"
        cfg = {
            "enabled": True,
            "type": norm_type,
            "host": host,
            "port": port_n,
            "user": user_input.text().strip() or None,
            "password": pass_input.text().strip() or None,
            "pac_url": pac_input.text().strip() or None,
        }
        prefs.set_proxy_config(base_dir, cfg)
        prefs.set_last_vpn_proxy(base_dir, cfg)
        parent._set_proxy_from_config(cfg)
        relaunch = getattr(parent, "smart_restart", None)
        dialog.done(1)
        if relaunch is not None:
            relaunch(reason=f"VPN connected: {host}:{port_n}")
        else:
            QMessageBox.information(parent, "VPN", f"Proxy {type_combo.currentText()} enabled: {host}:{port_n}\n\nRestart Mei to route all tabs through it.")
    elif result == 2:
        prefs.set_proxy_config(base_dir, {"enabled": False})
        prefs.set_auto_connect_vpn(base_dir, False)
        QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.NoProxy))
        existing = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").strip()
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(
            tok for tok in existing.split() if not tok.startswith("--proxy-server=")
        ).strip()
        relaunch = getattr(parent, "smart_restart", None)
        dialog.done(2)
        if relaunch is not None:
            relaunch(reason="VPN disconnected")
        else:
            QMessageBox.information(
                parent,
                "VPN",
                "Proxy disabled. Restart Mei so web tabs no longer route through the proxy.",
            )


def show_startup_dialog(parent):
    base_dir = parent.base_dir
    dialog = QDialog(parent)
    dialog.setWindowTitle("On Startup")
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Behavior when Mei starts:"))
    combo = QComboBox()
    combo.addItem("Restore tabs (session)", "restore")
    combo.addItem("New Tab page", "newtab")
    combo.addItem("Home page (custom URL)", "home")
    mode, home_url = prefs.get_startup_prefs(base_dir)
    for i in range(combo.count()):
        if combo.itemData(i) == mode:
            combo.setCurrentIndex(i)
            break
    layout.addWidget(combo)
    layout.addWidget(QLabel("Home page URL (only when \"Home page\" is selected):"))
    home_edit = QLineEdit()
    home_edit.setPlaceholderText("https://google.com")
    home_edit.setText(home_url)
    layout.addWidget(home_edit)
    def save_startup():
        data = prefs.load_prefs(base_dir)
        data["startup_mode"] = combo.currentData()
        data["home_url"] = home_edit.text().strip() or "https://google.com"
        prefs.save_prefs(base_dir, data)
        QMessageBox.information(parent, "Saved", "Applied from the next time Mei opens.")
        dialog.accept()
    btn = primary_button("Save")
    btn.clicked.connect(save_startup)
    dialog_footer(layout, primary=btn)
    dialog.exec_()


def show_hibernate_pref_dialog(parent):
    base_dir = parent.base_dir
    dialog = QDialog(parent)
    dialog.setWindowTitle("Tab Hibernation Time")
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Inactive tabs will hibernate after:"))
    combo = QComboBox()
    combo.addItem("Off", 0)
    combo.addItem("1 minute", 60)
    combo.addItem("5 minutes", 300)
    combo.addItem("15 minutes", 900)
    combo.addItem("30 minutes", 1800)
    current = prefs.get_hibernate_seconds(base_dir)
    for i in range(combo.count()):
        if combo.itemData(i) == current:
            combo.setCurrentIndex(i)
            break
    layout.addWidget(combo)
    btn = primary_button("Save")
    btn.clicked.connect(dialog.accept)
    dialog_footer(layout, primary=btn)
    if dialog.exec_() == QDialog.Accepted:
        val = combo.currentData() if hasattr(combo, "currentData") else combo.itemData(combo.currentIndex())
        prefs.save_hibernate_seconds(base_dir, val)
        QMessageBox.information(parent, "Saved", "Applied to new tabs and the next hibernation.")


def show_history_dialog(parent):
    base_dir = parent.base_dir
    dialog = QDialog(parent)
    dialog.setWindowTitle("Browsing History")
    dialog.resize(620, 480)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    search_edit = QLineEdit()
    search_edit.setPlaceholderText("Filter history by title or URL...")
    layout.addWidget(search_edit)
    list_widget = QListWidget()
    entries = prefs.load_history_entries(base_dir)
    entries.sort(key=lambda x: -x[0])
    history_data = list(entries)

    def refresh_list(query=""):
        list_widget.clear()
        ent = prefs.load_history_entries(base_dir)
        ent.sort(key=lambda x: -x[0])
        history_data.clear()
        history_data.extend(ent)
        q = (query or "").strip().lower()
        shown = 0
        for _ts, url in ent:
            if q and q not in url.lower():
                continue
            list_widget.addItem(url)
            shown += 1
            if shown >= 500:
                break
        if not shown:
            list_widget.addItem("No history yet...")

    search_edit.textChanged.connect(refresh_list)

    # Initial fill (unfiltered)
    for _ts, url in entries[:500]:
        list_widget.addItem(url)
    if not entries:
        list_widget.addItem("No history yet...")

    def clear_history(seconds_back):
        ent = prefs.load_history_entries(base_dir)
        now = int(time.time())
        if seconds_back is None:
            ent = []
        else:
            ent = [(t, u) for t, u in ent if now - t > seconds_back]
        prefs.save_history_entries(base_dir, ent)
        refresh_list()
        dialog.setWindowTitle("Browsing History (updated)")

    layout.addWidget(list_widget)

    def open_selected():
        item = list_widget.currentItem()
        if item and item.text() and item.text() != "No history yet...":
            parent.tab_manager.add_tab(QUrl(item.text()))
            dialog.accept()

    # Four look-alike "Delete …" boxes (one of them irreversible) became a single
    # tidy-up menu; opening the selected page is what the dialog is for.
    btn_open = primary_button("Open selected page")
    btn_open.clicked.connect(open_selected)
    dialog_footer(
        layout,
        primary=btn_open,
        menu=(
            ("Delete the last hour", lambda: clear_history(3600)),
            ("Delete the last 24 hours", lambda: clear_history(86400)),
            ("Delete the last 7 days", lambda: clear_history(7 * 86400)),
            (None, None),
            ("🗑  Delete everything", lambda: clear_history(None)),
        ),
    )
    dialog.exec_()


def show_bookmarks_dialog(parent):
    base_dir = parent.base_dir
    dialog = QDialog(parent)
    dialog.setWindowTitle("Bookmarks")
    dialog.resize(640, 480)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    list_widget = QListWidget()
    bookmarks = list(prefs.load_bookmarks(base_dir))

    def refresh_list():
        list_widget.clear()
        bookmarks.clear()
        bookmarks.extend(prefs.load_bookmarks(base_dir))
        for bm in bookmarks:
            # .get: a malformed entry must not crash the dialog (v6.4 KeyError).
            title = (bm.get("title") if isinstance(bm, dict) else "") or ""
            url = (bm.get("url") if isinstance(bm, dict) else "") or ""
            list_widget.addItem(f"{title} - {url}")
        if not bookmarks:
            list_widget.addItem("No bookmarks yet...")

    for bm in bookmarks:
        title = (bm.get("title") if isinstance(bm, dict) else "") or ""
        url = (bm.get("url") if isinstance(bm, dict) else "") or ""
        list_widget.addItem(f"{title} - {url}")
    if not bookmarks:
        list_widget.addItem("No bookmarks yet...")
    layout.addWidget(list_widget)

    def export_json():
        path, _ = QFileDialog.getSaveFileName(dialog, "Export bookmarks", "", "JSON (*.json)")
        if path:
            prefs.save_bookmarks(base_dir, bookmarks)
            shutil.copy(prefs.bookmarks_path(base_dir), path)
            QMessageBox.information(dialog, "Export", "JSON file saved.")

    def export_html():
        path, _ = QFileDialog.getSaveFileName(dialog, "Export bookmarks (Chrome)", "", "HTML (*.html)")
        if path:
            lines = ["<!DOCTYPE NETSCAPE-Bookmark-file-1>", "<META HTTP-EQUIV=\"Content-Type\" CONTENT=\"text/html; charset=UTF-8\">", "<TITLE>Bookmarks</TITLE>", "<H1>Bookmarks</H1>", "<DL><p>"]
            for b in bookmarks:
                title = b.get("title", "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                url = b.get("url", "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                lines.append('    <DT><A HREF="%s">%s</A>' % (url, title))
            lines.append("</DL><p>")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            QMessageBox.information(dialog, "Export", "HTML file saved.")

    def import_file():
        path, _ = QFileDialog.getOpenFileName(dialog, "Import bookmarks", "", "JSON (*.json);;HTML (*.html);;All (*.*)")
        if not path:
            return
        new_bms = []
        try:
            if path.lower().endswith(".json"):
                with open(path, "r", encoding="utf-8") as f:
                    new_bms = json.load(f)
                if not isinstance(new_bms, list):
                    new_bms = []
            else:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    html = f.read()
                for m in re.finditer(r'<A[^>]+HREF="([^"]+)"[^>]*>([^<]*)</A>', html, re.IGNORECASE):
                    new_bms.append({"url": m.group(1), "title": m.group(2).strip() or m.group(1)})
        except Exception as e:
            QMessageBox.warning(dialog, "Error", "Could not read file: " + str(e))
            return
        if not new_bms:
            QMessageBox.information(dialog, "Import", "No bookmarks found in the file.")
            return
        existing_urls = {b["url"] for b in bookmarks}
        added = 0
        for b in new_bms:
            if b.get("url") and b["url"] not in existing_urls:
                bookmarks.append({"title": b.get("title", b["url"]), "url": b["url"]})
                existing_urls.add(b["url"])
                added += 1
        prefs.save_bookmarks(base_dir, bookmarks)
        refresh_list()
        QMessageBox.information(dialog, "Import", "Added %d bookmark(s)." % added)

    def open_selected():
        idx = list_widget.currentRow()
        if idx >= 0 and 0 <= idx < len(bookmarks):
            url = bookmarks[idx].get("url") if isinstance(bookmarks[idx], dict) else ""
            if url:
                parent.tab_manager.add_tab(QUrl(url))
                dialog.accept()

    # Three file verbs (two exports that differ only by format) live behind one
    # menu; double-clicking a row still opens it.
    btn_open = primary_button("Open selected page")
    btn_open.clicked.connect(open_selected)
    list_widget.itemDoubleClicked.connect(lambda _item: open_selected())
    dialog_footer(
        layout,
        primary=btn_open,
        menu=(
            ("Export as JSON", export_json),
            ("Export as HTML", export_html),
            (None, None),
            ("Import from file…", import_file),
        ),
    )
    dialog.exec_()


def show_extension_popup(parent, ext, *, page_path=None, title=None, active_tab=None, host=None):
    """Render an MV3 extension's popup or options page inside a Mei window.

    ``parent`` is the Qt dialog/widget that owns the popup; ``host`` is the
    browser page or shell that owns the WebEngine profile and extension folder.
    The Extensions manager passes itself as ``parent`` (so the popup stacks over
    it) and the browser window as ``host`` — using the QDialog as the profile
    host was why "Open popup"/"Options" said the profile was not ready.

    The page gets the same bounded ``chrome.storage.local`` /
    ``chrome.runtime`` / current-tab shim the content scripts receive;
    storage writes come back through the page's
    ``mei-capture://ext-storage`` channel.
    """
    from PyQt5.QtWebEngineWidgets import QWebEngineView
    from litebrowser.browser.browser_page import BrowserPage

    host = host or parent
    profile = getattr(host, "profile", None)
    if profile is None:
        QMessageBox.information(parent, "Extension page", "The browser profile is not ready yet.")
        return
    token = extension_runtime.secrets.token_urlsafe(18)
    dialog = QDialog(parent)
    if title:
        dialog_title = title
    else:
        dialog_title = (ext.get("action") or {}).get("default_title") or ext.get("name") or "Extension"
    dialog.setWindowTitle(dialog_title)
    dialog.resize(460, 560)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(0, 0, 0, 0)
    view = QWebEngineView(dialog)
    page = BrowserPage(profile, view, getattr(host, "base_dir", None), host=host)
    page._mei_ext_token = token
    view.setPage(page)
    layout.addWidget(view)

    def on_message(target):
        try:
            extension_runtime.handle_storage_message(host.ext_path, target, token)
        except Exception as exc:  # noqa: BLE001  page storage errors stay local
            get_logger("extensions_dialog").debug("extension page storage message failed: %s", exc)

    page.captureActionRequested.connect(on_message)
    if active_tab is None:
        try:
            browser = host.current_browser() if hasattr(host, "current_browser") else None
            if browser is not None:
                active_tab = {
                    "id": 1,
                    "windowId": 1,
                    "active": True,
                    "currentWindow": True,
                    "url": browser.url().toString(),
                    "title": browser.title(),
                }
        except Exception:
            active_tab = None
    if page_path is None:
        html = extension_runtime.build_popup_document(
            ext, ext.get("storage") or {}, token, active_tab=active_tab
        )
    else:
        html = extension_runtime.build_extension_page_document(
            ext, ext.get("storage") or {}, token, page_path, active_tab=active_tab
        )
    page.setHtml(html, QUrl("about:blank"))
    dialog.exec_()


def show_extensions_dialog(parent):
    """Simple Chrome-style Extensions manager: local MV3 extensions + userscripts."""
    # Usually called from SearchWindow, but Hub can pass an AppShell-like host
    # whose browser_page owns ext_path. Resolve the owner once so every action
    # (toggles, install, popup/options, remove) uses the same real host.
    host = parent
    if not hasattr(host, "ext_path"):
        host = getattr(parent, "browser_page", parent)
    ext_path = host.ext_path
    dialog = QDialog(parent)
    dialog.setObjectName("ExtensionsDialog")
    dialog.setWindowTitle("Extensions")
    dialog.resize(700, 640)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    layout.setSpacing(8)

    title = QLabel("Extensions")
    title.setObjectName("DialogTitle")
    layout.addWidget(title)
    subtitle = QLabel(
        "Local extensions and userscripts, without the Chrome Web Store. Toggle an extension "
        "on or off and it applies right away — there is no separate save step. To import tabs "
        "from Mei's Chrome / Opera GX companion extension, use the separate Companion "
        "Extension Import (Options menu → Data, sync & extensions)."
    )
    subtitle.setObjectName("MutedLabel")
    subtitle.setWordWrap(True)
    layout.addWidget(subtitle)

    mv3_title = QLabel("Extensions")
    mv3_title.setObjectName("SectionTitle")
    layout.addWidget(mv3_title)
    mv3_list = QListWidget()
    mv3_list.setObjectName("ExtensionsList")
    mv3_list.setMaximumHeight(150)
    mv3_list.setToolTip("Toggle an extension on or off; changes apply immediately.")
    layout.addWidget(mv3_list)
    mv3_details = QLabel("")
    mv3_details.setObjectName("MutedLabel")
    mv3_details.setWordWrap(True)
    mv3_details.setTextInteractionFlags(Qt.TextSelectableByMouse)
    layout.addWidget(mv3_details)
    mv3_actions = QHBoxLayout()
    mv3_actions.setSpacing(8)
    btn_popup = ghost_button("Open popup", "Open the selected extension's popup")
    btn_options = ghost_button("Options", "Open the selected extension's options page")
    btn_remove_mv3 = danger_button("Remove", "Remove the selected extension and its storage")
    mv3_actions.addWidget(btn_popup)
    mv3_actions.addWidget(btn_options)
    mv3_actions.addStretch(1)
    mv3_actions.addWidget(btn_remove_mv3)
    layout.addLayout(mv3_actions)

    user_title = QLabel("Userscripts")
    user_title.setObjectName("SectionTitle")
    layout.addWidget(user_title)
    user_hint = QLabel("Small scripts that change pages you visit (GreasyFork-compatible).")
    user_hint.setObjectName("MutedLabel")
    user_hint.setWordWrap(True)
    layout.addWidget(user_hint)
    list_widget = QListWidget()
    list_widget.setObjectName("UserscriptsList")
    layout.addWidget(list_widget, 1)
    details_label = QLabel("")
    details_label.setObjectName("MutedLabel")
    details_label.setWordWrap(True)
    details_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    layout.addWidget(details_label)
    user_actions = QHBoxLayout()
    user_actions.setSpacing(8)
    btn_install_user = ghost_button(
        "Install userscript…", "Install a userscript from a file, URL or GreasyFork"
    )
    btn_remove_user = danger_button("Remove", "Remove the selected userscript")
    user_actions.addWidget(btn_install_user)
    user_actions.addStretch(1)
    user_actions.addWidget(btn_remove_user)
    layout.addLayout(user_actions)

    mv3_refreshing = {"on": False}
    user_refreshing = {"on": False}

    def apply_extension_change(reload=True):
        if hasattr(host, "invalidate_extension_cache"):
            host.invalidate_extension_cache()
        if reload and hasattr(host, "browsers"):
            for browser in getattr(host, "browsers", []):
                try:
                    if browser.url().toString().startswith("http"):
                        browser.reload()
                except Exception as exc:  # noqa: BLE001  one dead tab must not abort the rest
                    get_logger("sessions_dialog").debug("could not reload a tab after extension change: %s", exc)

    def show_mv3_details():
        item = mv3_list.currentItem()
        ext_id = item.data(Qt.UserRole) if item is not None else ""
        ext = extension_runtime.get_extension(ext_path, ext_id) if ext_id else None
        if not ext:
            mv3_details.setText("")
            btn_popup.setEnabled(False)
            btn_options.setEnabled(False)
            btn_remove_mv3.setEnabled(False)
            return
        btn_popup.setEnabled(bool(ext.get("action", {}).get("default_popup")))
        btn_options.setEnabled(bool(ext.get("options_path")))
        btn_remove_mv3.setEnabled(True)
        lines = []
        if ext.get("description"):
            lines.append(str(ext["description"]))
        lines.append(f"Version {ext.get('version') or '?'} · ID: {ext['id']}")
        permissions = ", ".join(ext.get("permissions") or []) or "none"
        lines.append(f"Permissions: {permissions}")
        if ext.get("content_scripts"):
            targets = sorted({match for entry in ext["content_scripts"] for match in entry.get("matches", [])})
            lines.append("Runs on: " + ", ".join(targets))
        if ext.get("action", {}).get("default_popup"):
            lines.append("Popup: " + ext["action"]["default_popup"])
        if ext.get("options_path"):
            lines.append("Options: " + (ext.get("options_page") or ""))
        if ext.get("dnr_rule_count"):
            dynamic_count = int(ext.get("dynamic_rule_count") or 0)
            static_count = max(0, int(ext["dnr_rule_count"]) - dynamic_count)
            if dynamic_count:
                lines.append(f"Network rules: {static_count} static + {dynamic_count} dynamic")
            else:
                lines.append(f"Network rules: {static_count}")
        for label, key in (
            ("Warnings", "warnings"),
            ("Errors", "errors"),
            ("Popup errors", "popup_errors"),
            ("Options errors", "options_errors"),
            ("Network rule errors", "dnr_errors"),
        ):
            if ext.get(key):
                lines.append(label + ": " + " | ".join(ext[key]))
        mv3_details.setText("\n".join(lines))

    def refresh_mv3(select_id=""):
        mv3_refreshing["on"] = True
        mv3_list.blockSignals(True)
        try:
            mv3_list.clear()
            extensions = extension_runtime.list_extensions(ext_path)
            for ext in extensions:
                label = f"{ext.get('name') or ext['id']} v{ext.get('version') or '?'}"
                if ext.get("errors"):
                    label += " — needs attention"
                if ext.get("dnr_rule_count"):
                    label += f" · rules {ext['dnr_rule_count']}"
                item = QListWidgetItem(label)
                flags = Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsUserCheckable
                item.setFlags(flags)
                item.setCheckState(Qt.Checked if ext.get("enabled") else Qt.Unchecked)
                item.setData(Qt.UserRole, ext["id"])
                tooltip = [ext.get("description") or "", f"id: {ext['id']}"]
                for warning in ext.get("warnings") or []:
                    tooltip.append("Warning: " + warning)
                for error in ext.get("errors") or []:
                    tooltip.append("Error: " + error)
                item.setToolTip("\n".join(part for part in tooltip if part))
                mv3_list.addItem(item)
                if select_id and ext["id"] == select_id:
                    mv3_list.setCurrentItem(item)
            if not extensions:
                empty = QListWidgetItem("No extensions installed yet. Use “Install extension…” below.")
                empty.setFlags(Qt.NoItemFlags)
                mv3_list.addItem(empty)
            elif mv3_list.currentItem() is None:
                mv3_list.setCurrentRow(0)
        finally:
            mv3_list.blockSignals(False)
            mv3_refreshing["on"] = False
        show_mv3_details()

    def on_mv3_changed(item):
        if mv3_refreshing["on"] or item is None:
            return
        ext_id = item.data(Qt.UserRole)
        if not ext_id:
            return
        enabled = item.checkState() == Qt.Checked
        try:
            extension_runtime.set_enabled(ext_path, ext_id, enabled)
        except Exception as exc:  # noqa: BLE001  show write failure, restore state
            QMessageBox.warning(dialog, "Extensions", str(exc))
            refresh_mv3(select_id=ext_id)
            return
        apply_extension_change(reload=True)

    def refresh_list(select_name=""):
        user_refreshing["on"] = True
        list_widget.blockSignals(True)
        try:
            list_widget.clear()
            scripts = userscript_service.list_scripts(ext_path)
            for script in scripts:
                label = f"{script.get('name') or script['file_name']}"
                if script.get("version"):
                    label += f" v{script['version']}"
                if script.get("errors"):
                    label += " — needs attention"
                item = QListWidgetItem(label)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked if script.get("enabled") else Qt.Unchecked)
                item.setData(Qt.UserRole, script["file_name"])
                tooltip_lines = [script["file_name"]]
                targets = ", ".join(script.get("matches") or []) or "all pages"
                tooltip_lines.append("Runs on: " + targets)
                if script.get("description"):
                    tooltip_lines.append(script["description"])
                if script.get("namespace"):
                    tooltip_lines.append("namespace: " + script["namespace"])
                if script.get("errors"):
                    tooltip_lines.append("Errors: " + " ".join(script["errors"]))
                if script.get("warnings"):
                    tooltip_lines.append("Warnings: " + " ".join(script["warnings"]))
                item.setToolTip("\n".join(tooltip_lines))
                list_widget.addItem(item)
                if select_name and script["file_name"] == select_name:
                    list_widget.setCurrentItem(item)
            if not scripts:
                empty = QListWidgetItem("No userscripts installed yet.")
                empty.setFlags(Qt.NoItemFlags)
                list_widget.addItem(empty)
            elif list_widget.currentItem() is None:
                list_widget.setCurrentRow(0)
        finally:
            list_widget.blockSignals(False)
            user_refreshing["on"] = False
        show_selected_details()

    def show_selected_details():
        item = list_widget.currentItem()
        file_name = item.data(Qt.UserRole) if item is not None else ""
        script = userscript_service.get_script(ext_path, file_name) if file_name else None
        if script is None:
            details_label.setText("")
            btn_remove_user.setEnabled(False)
            return
        btn_remove_user.setEnabled(True)
        parts = [
            script["file_name"],
            "runs on: " + (", ".join(script.get("matches") or []) or "all pages"),
            "run-at: " + (script.get("run_at") or "document-idle"),
            "world: " + (script.get("world") or "isolated"),
        ]
        if script.get("description"):
            parts.insert(0, script["description"])
        if script.get("grants"):
            parts.append("grant: " + ", ".join(script["grants"]))
        if script.get("requires"):
            parts.append("requires: " + ", ".join(script["requires"]))
        if script.get("errors"):
            parts.append("ERRORS: " + " ".join(script["errors"]))
        if script.get("warnings"):
            parts.append("WARNINGS: " + " ".join(script["warnings"]))
        details_label.setText("\n".join(parts))

    def on_user_changed(item):
        if user_refreshing["on"] or item is None:
            return
        file_name = item.data(Qt.UserRole)
        if not file_name:
            return
        enabled = item.checkState() == Qt.Checked
        try:
            userscript_service.set_enabled(ext_path, file_name, enabled)
        except Exception as exc:  # noqa: BLE001  show write failure, restore state
            QMessageBox.warning(dialog, "Extensions", str(exc))
            refresh_list(select_name=file_name)
            return
        apply_extension_change(reload=True)

    mv3_list.currentItemChanged.connect(lambda *_args: show_mv3_details())
    mv3_list.itemChanged.connect(on_mv3_changed)
    list_widget.currentItemChanged.connect(lambda *_args: show_selected_details())
    list_widget.itemChanged.connect(on_user_changed)

    def install_mv3_folder():
        folder = QFileDialog.getExistingDirectory(
            dialog,
            "Load unpacked extension (folder with manifest.json)",
            "",
        )
        if not folder:
            return
        try:
            installed = extension_runtime.install_extension(ext_path, folder, enable=True)
        except Exception as exc:  # noqa: BLE001  show validation/copy errors to the user
            QMessageBox.warning(dialog, "Install extension", str(exc))
            return
        apply_extension_change(reload=True)
        refresh_mv3(installed["id"])
        QMessageBox.information(
            dialog,
            "Extension installed",
            f"Installed {installed['name']} v{installed['version']}.\n"
            + ("\n".join(installed.get("warnings") or [])),
        )

    def install_mv3_crx():
        path, _ = QFileDialog.getOpenFileName(
            dialog,
            "Install extension from .crx",
            "",
            "Chrome extension package (*.crx);;All files (*.*)",
        )
        if not path:
            return
        try:
            installed = extension_runtime.install_extension_from_crx(ext_path, path, enable=True)
        except Exception as exc:  # noqa: BLE001  show validation/zip errors to the user
            QMessageBox.warning(dialog, "Install extension", str(exc))
            return
        apply_extension_change(reload=True)
        refresh_mv3(installed["id"])
        QMessageBox.information(
            dialog,
            "Extension installed",
            f"Installed {installed['name']} v{installed['version']} from a local .crx.\n"
            "The CRX signature was not verified; review the source before enabling it.\n"
            + ("\n".join(installed.get("warnings") or [])),
        )

    def open_mv3_popup():
        item = mv3_list.currentItem()
        ext_id = item.data(Qt.UserRole) if item is not None else ""
        ext = extension_runtime.get_extension(ext_path, ext_id) if ext_id else None
        if not ext:
            return
        if not ext.get("action", {}).get("default_popup"):
            QMessageBox.information(dialog, "Extension popup", "This extension has no popup.")
            return
        show_extension_popup(dialog, ext, host=host)

    def open_mv3_options():
        item = mv3_list.currentItem()
        ext_id = item.data(Qt.UserRole) if item is not None else ""
        ext = extension_runtime.get_extension(ext_path, ext_id) if ext_id else None
        if not ext:
            return
        options_path = ext.get("options_path") or ""
        if not options_path:
            QMessageBox.information(dialog, "Extension options", "This extension has no options page.")
            return
        show_extension_popup(
            dialog,
            ext,
            page_path=options_path,
            title=f"Options — {ext.get('name') or ext_id}",
            host=host,
        )

    def remove_mv3():
        item = mv3_list.currentItem()
        ext_id = item.data(Qt.UserRole) if item is not None else ""
        if not ext_id:
            return
        answer = QMessageBox.question(
            dialog,
            "Remove extension",
            "Remove this extension and its extension storage from this profile?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            extension_runtime.remove_extension(ext_path, ext_id)
        except Exception as exc:  # noqa: BLE001  filesystem failure is shown
            QMessageBox.warning(dialog, "Extensions", str(exc))
            return
        apply_extension_change(reload=True)
        refresh_mv3()

    def show_install_menu():
        menu = QMenu(dialog)
        menu.addAction("Load unpacked folder…").triggered.connect(install_mv3_folder)
        menu.addAction("Install .crx file…").triggered.connect(install_mv3_crx)
        menu.exec_(btn_install.mapToGlobal(btn_install.rect().bottomLeft()))

    def install_file():
        path, _ = QFileDialog.getOpenFileName(
            dialog,
            "Install userscript",
            "",
            "Userscripts (*.js);;All files (*.*)",
        )
        if not path:
            return
        try:
            installed = userscript_service.install_from_file(ext_path, path)
        except Exception as exc:  # noqa: BLE001  show validation/read errors to the user
            QMessageBox.warning(dialog, "Install userscript", str(exc))
            return
        apply_extension_change(reload=True)
        refresh_list(installed["file_name"])
        QMessageBox.information(
            dialog,
            "Userscript installed",
            f"Installed {installed['name']} as {installed['file_name']}.",
        )

    def install_url():
        url, ok = QInputDialog.getText(
            dialog,
            "Install userscript from URL",
            "Script URL (https://…/example.user.js):",
        )
        if not ok or not str(url).strip():
            return
        try:
            installed = userscript_service.install_from_url(ext_path, url)
        except Exception as exc:  # noqa: BLE001  validation/network errors are shown, never swallowed
            QMessageBox.warning(dialog, "Install userscript", str(exc))
            return
        apply_extension_change(reload=True)
        refresh_list(installed["file_name"])
        QMessageBox.information(
            dialog,
            "Userscript installed",
            f"Installed {installed['name']} as {installed['file_name']}.",
        )

    def browse_greasyfork():
        dialog.accept()
        tab_manager = getattr(host, "tab_manager", None) or getattr(parent, "tab_manager", None)
        if tab_manager is not None:
            tab_manager.add_tab(QUrl("https://greasyfork.org/vi"), "GreasyFork", is_active=True)

    def make_sample():
        sample = """// ==UserScript==
// @name        Simple Adblock
// @version     1.0
// @match       *://*/*
// ==/UserScript==
(function() {
    var badElems = document.querySelectorAll('iframe, .ads, [id*="ad-"], [class*="banner"]');
    badElems.forEach(e => e.style.display = "none");
})();"""
        try:
            installed = userscript_service.install_from_text(
                ext_path, "Simple Adblock.user.js", sample
            )
        except Exception as exc:  # noqa: BLE001  show a sample-install failure
            QMessageBox.warning(dialog, "Extensions", str(exc))
            return
        apply_extension_change(reload=True)
        refresh_list(installed["file_name"])

    def remove_selected():
        item = list_widget.currentItem()
        file_name = item.data(Qt.UserRole) if item is not None else ""
        if not file_name:
            return
        answer = QMessageBox.question(
            dialog,
            "Remove userscript",
            f"Delete {file_name} from the extensions folder?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            userscript_service.remove_script(ext_path, file_name)
        except Exception as exc:  # noqa: BLE001  filesystem failure is shown
            QMessageBox.warning(dialog, "Extensions", str(exc))
            return
        apply_extension_change(reload=True)
        refresh_list()

    def show_user_install_menu():
        menu = QMenu(dialog)
        menu.addAction("From file…").triggered.connect(install_file)
        menu.addAction("From URL…").triggered.connect(install_url)
        menu.addAction("Browse GreasyFork…").triggered.connect(browse_greasyfork)
        menu.addAction("Create an adblock sample (.js)").triggered.connect(make_sample)
        menu.exec_(btn_install_user.mapToGlobal(btn_install_user.rect().bottomLeft()))

    btn_popup.clicked.connect(open_mv3_popup)
    btn_options.clicked.connect(open_mv3_options)
    btn_remove_mv3.clicked.connect(remove_mv3)
    btn_remove_user.clicked.connect(remove_selected)
    btn_install_user.clicked.connect(show_user_install_menu)

    btn_install = primary_button(
        "Install extension…", "Add a local Chrome-style extension from a folder or .crx file"
    )
    btn_install.clicked.connect(show_install_menu)
    dialog_footer(layout, primary=btn_install)
    refresh_list()
    refresh_mv3()
    dialog.exec_()

def show_tab_sets_dialog(parent):
    """List saved tab collections; open or delete them."""
    base_dir = parent.base_dir
    dialog = QDialog(parent)
    dialog.setWindowTitle("Tab Sets")
    dialog.resize(560, 420)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    info = QLabel("Saved tab and research collections. Opening adds tabs to the current workspace; inactive tabs start suspended.")
    info.setWordWrap(True)
    layout.addWidget(info)
    list_widget = QListWidget()
    layout.addWidget(list_widget)

    def refresh():
        list_widget.clear()
        for item in tab_sets.list_tab_sets(base_dir):
            count = len(item.get("tabs", []))
            updated = time_utils.format_ts(item.get("updated_at"))
            label = f"{item.get('title', 'Untitled')}  ·  {count} tab(s)  ·  {updated}"
            related = []
            if item.get("notes"):
                related.append(f"{len(item['notes'])} note(s)")
            if item.get("tasks"):
                related.append(f"{len(item['tasks'])} task(s)")
            if related:
                label += "  ·  " + ", ".join(related)
            if item.get("kind"):
                label += f"  ·  {item.get('kind')}"
            list_item = QListWidgetItem(label)
            list_item.setData(Qt.UserRole, item.get("id"))
            list_widget.addItem(list_item)

    refresh()

    def open_selected(mode="merge"):
        current = list_widget.currentItem()
        if not current:
            return
        set_id = current.data(Qt.UserRole)
        dialog.accept()
        if hasattr(parent, "restore_tab_set"):
            parent.restore_tab_set(set_id, mode=mode)

    def replace_selected():
        current = list_widget.currentItem()
        if not current:
            return
        data = tab_sets.get_tab_set(base_dir, current.data(Qt.UserRole))
        if not data:
            return
        if QMessageBox.warning(
            dialog,
            "Replace current tabs?",
            f"Close the tabs in this browser workspace and open \"{data.get('title', '')}\"?\n\n"
            "Closed tabs remain available through Reopen Closed Tab.",
            QMessageBox.Yes | QMessageBox.Cancel,
            QMessageBox.Cancel,
        ) != QMessageBox.Yes:
            return
        open_selected("replace")

    def delete_selected():
        current = list_widget.currentItem()
        if not current:
            return
        set_id = current.data(Qt.UserRole)
        data = tab_sets.get_tab_set(base_dir, set_id)
        title = data.get("title", "") if data else "this tab set"
        if QMessageBox.question(dialog, "Delete", f"Delete \"{title}\"?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            tab_sets.remove_tab_set(base_dir, set_id)
            refresh()

    def rename_selected():
        current = list_widget.currentItem()
        if not current:
            return
        set_id = current.data(Qt.UserRole)
        existing = tab_sets.get_tab_set(base_dir, set_id)
        if not existing:
            return
        title, ok = QInputDialog.getText(
            dialog, "Rename tab set", "Name this collection:", text=existing.get("title", "")
        )
        if not ok or not tab_sets.rename_tab_set(base_dir, set_id, title):
            return
        refresh()

    list_widget.itemDoubleClicked.connect(lambda _item: open_selected())

    # Five flat buttons became: open (what you came for), a refresh glyph that
    # belongs to the list, and one menu holding rename/delete.
    btn_open = primary_button("Open && merge")
    btn_open.clicked.connect(lambda: open_selected("merge"))
    btn_refresh = icon_button("↻", "Reload the list from disk")
    btn_refresh.clicked.connect(refresh)
    dialog_footer(
        layout,
        primary=btn_open,
        secondary=(btn_refresh,),
        menu=(
            ("Replace current workspace…", replace_selected),
            (None, None),
            ("Rename…", rename_selected),
            (None, None),
            ("🗑  Delete this tab set", delete_selected),
        ),
        close=dialog.accept,
    )
    dialog.exec_()


def show_save_research_workspace_dialog(parent):
    """Save current browser tabs with references to existing notes and tasks."""
    base_dir = parent.base_dir
    tabs = parent.get_current_tab_state()
    active_workspace = str(getattr(parent, "current_workspace_id", "") or "")
    if active_workspace:
        tabs = [tab for tab in tabs if str(tab.get("workspace_id") or "") == active_workspace]
    if not tabs:
        QMessageBox.information(parent, "Research workspace", "There are no regular tabs in this browser workspace to save.")
        return
    dialog = QDialog(parent)
    dialog.setWindowTitle("Save Research Workspace")
    dialog.resize(480, 300)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Save these tabs as a named research workspace. Related items are references to your existing profile data."))
    title_edit = QLineEdit()
    title_edit.setPlaceholderText("Workspace name")
    layout.addWidget(title_edit)
    note_combo = QComboBox()
    note_combo.addItem("No linked note", "")
    notes = personal_service.list_notes(base_dir)[:300]
    for note in notes:
        note_combo.addItem(str(note.get("title") or "Untitled note"), str(note.get("id") or ""))
    layout.addWidget(QLabel("Related note"))
    layout.addWidget(note_combo)
    task_combo = QComboBox()
    task_combo.addItem("No linked task", "")
    tasks = [row for row in life_service.load_tasks(base_dir) if not row.get("archived")][:300]
    for task in tasks:
        task_combo.addItem(str(task.get("title") or "Untitled task"), str(task.get("id") or ""))
    layout.addWidget(QLabel("Related task"))
    layout.addWidget(task_combo)
    btn_save = primary_button("Save workspace")

    def save():
        title = title_edit.text().strip()
        if not title:
            title_edit.setFocus()
            return
        try:
            saved = tab_sets.add_tab_set(
                base_dir,
                "workspace",
                title,
                tabs,
                workspace_id=str(getattr(parent, "current_workspace_id", "") or ""),
                notes=[note_combo.currentData()] if note_combo.currentData() else [],
                tasks=[task_combo.currentData()] if task_combo.currentData() else [],
            )
            tab_sets.set_active_research_workspace(base_dir, saved["id"])
        except (OSError, ValueError) as exc:
            QMessageBox.warning(dialog, "Research workspace", f"Could not save workspace:\n{exc}")
            return
        dialog.accept()
        QMessageBox.information(parent, "Research workspace", f"Saved {len(tabs)} tab(s) with linked context.")

    btn_save.clicked.connect(save)
    dialog_footer(layout, primary=btn_save, close=dialog.reject)
    dialog.exec_()

