"""Multi-tab research digest dialog: extract, combine, save, and study."""
from __future__ import annotations

from litebrowser.qt import QtCore, QtWidgets
from litebrowser.core import prefs
from litebrowser.services import browser_digest_service, reading_memory_service
from litebrowser.ui import theme
from litebrowser.ui.dialogs.common import (
    dialog_footer,
    ghost_button,
    primary_button,
    quiet_button,
)
from litebrowser.ui.dialogs.study_builder_dialog import StudyBuilderDialog

Qt = QtCore.Qt
QDialog = QtWidgets.QDialog
QLabel = QtWidgets.QLabel
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QLineEdit = QtWidgets.QLineEdit
QPlainTextEdit = QtWidgets.QPlainTextEdit
QApplication = QtWidgets.QApplication

MAX_DIGEST_TABS = 12
EXTRACT_TIMEOUT_MS = 4500


class TabDigestDialog(QDialog):
    """Turn several open tabs into one offline Markdown research note."""

    def __init__(self, base_dir: str, tabs: list[dict] | None = None, parent=None, on_saved=None):
        super().__init__(parent)
        self.base_dir = base_dir
        self.on_saved = on_saved
        self.markdown = ""
        self._all_tabs = [dict(tab) for tab in (tabs or []) if isinstance(tab, dict)]
        private_count = sum(1 for tab in self._all_tabs if tab.get("private"))
        self._tabs = [tab for tab in self._all_tabs if not tab.get("private")]
        self._pending = []
        self._collected = []
        self._busy = False
        self._active_callback = None
        self.setWindowTitle("Multi-tab digest")
        self.setModal(True)
        self.setMinimumSize(780, 600)
        self.setStyleSheet(theme.dialog_qss(prefs.resolved_auto_theme(base_dir), prefs.get_accent(base_dir)))

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        heading = QLabel("Multi-tab digest — research across open pages")
        heading.setObjectName("DialogTitle")
        layout.addWidget(heading)
        hint_text = (
            "Pick tabs and Mei extracts their visible text on this device, pulls out key points, "
            "and builds one Markdown digest with source links. No AI service or network call is needed."
        )
        if private_count:
            hint_text += f" {private_count} private tab(s) are excluded and never written to this profile."
        hint = QLabel(hint_text)
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        title_row = QtWidgets.QHBoxLayout()
        title_row.setSpacing(6)
        title_row.addWidget(QLabel("Title"))
        self.ed_title = QLineEdit()
        self.ed_title.setPlaceholderText("Optional digest title — defaults to date")
        self.ed_title.setAccessibleName("Digest title")
        title_row.addWidget(self.ed_title, 1)
        layout.addLayout(title_row)

        list_header = QtWidgets.QHBoxLayout()
        list_header.setSpacing(6)
        list_header.addWidget(QLabel("Tabs to include"))
        list_header.addStretch(1)
        self.btn_check_all = quiet_button("Check all", "Tick every listed tab")
        self.btn_check_all.clicked.connect(lambda: self._set_all_checked(True))
        list_header.addWidget(self.btn_check_all)
        self.btn_uncheck_all = quiet_button("Uncheck all", "Untick every listed tab")
        self.btn_uncheck_all.clicked.connect(lambda: self._set_all_checked(False))
        list_header.addWidget(self.btn_uncheck_all)
        layout.addLayout(list_header)

        self.list_tabs = QListWidget()
        self.list_tabs.setObjectName("LedgerList")
        self.list_tabs.setMaximumHeight(190)
        for tab in self._tabs[:40]:
            title = str(tab.get("title") or tab.get("url") or "Untitled tab")
            url = str(tab.get("url") or "")
            item = QListWidgetItem(f"{title}\n{url}")
            item.setData(Qt.UserRole, tab)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.list_tabs.addItem(item)
        if not self.list_tabs.count():
            placeholder = QListWidgetItem("No regular tabs available to digest.")
            placeholder.setFlags(Qt.NoItemFlags)
            self.list_tabs.addItem(placeholder)
        layout.addWidget(self.list_tabs)

        build_row = QtWidgets.QHBoxLayout()
        build_row.setSpacing(8)
        self.btn_build = primary_button("Build digest", "Extract selected tabs and build the digest preview")
        self.btn_build.clicked.connect(self._build_digest)
        build_row.addWidget(self.btn_build)
        self.lbl_status = QLabel(
            "Private tabs excluded." if private_count else "Choose tabs and build the digest."
        )
        self.lbl_status.setObjectName("MutedLabel")
        self.lbl_status.setWordWrap(True)
        build_row.addWidget(self.lbl_status, 1)
        layout.addLayout(build_row)

        self.txt_preview = QPlainTextEdit()
        self.txt_preview.setReadOnly(True)
        self.txt_preview.setPlaceholderText("The generated Markdown digest appears here.")
        layout.addWidget(self.txt_preview, 1)

        self.btn_save = ghost_button("Save to Notes", "Save this digest as a Research note in this profile")
        self.btn_save.setEnabled(False)
        self.btn_save.clicked.connect(self._save_note)
        self.btn_study = ghost_button("Send to Study Builder", "Turn this digest into flashcards, a quiz, or a plan")
        self.btn_study.setEnabled(False)
        self.btn_study.clicked.connect(self._send_to_study)
        self.btn_copy = ghost_button("Copy Markdown", "Copy the digest Markdown to the clipboard")
        self.btn_copy.setEnabled(False)
        self.btn_copy.clicked.connect(self._copy_markdown)
        dialog_footer(layout, secondary=(self.btn_save, self.btn_study, self.btn_copy), close=True)

        self._extract_timer = QtCore.QTimer(self)
        self._extract_timer.setSingleShot(True)
        self._extract_timer.timeout.connect(self._on_extract_timeout)

    # -- tab selection ------------------------------------------------------
    def _set_all_checked(self, checked: bool):
        state = Qt.Checked if checked else Qt.Unchecked
        for row in range(self.list_tabs.count()):
            item = self.list_tabs.item(row)
            if item.flags() & Qt.ItemIsUserCheckable:
                item.setCheckState(state)

    def _selected_tabs(self) -> list[dict]:
        selected = []
        for row in range(self.list_tabs.count()):
            item = self.list_tabs.item(row)
            if not (item.flags() & Qt.ItemIsUserCheckable):
                continue
            if item.checkState() != Qt.Checked:
                continue
            data = item.data(Qt.UserRole)
            if isinstance(data, dict):
                selected.append(dict(data))
        return selected[:MAX_DIGEST_TABS]

    def _set_busy(self, busy: bool):
        self._busy = busy
        self.btn_build.setEnabled(not busy)
        self.btn_save.setEnabled(not busy and bool(self.markdown))
        self.btn_study.setEnabled(not busy and bool(self.markdown))
        self.btn_copy.setEnabled(not busy and bool(self.markdown))

    # -- extraction and digest building ------------------------------------
    def _build_digest(self):
        if self._busy:
            return
        selected = self._selected_tabs()
        if not selected:
            self.lbl_status.setText("Select at least one tab first.")
            return
        self.markdown = ""
        self._set_busy(True)
        self._pending = selected
        self._collected = []
        self._active_callback = None
        self.lbl_status.setText(f"Extracting text from {len(selected)} tab(s)…")
        self._extract_next()

    def _extract_next(self):
        if self._busy is False:
            return
        self._extract_timer.stop()
        self._active_callback = None
        if not self._pending:
            self._finish_extraction()
            return
        tab = self._pending.pop(0)
        provided = str(tab.get("text") or "").strip()
        if provided:
            self._collected.append(
                {"title": tab.get("title", ""), "url": tab.get("url", ""), "text": provided}
            )
            self._extract_next()
            return
        browser = tab.get("browser")
        page = browser.page() if browser is not None and hasattr(browser, "page") else None
        if page is None or not hasattr(page, "runJavaScript"):
            self._extract_next()
            return
        finished = False

        def done(result, _tab=tab):
            nonlocal finished
            if finished:
                return
            finished = True
            self._extract_timer.stop()
            self._active_callback = None
            if self._busy is False:
                return
            text = str(result or "").strip() if isinstance(result, str) else ""
            if text:
                self._collected.append(
                    {
                        "title": _tab.get("title", ""),
                        "url": _tab.get("url", ""),
                        "text": text,
                    }
                )
            self._extract_next()

        self._active_callback = done
        self._extract_timer.start(EXTRACT_TIMEOUT_MS)
        try:
            page.runJavaScript(reading_memory_service.MEMORY_CAPTURE_JS, done)
        except Exception:
            finished = True
            self._extract_timer.stop()
            self._active_callback = None
            QtCore.QTimer.singleShot(0, self._extract_next)

    def _on_extract_timeout(self):
        callback = self._active_callback
        self._active_callback = None
        if callable(callback):
            callback("")

    def _finish_extraction(self):
        self._set_busy(False)
        title = self.ed_title.text().strip()
        self.markdown = browser_digest_service.build_tab_digest(self._collected, title=title)
        self.txt_preview.setPlainText(self.markdown)
        if not self._collected:
            self.lbl_status.setText("No readable text was found in the selected tabs.")
            self.markdown = ""
            self._set_busy(False)
            return
        words = sum(browser_digest_service.word_count(tab.get("text", "")) for tab in self._collected)
        self.lbl_status.setText(
            f"Digest ready: {len(self._collected)} page(s), {words} words. Save it as a note or send it to Study Builder."
        )
        self._set_busy(False)

    # -- actions ------------------------------------------------------------
    def _save_note(self):
        if not self.markdown:
            return
        title = self.ed_title.text().strip() or "Tab digest"
        try:
            note = browser_digest_service.save_digest_note(
                self.base_dir, title, self.markdown, category="Research"
            )
        except Exception as exc:  # noqa: BLE001 - surface the failure to the user
            self.lbl_status.setText(f"Could not save the digest note: {exc}")
            return
        self.lbl_status.setText(f"Saved to Notes as “{note.get('title', title)}” (Research).")
        try:
            from litebrowser.services import tab_sets

            workspace = tab_sets.get_active_research_workspace(self.base_dir)
            if workspace and note.get("id"):
                tab_sets.add_research_reference(self.base_dir, workspace["id"], "note", str(note["id"]))
        except (OSError, ValueError, RuntimeError):
            pass
        if callable(self.on_saved):
            self.on_saved(note)

    def _send_to_study(self):
        if not self.markdown:
            return
        title = self.ed_title.text().strip() or "Tab digest"
        first_url = next(
            (str(tab.get("url") or "") for tab in getattr(self, "_collected", []) if tab.get("url")),
            "",
        )
        source = {"page_title": title, "page_text": self.markdown, "page_url": first_url}
        dialog = StudyBuilderDialog(self.base_dir, source=source, parent=self, on_applied=self._after_study_apply)
        dialog.exec()

    def _after_study_apply(self, *_args):
        self.lbl_status.setText("Study material approved and added from this digest.")
        if callable(self.on_saved):
            self.on_saved(None)

    def _copy_markdown(self):
        if not self.markdown:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.markdown)
            self.lbl_status.setText("Copied digest Markdown to the clipboard.")
