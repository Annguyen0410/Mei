"""Notes page for the personal window (R4 extraction).

Moved verbatim; ``PersonalWindow`` mixes this in, so the public API is unchanged.
"""
import os
import re
import time

from litebrowser.services import link_service, personal_plan
from litebrowser.ui.dialogs.common import ghost_button, primary_button
from litebrowser.qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
QStringListModel = QtCore.QStringListModel
QTimer = QtCore.QTimer
Qt = QtCore.Qt
QColor = QtGui.QColor
QFont = QtGui.QFont
QPixmap = QtGui.QPixmap
QTextCursor = QtGui.QTextCursor
QCheckBox = QtWidgets.QCheckBox
QComboBox = QtWidgets.QComboBox
QCompleter = QtWidgets.QCompleter
QFrame = QtWidgets.QFrame
QGridLayout = QtWidgets.QGridLayout
QHBoxLayout = QtWidgets.QHBoxLayout
QInputDialog = QtWidgets.QInputDialog
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QMessageBox = QtWidgets.QMessageBox
QPlainTextEdit = QtWidgets.QPlainTextEdit
QPushButton = QtWidgets.QPushButton
QSplitter = QtWidgets.QSplitter
QTextEdit = QtWidgets.QTextEdit
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.services import (flashcard_service, personal_service)
from litebrowser.core import prefs
from litebrowser.ui import components, theme
from litebrowser.ui.personal_support import (NEURAL_GRAPH_MAX_NOTES, NOTE_FONT_DEFAULT, NOTE_FONT_SIZES, NOTE_ID_ROLE, NOTE_MEASURE_MAX, _note_preview, _note_row_payload, _repolish)
from litebrowser.ui.personal_widgets import (CategoryDropList, ITEM_ACCESSIBLE_TEXT, MeiNotesList, NOTE_ROW_ROLE, NeuralGraphWidget, NoteRowDelegate, WIKILINK_RE, WikiLinkHighlighter)


class NotesPageMixin:
    """The notes page: editor, categories, backlinks, attachments, find."""

    def _build_notes_page(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(24, 18, 24, 22)
        l.setSpacing(12)
        l.addWidget(components.page_header("Notes", "A quiet page for reading, writing and linking ideas", kicker="SafeVault"))
        top_row = QHBoxLayout()
        self.ed_note_search = QLineEdit()
        self.ed_note_search.setPlaceholderText("Search notes in SafeVault…")
        self.ed_note_search.setAccessibleName("Search notes")
        self.ed_note_search.setClearButtonEnabled(True)
        # This resets the *list* (category filter and selection), so it sits with
        # the list it resets instead of floating above both columns.
        self.btn_note_back = components.chip("All notes", checkable=False)
        self.btn_note_back.setToolTip("Clear the category filter and show every note")
        self.btn_note_back.setAccessibleName("Show all notes")
        self.cmb_note_category = QComboBox()
        self.cmb_note_category.setEditable(True)
        self.cmb_note_category.setMinimumWidth(130)
        self.cmb_note_font = QComboBox()
        # Pixel sizes, matching how the editor font is applied (see
        # _apply_note_font_size): the old list was point sizes while the control
        # was labelled as a size in the editor's own pixels.
        self.cmb_note_font.addItems([str(size) for size in NOTE_FONT_SIZES])
        self.btn_new_note = primary_button("New note", "Create a note in the category named in the filter")
        self.btn_delete_note = QPushButton("Delete")
        self.btn_save_note = QPushButton("Save")
        self.btn_save_note.setObjectName("NoteSave")
        # Set explicitly so the themed rule is deterministic rather than
        # depending on a property that no one has written yet.
        self.btn_save_note.setProperty("dirty", False)
        self.btn_note_ai = ghost_button("Ask AI", "Ask the assistant about this note")
        self.btn_note_flash = ghost_button(
            "⇄ Make flashcard",
            "Create a flashcard from the selected text (front = selection, back = prompt)",
        )
        self.chk_neural_graph = QCheckBox("Show neural graph")
        self.chk_neural_graph.setChecked(prefs.get_show_neural_notes_graph(self.base_dir))
        self.chk_neural_graph.toggled.connect(self._on_neural_graph_toggled)
        top_row.addWidget(self.ed_note_search, 1)
        top_row.addWidget(self.cmb_note_category)
        self.cmb_note_category.setAccessibleName("Filter notes by category")
        self.cmb_note_category.setMaximumWidth(160)
        self.ed_note_search.setMinimumWidth(0)
        top_row.addWidget(self.btn_new_note)
        l.addLayout(top_row)
        # Save, New note and the note title stay outside this row. Everything
        # occasional (flashcards, AI, delete, text size, the graph) folds into
        # one collapsible Tools row inside the writing column.
        self.lbl_note_save = QLabel("Saved locally")
        self.lbl_note_save.setObjectName("NoteSaveState")
        self.lbl_note_save.setAccessibleName("Note save status")
        self.lbl_note_save.setProperty("state", "saved")
        self.btn_note_tools = components.chip("Tools ▾", checkable=True, checked=False)
        self.btn_note_tools.setToolTip("Flashcards, AI, delete, text size and the neural graph")
        self.btn_note_tools.toggled.connect(self._toggle_note_tools)
        self._note_tools = QWidget()
        tools = QGridLayout(self._note_tools)
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setSpacing(6)
        tools.addWidget(self.btn_note_ai, 0, 0)
        tools.addWidget(self.btn_note_flash, 0, 1)
        tools.addWidget(self.btn_delete_note, 0, 2)
        self.btn_delete_note.setObjectName("DangerButton")
        font_caption = QLabel("Text size")
        font_caption.setObjectName("MutedLabel")
        tools.addWidget(font_caption, 1, 0)
        tools.addWidget(self.cmb_note_font, 1, 1)
        self.cmb_note_font.setAccessibleName("Note text size")
        self.cmb_note_font.setToolTip("Writing size for the note editor")
        self.cmb_note_font.setCurrentText(str(NOTE_FONT_DEFAULT))
        tools.addWidget(self.chk_neural_graph, 1, 2)
        self._note_tools.hide()
        # Transient messages get their own line at the foot of the page, so a
        # move or a wiki-link open never rewrites the note's title (see _flash).
        self.lbl_note_status = QLabel("")
        self.lbl_note_status.setObjectName("NoteStatus")
        self.lbl_note_status.setAccessibleName("Note status message")
        self.lbl_note_status.setWordWrap(True)
        self.lbl_note_status.hide()

        # Find-within-note toolbar. It lives inside the writing column, not
        # above the whole page: two full-width search fields stacked on top of
        # each other made it unclear which one searched what.
        self._find_bar = QWidget()
        self._find_bar.setObjectName("NoteFindBar")
        find_row = QHBoxLayout(self._find_bar)
        find_row.setContentsMargins(0, 0, 0, 0)
        find_row.setSpacing(6)
        self.ed_note_find = QLineEdit()
        self.ed_note_find.setObjectName("NoteFind")
        self.ed_note_find.setPlaceholderText("Find in this note…")
        self.btn_find_prev = QPushButton("‹")
        self.btn_find_prev.setObjectName("FindStep")
        self.btn_find_prev.setToolTip("Previous match")
        self.btn_find_next = QPushButton("›")
        self.btn_find_next.setObjectName("FindStep")
        self.btn_find_next.setToolTip("Next match")
        self.lbl_find_count = QLabel("")
        self.lbl_find_count.setObjectName("MutedLabel")
        find_row.addWidget(self.ed_note_find, 1)
        find_row.addWidget(self.btn_find_prev)
        find_row.addWidget(self.btn_find_next)
        find_row.addWidget(self.lbl_find_count)

        split = QSplitter(Qt.Horizontal)
        left_pane = QWidget()
        left_pane.setObjectName("NoteListPane")
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(4)
        # The shelf names itself and says how much of the vault it is showing.
        self._notes_header = components.section_header("Notes", "No notes yet", action=self.btn_note_back)
        self._notes_header_subtitle = getattr(self._notes_header, "_subtitle", None)
        left_layout.addWidget(self._notes_header)
        self.notes_list = MeiNotesList(self)
        self.notes_list.setObjectName("CafeList")
        # A narrow shelf must elide its titles, not slice them mid-word.
        self.notes_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.notes_list.setTextElideMode(Qt.ElideRight)
        self.notes_list.setItemDelegate(NoteRowDelegate(self.notes_list, base_dir=self.base_dir))
        self.notes_list.setUniformItemSizes(True)
        self.notes_list.currentItemChanged.connect(self._load_selected_note)
        left_layout.addWidget(self.notes_list, 1)
        left_layout.addWidget(components.rule())
        categories_hint = QLabel("Drag a note to a category to move it")
        categories_hint.setObjectName("MutedLabel")
        categories_hint.setWordWrap(True)
        left_layout.addWidget(categories_hint)
        self._categories_hint = categories_hint
        self.categories_list = CategoryDropList(self)
        self.categories_list.setObjectName("CafeList")
        self.categories_list.setMaximumHeight(150)
        left_layout.addWidget(self.categories_list)
        split.addWidget(left_pane)
        editor_wrap = QWidget()
        editor_wrap.setObjectName("NoteWritingColumn")
        self._writing_column = editor_wrap
        editor_wrap.installEventFilter(self)
        editor_layout = QVBoxLayout(editor_wrap)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(8)
        # Kept so the writing column's measure can be inset on a wide window.
        self._editor_layout = editor_layout
        self.neural_graph = NeuralGraphWidget()
        editor_layout.addWidget(self.neural_graph)
        # The open note's own header: which note this is, whether it is saved,
        # and the verbs that act on it — Save next to the text it saves.
        self._note_head = QWidget()
        self._note_head.setObjectName("NoteHead")
        head_row = QHBoxLayout(self._note_head)
        head_row.setContentsMargins(2, 0, 0, 0)
        head_row.setSpacing(8)
        self.lbl_note_title = QLabel("No note selected")
        self.lbl_note_title.setObjectName("NoteTitleLabel")
        self.lbl_note_title.setWordWrap(True)
        head_row.addWidget(self.lbl_note_title, 1)
        head_row.addWidget(self.lbl_note_save)
        head_row.addWidget(self.btn_save_note)
        head_row.addWidget(self.btn_note_tools)
        editor_layout.addWidget(self._note_head)
        editor_layout.addWidget(self._note_tools)
        editor_layout.addWidget(self._find_bar)
        self.lbl_note_image = QLabel()
        self.lbl_note_image.setAlignment(Qt.AlignCenter)
        self.lbl_note_image.hide()
        editor_layout.addWidget(self.lbl_note_image)
        self.btn_open_note_image = QPushButton("Open image")
        self.btn_open_note_image.setToolTip("Open the attached image at full size")
        self.btn_open_note_image.hide()
        editor_layout.addWidget(self.btn_open_note_image)
        # Nothing open: say so, and offer the one next step. A live editor with
        # no note behind it looked broken and quietly dropped what was typed.
        self._note_empty = QFrame()
        self._note_empty.setObjectName("EmptyState")
        empty_box = QVBoxLayout(self._note_empty)
        empty_box.setContentsMargins(24, 28, 24, 28)
        empty_box.setSpacing(8)
        empty_box.setAlignment(Qt.AlignCenter)
        empty_art = QLabel()
        empty_art.setObjectName("EmptyArt")
        empty_art.setAlignment(Qt.AlignCenter)
        empty_art.setPixmap(components.illustration("page", 62))
        empty_box.addWidget(empty_art, 0, Qt.AlignHCenter)
        self._note_empty_title = QLabel("Pick a note to start writing")
        self._note_empty_title.setObjectName("NoteEmptyTitle")
        self._note_empty_title.setAlignment(Qt.AlignCenter)
        self._note_empty_title.setWordWrap(True)
        empty_box.addWidget(self._note_empty_title)
        self._note_empty_hint = QLabel("")
        self._note_empty_hint.setObjectName("NoteEmptyHint")
        self._note_empty_hint.setAlignment(Qt.AlignCenter)
        self._note_empty_hint.setWordWrap(True)
        empty_box.addWidget(self._note_empty_hint)
        empty_actions = QHBoxLayout()
        empty_actions.setSpacing(8)
        empty_actions.addStretch(1)
        self.btn_empty_new = primary_button("New note", "Create a note in the category named in the filter")
        self.btn_empty_new.clicked.connect(self._create_note)
        empty_actions.addWidget(self.btn_empty_new)
        self.btn_empty_search = ghost_button("Search notes…", "Jump to the note search field")
        self.btn_empty_search.clicked.connect(self._focus_note_search)
        empty_actions.addWidget(self.btn_empty_search)
        empty_actions.addStretch(1)
        empty_box.addLayout(empty_actions)
        self._note_empty.hide()
        editor_layout.addWidget(self._note_empty, 1)
        self.note_editor = QPlainTextEdit()
        self.note_editor.setObjectName("NoteEditor")
        self.note_editor.setAccessibleName("Note content")
        self.note_editor.setFont(components._font(NOTE_FONT_DEFAULT, components.WEIGHT_NORMAL))
        self.note_editor.setPlaceholderText("Longform notes, clipped notes, study notes...\n\nTip: type [[ to link another note — Obsidian-style, with autocomplete.")
        editor_layout.addWidget(self.note_editor, 1)
        # Wiki-links: accent-highlight [[targets]] + completion from note titles.
        self._wiki_highlighter = WikiLinkHighlighter(
            self.note_editor.document(), lambda: theme.palette(base_dir=self.base_dir)
        )
        self._wiki_completer = QCompleter(self)
        try:
            self._wiki_completer.setCaseSensitivity(Qt.CaseInsensitive)
        except AttributeError:
            self._wiki_completer.setCaseSensitivity(Qt.CaseInsensitive if hasattr(Qt, "CaseInsensitive") else False)
        self._wiki_completer.setCompletionMode(
            QCompleter.CompletionMode.PopupCompletion if hasattr(QCompleter, "CompletionMode") else QCompleter.PopupCompletion
        )
        self._wiki_completer.activated.connect(self._insert_wiki_link)
        self._wiki_start = -1
        self.lbl_note_stats = QLabel("0 words · 0 characters")
        self.lbl_note_stats.setObjectName("MutedLabel")
        editor_layout.addWidget(self.lbl_note_stats)
        self.lbl_backlinks = QLabel("")
        self.lbl_backlinks.setObjectName("MutedLabel")
        self.lbl_backlinks.setWordWrap(True)
        self.lbl_backlinks.setTextFormat(Qt.RichText)
        self.lbl_backlinks.hide()
        editor_layout.addWidget(self.lbl_backlinks)
        # Entity links: note <-> planner item / card / page, stored once in
        # entity_links.json so both directions always agree.
        self.links_list = QListWidget()
        self.links_list.setObjectName("CafeList")
        self.links_list.setMaximumHeight(84)
        self.links_list.setToolTip("Links between this note and planner items, cards, or pages")
        self.links_list.hide()
        editor_layout.addWidget(self.links_list)
        links_row = QHBoxLayout()
        self.btn_note_link_add = QPushButton("Link…")
        self.btn_note_link_add.setToolTip("Link this note to a planner item")
        self.btn_note_link_remove = QPushButton("Unlink")
        self.btn_note_link_remove.setToolTip("Remove the selected link")
        links_row.addWidget(self.btn_note_link_add)
        links_row.addWidget(self.btn_note_link_remove)
        links_row.addStretch(1)
        editor_layout.addLayout(links_row)
        # Click a [[wiki-link]] in the editor (Ctrl+click safer than plain):
        self.note_editor.mousePressEvent = self._note_mouse_press  # type: ignore[assignment]
        split.addWidget(editor_wrap)
        self._notes_splitter = split
        split.setChildrenCollapsible(False)
        split.setHandleWidth(10)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([250, 800])
        split.splitterMoved.connect(lambda *_: self._apply_notes_measure())
        l.addWidget(split, 1)
        l.addWidget(self.lbl_note_status)

        self.ed_note_search.textChanged.connect(self._schedule_notes_refresh)
        self.btn_note_back.clicked.connect(self._back_to_all_notes)
        self.btn_open_note_image.clicked.connect(self._open_note_image)
        self.ed_note_find.textChanged.connect(self._find_in_note)
        self.btn_find_prev.clicked.connect(self._find_prev)
        self.btn_find_next.clicked.connect(self._find_next)
        self.cmb_note_category.currentTextChanged.connect(lambda _value: self._refresh_notes())
        self.cmb_note_font.currentTextChanged.connect(self._apply_note_font_size)
        self.btn_new_note.clicked.connect(self._create_note)
        self.btn_delete_note.clicked.connect(self._delete_note)
        self.btn_save_note.clicked.connect(self._save_note)
        self.btn_note_ai.clicked.connect(self._ask_ai_about_note)
        self.btn_note_flash.clicked.connect(self._make_flashcard_from_selection)
        self.btn_note_link_add.clicked.connect(self._add_note_link)
        self.btn_note_link_remove.clicked.connect(self._remove_note_link)
        self.links_list.itemDoubleClicked.connect(self._open_entity_link)
        self.note_editor.textChanged.connect(self._on_note_text_changed)
        self._note_idle_timer = QTimer(self)
        self._note_idle_timer.setSingleShot(True)
        self._note_idle_timer.setInterval(250)
        self._note_idle_timer.timeout.connect(self._on_note_edit_idle)
        self._notes_search_timer = QTimer(self)
        self._notes_search_timer.setSingleShot(True)
        self._notes_search_timer.setInterval(250)
        self._notes_search_timer.timeout.connect(self._refresh_notes)
        if not self.embedded:
            self.btn_note_ai.hide()
        self._apply_neural_graph_visibility()
        # Nothing is open yet on a cold start: the column states that instead of
        # presenting a live editor with no note behind it.
        self._apply_note_font_size()
        self._set_writing_active(False)
        return w

    def _schedule_notes_refresh(self):
        """Debounce list rebuilds so typing in the search box stays smooth."""
        self._notes_search_timer.start()

    def _on_neural_graph_toggled(self, checked: bool):
        prefs.set_show_neural_notes_graph(self.base_dir, checked)
        self._apply_neural_graph_visibility()
        if checked and hasattr(self, "notes_list"):
            all_notes = personal_service.list_notes(self.base_dir, "")
            self.neural_graph.set_notes(all_notes[:NEURAL_GRAPH_MAX_NOTES], total_note_count=len(all_notes))

    def _apply_neural_graph_visibility(self):
        if not hasattr(self, "neural_graph") or not hasattr(self, "chk_neural_graph"):
            return
        on = self.chk_neural_graph.isChecked()
        self.neural_graph.setVisible(on)
        if on:
            self.neural_graph.setMinimumHeight(120)
            self.neural_graph.setMaximumHeight(150)
            self.neural_graph.set_animation_running(True)
        else:
            self.neural_graph.setMinimumHeight(0)
            self.neural_graph.setMaximumHeight(0)
            self.neural_graph.set_animation_running(False)

    def _apply_note_font_size(self):
        """The writing size, applied where Qt actually reads it.

        The editor is styled by the window stylesheet, which re-applies its own
        font at every polish — the old ``setPointSize`` on the widget font was
        therefore a no-op (and mixed point sizes into a combo labelled in
        pixels). The size is a themed stylesheet rule selected by a dynamic
        property; the document font is then synced to the polished widget font
        so layout and cursor agree.
        """
        try:
            size = int(self.cmb_note_font.currentText())
        except (TypeError, ValueError):
            size = NOTE_FONT_DEFAULT
        size = min(max(size, min(NOTE_FONT_SIZES)), max(NOTE_FONT_SIZES))
        self.note_editor.setProperty("textSize", str(size))
        style = self.note_editor.style()
        if style is not None:
            style.unpolish(self.note_editor)
            style.polish(self.note_editor)
        font = QFont(self.note_editor.font())
        if font.pixelSize() > 0:
            document = self.note_editor.document()
            if document is not None:
                document.setDefaultFont(font)
        self.note_editor.update()

    def _toggle_note_tools(self, checked: bool):
        self._note_tools.setVisible(bool(checked))
        self.btn_note_tools.setText("Tools ▴" if checked else "Tools ▾")
        self.btn_note_tools.setToolTip(
            "Hide the note tools" if checked else "Flashcards, AI, delete, text size and the neural graph"
        )

    def _focus_note_search(self):
        self.ed_note_search.setFocus()
        self.ed_note_search.selectAll()

    def _apply_notes_measure(self):
        """Keep prose lines readable on a wide window.

        The writing column is inset until the editor measures about 760px; a
        narrow window and the stacked (vertical) layout keep the full width.
        Only the column's margins change, so both splitter handles stay
        draggable and no widget is reparented.
        """
        layout = getattr(self, "_editor_layout", None)
        split = getattr(self, "_notes_splitter", None)
        if layout is None or split is None:
            return
        inset = 0
        if split.orientation() == Qt.Horizontal:
            column = getattr(self, "_writing_column", None)
            width = column.width() if column is not None else 0
            if width <= 0:
                sizes = split.sizes()
                width = sizes[1] if len(sizes) > 1 else 0
            if width > NOTE_MEASURE_MAX + 120:
                inset = min(170, (width - NOTE_MEASURE_MAX) // 2)
        margins = layout.contentsMargins()
        if margins.left() != inset:
            layout.setContentsMargins(inset, margins.top(), inset, margins.bottom())

    def _set_save_state(self, state: str, text: str = ""):
        """One place for the save line and the Save button's weight.

        ``dirty`` gives Save the accent fill so an unsaved note is visible at a
        glance; ``saved`` leaves it quiet next to a muted line; ``error``
        (a conflict or a failed write) colours the line instead of adding a
        badge for a state that should be rare.
        """
        label = getattr(self, "lbl_note_save", None)
        if label is not None:
            if text:
                label.setText(text)
            if label.property("state") != state:
                label.setProperty("state", state)
                _repolish(label)
        button = getattr(self, "btn_save_note", None)
        if button is not None:
            on = state == "dirty"
            if bool(button.property("dirty")) != on:
                button.setProperty("dirty", on)
                _repolish(button)
            button.setToolTip(
                "Save this note now — it is currently unsaved"
                if on
                else "Write this note to SafeVault (saves happen automatically while you type)"
            )

    def _on_note_text_changed(self):
        self._update_note_stats()
        if self._suppress_note_dirty:
            return
        if not self.current_note_id:
            return
        self._note_dirty = True
        self._set_save_state("dirty", "Unsaved changes…")
        self._note_idle_timer.start()
        self._maybe_wiki_autocomplete()

    def _maybe_wiki_autocomplete(self):
        """When the user just typed '[[', offer note titles as completions."""
        editor = self.note_editor
        pos = editor.textCursor().position()
        text = editor.toPlainText()
        start = text.rfind("[[", 0, pos)
        if start < 0:
            return
        between = text[start + 2:pos]
        if "]]" in between or "\n" in between or len(between) > 80:
            return
        titles = sorted({n["title"] for n in personal_service.list_notes(self.base_dir)})
        model = self._wiki_completer.model()

        if model is None or not isinstance(model, QStringListModel):
            model = QStringListModel(titles, self._wiki_completer)
            self._wiki_completer.setModel(model)
        else:
            model.setStringList(titles)
        self._wiki_start = start
        self._wiki_completer.setCompletionPrefix(between)
        if between and self._wiki_completer.currentRow() < 0:
            return  # no candidates; stay quiet instead of popping an empty box
        rect = editor.cursorRect()
        self._wiki_completer.complete(rect.adjusted(0, 18, 140, 18))

    def _insert_wiki_link(self, choice: str):
        editor = self.note_editor
        pos = editor.textCursor().position()
        start = getattr(self, "_wiki_start", -1)
        if start < 0 or start > pos:
            return
        cursor = editor.textCursor()
        cursor.setPosition(start, QTextCursor.MoveAnchor)
        cursor.setPosition(pos, QTextCursor.KeepAnchor)
        cursor.insertText(f"[[{choice}]]")
        self._wiki_start = -1

    def _on_note_edit_idle(self):
        """Autosave debounced: persist edits 250 ms after typing stops."""
        if not self._note_dirty or not self.current_note_id:
            return
        self._flush_note_edits()
        # Find highlights were computed against the old text; offsets are now
        # stale (v6.4 jumped to wrong spans). Recompute on the edited content.
        self._find_in_note()

    def _update_note_stats(self):
        if not hasattr(self, "lbl_note_stats"):
            return
        text = self.note_editor.toPlainText()
        # Avoid building a full word list on every keystroke for large notes.
        word_count = sum(1 for _ in re.finditer(r"\S+", text))
        self.lbl_note_stats.setText("%d words · %d characters" % (word_count, len(text)))

    def _refresh_notes(self):
        query = self.ed_note_search.text().strip() if hasattr(self, "ed_note_search") else ""
        selected_category = self.cmb_note_category.currentText().strip() if hasattr(self, "cmb_note_category") else ""
        self._refresh_note_categories(keep_value=selected_category)
        if hasattr(self, "btn_note_back"):
            self.btn_note_back.setVisible(bool(selected_category and selected_category.lower() != "all"))
        # Flush pending edits BEFORE touching the list: list.clear() fires
        # currentItemChanged(None) which used to blank the editor and wipe
        # unsaved edits on every search keystroke (v6.4 data-loss bug).
        self._on_note_edit_idle()
        keep_selection = self.current_note_id
        self._suppress_note_dirty = True
        try:
            self.notes_list.clear()
        finally:
            self._suppress_note_dirty = False
        notes = []
        for note in personal_service.list_notes(self.base_dir, query):
            if selected_category and selected_category.lower() != "all" and note.get("category", "").lower() != selected_category.lower():
                continue
            notes.append(note)
        total_notes = len(personal_service.list_notes(self.base_dir, ""))
        self._update_notes_header(len(notes), total_notes)
        # The empty column's wording follows the vault: "no notes yet" becomes
        # "pick a note" as soon as the first note exists.
        if not self.current_note_id:
            self._set_note_empty(bool(total_notes))
        # Honour the user's drag-and-drop arrangement; unknown ids keep their
        # natural (most-recent-first) order at the end.
        order = prefs.get_note_order(self.base_dir)
        if order:
            rank = {nid: idx for idx, nid in enumerate(order)}
            notes.sort(key=lambda n: rank.get(n["id"], len(order)))
        restored = None
        for note in notes:
            # Empty DisplayRole: the row's title is painted by NoteRowDelegate
            # from the payload, and QStyledItemDelegate.paint re-reads the
            # DisplayRole — an item that carried the title rendered it twice,
            # stacked. AccessibleText keeps the title for screen readers.
            item = QListWidgetItem("")
            item.setData(ITEM_ACCESSIBLE_TEXT, note["title"] or "(untitled)")
            item.setData(NOTE_ID_ROLE, note["id"])
            # The delegate paints these two lines; the tooltip carries the full
            # title (long ones elide) and the note's own opening words.
            item.setData(NOTE_ROW_ROLE, _note_row_payload(note))
            item.setToolTip(self._note_row_tooltip(note))
            self.notes_list.addItem(item)
            if keep_selection and note["id"] == keep_selection:
                restored = item
        # Keep the note that was open selected across filter changes; with
        # signals blocked the editor is left untouched (no wipe, no scroll jump).
        if restored is not None:
            self.notes_list.blockSignals(True)
            try:
                self.notes_list.setCurrentItem(restored)
            finally:
                self.notes_list.blockSignals(False)
            self.current_note_id = keep_selection
        if hasattr(self, "neural_graph") and getattr(self, "chk_neural_graph", None) and self.chk_neural_graph.isChecked():
            all_notes = personal_service.list_notes(self.base_dir, "")
            self.neural_graph.set_notes(all_notes[:NEURAL_GRAPH_MAX_NOTES], total_note_count=len(all_notes))
        # Empty state: a muted hint row (disabled, unselectable) instead of a
        # blank list when the search/filter matches nothing.
        if self.notes_list.count() == 0:
            # The shelf is ~330px wide; the old sentence lost its verb to the
            # ellipsis. Say the short true thing for each reason.
            # One short true line per reason: "No notes match" only while a
            # search is actually running.
            if not personal_service.list_notes(self.base_dir, ""):
                hint_text = "No notes yet"
            elif self.ed_note_search.text().strip():
                hint_text = "No notes match — try another search"
            else:
                hint_text = "No notes in this category"
            hint = components.hint_list_item(hint_text)
            hint.setFlags(Qt.NoItemFlags)
            self.notes_list.addItem(hint)
        if hasattr(self, "_notes_fs_watcher"):
            now = time.time()
            if not hasattr(self, "_last_watcher_sync") or (now - self._last_watcher_sync) > 5.0:
                self._last_watcher_sync = now
                self._sync_notes_watcher_paths()

    def _update_notes_header(self, shown: int, total: int):
        """Say how much of the vault the shelf is showing."""
        label = getattr(self, "_notes_header_subtitle", None)
        if label is None:
            return
        if total == 0:
            text = "No notes yet"
        elif shown == total:
            text = f"{total} note" if total == 1 else f"{total} notes"
        else:
            text = f"{shown} of {total} notes"
        if label.text() != text:
            label.setText(text)

    def _note_row_tooltip(self, note: dict) -> str:
        payload = _note_row_payload(note)
        head = payload["title"]
        meta = payload["category"] + (f"  ·  {payload['meta']}" if payload["meta"] else "")
        preview = _note_preview(note)
        parts = [head, meta]
        if preview:
            parts.append("")
            parts.append(preview)
        return "\n".join(parts)

    def _refresh_note_categories(self, keep_value: str = ""):
        if not hasattr(self, "cmb_note_category"):
            return
        current = keep_value or self.cmb_note_category.currentText().strip() or "All"
        self.cmb_note_category.blockSignals(True)
        self.cmb_note_category.clear()
        self.cmb_note_category.addItem("All")
        for category in personal_service.list_note_categories(self.base_dir):
            self.cmb_note_category.addItem(category)
        idx = self.cmb_note_category.findText(current)
        if idx >= 0:
            self.cmb_note_category.setCurrentIndex(idx)
        else:
            self.cmb_note_category.setEditText(current)
        self.cmb_note_category.blockSignals(False)
        # Refresh the drag-and-drop category target list.
        if hasattr(self, "categories_list"):
            self.categories_list.blockSignals(True)
            self.categories_list.clear()
            for category in personal_service.list_note_categories(self.base_dir):
                drop_item = QListWidgetItem(category)
                drop_item.setData(Qt.UserRole, category)
                self.categories_list.addItem(drop_item)
            self.categories_list.blockSignals(False)

    def _create_note(self):
        title, ok = QInputDialog.getText(self, "Create note", "Note title:")
        if not ok or not (title or "").strip():
            return
        category = (self.cmb_note_category.currentText().strip() or "General")
        if category.lower() == "all":
            category = "General"
        note = personal_service.create_note(self.base_dir, title.strip(), "# " + title.strip() + "\n\n", category=category)
        # New notes appear at the top of the manual order.
        order = [nid for nid in prefs.get_note_order(self.base_dir) if nid != note["id"]]
        prefs.set_note_order(self.base_dir, [note["id"]] + order)
        self._refresh_notes()
        self.select_note(note["id"])

    def select_note(self, note_id: str):
        if not note_id or not self._flush_note_edits():
            return
        self._switch_page("notes")
        if not any(self.notes_list.item(i).data(Qt.UserRole) == note_id for i in range(self.notes_list.count())):
            # Deep links from Home/Library must work even when a prior filter
            # hid the target. Keep the editor's text safe before clearing it.
            self.ed_note_search.clear()
            self.cmb_note_category.setCurrentIndex(0)
            self._notes_search_timer.stop()
            self._refresh_notes()
        for index in range(self.notes_list.count()):
            item = self.notes_list.item(index)
            if item.data(Qt.UserRole) == note_id:
                if self.notes_list.currentItem() is item:
                    return  # already selected; re-selecting would reset the editor
                self.notes_list.setCurrentItem(item)
                self._switch_page("notes")
                break

    def _load_selected_note(self, current, _previous):
        if self._suppress_note_dirty:
            return
        if not self._flush_note_edits():
            self.notes_list.blockSignals(True)
            self.notes_list.setCurrentItem(_previous)
            self.notes_list.blockSignals(False)
            return
        if not current:
            # Mid-refresh the list clear is spurious: _refresh_notes re-selects
            # the open note afterwards, so keep the editor untouched here.
            if self._suppress_note_dirty:
                return
            self._show_no_note_state()
            return
        note = personal_service.read_note(self.base_dir, current.data(Qt.UserRole))
        if not note:
            return
        self.current_note_id = note["id"]
        self.current_note_category = note.get("category") or "General"
        self._note_title = note["title"]
        self._note_loaded_content = note["content"]
        self._note_dirty = False
        self._set_writing_active(True)
        self._suppress_note_dirty = True
        try:
            prev_content = self.note_editor.toPlainText()
            if note["content"] != prev_content:
                self.note_editor.setPlainText(note["content"])
                self._render_note_attachments(note["content"])
        finally:
            self._suppress_note_dirty = False
        # The category combo is a *filter* only. Do not change it here, or the
        # note's own category would leak into the filter and hide every other note.
        self.lbl_note_title.setText(f"{note['title']}  ·  {self.current_note_category}")
        self._set_save_state("saved", "Saved locally")
        self._refresh_backlinks(note)
        self._find_in_note()

    def _show_no_note_state(self):
        """Nothing is open: an intentional empty column, never a dead editor.

        The editor used to stay live with no note behind it, so anything typed
        there was dropped on the next selection without a word. Disabling the
        writing surface while nothing is open (and explaining it) is the honest
        version of the same screen.
        """
        self.current_note_id = None
        self.current_note_category = "General"
        self._note_title = ""
        self._note_dirty = False
        self.lbl_note_title.setText("No note selected")
        self._suppress_note_dirty = True
        try:
            self.note_editor.setPlainText("")
        finally:
            self._suppress_note_dirty = False
        self._clear_note_attachments()
        self._find_in_note()
        self._set_writing_active(False)

    def _set_writing_active(self, active: bool):
        """Enable the writing surface only while a note is behind it.

        A read-only editor keeps selection, copy and find usable, and stops the
        old failure mode where text typed with nothing open disappeared on the
        next selection without a word. The verbs that need an open note go with
        it, and the column explains the state instead of sitting blank.
        """
        active = bool(active)
        self.note_editor.setReadOnly(not active)
        self.btn_save_note.setEnabled(active)
        self.ed_note_find.setEnabled(active)
        self.btn_find_prev.setEnabled(active)
        self.btn_find_next.setEnabled(active)
        self.lbl_note_save.setVisible(active)
        self.btn_save_note.setVisible(active)
        self.btn_note_tools.setVisible(active)
        # With nothing open the column already carries one empty state; the
        # note header ("No note selected"), the word count and the Link verbs
        # repeated or contradicted it.
        self._note_head.setVisible(active)
        self.lbl_note_stats.setVisible(active)
        self.btn_note_link_add.setVisible(active)
        self.btn_note_link_remove.setVisible(active)
        if not active:
            self.btn_note_tools.setChecked(False)
            self._note_tools.hide()
            self._set_note_empty()
        self._find_bar.setVisible(active)
        self.note_editor.setVisible(active)
        self._note_empty.setVisible(not active)

    def _set_note_empty(self, has_notes: bool | None = None):
        """Name the empty column honestly: no vault yet, or nothing selected."""
        if not hasattr(self, "_note_empty_title"):
            return
        if has_notes is None:
            try:
                has_notes = bool(personal_service.list_notes(self.base_dir, ""))
            except OSError:
                has_notes = True
        if has_notes:
            self._note_empty_title.setText("Pick a note to start writing")
            self._note_empty_hint.setText(
                "Search or filter on the left. Everything typed here saves to SafeVault, "
                "and [[double brackets]] link one note to another."
            )
            self.btn_empty_search.show()
            self.btn_empty_new.hide()
        else:
            self._note_empty_title.setText("Your vault is empty")
            self._note_empty_hint.setText(
                "Notes stay on this machine as markdown files under SafeVault. "
                "Start with a title — you can organise and link them as the shelf fills up."
            )
            self.btn_empty_search.hide()
            self.btn_empty_new.show()

    def _refresh_backlinks(self, note):
        """'Linked mentions' — every note whose content references this one."""
        if not hasattr(self, "lbl_backlinks"):
            return
        target = note.get("title", "")
        if not target:
            self.lbl_backlinks.hide()
            return
        needle = f"[[{target}]]"
        links = []
        for other in personal_service.list_notes(self.base_dir):
            if other["id"] == note["id"]:
                continue
            if needle in (other.get("content") or ""):
                links.append(other)
        if links:
            names = ", ".join(other["title"] for other in links[:6])
            more = f" (+{len(links) - 6})" if len(links) > 6 else ""
            self.lbl_backlinks.setText(f"Linked from: {names}{more}")
            self.lbl_backlinks.setToolTip("\n".join(other["title"] for other in links))
            self.lbl_backlinks.show()
        else:
            self.lbl_backlinks.hide()
        self._refresh_entity_links()

    def _link_title(self, entity_type: str, entity_id: str) -> str:
        """Human title for one side of an entity link."""
        if entity_type == "note":
            for note in personal_service.list_notes(self.base_dir):
                if note.get("id") == entity_id:
                    return note.get("title", "")
        elif entity_type == "task":
            from litebrowser.services import life_service

            for task in life_service.load_tasks(self.base_dir):
                if task.get("id") == entity_id:
                    return task.get("title", "")
        elif entity_type == "planner_item":
            for item in personal_plan.load_plan(self.base_dir)["items"]:
                if item.get("id") == entity_id:
                    return item.get("title", "")
        elif entity_type == "planner_course":
            for course in personal_plan.load_plan(self.base_dir)["courses"]:
                if course.get("id") == entity_id:
                    return course.get("name", "")
        elif entity_type == "planner_block":
            for block in personal_plan.load_plan(self.base_dir)["time_blocks"]:
                if block.get("id") == entity_id:
                    return block.get("title", "")
        elif entity_type == "saved_page":
            from litebrowser.services import life_service

            for page in life_service.load_saved_pages(self.base_dir):
                if page.get("id") == entity_id:
                    return page.get("title") or page.get("url", "")
        elif entity_type == "highlight":
            from litebrowser.services import highlight_service

            for item in highlight_service.load_highlights(self.base_dir):
                if item.get("id") == entity_id:
                    return item.get("quote") or item.get("note") or item.get("title", "")
        elif entity_type == "snapshot":
            from litebrowser.services import offline_snapshot_service

            for item in offline_snapshot_service.list_snapshots(self.base_dir):
                if item.get("id") == entity_id:
                    return item.get("title") or item.get("url", "")
        elif entity_type == "flashcard":
            from litebrowser.services import flashcard_service

            for card in flashcard_service.load_cards(self.base_dir):
                if card.get("id") == entity_id:
                    return card.get("front", "")
        elif entity_type == "board_node":
            from litebrowser.services import life_service

            for board in life_service.load_boards(self.base_dir):
                for node in board.get("nodes", []) or []:
                    if isinstance(node, dict) and node.get("id") == entity_id:
                        return str(node.get("text") or node.get("title") or "Board note")[:80]
        return f"{entity_type} · {entity_id[:8]}"

    def _refresh_entity_links(self):
        if not hasattr(self, "links_list"):
            return
        self.links_list.clear()
        if not self.current_note_id:
            self.links_list.hide()
            return
        related = link_service.links_for(self.base_dir, "note", self.current_note_id)
        entries = [(link, link["to_type"], link["to_id"]) for link in related["outgoing"]]
        entries += [(link, link["from_type"], link["from_id"]) for link in related["incoming"]]
        for link, entity_type, entity_id in entries:
            row = QListWidgetItem(f"{self._link_title(entity_type, entity_id)} · {entity_type}")
            row.setData(
                Qt.UserRole,
                {"link_id": link.get("id", ""), "kind": entity_type, "id": entity_id},
            )
            row.setToolTip("Double-click to open; select and choose Unlink to remove")
            self.links_list.addItem(row)
        self.links_list.setVisible(self.links_list.count() > 0)

    def _link_candidates(self, entity_type: str):
        """Return [(id, label)] for one linkable entity type."""
        candidates = []
        if entity_type == "note":
            for note in personal_service.list_notes(self.base_dir):
                if note.get("id") != self.current_note_id:
                    candidates.append((note.get("id", ""), note.get("title", "")))
        elif entity_type == "task":
            from litebrowser.services import life_service

            for task in life_service.load_tasks(self.base_dir):
                candidates.append((task.get("id", ""), task.get("title", "")))
        elif entity_type == "planner_item":
            plan = personal_plan.load_plan(self.base_dir)
            course_names = {course.get("id", ""): course.get("name", "") for course in plan["courses"]}
            for item in plan["items"]:
                course = course_names.get(item.get("course_id", ""), "")
                candidates.append((item.get("id", ""), item.get("title", "") + (f" · {course}" if course else "")))
        elif entity_type == "planner_course":
            for course in personal_plan.load_plan(self.base_dir)["courses"]:
                candidates.append((course.get("id", ""), course.get("name", "")))
        elif entity_type == "planner_block":
            for block in personal_plan.load_plan(self.base_dir)["time_blocks"]:
                candidates.append((block.get("id", ""), block.get("title", "")))
        elif entity_type == "saved_page":
            from litebrowser.services import life_service

            for page in life_service.load_saved_pages(self.base_dir):
                candidates.append((page.get("id", ""), page.get("title") or page.get("url", "")))
        elif entity_type == "highlight":
            from litebrowser.services import highlight_service

            for item in highlight_service.load_highlights(self.base_dir):
                candidates.append((item.get("id", ""), (item.get("quote") or item.get("note") or "Highlight")[:90]))
        elif entity_type == "snapshot":
            from litebrowser.services import offline_snapshot_service

            for item in offline_snapshot_service.list_snapshots(self.base_dir):
                candidates.append((item.get("id", ""), item.get("title") or item.get("url", "")))
        elif entity_type == "flashcard":
            from litebrowser.services import flashcard_service

            for card in flashcard_service.load_cards(self.base_dir):
                candidates.append((card.get("id", ""), card.get("front", "")))
        elif entity_type == "board_node":
            from litebrowser.services import life_service

            for board in life_service.load_boards(self.base_dir):
                for node in board.get("nodes", []) or []:
                    if isinstance(node, dict):
                        candidates.append((node.get("id", ""), str(node.get("text") or node.get("title") or "Board note")[:90]))
        seen = set()
        result = []
        for entity_id, label in candidates:
            if entity_id and entity_id not in seen:
                seen.add(entity_id)
                result.append((entity_id, label or entity_id[:8]))
        return result

    def _add_note_link(self):
        """Link the open note to any other Mei entity (the study graph)."""
        if not self.current_note_id:
            QMessageBox.information(self, "Links", "Open a note first.")
            return
        kinds = [
            ("planner_item", "Planner item"),
            ("note", "Note"),
            ("task", "Task"),
            ("flashcard", "Flashcard"),
            ("highlight", "Highlight"),
            ("saved_page", "Saved page"),
            ("snapshot", "Offline snapshot"),
            ("planner_course", "Course"),
            ("planner_block", "Time block"),
            ("board_node", "Board note"),
        ]
        kind_labels = [label for _kind, label in kinds]
        choice_kind, ok = QInputDialog.getItem(
            self, "Link note", "What should this note link to?", kind_labels, 0, False
        )
        if not ok:
            return
        entity_type = kinds[kind_labels.index(choice_kind)][0]
        candidates = self._link_candidates(entity_type)
        if not candidates:
            QMessageBox.information(
                self, "Links", f"No {choice_kind.lower()} entries yet — create one first."
            )
            return
        target_labels = [label for _id, label in candidates]
        choice_target, ok = QInputDialog.getItem(
            self, "Link note", "Link this note to", target_labels, 0, False
        )
        if not ok:
            return
        target_id = candidates[target_labels.index(choice_target)][0]
        link_service.add_link(self.base_dir, "note", self.current_note_id, entity_type, target_id)
        self._refresh_entity_links()

    def _remove_note_link(self):
        row = self.links_list.currentItem() if hasattr(self, "links_list") else None
        data = row.data(Qt.UserRole) if row is not None else {}
        if not data:
            QMessageBox.information(self, "Links", "Select a link to remove.")
            return
        link_service.remove_link(self.base_dir, data.get("link_id", ""))
        self._refresh_entity_links()

    def _open_entity_link(self, row: QListWidgetItem):
        data = row.data(Qt.UserRole) or {}
        kind = data.get("kind", "")
        entity_id = data.get("id", "")
        if kind == "note":
            self.select_note(entity_id)
        elif kind == "planner_item":
            self.open_plan_item(entity_id)
        elif kind == "planner_block":
            self.open_plan_block(entity_id)
        elif kind == "planner_course":
            self.open_plan_course(entity_id)
        elif kind == "flashcard":
            self.open_flashcard(entity_id)
        elif kind == "task":
            self.open_life_item("task", entity_id)
        elif kind == "board_node":
            self.open_life_item("board-node", entity_id)
        elif kind in ("highlight", "snapshot"):
            self._open_reading_artifact(kind, entity_id)
        elif kind == "saved_page":
            from litebrowser.services import life_service

            for page in life_service.load_saved_pages(self.base_dir):
                if page.get("id") == entity_id:
                    self._open_external_url(page.get("url", ""))
                    break

    def _open_reading_artifact(self, kind: str, entity_id: str):
        url = ""
        if kind == "highlight":
            from litebrowser.services import highlight_service

            for item in highlight_service.load_highlights(self.base_dir):
                if item.get("id") == entity_id:
                    url = item.get("url", "")
                    break
        elif kind == "snapshot":
            from litebrowser.services import offline_snapshot_service

            item = offline_snapshot_service.get_snapshot(self.base_dir, entity_id)
            url = (item or {}).get("url", "")
        if url:
            self._open_external_url(url)

    def _open_external_url(self, url: str):
        url = str(url or "").strip()
        if not url:
            return
        callback = getattr(self, "_open_url_callback", None)
        if callable(callback):
            callback(url)
            return
        from litebrowser.qt import QtGui

        QtGui.QDesktopServices.openUrl(QtCore.QUrl(url))

    def _note_mouse_press(self, event):
        """Ctrl+click on a [[wiki-link]] opens that note (creates it if missing)."""

        if not (event.modifiers() & Qt.ControlModifier) or event.button() != Qt.LeftButton:
            QPlainTextEdit.mousePressEvent(self.note_editor, event)
            return
        cursor = self.note_editor.cursorForPosition(event.pos())
        pos = cursor.position()
        text = self.note_editor.toPlainText()
        match = None
        for m in WIKILINK_RE.finditer(text):
            if m.start() <= pos <= m.end():
                match = m
                break
        if match is None:
            QPlainTextEdit.mousePressEvent(self.note_editor, event)
            return
        target = match.group(1).strip()
        if not target:
            return
        self._flush_note_edits()
        for note in personal_service.list_notes(self.base_dir):
            if note["title"].lower() == target.lower():
                self.select_note(note["id"])
                self._flash(f"Opened [[{target}]]")
                return
        # Missing link → create a stub note (Obsidian behavior).
        note = personal_service.create_note(self.base_dir, target, f"# {target}\n\n", category=self.current_note_category or "General")
        self._refresh_notes()
        self.select_note(note["id"])
        self._flash(f"Created [[{target}]]")

    def _flush_note_edits(self) -> bool:
        if not getattr(self, "_note_dirty", False) or not self.current_note_id:
            return True
        self._note_idle_timer.stop()
        try:
            saved = personal_service.save_note(self.base_dir, self.current_note_id, self.note_editor.toPlainText(), expected_content=getattr(self, "_note_loaded_content", None))
        except personal_service.NoteConflictError:
            self._flash("Newer version found — your draft is retained. Press Save to keep both.")
            self._set_save_state("error", "Conflict · Save keeps both")
            return False
        except OSError:
            saved = False
        if not saved:
            # Keep both the dirty flag and the text; never navigate away from
            # the only copy of an edit after a failed autosave.
            self._flash("Not saved — check disk access and press Save to retry")
            self._set_save_state("error", "Not saved · retry Save")
            return False
        self._note_dirty = False
        self._note_loaded_content = self.note_editor.toPlainText()
        self._set_save_state("saved", "Saved locally")
        return True

    def _flash(self, message: str):
        """Show a transient status line in the writing column.

        Never the note title: ``_flash`` wrote into ``lbl_note_title`` before,
        so a drag-to-category or a wiki-link open replaced the open note's
        title with a status sentence and the next reader of that label (delete
        prompt, flashcard back, the AI context sent to the shell) treated the
        status text as the note's name.
        """
        label = getattr(self, "lbl_note_status", None)
        if label is None:
            return
        label.setText(message or "")
        # Hidden while empty so the foot of the page costs nothing until a
        # message actually exists.
        label.setVisible(bool(message))
        timer = getattr(self, "_note_status_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(6000)
            timer.timeout.connect(self._clear_note_status)
            self._note_status_timer = timer
        timer.start()

    def _clear_note_status(self):
        label = getattr(self, "lbl_note_status", None)
        if label is not None:
            label.clear()
            label.hide()

    def _back_to_all_notes(self):
        """Return to the full note list: clear any category filter + selection."""
        if not self._flush_note_edits():
            return
        self.cmb_note_category.blockSignals(True)
        self.cmb_note_category.setCurrentIndex(0)  # "All"
        self.cmb_note_category.blockSignals(False)
        self.notes_list.clearSelection()
        self.notes_list.setCurrentItem(None)  # resets the editor via currentItemChanged
        self._refresh_notes()

    def _first_note_image_path(self, content: str) -> str:
        """Find the first image referenced by a note (Attachment: or ![..](..))."""
        candidates: list[str] = []
        for line in (content or "").splitlines():
            stripped = line.strip()
            if stripped.lower().startswith("attachment:"):
                candidates.append(stripped.split(":", 1)[1].strip())
            for match in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", stripped):
                candidates.append(match.group(1).strip())
        vault = prefs.vault_path(self.base_dir)
        image_exts = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")
        for raw in candidates:
            raw = (raw or "").strip().strip("\"'<>")
            if not raw:
                continue
            resolved = raw if os.path.isabs(raw) else os.path.join(vault, raw.replace("/", os.sep))
            if os.path.isfile(resolved) and resolved.lower().endswith(image_exts):
                return resolved
        return ""

    def _render_note_attachments(self, content: str):
        self._clear_note_attachments()
        path = self._first_note_image_path(content or "")
        if not path:
            return
        try:
            pixmap = QPixmap(path)
            if pixmap.isNull():
                return
            max_w, max_h = 460, 260
            if pixmap.width() > max_w or pixmap.height() > max_h:
                pixmap = pixmap.scaled(max_w, max_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.lbl_note_image.setPixmap(pixmap)
            self.lbl_note_image.show()
            self._current_note_image_path = path
            self.btn_open_note_image.show()
        except Exception:
            self._clear_note_attachments()

    def _clear_note_attachments(self):
        self._current_note_image_path = ""
        if hasattr(self, "lbl_note_image"):
            self.lbl_note_image.clear()
            self.lbl_note_image.hide()
        if hasattr(self, "btn_open_note_image"):
            self.btn_open_note_image.hide()

    def _open_note_image(self):
        path = getattr(self, "_current_note_image_path", "")
        if path and os.path.isfile(path):
            try:
                os.startfile(path)
            except Exception:
                QMessageBox.information(self, "Notes", "Cannot open:\n" + str(path))

    def _find_in_note(self):
        """Highlight every match of the find query in the current note."""
        self._note_find_matches = []
        if not hasattr(self, "ed_note_find"):
            return
        query = self.ed_note_find.text().strip()
        selections = []
        if query and self.current_note_id:
            text = self.note_editor.toPlainText()
            lowered = text.lower()
            needle = query.lower()
            doc = self.note_editor.document()
            pos = 0
            while True:
                idx = lowered.find(needle, pos)
                if idx < 0:
                    break
                extra = QTextEdit.ExtraSelection()
                cursor = QTextCursor(doc)
                cursor.setPosition(idx)
                cursor.setPosition(idx + len(query), QTextCursor.KeepAnchor)
                extra.cursor = cursor
                # Theme-aware highlight: v6.4 hard-coded amber/ink colors that
                # vanished on dark themes.
                p = theme.palette(base_dir=self.base_dir)
                extra.format.setBackground(QColor(p["ACCENT"]))
                extra.format.setForeground(QColor(p["MAIN_BG"]))
                selections.append(extra)
                self._note_find_matches.append(idx)
                pos = idx + len(query)
        self.note_editor.setExtraSelections(selections)
        if not hasattr(self, "lbl_find_count"):
            return
        if not query:
            self.lbl_find_count.setText("")
        elif self._note_find_matches:
            self.lbl_find_count.setText(f"{len(self._note_find_matches)} matches")
        else:
            self.lbl_find_count.setText("No matches")

    def _find_note_step(self, direction):
        matches = getattr(self, "_note_find_matches", [])
        if not matches:
            return
        query = self.ed_note_find.text()
        if not query:
            return
        doc = self.note_editor.document()
        current = self.note_editor.textCursor().selectionStart()
        target = -1
        if direction > 0:
            for match in matches:
                if match > current:
                    target = match
                    break
            if target < 0:
                target = matches[0]
        else:
            for match in reversed(matches):
                if match < current:
                    target = match
                    break
            if target < 0:
                target = matches[-1]
        cursor = QTextCursor(doc)
        cursor.setPosition(target)
        cursor.setPosition(target + len(query), QTextCursor.KeepAnchor)
        self.note_editor.setTextCursor(cursor)
        self.note_editor.centerCursor()

    def _find_next(self):
        self._find_note_step(1)

    def _find_prev(self):
        self._find_note_step(-1)

    def _persist_note_order(self):
        order = []
        for index in range(self.notes_list.count()):
            item = self.notes_list.item(index)
            if item is None:
                continue
            note_id = item.data(Qt.UserRole)
            if note_id:
                order.append(str(note_id))
        prefs.set_note_order(self.base_dir, order)

    def _move_notes_to_category(self, note_ids, category):
        # Flush unsaved edits first: moving rewrites the file under a new id,
        # and pending editor text would otherwise be lost (v6.4 bug).
        if not self._flush_note_edits():
            return
        moved = 0
        open_moved = None
        for note_id in note_ids:
            note = personal_service.read_note(self.base_dir, note_id)
            if not note:
                continue
            result = personal_service.update_note(self.base_dir, note_id, note["content"], category=category)
            if result:
                moved += 1
                if note_id == self.current_note_id:
                    open_moved = result
        # update_note relocates the file, which changes the note id; the open
        # note must follow or later saves would fail silently.
        if open_moved is not None:
            self.current_note_id = open_moved["id"]
            self.current_note_category = open_moved.get("category") or category
        self._refresh_notes()
        if self.current_note_id:
            self.select_note(self.current_note_id)
        self._refresh_overview()
        if moved:
            self._flash(f"Moved {moved} note(s) to {category}")
        else:
            self._flash("Could not move the notes")

    def _save_note(self):
        if not self.current_note_id:
            QMessageBox.information(self, "Notes", "Select a note first.")
            return
        # Preserve the note's own category on save; the combo is only a filter.
        category = self.current_note_category or "General"
        try:
            saved = personal_service.save_note(self.base_dir, self.current_note_id, self.note_editor.toPlainText(), expected_content=getattr(self, "_note_loaded_content", None))
            note = personal_service.read_note(self.base_dir, self.current_note_id) if saved else None
        except personal_service.NoteConflictError:
            # Explicit Save offers a non-destructive resolution without a modal.
            existing = personal_service.read_note(self.base_dir, self.current_note_id)
            title = (existing or {}).get("title", "Note") + " (my draft)"
            try:
                note = personal_service.create_note(self.base_dir, title, self.note_editor.toPlainText(), category=category)
            except OSError:
                note = None
        except OSError:
            note = None
        if not note:
            QMessageBox.warning(self, "Notes", "Could not save this note.")
            return
        self.current_note_id = note["id"]
        self.current_note_category = note.get("category") or "General"
        self._note_loaded_content = note["content"]
        self._note_dirty = False
        self._set_writing_active(True)
        self._set_save_state("saved", "Saved locally")
        self._refresh_notes()
        self.select_note(self.current_note_id)
        self._refresh_overview()

    def _ask_ai_about_note(self):
        if not self.current_note_id:
            QMessageBox.information(self, "AI", "Select a note first.")
            return
        shell = self._host_shell()
        if not shell or not hasattr(shell, "ai_page"):
            QMessageBox.information(self, "AI", "Open Personal Hub inside the main shell to use the assistant.")
            return
        title = self._note_title or "Current note"
        body = self.note_editor.toPlainText().strip()
        question = f"Summarize and improve this note: {title}"
        if not shell.switch_workspace("ai"):
            return
        shell.ed_ai_quick.setText(question)
        shell.ai_page.ask_with_context(question, "Current note", f"Title: {title}\n\n{body[:3000]}")

    def _delete_note(self):
        if not self.current_note_id:
            return
        deleted_id = self.current_note_id
        # The note's own title, not the title label: the label carries the
        # category suffix and once held transient status text.
        confirm = QMessageBox.question(
            self,
            "Delete note",
            "Delete this note permanently?\n\n" + (self._note_title or deleted_id),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        personal_service.delete_note(self.base_dir, deleted_id)
        # Cascade: cards generated from this note have no context without it.

        removed_cards = flashcard_service.delete_cards_for_note(self.base_dir, deleted_id)
        prefs.set_note_order(self.base_dir, [nid for nid in prefs.get_note_order(self.base_dir) if nid != deleted_id])
        self.current_note_id = None
        self._note_title = ""
        self._note_dirty = False
        self.note_editor.setPlainText("")
        self.lbl_note_title.setText("No note selected")
        self._clear_note_attachments()
        self._find_in_note()
        self._set_writing_active(False)
        self._refresh_notes()
        self._refresh_overview()
        if removed_cards:
            self._flash(
                f"Note deleted — {removed_cards} linked card{'s' if removed_cards != 1 else ''} removed too"
            )

    def _make_flashcard_from_selection(self):
        """Selection → flashcard: front = the selection, back = a prompt; or
        'question ==== answer' on one line splits into both sides."""
        if not self.current_note_id:
            QMessageBox.information(self, "Flashcards", "Open a note first.")
            return
        cursor = self.note_editor.textCursor()
        selection = cursor.selectedText().strip()
        if not selection:
            QMessageBox.information(self, "Flashcards", "Select the text to turn into a card first.")
            return
        selection = selection.replace("\u2029", "\n")
        if "====" in selection:
            front, _, back = selection.partition("====")
            front, back = front.strip(), back.strip()
        else:
            front = selection[:200]
            back = f"From: {self._note_title}"
        if not front or not back:
            QMessageBox.information(self, "Flashcards", "Selection did not yield both sides of a card.")
            return
        self.make_flashcard_from_note(front, back, self.current_note_id)
        self._switch_page("review")
