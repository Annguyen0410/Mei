"""Per-device identity for the mobile bridge (R7 / ADR-0009).

Each paired device gets its own token instead of sharing one long-lived
secret. Only a SHA-256 of the token is stored, so a leaked registry file does
not leak live credentials; the plaintext exists once, at pairing/rotation
time. Devices can be listed, revoked and rotated from the UI.

The legacy shared token (``prefs.get_mobile_bridge_token``) keeps working for
1.x clients — compat is a directive — and is reported as the ``legacy`` device
in listings so the migration is visible.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import threading
import time
import uuid

from litebrowser.core import storage_utils
from litebrowser.core.log import get_logger
from litebrowser.core.profile_lock import profile_locked

_log = get_logger("device_registry")

REGISTRY_VERSION = 1
TOKEN_BYTES = 32
MAX_DEVICES = 32
MAX_NAME_CHARS = 64

_lock = threading.Lock()


def _registry_path(base_dir: str) -> str:
    return os.path.join(base_dir, "bridge_devices.json")


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", errors="ignore")).hexdigest()


def _load(base_dir: str) -> dict:
    data = storage_utils.read_json(_registry_path(base_dir), {"version": REGISTRY_VERSION, "devices": []})
    if not isinstance(data, dict) or not isinstance(data.get("devices"), list):
        return {"version": REGISTRY_VERSION, "devices": []}
    return data


def _save(base_dir: str, data: dict) -> None:
    with profile_locked(base_dir):
        storage_utils.write_json(_registry_path(base_dir), data)


def _clean_name(name: object) -> str:
    text = str(name or "Device").strip()
    text = "".join(ch for ch in text if ch.isprintable())
    return text[:MAX_NAME_CHARS] or "Device"


def register_device(base_dir: str, name: str = "") -> dict:
    """Create a device identity. Returns the row INCLUDING the plaintext token
    — the only time the token is ever readable."""
    with _lock:
        data = _load(base_dir)
        active = [d for d in data["devices"] if not d.get("revoked")]
        if len(active) >= MAX_DEVICES:
            raise ValueError(f"At most {MAX_DEVICES} paired devices are supported")
        token = secrets.token_urlsafe(TOKEN_BYTES)
        row = {
            "id": uuid.uuid4().hex[:12],
            "name": _clean_name(name),
            "token_sha256": _token_digest(token),
            "created": time.time(),
            "last_seen": 0.0,
            "revoked": False,
        }
        data["devices"].append(row)
        _save(base_dir, data)
        _log.info("bridge device %s (%s) paired", row["id"], row["name"])
        out = dict(row)
        out["token"] = token
        return out


def list_devices(base_dir: str) -> list[dict]:
    """Device rows WITHOUT tokens — safe for UI display and logs."""
    with _lock:
        rows = []
        for d in _load(base_dir)["devices"]:
            rows.append({k: v for k, v in d.items() if k != "token_sha256"})
        return rows


def revoke_device(base_dir: str, device_id: str) -> bool:
    """Revoke a device immediately. Its token stops authenticating."""
    with _lock:
        data = _load(base_dir)
        for d in data["devices"]:
            if d.get("id") == device_id and not d.get("revoked"):
                d["revoked"] = True
                d["revoked_at"] = time.time()
                _save(base_dir, data)
                _log.info("bridge device %s revoked", device_id)
                return True
        return False


def rotate_device_token(base_dir: str, device_id: str) -> str:
    """New token for a device; the old one stops authenticating at once."""
    with _lock:
        data = _load(base_dir)
        for d in data["devices"]:
            if d.get("id") == device_id and not d.get("revoked"):
                token = secrets.token_urlsafe(TOKEN_BYTES)
                d["token_sha256"] = _token_digest(token)
                d["rotated_at"] = time.time()
                _save(base_dir, data)
                _log.info("bridge device %s token rotated", device_id)
                return token
        raise ValueError(f"No active device {device_id!r}")


def find_active_device(base_dir: str, token: str) -> dict | None:
    """Constant-time lookup of an ACTIVE device by plaintext token."""
    if not token:
        return None
    digest = _token_digest(token)
    with _lock:
        data = _load(base_dir)
        match = None
        for d in data["devices"]:
            if d.get("revoked"):
                continue
            stored = str(d.get("token_sha256") or "")
            if stored and secrets.compare_digest(stored, digest):
                match = dict(d)
        return match


def touch_device(base_dir: str, device_id: str) -> None:
    """Record last-seen. Best-effort; never fails a request."""
    try:
        with _lock:
            data = _load(base_dir)
            for d in data["devices"]:
                if d.get("id") == device_id:
                    d["last_seen"] = time.time()
                    _save(base_dir, data)
                    return
    except Exception as exc:  # noqa: BLE001  telemetry must not fail auth
        _log.debug("device touch failed (%s)", type(exc).__name__)
