"""AI Study Builder dialog with preview and an approval queue."""
from __future__ import annotations

from litebrowser.qt import QtCore, QtWidgets
from litebrowser.core import prefs
from litebrowser.services import personal_service, study_builder
from litebrowser.ui import theme
from litebrowser.ui.dialogs.common import dialog_footer, ghost_button, primary_button

Qt = QtCore.Qt
QDialog = QtWidgets.QDialog
QLabel = QtWidgets.QLabel
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QComboBox = QtWidgets.QComboBox
QLineEdit = QtWidgets.QLineEdit
QPlainTextEdit = QtWidgets.QPlainTextEdit
QTabWidget = QtWidgets.QTabWidget
QCheckBox = QtWidgets.QCheckBox


class StudyBuilderDialog(QDialog):
    """Generate flashcards, a quiz, an outline, or a plan; apply only ticked items."""

    def __init__(self, base_dir: str, source: dict | None = None, parent=None, on_applied=None):
        super().__init__(parent)
        self.base_dir = base_dir
        self.source = dict(source or {})
        self.on_applied = on_applied
        self._selected_note_id = str(self.source.get("source_note_id") or "")
        self.material = None
        self.last_apply_result = None
        self.setWindowTitle("AI Study Builder")
        self.setModal(True)
        self.setMinimumSize(720, 620)
        self.setStyleSheet(theme.dialog_qss(prefs.resolved_auto_theme(base_dir), prefs.get_accent(base_dir)))

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(9)
        heading = QLabel("AI Study Builder")
        heading.setObjectName("DialogTitle")
        layout.addWidget(heading)
        hint = QLabel(
            "Build study material from the current page, selected text, a note, or pasted text. "
            "Nothing is saved until you tick items and approve them below."
        )
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        source_row = QtWidgets.QHBoxLayout()
        source_row.setSpacing(6)
        source_row.addWidget(QLabel("Source"))
        self.cmb_source = QComboBox()
        self.cmb_source.addItem("Current page", "page")
        self.cmb_source.addItem("Selected text", "selection")
        self.cmb_source.addItem("Note", "note")
        self.cmb_source.addItem("Typed / pasted text", "custom")
        source_row.addWidget(self.cmb_source)
        self.cmb_note = QComboBox()
        self.cmb_note.setMinimumWidth(160)
        source_row.addWidget(self.cmb_note, 1)
        self.btn_refresh_notes = ghost_button("Refresh notes", "Reload the note list from this profile")
        self.btn_refresh_notes.clicked.connect(self._refresh_notes)
        source_row.addWidget(self.btn_refresh_notes)
        layout.addLayout(source_row)

        title_row = QtWidgets.QHBoxLayout()
        title_row.setSpacing(6)
        title_row.addWidget(QLabel("Title"))
        self.ed_title = QLineEdit()
        self.ed_title.setPlaceholderText("Study set title")
        self.ed_title.setText(str(self.source.get("page_title") or self.source.get("title") or "Study set"))
        title_row.addWidget(self.ed_title, 1)
        layout.addLayout(title_row)

        self.txt_source = QPlainTextEdit()
        self.txt_source.setPlaceholderText("Source text appears here — you can edit or paste text before generating.")
        self.txt_source.setMaximumHeight(120)
        layout.addWidget(self.txt_source)
        self.lbl_source_info = QLabel("")
        self.lbl_source_info.setObjectName("MutedLabel")
        self.lbl_source_info.setWordWrap(True)
        layout.addWidget(self.lbl_source_info)

        mode_row = QtWidgets.QHBoxLayout()
        mode_row.setSpacing(6)
        mode_row.addWidget(QLabel("Build"))
        self.cmb_mode = QComboBox()
        self.cmb_mode.addItem("Flashcards", "flashcards")
        self.cmb_mode.addItem("Quiz", "quiz")
        self.cmb_mode.addItem("Outline", "outline")
        self.cmb_mode.addItem("Study plan", "plan")
        self.cmb_mode.addItem("Everything", "all")
        mode_row.addWidget(self.cmb_mode)
        self.btn_generate = primary_button("Generate preview", "Build study material for preview; nothing is saved yet")
        self.btn_generate.clicked.connect(self._generate)
        mode_row.addWidget(self.btn_generate)
        mode_row.addStretch(1)
        layout.addLayout(mode_row)

        self.tabs = QTabWidget()
        self.list_cards = QListWidget()
        self.list_cards.setObjectName("LedgerList")
        self.list_quiz = QListWidget()
        self.list_quiz.setObjectName("LedgerList")
        self.list_outline = QListWidget()
        self.list_outline.setObjectName("LedgerList")
        self.tabs.addTab(self.list_cards, "Flashcards")
        self.tabs.addTab(self.list_quiz, "Quiz")
        outline_page = QtWidgets.QWidget()
        outline_layout = QtWidgets.QVBoxLayout(outline_page)
        outline_layout.setContentsMargins(0, 0, 0, 0)
        outline_layout.setSpacing(4)
        self.chk_outline = QCheckBox("Save the outline as a study note (ticked points are kept)")
        self.chk_outline.setChecked(True)
        outline_layout.addWidget(self.chk_outline)
        outline_layout.addWidget(self.list_outline, 1)
        self.tabs.addTab(outline_page, "Outline")
        self.list_plan = QListWidget()
        self.list_plan.setObjectName("LedgerList")
        self.tabs.addTab(self.list_plan, "Study plan")
        layout.addWidget(self.tabs, 1)

        self.lbl_status = QLabel("Choose a source and generate a preview.")
        self.lbl_status.setObjectName("MutedLabel")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)
        self.btn_apply = primary_button("Add approved items", "Save only the ticked study items to this profile")
        self.btn_apply.setEnabled(False)
        self.btn_apply.clicked.connect(self._apply)
        dialog_footer(layout, secondary=(self.btn_apply,), close=True)

        self.cmb_source.currentIndexChanged.connect(self._source_changed)
        self.cmb_note.currentIndexChanged.connect(self._load_selected_note)
        self._refresh_notes()
        self._source_changed()

    # -- source handling ----------------------------------------------------
    def _refresh_notes(self):
        self.cmb_note.blockSignals(True)
        self.cmb_note.clear()
        try:
            notes = personal_service.list_notes(self.base_dir)
        except Exception:
            notes = []
        for note in notes:
            self.cmb_note.addItem(f"{note.get('title', 'Untitled')} · {note.get('category', '')}", note.get("id", ""))
        self.cmb_note.blockSignals(False)
        if notes:
            self._load_selected_note()
        else:
            self.cmb_note.addItem("No notes yet", "")

    def _source_changed(self, _index=None):
        mode = self.cmb_source.currentData()
        self.cmb_note.setEnabled(mode == "note")
        self.btn_refresh_notes.setEnabled(mode == "note")
        if mode == "page":
            text = str(self.source.get("page_text") or "")
            title = str(self.source.get("page_title") or "") or self.ed_title.text()
            url = str(self.source.get("page_url") or "")
            self.txt_source.setPlainText(text)
            if title:
                self.ed_title.setText(title)
            self.lbl_source_info.setText(
                f"Reading: {title or 'current page'}" + (f" — {url}" if url else "")
                if text else "No page text available. Open a browser tab, choose a note, or paste text below."
            )
        elif mode == "selection":
            text = str(self.source.get("selection") or "")
            url = str(self.source.get("page_url") or "")
            self.txt_source.setPlainText(text)
            self.lbl_source_info.setText(
                f"Selected text ({len(text)} chars)" + (f" from {url}" if url else "")
                if text else "No selected text was captured. Paste text below or choose a note."
            )
        elif mode == "note":
            self._load_selected_note()
        else:
            self.lbl_source_info.setText("Type or paste the material you want to study.")
            if not self.txt_source.toPlainText().strip():
                self.txt_source.setFocus()

    def _load_selected_note(self, _index=None):
        if self.cmb_source.currentData() != "note":
            return
        note_id = self.cmb_note.currentData() or ""
        if not note_id:
            self.txt_source.setPlainText("")
            self.lbl_source_info.setText("Choose a note from the list.")
            return
        try:
            record = personal_service.read_note(self.base_dir, note_id)
        except Exception:
            record = None
        if not record:
            self.txt_source.setPlainText("")
            self.lbl_source_info.setText("That note could not be read.")
            return
        self._selected_note_id = note_id
        self.txt_source.setPlainText(str(record.get("content") or ""))
        self.ed_title.setText(str(record.get("title") or "Note study set"))
        self.lbl_source_info.setText(f"Note: {record.get('title', '')} ({record.get('category', '')})")

    # -- generation ---------------------------------------------------------
    def _generate(self):
        text = self.txt_source.toPlainText().strip()
        if not text:
            self.lbl_status.setText("There is no source text to generate from yet.")
            return
        mode = self.cmb_mode.currentData() or "flashcards"
        title = self.ed_title.text().strip() or "Study set"
        source_mode = self.cmb_source.currentData()
        url = str(self.source.get("page_url") or "") if source_mode in ("page", "selection") else ""
        note_id = str(self.cmb_note.currentData() or self._selected_note_id) if source_mode == "note" else str(self.source.get("source_note_id") or "")
        self.btn_generate.setEnabled(False)
        self.lbl_status.setText("Generating preview...")
        QtWidgets.QApplication.processEvents()
        try:
            material = study_builder.generate_study_material(
                self.base_dir,
                text,
                title=title,
                source_url=url,
                mode=mode,
                source_note_id=note_id,
            )
        except Exception as exc:  # noqa: BLE001 - display error clearly
            self.material = None
            self.btn_apply.setEnabled(False)
            self.lbl_status.setText(f"Could not generate study material: {exc}")
            self.btn_generate.setEnabled(True)
            return
        self.material = material
        self._populate_preview()
        self.btn_generate.setEnabled(True)
        self.btn_apply.setEnabled(True)
        planner = "AI" if material.get("planner") == "ai" else "local rules"
        self.lbl_status.setText(
            f"Preview ready ({planner}): {len(material.get('cards', []))} flashcards, "
            f"{len(material.get('quiz', []))} quiz questions, {len(material.get('outline', []))} outline points, "
            f"{len(material.get('plan', []))} plan days. Tick what you want, then add approved items."
        )

    def _populate_preview(self):
        material = self.material or {}
        for list_widget in (self.list_cards, self.list_quiz, self.list_outline, self.list_plan):
            list_widget.clear()
        for index, card in enumerate(material.get("cards", [])):
            item = QListWidgetItem(f"{card.get('front', '')}\n→ {card.get('back', '')}")
            item.setData(Qt.UserRole, index)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.list_cards.addItem(item)
        for index, quiz in enumerate(material.get("quiz", [])):
            options = "\n".join(f"  {chr(65 + i)}. {opt}" for i, opt in enumerate(quiz.get("options", [])[:4]))
            item = QListWidgetItem(f"{quiz.get('question', '')}\n{options}\nAnswer: {quiz.get('answer', '')}")
            item.setData(Qt.UserRole, index)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.list_quiz.addItem(item)
        for point in material.get("outline", []):
            self.list_outline.addItem(f"• {point}")
        for index, step in enumerate(material.get("plan", [])):
            tasks = "\n".join(f"  - {task}" for task in step.get("tasks", []))
            item = QListWidgetItem(
                f"Day {step.get('day', index + 1)}: {step.get('title', '')} ({step.get('minutes', 25)} min)\n{tasks}"
            )
            item.setData(Qt.UserRole, index)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.list_plan.addItem(item)
        self.chk_outline.setEnabled(bool(material.get("outline")))
        self.chk_outline.setChecked(bool(material.get("outline")))
        self.tabs.setCurrentIndex(0)

    @staticmethod
    def _checked_indices(list_widget) -> list[int]:
        indices = []
        for row in range(list_widget.count()):
            item = list_widget.item(row)
            if item.flags() & Qt.ItemIsUserCheckable and item.checkState() == Qt.Checked:
                indices.append(int(item.data(Qt.UserRole)))
        return indices

    def _apply(self):
        if not self.material:
            self.lbl_status.setText("Generate a preview first.")
            return
        selected = {
            "cards": self._checked_indices(self.list_cards),
            "quiz": self._checked_indices(self.list_quiz),
            "outline": bool(self.chk_outline.isChecked() and self.chk_outline.isEnabled()),
            "plan": self._checked_indices(self.list_plan),
        }
        if not selected["cards"] and not selected["quiz"] and not selected["outline"] and not selected["plan"]:
            self.lbl_status.setText("Tick at least one item to add.")
            return
        try:
            result = study_builder.apply_selected_study_items(self.base_dir, self.material, selected)
        except Exception as exc:  # noqa: BLE001 - show the failure without closing
            self.lbl_status.setText(f"Could not save approved items: {exc}")
            return
        self.last_apply_result = result
        parts = []
        if result.get("cards"):
            parts.append(f"{result['cards']} flashcard{'s' if result['cards'] != 1 else ''}")
        if result.get("quiz_cards"):
            parts.append(f"{result['quiz_cards']} quiz card{'s' if result['quiz_cards'] != 1 else ''}")
        if result.get("outline_note"):
            parts.append("outline note")
        if result.get("plan_items"):
            parts.append(f"{result['plan_items']} plan item{'s' if result['plan_items'] != 1 else ''}")
        self.lbl_status.setText("Added: " + (", ".join(parts) if parts else "nothing selected"))
        if callable(self.on_applied):
            self.on_applied(result)
