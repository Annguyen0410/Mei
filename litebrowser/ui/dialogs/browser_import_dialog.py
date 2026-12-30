"""Import Chrome / Edge bookmarks, history, and password-export CSV into Mei.

Everything is read-only on the Chromium side: profile discovery only lists
folders, History is copied to a temp file before SQLite opens it, and password
values from a CSV export are encrypted straight into Mei's vault and never
shown or logged.  The dialog surfaces per-section errors instead of failing the
whole import silently.
"""
from __future__ import annotations

import os

from litebrowser.qt import QtCore, QtWidgets

Qt = QtCore.Qt
QCheckBox = QtWidgets.QCheckBox
QComboBox = QtWidgets.QComboBox
QDialog = QtWidgets.QDialog
QFileDialog = QtWidgets.QFileDialog
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QVBoxLayout = QtWidgets.QVBoxLayout

from litebrowser.services import browser_import
from litebrowser.ui.dialogs.common import _stylesheet, dialog_footer, ghost_button, primary_button


def show_browser_import_dialog(parent):
    base_dir = getattr(parent, "base_dir", None) or getattr(parent, "profile_dir", "")
    dialog = QDialog(parent)
    dialog.setWindowTitle("Import from Chrome / Edge")
    dialog.resize(640, 520)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    info = QLabel(
        "Copy bookmarks, browsing history, and a Chrome/Edge password-export CSV into this "
        "Mei profile. The source browser stays untouched (read-only copies). Password import "
        "needs Mei's master password so entries are encrypted immediately; passwords are "
        "never shown or written to logs. Re-importing skips URLs/entries that already exist."
    )
    info.setWordWrap(True)
    info.setObjectName("MutedLabel")
    layout.addWidget(info)

    profile_row = QHBoxLayout()
    profile_row.addWidget(QLabel("Profile"))
    profile_combo = QComboBox()
    profile_combo.setMinimumWidth(300)
    profile_row.addWidget(profile_combo, 1)
    btn_browse_profile = ghost_button("Browse folder…", "Pick a profile folder manually")
    profile_row.addWidget(btn_browse_profile)
    layout.addLayout(profile_row)

    profile_note = QLabel("")
    profile_note.setObjectName("MutedLabel")
    profile_note.setWordWrap(True)
    layout.addWidget(profile_note)

    chk_bookmarks = QCheckBox("Bookmarks")
    chk_bookmarks.setChecked(True)
    chk_history = QCheckBox("History")
    chk_history.setChecked(True)
    chk_passwords = QCheckBox("Passwords from exported CSV")
    layout.addWidget(chk_bookmarks)
    layout.addWidget(chk_history)
    layout.addWidget(chk_passwords)

    csv_row = QHBoxLayout()
    csv_row.addWidget(QLabel("Password CSV"))
    ed_csv = QLineEdit()
    ed_csv.setPlaceholderText("Chrome/Edge → Password Manager → Export passwords (.csv)")
    csv_row.addWidget(ed_csv, 1)
    btn_browse_csv = ghost_button("Browse…", "Choose the exported password CSV")
    csv_row.addWidget(btn_browse_csv)
    layout.addLayout(csv_row)

    password_row = QHBoxLayout()
    password_row.addWidget(QLabel("Mei master password"))
    ed_master = QLineEdit()
    ed_master.setEchoMode(QLineEdit.Password)
    ed_master.setPlaceholderText("Required only when importing passwords")
    password_row.addWidget(ed_master, 1)
    layout.addLayout(password_row)

    status_label = QLabel("")
    status_label.setObjectName("MutedLabel")
    status_label.setWordWrap(True)
    status_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    layout.addWidget(status_label, 1)

    def refresh_profiles():
        profile_combo.clear()
        try:
            profiles = browser_import.find_profile_paths()
        except Exception as exc:  # noqa: BLE001  discovery failure is shown as a note
            profiles = []
            profile_note.setText(f"Could not scan Chrome/Edge profiles: {exc}")
        else:
            if profiles:
                profile_note.setText(
                    f"Found {len(profiles)} Chrome/Edge profile(s). Choose one, or browse to another folder."
                )
            else:
                profile_note.setText(
                    "No Chrome or Edge profile was found automatically. Browse to a profile folder "
                    "that contains a Bookmarks or History file."
                )
        for profile in profiles:
            label = f"{profile.get('browser') or 'Chromium'} — {profile.get('name') or 'Profile'}"
            profile_combo.addItem(label, profile.get("path"))

    def browse_profile():
        chosen = QFileDialog.getExistingDirectory(dialog, "Choose a Chrome/Edge profile folder", "")
        if not chosen:
            return
        # Allow either the profile folder itself or its parent User Data folder
        # when it contains a single Default profile.
        candidate = chosen
        if not any(
            os.path.isfile(os.path.join(candidate, marker))
            for marker in ("Bookmarks", "History", "Login Data")
        ):
            default_dir = os.path.join(candidate, "Default")
            if os.path.isdir(default_dir):
                candidate = default_dir
        profile_combo.addItem(f"Folder — {os.path.basename(candidate) or candidate}", candidate)
        profile_combo.setCurrentIndex(profile_combo.count() - 1)

    def browse_csv():
        path, _ = QFileDialog.getOpenFileName(
            dialog,
            "Choose password CSV",
            "",
            "CSV files (*.csv);;All files (*.*)",
        )
        if path:
            ed_csv.setText(path)

    def run_import():
        profile_path = profile_combo.currentData()
        if not profile_path:
            QMessageBox.warning(dialog, "Chrome / Edge import", "Choose a Chrome/Edge profile first.")
            return
        include_passwords = chk_passwords.isChecked()
        csv_path = ed_csv.text().strip()
        master = ed_master.text()
        if include_passwords and not csv_path:
            QMessageBox.warning(
                dialog,
                "Chrome / Edge import",
                "Choose the exported password CSV file before importing passwords.",
            )
            return
        if include_passwords and not master:
            QMessageBox.warning(
                dialog,
                "Chrome / Edge import",
                "Enter Mei's master password to encrypt imported passwords.",
            )
            return
        try:
            summary = browser_import.import_from_chromium_profile(
                base_dir,
                profile_path,
                include_bookmarks=chk_bookmarks.isChecked(),
                include_history=chk_history.isChecked(),
                include_passwords=include_passwords,
                master_password=master if include_passwords else "",
                password_csv_path=csv_path if include_passwords else "",
            )
        except Exception as exc:  # noqa: BLE001  unexpected failure is reported, not swallowed
            status_label.setText(f"Import failed: {exc}")
            QMessageBox.warning(dialog, "Chrome / Edge import", f"Import failed:\n{exc}")
            return
        lines = [
            f"Bookmarks added: {summary.get('bookmarks', 0)}",
            f"History entries added: {summary.get('history', 0)}",
            f"Passwords added: {summary.get('passwords', 0)}",
        ]
        errors = summary.get("errors") or []
        if errors:
            lines.append("")
            lines.append("Warnings / errors:")
            lines.extend(f"• {error}" for error in errors)
        report = "\n".join(lines)
        status_label.setText(report)
        ed_master.clear()
        try:
            refresh_parent = getattr(parent, "refresh_shell", None)
            if callable(refresh_parent):
                refresh_parent()
        except Exception:
            pass
        QMessageBox.information(dialog, "Chrome / Edge import", report)

    refresh_profiles()
    btn_browse_profile.clicked.connect(browse_profile)
    btn_browse_csv.clicked.connect(browse_csv)
    btn_import = primary_button("Import selected data")
    btn_import.clicked.connect(run_import)
    btn_refresh = ghost_button("↻", "Scan for Chrome / Edge profiles again")
    btn_refresh.clicked.connect(refresh_profiles)
    dialog_footer(layout, primary=btn_import, secondary=(btn_refresh,), close=dialog.accept)
    dialog.exec_()
