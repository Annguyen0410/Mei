"""Review and manage persistent web highlights / quote and PDF notes."""
from __future__ import annotations

from litebrowser.qt import QtCore, QtWidgets
from litebrowser.core import prefs
from litebrowser.services import highlight_service
from litebrowser.ui import theme
from litebrowser.ui.dialogs.common import (
    danger_button,
    dialog_footer,
    ghost_button,
    primary_button,
    quiet_button,
)

Qt = QtCore.Qt
QDialog = QtWidgets.QDialog
QLabel = QtWidgets.QLabel
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QPushButton = QtWidgets.QPushButton
QComboBox = QtWidgets.QComboBox
QLineEdit = QtWidgets.QLineEdit
QPlainTextEdit = QtWidgets.QPlainTextEdit
QMessageBox = QtWidgets.QMessageBox


class HighlightsDialog(QDialog):
    """Browse highlights by page, desk, topic or text and turn them into notes/cards."""

    def __init__(self, base_dir: str, parent=None, on_open_url=None, on_changed=None):
        super().__init__(parent)
        self.base_dir = base_dir
        self.on_open_url = on_open_url
        self.on_changed = on_changed
        self._items = []
        self.setWindowTitle("Highlights & annotations")
        self.setModal(True)
        self.setMinimumSize(740, 540)
        self.setStyleSheet(theme.dialog_qss(prefs.resolved_auto_theme(base_dir), prefs.get_accent(base_dir)))

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        heading = QLabel("Highlights & annotations")
        heading.setObjectName("DialogTitle")
        layout.addWidget(heading)
        hint = QLabel("Saved highlights are kept per page in this profile. Private windows never save highlights.")
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        filters = QtWidgets.QHBoxLayout()
        filters.setSpacing(6)
        filters.addWidget(QLabel("View"))
        self.cmb_view = QComboBox()
        self.cmb_view.addItem("All highlights", "all")
        self.cmb_view.addItem("By page", "page")
        self.cmb_view.addItem("By desk", "desk")
        self.cmb_view.addItem("By topic", "topic")
        filters.addWidget(self.cmb_view)
        self.cmb_filter = QComboBox()
        self.cmb_filter.setMinimumWidth(160)
        filters.addWidget(self.cmb_filter)
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("Search highlights, notes, tags...")
        self.ed_search.setClearButtonEnabled(True)
        filters.addWidget(self.ed_search, 1)
        layout.addLayout(filters)

        color_row = QtWidgets.QHBoxLayout()
        color_row.setSpacing(6)
        color_row.addWidget(QLabel("Color"))
        self.cmb_color_filter = QComboBox()
        self.cmb_color_filter.addItem("Any color", "")
        for color in highlight_service.COLORS:
            self.cmb_color_filter.addItem(color.title(), color)
        color_row.addWidget(self.cmb_color_filter)
        color_row.addStretch(1)
        self.btn_add_quote = ghost_button("Add quote / PDF note...", "Save a quote or a PDF excerpt with page number")
        self.btn_add_quote.clicked.connect(self._open_quote_dialog)
        color_row.addWidget(self.btn_add_quote)
        layout.addLayout(color_row)

        split = QtWidgets.QHBoxLayout()
        split.setSpacing(10)
        self.list_highlights = QListWidget()
        self.list_highlights.setObjectName("LedgerList")
        self.list_highlights.setMinimumWidth(280)
        split.addWidget(self.list_highlights, 1)

        detail_box = QtWidgets.QFrame()
        detail_box.setObjectName("DialogCard")
        detail_layout = QtWidgets.QVBoxLayout(detail_box)
        detail_layout.setContentsMargins(10, 8, 10, 8)
        detail_layout.setSpacing(6)
        self.lbl_meta = QLabel("Select a highlight")
        self.lbl_meta.setObjectName("MutedLabel")
        self.lbl_meta.setWordWrap(True)
        detail_layout.addWidget(self.lbl_meta)
        self.txt_text = QPlainTextEdit()
        self.txt_text.setReadOnly(True)
        self.txt_text.setMaximumHeight(110)
        detail_layout.addWidget(self.txt_text)
        self.ed_note = QPlainTextEdit()
        self.ed_note.setPlaceholderText("Add a note...")
        self.ed_note.setMaximumHeight(80)
        detail_layout.addWidget(self.ed_note)
        edit_row = QtWidgets.QHBoxLayout()
        edit_row.setSpacing(6)
        edit_row.addWidget(QLabel("Tags"))
        self.ed_tags = QLineEdit()
        self.ed_tags.setPlaceholderText("comma, separated")
        edit_row.addWidget(self.ed_tags, 1)
        self.cmb_edit_color = QComboBox()
        for color in highlight_service.COLORS:
            self.cmb_edit_color.addItem(color.title(), color)
        edit_row.addWidget(self.cmb_edit_color)
        detail_layout.addLayout(edit_row)
        detail_actions = QtWidgets.QHBoxLayout()
        detail_actions.setSpacing(6)
        self.btn_save = ghost_button("Save annotation", "Save the note, tags and color")
        self.btn_save.clicked.connect(self._save_selected)
        self.btn_to_note = ghost_button("To note", "Create a local note from this highlight")
        self.btn_to_note.clicked.connect(self._to_note)
        self.btn_to_card = ghost_button("To card", "Create a flashcard from this highlight")
        self.btn_to_card.clicked.connect(self._to_card)
        self.btn_open = quiet_button("Open page", "Open the source page in the browser")
        self.btn_open.clicked.connect(self._open_selected)
        self.btn_delete = danger_button("Delete", "Delete this highlight")
        self.btn_delete.clicked.connect(self._delete_selected)
        for button in (self.btn_to_note, self.btn_to_card, self.btn_open, self.btn_delete):
            detail_actions.addWidget(button)
        detail_actions.addStretch(1)
        detail_layout.addLayout(detail_actions)
        split.addWidget(detail_box, 1)
        layout.addLayout(split, 1)

        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("MutedLabel")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)
        dialog_footer(layout, primary=self.btn_save, close=True)

        self.cmb_view.currentIndexChanged.connect(self._on_view_changed)
        self.cmb_filter.currentIndexChanged.connect(lambda _idx: self.refresh())
        self.cmb_color_filter.currentIndexChanged.connect(lambda _idx: self.refresh())
        self.ed_search.textChanged.connect(lambda _text: self.refresh())
        self.list_highlights.currentItemChanged.connect(self._on_selection_changed)
        self._on_view_changed()
        self.refresh()

    # -- filtering ----------------------------------------------------------
    def _on_view_changed(self, _index=None):
        mode = self.cmb_view.currentData()
        self.cmb_filter.blockSignals(True)
        self.cmb_filter.clear()
        if mode == "page":
            for entry in highlight_service.highlight_pages(self.base_dir):
                self.cmb_filter.addItem(f"{entry['title']} ({entry['count']})", entry["url"])
            self.cmb_filter.setVisible(self.cmb_filter.count() > 0)
        elif mode == "desk":
            for entry in highlight_service.highlight_desks(self.base_dir):
                self.cmb_filter.addItem(f"{entry['desk']} ({entry['count']})", entry["desk"])
            self.cmb_filter.setVisible(self.cmb_filter.count() > 0)
        elif mode == "topic":
            for entry in highlight_service.highlight_topics(self.base_dir):
                self.cmb_filter.addItem(f"{entry['tag']} ({entry['count']})", entry["tag"])
            self.cmb_filter.setVisible(self.cmb_filter.count() > 0)
        else:
            self.cmb_filter.setVisible(False)
        self.cmb_filter.blockSignals(False)
        self.refresh()

    def refresh(self):
        mode = self.cmb_view.currentData()
        value = self.cmb_filter.currentData() or ""
        kwargs = {
            "query": self.ed_search.text().strip(),
            "color": self.cmb_color_filter.currentData() or "",
        }
        if mode == "page":
            kwargs["url"] = value
        elif mode == "desk":
            kwargs["desk"] = value
        elif mode == "topic":
            kwargs["tag"] = value
        self._items = highlight_service.list_highlights(self.base_dir, **kwargs)
        self.list_highlights.blockSignals(True)
        self.list_highlights.clear()
        current_id = getattr(self, "_current_id", "")
        selected_row = -1
        for row, item in enumerate(self._items):
            title = item.get("title") or item.get("url") or "Highlight"
            excerpt = " ".join(str(item.get("text") or "").split())[:120]
            label = f"[{item.get('color', 'yellow')}] {title}\n{excerpt}"
            if item.get("note"):
                label += f"\nNote: {item['note'][:90]}"
            if item.get("tags"):
                label += f"\nTags: {', '.join(item['tags'])}"
            entry = QListWidgetItem(label)
            entry.setData(Qt.UserRole, item.get("id", ""))
            self.list_highlights.addItem(entry)
            if item.get("id") == current_id:
                selected_row = row
        self.list_highlights.blockSignals(False)
        if selected_row >= 0:
            self.list_highlights.setCurrentRow(selected_row)
        elif self._items:
            self.list_highlights.setCurrentRow(0)
        else:
            self._clear_detail()
            self.lbl_status.setText("No highlights yet. Select text on a page and choose Highlight, or add a quote/PDF note.")

    def _selected(self):
        entry = self.list_highlights.currentItem()
        if entry is None:
            return None
        target = entry.data(Qt.UserRole)
        return next((item for item in self._items if item.get("id") == target), None)

    def _clear_detail(self):
        self._current_id = ""
        self.lbl_meta.setText("Select a highlight")
        self.txt_text.setPlainText("")
        self.ed_note.setPlainText("")
        self.ed_tags.setText("")
        for button in (self.btn_save, self.btn_to_note, self.btn_to_card, self.btn_open, self.btn_delete):
            button.setEnabled(False)

    def _on_selection_changed(self, *_args):
        item = self._selected()
        if item is None:
            self._clear_detail()
            return
        self._current_id = item.get("id", "")
        meta = f"{item.get('title', '')}\n{item.get('url', '')}"
        if item.get("page"):
            meta += f"\nPage {item.get('page')}"
        meta += f"\n{item.get('kind', 'web')} · added {item.get('created_at', 0)}"
        self.lbl_meta.setText(meta.strip())
        self.txt_text.setPlainText(item.get("text", ""))
        self.ed_note.setPlainText(item.get("note", ""))
        self.ed_tags.setText(", ".join(item.get("tags", [])))
        idx = self.cmb_edit_color.findData(item.get("color", "yellow"))
        if idx >= 0:
            self.cmb_edit_color.setCurrentIndex(idx)
        for button in (self.btn_save, self.btn_to_note, self.btn_to_card, self.btn_open, self.btn_delete):
            button.setEnabled(True)
        self.btn_open.setEnabled(bool(item.get("url")) and callable(self.on_open_url))

    # -- annotation actions -------------------------------------------------
    def _save_selected(self):
        item = self._selected()
        if item is None:
            return
        try:
            highlight_service.update_highlight(
                self.base_dir,
                item["id"],
                note=self.ed_note.toPlainText(),
                tags=self.ed_tags.text(),
                color=self.cmb_edit_color.currentData(),
            )
        except (OSError, ValueError) as exc:
            self.lbl_status.setText(f"Could not save annotation: {exc}")
            return
        self.lbl_status.setText("Annotation saved.")
        self.refresh()
        if callable(self.on_changed):
            self.on_changed()

    def _to_note(self):
        item = self._selected()
        if item is None:
            return
        try:
            note = highlight_service.highlight_to_note(self.base_dir, item["id"])
        except (OSError, ValueError) as exc:
            self.lbl_status.setText(f"Could not create note: {exc}")
            return
        if note is None:
            self.lbl_status.setText("Could not create note from this highlight.")
            return
        self.lbl_status.setText(f"Saved note: {note.get('title', '')}")
        self.refresh()
        if callable(self.on_changed):
            self.on_changed()

    def _to_card(self):
        item = self._selected()
        if item is None:
            return
        try:
            card = highlight_service.highlight_to_card(self.base_dir, item["id"], back=item.get("note", ""))
        except (OSError, ValueError) as exc:
            self.lbl_status.setText(f"Could not create flashcard: {exc}")
            return
        if card is None:
            self.lbl_status.setText("Could not create flashcard from this highlight.")
            return
        self.lbl_status.setText("Flashcard created from highlight.")
        self.refresh()
        if callable(self.on_changed):
            self.on_changed()

    def _open_selected(self):
        item = self._selected()
        if item is None or not callable(self.on_open_url):
            return
        self.on_open_url(item.get("url", ""))
        self.accept()

    def _delete_selected(self):
        item = self._selected()
        if item is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete highlight",
            "Delete this highlight? Notes or cards already created from it are kept.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        highlight_service.delete_highlight(self.base_dir, item["id"])
        self._current_id = ""
        self.lbl_status.setText("Highlight deleted.")
        self._on_view_changed()
        if callable(self.on_changed):
            self.on_changed()

    def _open_quote_dialog(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Add quote / PDF note")
        dialog.setMinimumWidth(460)
        form = QtWidgets.QVBoxLayout(dialog)
        form.setContentsMargins(16, 14, 16, 12)
        form.setSpacing(8)
        url_field = QLineEdit()
        url_field.setPlaceholderText("https://... or file:///.../paper.pdf")
        title_field = QLineEdit()
        title_field.setPlaceholderText("Source title")
        text_field = QPlainTextEdit()
        text_field.setPlaceholderText("Quote or excerpt")
        text_field.setMaximumHeight(120)
        note_field = QPlainTextEdit()
        note_field.setPlaceholderText("Your note (optional)")
        note_field.setMaximumHeight(70)
        tags_field = QLineEdit()
        tags_field.setPlaceholderText("tags, comma separated")
        page_field = QLineEdit()
        page_field.setPlaceholderText("PDF page number (optional)")
        for label, widget in (
            ("Source URL", url_field),
            ("Title", title_field),
            ("Excerpt", text_field),
            ("Note", note_field),
            ("Tags", tags_field),
            ("PDF page", page_field),
        ):
            form.addWidget(QLabel(label))
            form.addWidget(widget)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        cancel = quiet_button("Cancel", "Close without adding")
        cancel.clicked.connect(dialog.reject)
        save = primary_button("Save quote", "Save this quote or PDF excerpt as a highlight")
        row.addWidget(cancel)
        row.addWidget(save)
        form.addLayout(row)

        def save_quote():
            excerpt = text_field.toPlainText().strip()
            if not excerpt:
                self.lbl_status.setText("Enter an excerpt to save.")
                return
            page_value = None
            raw_page = page_field.text().strip()
            if raw_page:
                try:
                    page_value = int(raw_page)
                except ValueError:
                    self.lbl_status.setText("Page number must be a whole number.")
                    return
            kind = "pdf" if page_value else "quote"
            try:
                highlight_service.add_highlight(
                    self.base_dir,
                    url_field.text().strip(),
                    title_field.text().strip() or "Quote / PDF note",
                    excerpt,
                    note=note_field.toPlainText(),
                    tags=tags_field.text(),
                    kind=kind,
                    page=page_value,
                )
            except (OSError, ValueError) as exc:
                self.lbl_status.setText(f"Could not save quote: {exc}")
                return
            dialog.accept()
            self.lbl_status.setText("Quote saved.")
            self._on_view_changed()
            if callable(self.on_changed):
                self.on_changed()

        save.clicked.connect(save_quote)
        dialog.exec_()
