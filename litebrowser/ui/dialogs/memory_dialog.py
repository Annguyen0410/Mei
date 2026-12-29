"""Manage Mei's local Reading Memory: search, preview, forget, opt out."""
from __future__ import annotations

import time

from litebrowser.qt import QtCore, QtWidgets
from litebrowser.core import prefs
from litebrowser.services import reading_memory_service
from litebrowser.ui import theme
from litebrowser.ui.dialogs.common import (
    danger_button,
    dialog_footer,
    ghost_button,
    quiet_button,
)

Qt = QtCore.Qt
QDialog = QtWidgets.QDialog
QLabel = QtWidgets.QLabel
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QLineEdit = QtWidgets.QLineEdit
QPlainTextEdit = QtWidgets.QPlainTextEdit
QCheckBox = QtWidgets.QCheckBox
QMessageBox = QtWidgets.QMessageBox


def _format_size(num_bytes: int) -> str:
    size = max(0, int(num_bytes or 0))
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _format_stamp(value) -> str:
    try:
        stamp = int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return "-"
    if stamp <= 0:
        return "-"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(stamp))


class MemoryDialog(QDialog):
    """Browse and full-text search the pages Mei remembers locally."""

    def __init__(self, base_dir: str, parent=None, on_open_url=None, on_changed=None):
        super().__init__(parent)
        self.base_dir = base_dir
        self.on_open_url = on_open_url
        self.on_changed = on_changed
        self._records: dict[str, dict] = {}
        self.setWindowTitle("Reading memory")
        self.setModal(True)
        self.setMinimumSize(820, 560)
        self.setStyleSheet(theme.dialog_qss(prefs.resolved_auto_theme(base_dir), prefs.get_accent(base_dir)))

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        heading = QLabel("Reading memory — search what you have read")
        heading.setObjectName("DialogTitle")
        layout.addWidget(heading)
        hint = QLabel(
            "Mei can keep a bounded, on-device text copy of regular pages you read so you can "
            "search their content later, even offline. Private windows are never remembered, "
            "pages with password fields are skipped, and you can turn this off or forget pages at any time."
        )
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        toggle_row = QtWidgets.QHBoxLayout()
        toggle_row.setSpacing(8)
        self.chk_enabled = QCheckBox("Remember pages I read in this profile (local only)")
        self.chk_enabled.setChecked(reading_memory_service.is_memory_enabled(base_dir))
        self.chk_enabled.toggled.connect(self._on_toggle_enabled)
        toggle_row.addWidget(self.chk_enabled)
        toggle_row.addStretch(1)
        self.lbl_stats = QLabel("")
        self.lbl_stats.setObjectName("MutedLabel")
        toggle_row.addWidget(self.lbl_stats)
        layout.addLayout(toggle_row)

        search_row = QtWidgets.QHBoxLayout()
        search_row.setSpacing(6)
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("Search titles, URLs, and page text…")
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.setAccessibleName("Search reading memory")
        self.ed_search.textChanged.connect(self._schedule_refresh)
        search_row.addWidget(self.ed_search, 1)
        self.btn_refresh = ghost_button("Refresh", "Reload the memory index from disk")
        self.btn_refresh.clicked.connect(self._refresh_list)
        search_row.addWidget(self.btn_refresh)
        layout.addLayout(search_row)

        split = QtWidgets.QHBoxLayout()
        split.setSpacing(10)
        self.list_pages = QListWidget()
        self.list_pages.setObjectName("LedgerList")
        self.list_pages.setMinimumWidth(300)
        self.list_pages.currentItemChanged.connect(self._on_selection_changed)
        split.addWidget(self.list_pages, 1)

        detail_box = QtWidgets.QFrame()
        detail_box.setObjectName("DialogCard")
        detail_layout = QtWidgets.QVBoxLayout(detail_box)
        detail_layout.setContentsMargins(10, 8, 10, 8)
        detail_layout.setSpacing(6)
        self.lbl_meta = QLabel("Select a remembered page")
        self.lbl_meta.setObjectName("MutedLabel")
        self.lbl_meta.setWordWrap(True)
        detail_layout.addWidget(self.lbl_meta)
        self.txt_preview = QPlainTextEdit()
        self.txt_preview.setReadOnly(True)
        self.txt_preview.setPlaceholderText("Stored page text appears here.")
        detail_layout.addWidget(self.txt_preview, 1)
        detail_actions = QtWidgets.QHBoxLayout()
        detail_actions.setSpacing(6)
        self.btn_open = quiet_button("Open page", "Open the remembered page in the browser")
        self.btn_open.clicked.connect(self._open_selected)
        self.btn_forget = danger_button("Forget page", "Remove this page and its stored text")
        self.btn_forget.clicked.connect(self._forget_selected)
        detail_actions.addWidget(self.btn_open)
        detail_actions.addWidget(self.btn_forget)
        detail_actions.addStretch(1)
        detail_layout.addLayout(detail_actions)
        split.addWidget(detail_box, 2)
        layout.addLayout(split, 1)

        footer_row = QtWidgets.QHBoxLayout()
        footer_row.setSpacing(6)
        self.btn_forget_site = ghost_button("Forget this site", "Remove every remembered page from the selected page's site")
        self.btn_forget_site.clicked.connect(self._forget_site)
        footer_row.addWidget(self.btn_forget_site)
        self.btn_clear = danger_button("Clear all memory", "Remove all remembered pages from this profile")
        self.btn_clear.clicked.connect(self._clear_all)
        footer_row.addWidget(self.btn_clear)
        layout.addLayout(footer_row)
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("MutedLabel")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)
        dialog_footer(layout, secondary=(), close=True)

        self._search_timer = QtCore.QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(220)
        self._search_timer.timeout.connect(self._refresh_list)
        self._refresh_list()

    def _schedule_refresh(self, *_args):
        self._search_timer.start()

    def _update_stats(self, matched: int | None = None):
        stats = reading_memory_service.memory_stats(self.base_dir)
        state = "On" if stats.get("enabled") else "Paused"
        text = f"Memory {state} · {stats.get('pages', 0)} pages · {_format_size(stats.get('bytes', 0))}"
        if matched is not None:
            text += f" · {matched} shown"
        self.lbl_stats.setText(text)

    def _refresh_list(self):
        self._search_timer.stop()
        query = self.ed_search.text().strip()
        if query:
            pages = reading_memory_service.search_memory(self.base_dir, query, limit=60)
        else:
            pages = reading_memory_service.list_memory_pages(self.base_dir)
        current_id = ""
        current = self.list_pages.currentItem()
        if current is not None:
            data = current.data(Qt.UserRole)
            if isinstance(data, dict):
                current_id = str(data.get("id") or "")
        self._records = {}
        self.list_pages.blockSignals(True)
        self.list_pages.clear()
        selected_row = -1
        for index, page in enumerate(pages):
            page_id = str(page.get("id") or "")
            self._records[page_id] = page
            label = str(page.get("title") or page.get("url") or "Untitled")
            domain = str(page.get("domain") or "")
            if domain:
                label = f"{label}\n{domain}"
            if page.get("snippet"):
                label = f"{label}\n{page.get('snippet')}"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, page)
            item.setToolTip(str(page.get("url") or ""))
            self.list_pages.addItem(item)
            if page_id and page_id == current_id:
                selected_row = index
        self.list_pages.blockSignals(False)
        if pages:
            self.list_pages.setCurrentRow(selected_row if selected_row >= 0 else 0)
        else:
            self._show_blank()
        self._update_stats(matched=len(pages) if query else None)

    def _show_blank(self):
        self.lbl_meta.setText(
            "No remembered pages match." if self.ed_search.text().strip() else "No remembered pages yet."
        )
        self.txt_preview.setPlainText("")

    def _selected_record(self) -> dict | None:
        item = self.list_pages.currentItem()
        if item is None:
            return None
        data = item.data(Qt.UserRole)
        return dict(data) if isinstance(data, dict) else None

    def _on_selection_changed(self, *_args):
        item = self._selected_record()
        if item is None:
            self._show_blank()
            return
        title = str(item.get("title") or "Untitled")
        url = str(item.get("url") or "")
        meta = (
            f"{title}\n{url}\n"
            f"{item.get('domain', '')} · {int(item.get('word_count') or 0)} words · "
            f"visited {int(item.get('visit_count') or 1)}× · last saved {_format_stamp(item.get('last_seen'))}"
        )
        self.lbl_meta.setText(meta)
        text = reading_memory_service.read_memory_text(self.base_dir, str(item.get("id") or ""))
        self.txt_preview.setPlainText(text[:30000])

    def _on_toggle_enabled(self, checked: bool):
        reading_memory_service.set_memory_enabled(self.base_dir, bool(checked))
        self.lbl_status.setText(
            "Local memory is on — regular pages you read will be remembered."
            if checked
            else "Local memory is paused. Existing remembered pages are kept until you forget them."
        )
        self._update_stats()
        if callable(self.on_changed):
            self.on_changed()

    def _open_selected(self):
        item = self._selected_record()
        if item is None or not callable(self.on_open_url):
            return
        self.on_open_url(str(item.get("url") or ""))
        self.accept()

    def _forget_selected(self):
        item = self._selected_record()
        if item is None:
            return
        answer = QMessageBox.question(
            self,
            "Forget page",
            "Remove this page and its stored text from local memory?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        reading_memory_service.delete_memory_page(self.base_dir, str(item.get("id") or ""))
        self.lbl_status.setText("Page forgotten.")
        self._refresh_list()
        if callable(self.on_changed):
            self.on_changed()

    def _forget_site(self):
        item = self._selected_record()
        if item is None:
            return
        domain = str(item.get("domain") or "")
        if not domain:
            return
        answer = QMessageBox.question(
            self,
            "Forget this site",
            f"Remove every remembered page from {domain}?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        removed = reading_memory_service.forget_memory_domain(self.base_dir, domain)
        self.lbl_status.setText(f"Forgot {removed} page(s) from {domain}.")
        self._refresh_list()
        if callable(self.on_changed):
            self.on_changed()

    def _clear_all(self):
        count = len(reading_memory_service.list_memory_pages(self.base_dir))
        if count <= 0:
            self.lbl_status.setText("Local memory is already empty.")
            return
        answer = QMessageBox.question(
            self,
            "Clear local memory",
            f"Remove all {count} remembered pages and their stored text? Notes already created are kept.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        removed = reading_memory_service.clear_memory(self.base_dir)
        self.lbl_status.setText(f"Cleared {removed} remembered page(s).")
        self._refresh_list()
        if callable(self.on_changed):
            self.on_changed()
