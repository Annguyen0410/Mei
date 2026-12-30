"""Tiny persisted queue of bridge changes for the GUI thread.

The Android/extension HTTP bridge runs on a worker thread and may write notes,
tasks, highlights, cards, tab sets or a sync bundle.  The GUI cannot be touched
from that thread, so successful writes append a content-free event here and the
existing window timer drains it to refresh the visible workspaces.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any

from litebrowser.core import storage_utils

_lock = threading.Lock()
_FILE_NAME = "pending_ui_events.json"
_MAX_STORED = 100


def events_path(base_dir: str) -> str:
    return os.path.join(base_dir, _FILE_NAME)


def push_event(base_dir: str, kind: str, **details) -> None:
    event = {"kind": str(kind or "changed")[:40], "at": int(time.time())}
    for key, value in details.items():
        if isinstance(value, (str, int, float, bool)) and str(value)[:120]:
            event[str(key)[:40]] = value if not isinstance(value, str) else value[:120]
    if not base_dir:
        return
    with _lock:
        data = storage_utils.read_json(events_path(base_dir), {"version": 1, "events": []})
        rows = data.get("events") if isinstance(data, dict) else []
        if not isinstance(rows, list):
            rows = []
        rows.append(event)
        rows = rows[-_MAX_STORED:]
        try:
            storage_utils.write_json(events_path(base_dir), {"version": 1, "events": rows})
        except (OSError, ValueError):
            # A notification is best-effort; the data write already succeeded.
            pass


def drain_events(base_dir: str) -> list[dict[str, Any]]:
    if not base_dir:
        return []
    with _lock:
        path = events_path(base_dir)
        if not os.path.exists(path):
            return []
        try:
            with open(path, "r", encoding="utf-8") as handle:
                raw = handle.read()
        except OSError:
            return []
        if not raw.strip():
            return []
        data = storage_utils.read_json(path, {"version": 1, "events": []})
        rows = data.get("events") if isinstance(data, dict) else []
        if not isinstance(rows, list) or not rows:
            return []
        try:
            storage_utils.write_json(path, {"version": 1, "events": []})
        except (OSError, ValueError):
            return []
    return [dict(row) for row in rows if isinstance(row, dict)]
