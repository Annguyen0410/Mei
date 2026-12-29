"""Selective Study Pack export/import dialog (``.meipack``)."""
from __future__ import annotations

import os

from litebrowser.core import prefs
from litebrowser.qt import QtCore, QtWidgets
from litebrowser.services import (
    flashcard_service,
    personal_service,
    study_pack_service,
)
from litebrowser.ui import theme
from litebrowser.ui.dialogs.common import ghost_button, primary_button, quiet_button


class StudyPackDialog(QtWidgets.QDialog):
    """Export selected study data to a pack, or preview and merge a pack in."""

    def __init__(self, base_dir: str, parent=None, on_imported=None):
        super().__init__(parent)
        self.base_dir = base_dir
        self.on_imported = on_imported
        self.selected_pack_path = ""
        self.last_export_summary: dict | None = None
        self.last_export_path: str = ""
        self.last_preview: dict | None = None
        self.last_import_summary: dict | None = None
        self.export_category_checks: dict[str, QtWidgets.QCheckBox] = {}
        self.import_category_checks: dict[str, QtWidgets.QCheckBox] = {}

        self.setWindowTitle("Study pack")
        self.setModal(True)
        self.setMinimumWidth(560)
        self.resize(560, 620)
        self.setStyleSheet(
            theme.dialog_qss(prefs.resolved_auto_theme(base_dir), prefs.get_accent(base_dir))
        )

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)

        heading = QtWidgets.QLabel("Study pack (.meipack)")
        heading.setObjectName("DialogTitle")
        layout.addWidget(heading)

        self.tabs = QtWidgets.QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.tabs.addTab(self._build_export_tab(), "Export")
        self.tabs.addTab(self._build_import_tab(), "Import")

        footer = QtWidgets.QHBoxLayout()
        footer.addStretch(1)
        self.btn_close = quiet_button("Close", "Close this dialog (Esc)")
        self.btn_close.clicked.connect(self.reject)
        footer.addWidget(self.btn_close)
        layout.addLayout(footer)

    # ------------------------------------------------------------------
    # Export tab
    # ------------------------------------------------------------------
    def _build_export_tab(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(4, 10, 4, 4)
        layout.setSpacing(8)

        info = QtWidgets.QLabel(
            "Choose what to include. Only the categories below are written to the pack; "
            "settings, passwords and API keys are never included."
        )
        info.setObjectName("MutedLabel")
        info.setWordWrap(True)
        layout.addWidget(info)

        categories_label = QtWidgets.QLabel("Categories")
        categories_label.setObjectName("SectionLabel")
        layout.addWidget(categories_label)

        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)
        for index, category in enumerate(study_pack_service.CATEGORIES):
            check = QtWidgets.QCheckBox(study_pack_service.CATEGORY_LABELS.get(category, category))
            check.setChecked(True)
            check.setProperty("categoryKey", category)
            check.setAccessibleName(f"Include {category} in the study pack")
            self.export_category_checks[category] = check
            grid.addWidget(check, index // 3, index % 3)
        layout.addLayout(grid)

        items_label = QtWidgets.QLabel("Individual notes and flashcards (uncheck to leave out)")
        items_label.setObjectName("SectionLabel")
        layout.addWidget(items_label)

        self.export_item_list = QtWidgets.QListWidget()
        self.export_item_list.setMaximumHeight(150)
        self.export_item_list.setAccessibleName("Selectable notes and flashcards for export")
        self._populate_export_items()
        layout.addWidget(self.export_item_list)

        password_label = QtWidgets.QLabel("Password (optional)")
        password_label.setObjectName("SectionLabel")
        layout.addWidget(password_label)

        self.export_password = QtWidgets.QLineEdit()
        self.export_password.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.export_password.setPlaceholderText("Leave blank for an unencrypted pack")
        self.export_password.setAccessibleName("Export password (optional)")
        layout.addWidget(self.export_password)

        self.export_password_confirm = QtWidgets.QLineEdit()
        self.export_password_confirm.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.export_password_confirm.setPlaceholderText("Repeat the password")
        self.export_password_confirm.setAccessibleName("Confirm export password")
        layout.addWidget(self.export_password_confirm)

        self.lbl_export_note = QtWidgets.QLabel(
            "If you set a password, the whole pack is encrypted (AES-256-GCM with scrypt). "
            "There is no password recovery; a lost password means the pack cannot be opened."
        )
        self.lbl_export_note.setObjectName("MutedLabel")
        self.lbl_export_note.setWordWrap(True)
        layout.addWidget(self.lbl_export_note)

        self.lbl_export_status = QtWidgets.QLabel("")
        self.lbl_export_status.setObjectName("MutedLabel")
        self.lbl_export_status.setWordWrap(True)
        layout.addWidget(self.lbl_export_status)

        layout.addStretch(1)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        self.btn_export = primary_button("Export .meipack", "Choose where to save the study pack")
        self.btn_export.clicked.connect(self._do_export)
        row.addWidget(self.btn_export)
        layout.addLayout(row)
        return page

    def _populate_export_items(self):
        self.export_item_list.clear()
        try:
            if personal_service is not None and self._notes_root_exists():
                notes = personal_service.list_notes(self.base_dir)
            else:
                notes = []
        except Exception:  # noqa: BLE001 - a damaged store must not crash the dialog
            notes = []
        for note in notes:
            label = f"Note · {note.get('title') or note.get('id')}"
            category = note.get("category") or "General"
            if category:
                label += f"  [{category}]"
            self._add_export_item(label, "notes", str(note.get("id") or ""))
        try:
            cards = flashcard_service.load_cards(self.base_dir)
        except Exception:  # noqa: BLE001 - a damaged store must not crash the dialog
            cards = []
        for card in cards:
            front = str(card.get("front") or "").strip() or "(untitled card)"
            label = f"Flashcard · {front[:70]}"
            self._add_export_item(label, "flashcards", str(card.get("id") or ""))

    def _notes_root_exists(self) -> bool:
        return os.path.isdir(os.path.join(self.base_dir, "SafeVault", "notes"))

    def _add_export_item(self, label: str, category: str, item_id: str):
        if not item_id:
            return
        item = QtWidgets.QListWidgetItem(label)
        item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(QtCore.Qt.CheckState.Checked)
        item.setData(QtCore.Qt.ItemDataRole.UserRole, item_id)
        item.setData(QtCore.Qt.ItemDataRole.UserRole + 1, category)
        self.export_item_list.addItem(item)
        item._study_pack_category = category  # type: ignore[attr-defined]
        item._study_pack_id = item_id  # type: ignore[attr-defined]

    def _selected_export_item_ids(self) -> dict[str, list[str]]:
        listed = {"notes": 0, "flashcards": 0}
        checked = {"notes": [], "flashcards": []}
        for index in range(self.export_item_list.count()):
            item = self.export_item_list.item(index)
            category = getattr(item, "_study_pack_category", "")
            item_id = getattr(item, "_study_pack_id", "")
            if category not in listed:
                continue
            listed[category] += 1
            if item.checkState() == QtCore.Qt.CheckState.Checked:
                checked[category].append(item_id)
        selected: dict[str, list[str]] = {}
        for category in ("notes", "flashcards"):
            if listed[category] > 0 and len(checked[category]) != listed[category]:
                selected[category] = checked[category]
        return selected

    def _do_export(self):
        categories = [
            key for key, check in self.export_category_checks.items() if check.isChecked()
        ]
        if not categories:
            QtWidgets.QMessageBox.warning(
                self, "Study pack export", "Select at least one category to export."
            )
            return
        password = self.export_password.text()
        confirm = self.export_password_confirm.text()
        if confirm and password != confirm:
            QtWidgets.QMessageBox.warning(
                self, "Study pack export", "The password and confirmation do not match."
            )
            return
        default_path = "Mei-Study-Pack.meipack"
        chosen = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export study pack", default_path, "Mei study pack (*.meipack)"
        )
        target_path = chosen[0] if isinstance(chosen, (tuple, list)) else chosen
        if not target_path:
            return
        try:
            summary = study_pack_service.export_study_pack(
                self.base_dir,
                target_path,
                include=categories,
                password=password,
                item_ids=self._selected_export_item_ids(),
            )
        except Exception as exc:  # noqa: BLE001 - surfaced to the user, never fatal
            QtWidgets.QMessageBox.warning(
                self, "Study pack export failed", str(exc)
            )
            return
        self.last_export_summary = summary
        self.last_export_path = summary.get("path", "")
        total = sum(int(value) for value in summary.get("counts", {}).values())
        encrypted = "encrypted" if summary.get("encrypted") else "not encrypted"
        status = f"Exported {total} item(s) to {self.last_export_path} ({encrypted})."
        self.lbl_export_status.setText(status)
        QtWidgets.QMessageBox.information(self, "Study pack exported", status)

    # ------------------------------------------------------------------
    # Import tab
    # ------------------------------------------------------------------
    def _build_import_tab(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(4, 10, 4, 4)
        layout.setSpacing(8)

        info = QtWidgets.QLabel(
            "Open a .meipack file to verify it and preview its contents before importing. "
            "Nothing is changed until you choose Import selected."
        )
        info.setObjectName("MutedLabel")
        info.setWordWrap(True)
        layout.addWidget(info)

        path_row = QtWidgets.QHBoxLayout()
        self.lbl_pack_path = QtWidgets.QLabel("No pack selected")
        self.lbl_pack_path.setObjectName("MutedLabel")
        self.lbl_pack_path.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_pack_path.setWordWrap(True)
        path_row.addWidget(self.lbl_pack_path, 1)
        self.btn_browse_pack = ghost_button("Choose .meipack…", "Choose a study pack file to preview")
        self.btn_browse_pack.clicked.connect(self._choose_pack)
        path_row.addWidget(self.btn_browse_pack)
        layout.addLayout(path_row)

        password_row = QtWidgets.QHBoxLayout()
        self.import_password = QtWidgets.QLineEdit()
        self.import_password.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.import_password.setPlaceholderText("Password (only for encrypted packs)")
        self.import_password.setAccessibleName("Import password (optional)")
        password_row.addWidget(self.import_password, 1)
        self.btn_preview = ghost_button("Preview pack", "Verify the pack and show its contents")
        self.btn_preview.clicked.connect(self._preview_pack)
        password_row.addWidget(self.btn_preview)
        layout.addLayout(password_row)

        self.lbl_preview = QtWidgets.QLabel("Choose a study pack to see its contents.")
        self.lbl_preview.setObjectName("MutedLabel")
        self.lbl_preview.setWordWrap(True)
        self.lbl_preview.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.lbl_preview.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.lbl_preview)

        categories_label = QtWidgets.QLabel("Categories to import")
        categories_label.setObjectName("SectionLabel")
        layout.addWidget(categories_label)
        self._import_categories_host = QtWidgets.QWidget()
        self._import_categories_layout = QtWidgets.QGridLayout(self._import_categories_host)
        self._import_categories_layout.setContentsMargins(0, 0, 0, 0)
        self._import_categories_layout.setHorizontalSpacing(14)
        self._import_categories_layout.setVerticalSpacing(4)
        layout.addWidget(self._import_categories_host)
        self.lbl_import_empty = QtWidgets.QLabel("Preview a pack to choose categories.")
        self.lbl_import_empty.setObjectName("MutedLabel")
        layout.addWidget(self.lbl_import_empty)

        merge_row = QtWidgets.QHBoxLayout()
        merge_label = QtWidgets.QLabel("If an item already exists:")
        merge_label.setObjectName("SectionLabel")
        merge_row.addWidget(merge_label)
        self.import_merge_combo = QtWidgets.QComboBox()
        self.import_merge_combo.setAccessibleName("Duplicate merge mode")
        self.import_merge_combo.addItem("Skip duplicates (recommended)", "skip")
        self.import_merge_combo.addItem("Rename duplicates and add them", "rename")
        self.import_merge_combo.addItem("Overwrite existing items with matching IDs", "overwrite")
        merge_row.addWidget(self.import_merge_combo, 1)
        layout.addLayout(merge_row)

        self.lbl_import_warning = QtWidgets.QLabel(
            "Existing items are never deleted. Overwrite replaces only records whose ID matches "
            "an item in the pack."
        )
        self.lbl_import_warning.setObjectName("MutedLabel")
        self.lbl_import_warning.setWordWrap(True)
        layout.addWidget(self.lbl_import_warning)

        self.lbl_import_status = QtWidgets.QLabel("")
        self.lbl_import_status.setObjectName("MutedLabel")
        self.lbl_import_status.setWordWrap(True)
        layout.addWidget(self.lbl_import_status)

        layout.addStretch(1)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        self.btn_import = primary_button("Import selected", "Merge the checked categories into this profile")
        self.btn_import.setEnabled(False)
        self.btn_import.clicked.connect(self._do_import)
        row.addWidget(self.btn_import)
        layout.addLayout(row)
        return page

    def _choose_pack(self):
        chosen = QtWidgets.QFileDialog.getOpenFileName(
            self, "Open study pack", "", "Mei study pack (*.meipack)"
        )
        path = chosen[0] if isinstance(chosen, (tuple, list)) else chosen
        if not path:
            return
        self.selected_pack_path = str(path)
        self.lbl_pack_path.setText(self.selected_pack_path)
        self.last_preview = None
        self._clear_import_categories()
        self.btn_import.setEnabled(False)
        self._preview_pack()

    def _clear_import_categories(self):
        while self._import_categories_layout.count():
            child = self._import_categories_layout.takeAt(0)
            widget = child.widget() if child is not None else None
            if widget is not None:
                widget.deleteLater()
        self.import_category_checks = {}
        self.lbl_import_empty.setVisible(True)

    def _preview_pack(self):
        if not self.selected_pack_path:
            QtWidgets.QMessageBox.warning(
                self, "Study pack preview", "Choose a .meipack file first."
            )
            return None
        password = self.import_password.text()
        try:
            preview = study_pack_service.inspect_study_pack(
                self.selected_pack_path, password=password, base_dir=self.base_dir
            )
        except Exception as exc:  # noqa: BLE001 - wrong password/corrupt pack is shown, not raised
            self.last_preview = None
            self._clear_import_categories()
            self.btn_import.setEnabled(False)
            self.lbl_preview.setText("Could not read this study pack.")
            QtWidgets.QMessageBox.warning(self, "Study pack preview failed", str(exc))
            return None
        self.last_preview = preview
        self.lbl_preview.setText(self._format_preview(preview))
        self._populate_import_categories(preview)
        self.btn_import.setEnabled(bool(preview.get("categories")))
        return preview

    def _format_preview(self, preview: dict) -> str:
        lines = [
            f"Format: {preview.get('format')} v{preview.get('version')}",
            f"Exported: {preview.get('exported_at')} (Mei {preview.get('app_version')})",
            "Encrypted: " + ("yes" if preview.get("encrypted") else "no"),
        ]
        for category, entry in preview.get("categories", {}).items():
            label = study_pack_service.CATEGORY_LABELS.get(category, category)
            line = f"• {label}: {entry.get('count', 0)} item(s)"
            if "duplicate_count" in entry:
                line += f" — {entry.get('new_count', 0)} new, {entry.get('duplicate_count', 0)} already exist"
            lines.append(line)
        return "\n".join(lines)

    def _populate_import_categories(self, preview: dict):
        self._clear_import_categories()
        for index, (category, entry) in enumerate(preview.get("categories", {}).items()):
            label = study_pack_service.CATEGORY_LABELS.get(category, category)
            count = entry.get("count", 0)
            check = QtWidgets.QCheckBox(f"{label} ({count})")
            check.setChecked(count > 0)
            check.setProperty("categoryKey", category)
            self.import_category_checks[category] = check
            self._import_categories_layout.addWidget(check, index // 2, index % 2)
        self.lbl_import_empty.setVisible(not self.import_category_checks)

    def _do_import(self):
        if not self.selected_pack_path:
            QtWidgets.QMessageBox.warning(self, "Study pack import", "Choose a .meipack file first.")
            return
        if self.last_preview is None and self._preview_pack() is None:
            return
        categories = [
            key for key, check in self.import_category_checks.items() if check.isChecked()
        ]
        if not categories:
            QtWidgets.QMessageBox.warning(
                self, "Study pack import", "Select at least one category to import."
            )
            return
        merge = self.import_merge_combo.currentData() or "skip"
        try:
            summary = study_pack_service.import_study_pack(
                self.base_dir,
                self.selected_pack_path,
                password=self.import_password.text(),
                include=categories,
                merge=merge,
            )
        except Exception as exc:  # noqa: BLE001 - clear warning, never a crash in a slot
            QtWidgets.QMessageBox.warning(self, "Study pack import failed", str(exc))
            return
        self.last_import_summary = summary
        imported_total = int(summary.get("total", 0))
        skipped_total = int(summary.get("skipped_total", 0))
        status = f"Imported {imported_total} item(s); skipped {skipped_total} duplicate(s)."
        self.lbl_import_status.setText(status)
        QtWidgets.QMessageBox.information(self, "Study pack imported", status)
        if callable(self.on_imported):
            try:
                self.on_imported()
            except Exception:  # noqa: BLE001, S110 - refresh callback must not break the dialog
                pass


__all__ = ["StudyPackDialog"]
