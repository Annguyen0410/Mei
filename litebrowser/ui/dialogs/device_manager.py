"""Paired-device management for the mobile bridge (R7 / ADR-0009).

Lists every device identity, and lets the user revoke one immediately or
rotate its token. The plaintext token is shown exactly once — at pairing and
at rotation — because the registry only stores its hash.
"""
from __future__ import annotations

from litebrowser.qt import QtCore, QtWidgets

QDialog = QtWidgets.QDialog
QHBoxLayout = QtWidgets.QHBoxLayout
QInputDialog = QtWidgets.QInputDialog
QLabel = QtWidgets.QLabel
QListWidget = QtWidgets.QListWidget
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QVBoxLayout = QtWidgets.QVBoxLayout
Qt = QtCore.Qt


def _fmt_ts(ts) -> str:
    from datetime import datetime

    try:
        value = float(ts or 0)
    except (TypeError, ValueError):
        return "never"
    if value <= 0:
        return "never"
    return datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M")


def show_device_manager_dialog(parent, base_dir: str) -> None:
    """Device listing + revoke + rotate. Nothing here logs a token."""
    from litebrowser.services import device_registry

    dialog = QDialog(parent)
    dialog.setWindowTitle("Paired devices")
    dialog.setMinimumWidth(460)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Each paired device has its own token. Revoking a device cuts it off immediately."))
    listing = QListWidget()
    listing.setMinimumHeight(180)
    layout.addWidget(listing)

    def refresh():
        listing.clear()
        for row in device_registry.list_devices(base_dir):
            status = "REVOKED" if row.get("revoked") else "active"
            listing.addItem(
                f"{row.get('name', 'Device')}  ·  {row.get('id', '')}  ·  "
                f"last seen {_fmt_ts(row.get('last_seen'))}  ·  {status}"
            )

    def selected_id():
        row = listing.currentRow()
        rows = device_registry.list_devices(base_dir)
        return rows[row]["id"] if 0 <= row < len(rows) else None

    def show_token_once(token: str) -> None:
        box = QMessageBox(dialog)
        box.setWindowTitle("Device token")
        box.setText(
            "This token is shown once. Give it to the device now.<br>"
            f"<code style='user-select:text'>{token}</code>"
        )
        box.exec_()

    def pair_new():
        name, ok = QInputDialog.getText(dialog, "Pair device", "Device name:")
        if not ok:
            return
        try:
            row = device_registry.register_device(base_dir, name)
        except ValueError as exc:
            QMessageBox.warning(dialog, "Pair device", str(exc))
            return
        show_token_once(row["token"])
        refresh()

    def revoke():
        device_id = selected_id()
        if not device_id:
            return
        if QMessageBox.question(dialog, "Revoke", "Revoke this device's access?") != QMessageBox.StandardButton.Yes:
            return
        device_registry.revoke_device(base_dir, device_id)
        refresh()

    def rotate():
        device_id = selected_id()
        if not device_id:
            return
        try:
            token = device_registry.rotate_device_token(base_dir, device_id)
        except ValueError as exc:
            QMessageBox.warning(dialog, "Rotate token", str(exc))
            return
        show_token_once(token)
        refresh()

    btn_row = QHBoxLayout()
    btn_pair = QPushButton("Pair new device…")
    btn_pair.clicked.connect(pair_new)
    btn_rotate = QPushButton("Rotate token")
    btn_rotate.clicked.connect(rotate)
    btn_revoke = QPushButton("Revoke")
    btn_revoke.clicked.connect(revoke)
    btn_close = QPushButton("Close")
    btn_close.clicked.connect(dialog.accept)
    for btn in (btn_pair, btn_rotate, btn_revoke):
        btn_row.addWidget(btn)
    btn_row.addStretch(1)
    btn_row.addWidget(btn_close)
    layout.addLayout(btn_row)
    refresh()
    dialog.exec_()
