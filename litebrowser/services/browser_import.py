"""Import Chrome / Edge data into Mei's canonical stores.

Pure Python service layer (no Qt, no network).  Chromium profile folders are
only ever *read*: the History SQLite database and its ``-wal``/``-shm`` sidecars
are copied to a private temp directory before opening, so a running browser's
locks can never break the import and the import can never write to the source.

Imported data lands in the existing single owners:

* bookmarks -> ``prefs.load_bookmarks`` / ``prefs.save_bookmarks``
* history   -> ``prefs.history_path`` lines ``timestamp\\turl``
* passwords -> ``password_manager`` encrypted vault (CSV export only)

Password values are never logged and never included in error messages.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from litebrowser.core import prefs
from litebrowser.core.log import get_logger
from litebrowser.core.profile_lock import profile_locked, profile_transaction
from litebrowser.core.storage_utils import write_text_atomic
from litebrowser.services import history_service, password_manager

_log = get_logger("browser_import")

#: Chromium timestamps are microseconds since 1601-01-01 UTC.
CHROMIUM_EPOCH_OFFSET_SECONDS = 11_644_473_600
#: Upper bound accepted as a real Unix timestamp (9999-12-31T23:59:59Z).
MAX_UNIX_SECONDS = 253_402_300_799

MAX_BOOKMARK_FILE_BYTES = 32 * 1024 * 1024
MAX_BOOKMARK_ENTRIES = 50_000
MAX_HISTORY_ROWS = 50_000
HISTORY_MAX_ENTRIES = 5_000
MAX_PASSWORD_CSV_BYTES = 32 * 1024 * 1024
MAX_PASSWORD_CSV_ROWS = 20_000
MAX_PREFERENCES_BYTES = 8 * 1024 * 1024

_PROFILE_DIR_RE = re.compile(r"^Profile (\d+)$")

_CHROMIUM_USER_DATA = (
    ("Chrome", ("Google", "Chrome", "User Data")),
    ("Edge", ("Microsoft", "Edge", "User Data")),
)

#: Files that make a Chromium profile directory worth importing.
_PROFILE_MARKERS = ("Bookmarks", "History", "Login Data")

__all__ = [
    "CHROMIUM_EPOCH_OFFSET_SECONDS",
    "MAX_BOOKMARK_ENTRIES",
    "MAX_BOOKMARK_FILE_BYTES",
    "MAX_HISTORY_ROWS",
    "HISTORY_MAX_ENTRIES",
    "MAX_PASSWORD_CSV_ROWS",
    "chromium_time_to_unix",
    "chromium_user_data_dirs",
    "list_profiles",
    "find_profile_paths",
    "default_chromium_bookmarks_path",
    "default_chromium_history_path",
    "default_chromium_login_data_path",
    "parse_chromium_bookmarks",
    "parse_chromium_history",
    "parse_password_csv_text",
    "parse_password_csv",
    "import_bookmarks",
    "import_history",
    "import_passwords",
    "import_from_chromium_profile",
]


# ---------------------------------------------------------------------------
# Small validation helpers
# ---------------------------------------------------------------------------

def _valid_http_url(value) -> str:
    """Return the stripped URL when it is an http(s) URL with a real host."""
    if not isinstance(value, str):
        return ""
    url = value.strip()
    if not url or "\x00" in url:
        return ""
    try:
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        host = parts.hostname
    except ValueError:
        return ""
    if scheme not in ("http", "https") or not host:
        return ""
    # Placeholder hosts such as "https://..." carry no real host name.
    if not host.strip("."):
        return ""
    return url


def _title_or_url(title, url: str) -> str:
    if isinstance(title, str):
        cleaned = title.strip()
        if cleaned:
            return cleaned
    return url


def _path_str(path) -> str:
    try:
        return os.fspath(path)
    except TypeError as exc:
        raise ValueError("A filesystem path is required") from exc


def chromium_time_to_unix(value) -> int:
    """Convert a Chromium timestamp (microseconds since 1601) to Unix seconds.

    Negative, non-numeric and absurd values (outside years 1970..9999) become 0
    so one damaged row cannot produce a wild timestamp in Mei's history.
    """
    if isinstance(value, bool):
        return 0
    try:
        micros = int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    if micros <= 0:
        return 0
    seconds = micros // 1_000_000 - CHROMIUM_EPOCH_OFFSET_SECONDS
    if seconds < 0 or seconds > MAX_UNIX_SECONDS:
        return 0
    return seconds


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

def chromium_user_data_dirs(local_appdata=None) -> list[tuple[str, str]]:
    """Return existing Chromium user-data dirs as ``(browser_name, path)``."""
    if local_appdata is None:
        base = os.environ.get("LOCALAPPDATA", "")
    else:
        base = _path_str(local_appdata)
    if not base:
        return []
    found: list[tuple[str, str]] = []
    for browser_name, parts in _CHROMIUM_USER_DATA:
        path = os.path.join(base, *parts)
        if os.path.isdir(path):
            found.append((browser_name, path))
    return found


def _profile_display_name(profile_dir: str, folder_name: str) -> str:
    prefs_path = os.path.join(profile_dir, "Preferences")
    try:
        if not os.path.isfile(prefs_path):
            return folder_name
        if os.path.getsize(prefs_path) > MAX_PREFERENCES_BYTES:
            return folder_name
        with open(prefs_path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
        profile = data.get("profile") if isinstance(data, dict) else None
        name = profile.get("name") if isinstance(profile, dict) else None
        if isinstance(name, str) and name.strip():
            return name.strip()
    except (OSError, ValueError, UnicodeError):
        pass
    return folder_name


def list_profiles(user_data_dir, browser_name: str = "") -> list[dict]:
    """Enumerate Chromium profiles under one user-data directory.

    Returns ``[{"browser", "name", "path"}]`` ordered Default first, then
    ``Profile N`` in numeric order.  Only folders that actually hold
    Bookmarks/History/Login Data are listed.
    """
    root = _path_str(user_data_dir)
    if not root or not os.path.isdir(root):
        return []
    try:
        entries = list(os.scandir(root))
    except OSError:
        return []
    found: list[tuple[tuple[int, int, str], dict]] = []
    for entry in entries:
        try:
            if not entry.is_dir():
                continue
        except OSError:
            continue
        name = entry.name
        if name == "Default":
            sort_key = (0, 0, name)
        else:
            match = _PROFILE_DIR_RE.match(name)
            if not match:
                continue
            sort_key = (1, int(match.group(1)), name)
        profile_dir = os.path.join(root, name)
        if not any(os.path.isfile(os.path.join(profile_dir, marker)) for marker in _PROFILE_MARKERS):
            continue
        found.append(
            (
                sort_key,
                {
                    "browser": browser_name,
                    "name": _profile_display_name(profile_dir, name),
                    "path": profile_dir,
                },
            )
        )
    found.sort(key=lambda item: item[0])
    return [item[1] for item in found]


def find_profile_paths(local_appdata=None) -> list[dict]:
    """Discover every Chrome/Edge profile on this machine."""
    profiles: list[dict] = []
    for browser_name, user_data_dir in chromium_user_data_dirs(local_appdata):
        profiles.extend(list_profiles(user_data_dir, browser_name))
    return profiles


def default_chromium_bookmarks_path(profile_path) -> str:
    return os.path.join(_path_str(profile_path), "Bookmarks")


def default_chromium_history_path(profile_path) -> str:
    return os.path.join(_path_str(profile_path), "History")


def default_chromium_login_data_path(profile_path) -> str:
    return os.path.join(_path_str(profile_path), "Login Data")


# ---------------------------------------------------------------------------
# Chromium Bookmarks
# ---------------------------------------------------------------------------

def parse_chromium_bookmarks(path) -> list[dict]:
    """Parse a Chromium ``Bookmarks`` JSON file into ``{title, url}`` rows.

    Walks ``roots.bookmark_bar``, ``roots.other`` and ``roots.synced``.  Only
    http(s) URL nodes are returned; titles fall back to the URL.
    """
    file_path = _path_str(path)
    if not os.path.isfile(file_path):
        raise ValueError(f"Bookmarks file not found: {file_path}")
    try:
        if os.path.getsize(file_path) > MAX_BOOKMARK_FILE_BYTES:
            raise ValueError("Bookmarks file is too large to import")
    except OSError as exc:
        raise ValueError(f"Bookmarks file could not be read: {file_path}") from exc
    try:
        with open(file_path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except (OSError, ValueError, UnicodeError) as exc:
        raise ValueError(f"Bookmarks file is not valid JSON: {file_path}") from exc
    if not isinstance(data, dict):
        return []
    roots = data.get("roots")
    if not isinstance(roots, dict):
        return []

    out: list[dict] = []
    for root_name in ("bookmark_bar", "other", "synced"):
        root = roots.get(root_name)
        if not isinstance(root, dict) or len(out) >= MAX_BOOKMARK_ENTRIES:
            continue
        children = root.get("children")
        if not isinstance(children, list):
            continue
        stack = list(reversed(children))
        while stack and len(out) < MAX_BOOKMARK_ENTRIES:
            node = stack.pop()
            if not isinstance(node, dict):
                continue
            if node.get("type") == "url":
                url = _valid_http_url(node.get("url"))
                if url:
                    out.append({"title": _title_or_url(node.get("title"), url), "url": url})
            kids = node.get("children")
            if isinstance(kids, list):
                stack.extend(reversed(kids))
    return out


@profile_transaction
def import_bookmarks(base_dir, entries) -> int:
    """Merge parsed bookmarks into Mei's bookmarks store; return count added."""
    existing = prefs.load_bookmarks(base_dir)
    seen: set[str] = set()
    for item in existing:
        if isinstance(item, dict):
            url = item.get("url")
            if isinstance(url, str):
                seen.add(url)
    merged = list(existing)
    added = 0
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        url = _valid_http_url(entry.get("url"))
        if not url or url in seen:
            continue
        seen.add(url)
        merged.append({"title": _title_or_url(entry.get("title"), url), "url": url})
        added += 1
    if added:
        prefs.save_bookmarks(base_dir, merged)
    return added


# ---------------------------------------------------------------------------
# Chromium History (SQLite)
# ---------------------------------------------------------------------------

_HISTORY_QUERY = (
    "SELECT url, title, last_visit_time FROM urls "
    "WHERE (lower(url) LIKE 'http://%' OR lower(url) LIKE 'https://%') "
    "AND last_visit_time IS NOT NULL "
    "ORDER BY last_visit_time DESC LIMIT ?"
)


def _connect_readonly(db_path: str) -> sqlite3.Connection:
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    try:
        return sqlite3.connect(uri, uri=True)
    except sqlite3.Error:
        # A temp copy is ours alone; plain open still cannot touch the source.
        return sqlite3.connect(db_path)


def parse_chromium_history(path, limit: int = MAX_HISTORY_ROWS) -> list[dict]:
    """Read a Chromium ``History`` SQLite DB, newest first.

    The DB and its ``-wal``/``-shm`` sidecars are copied to a private temp dir
    first, so locks held by a running Chrome/Edge process never break the read.
    Returns ``[{"url", "title", "visited_at"}]`` with Unix-second timestamps.
    Missing path raises ``ValueError``; unreadable/corrupt DBs return ``[]``.
    """
    file_path = _path_str(path)
    if not os.path.isfile(file_path):
        raise ValueError(f"History file not found: {file_path}")
    try:
        row_limit = int(limit)
    except (TypeError, ValueError):
        return []
    if row_limit <= 0:
        return []
    row_limit = min(row_limit, MAX_HISTORY_ROWS)

    temp_dir = tempfile.mkdtemp(prefix="mei-chromium-history-")
    connection: sqlite3.Connection | None = None
    try:
        db_copy = os.path.join(temp_dir, "History")
        try:
            shutil.copyfile(file_path, db_copy)
            for suffix in ("-wal", "-shm"):
                sidecar = file_path + suffix
                if os.path.isfile(sidecar):
                    shutil.copyfile(sidecar, db_copy + suffix)
        except OSError as exc:
            _log.debug("could not copy Chromium history for import: %s", exc)
            return []
        try:
            connection = _connect_readonly(db_copy)
            rows = connection.execute(_HISTORY_QUERY, (row_limit,)).fetchall()
        except (sqlite3.Error, OSError, ValueError) as exc:
            _log.debug("could not read Chromium history copy: %s", exc)
            return []
        out: list[dict] = []
        for raw_url, raw_title, last_visit_time in rows:
            url = _valid_http_url(raw_url)
            if not url:
                continue
            out.append(
                {
                    "url": url,
                    "title": _title_or_url(raw_title, url),
                    "visited_at": chromium_time_to_unix(last_visit_time),
                }
            )
        return out
    finally:
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error:
                pass
        shutil.rmtree(temp_dir, ignore_errors=True)


@profile_transaction
def import_history(base_dir, entries) -> int:
    """Merge parsed history into Mei's history file; return count added.

    Existing entries are kept.  Incoming entries are restricted to http(s),
    deduplicated by URL (newest timestamp wins), capped to the newest
    ``HISTORY_MAX_ENTRIES`` rows and written ascending by timestamp.
    """
    existing = prefs.load_history_entries(base_dir)
    existing_urls: set[str] = set()
    merged: dict[str, int] = {}
    for ts, url in existing:
        if not isinstance(url, str) or not url:
            continue
        existing_urls.add(url)
        try:
            stamp = int(ts or 0)
        except (TypeError, ValueError):
            stamp = 0
        if stamp < 0:
            stamp = 0
        if url not in merged or stamp > merged[url]:
            merged[url] = stamp

    incoming_urls: set[str] = set()
    changed = False
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        url = _valid_http_url(entry.get("url"))
        if not url:
            continue
        try:
            stamp = int(entry.get("visited_at") or 0)
        except (TypeError, ValueError):
            stamp = 0
        if stamp < 0:
            stamp = 0
        incoming_urls.add(url)
        previous = merged.get(url)
        if previous is None:
            merged[url] = stamp
            changed = True
        elif stamp > previous:
            merged[url] = stamp
            changed = True

    if not changed:
        return 0

    newest = sorted(merged.items(), key=lambda item: (item[1], item[0]), reverse=True)
    kept = newest[: max(0, int(HISTORY_MAX_ENTRIES))]
    kept_urls = {url for url, _stamp in kept}
    rows = sorted(((stamp, url) for url, stamp in kept), key=lambda item: (item[0], item[1]))
    added = sum(1 for url in incoming_urls if url not in existing_urls and url in kept_urls)

    prefs.ensure_profile_layout(base_dir)
    text = "".join(f"{int(stamp)}\t{url}\n" for stamp, url in rows)
    with profile_locked(base_dir):
        write_text_atomic(prefs.history_path(base_dir), text)
    # The History page reads activity_history.json, not the legacy tab-file
    # above; mirror the newly imported visits so Chrome/Edge history is
    # actually visible there with its original timestamps.
    affected = {
        url
        for url in incoming_urls
        if url not in existing_urls and url in kept_urls
    }
    if affected:
        history_service.import_visits(
            base_dir,
            [
                entry
                for entry in (entries or [])
                if isinstance(entry, dict) and _valid_http_url(entry.get("url")) in affected
            ],
        )
    return added


# ---------------------------------------------------------------------------
# Chrome / Edge password export CSV
# ---------------------------------------------------------------------------

def parse_password_csv_text(text) -> list[dict]:
    """Parse Chromium's password export CSV text.

    Columns are matched case-insensitively (``url``, ``username``,
    ``password``; ``name``/``note`` are ignored).  Rows with an empty URL or
    password, or a non-http(s) URL, are skipped.  Bounded to
    ``MAX_PASSWORD_CSV_ROWS`` rows.
    """
    if not isinstance(text, str):
        text = str(text or "")
    text = text.lstrip("\ufeff")
    if not text.strip():
        return []
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if not reader.fieldnames:
        return []
    reader.fieldnames = [
        (name or "").strip().lstrip("\ufeff").lower() for name in reader.fieldnames
    ]
    columns = set(reader.fieldnames)
    missing = [name for name in ("url", "password") if name not in columns]
    if missing:
        raise ValueError("Password CSV is missing required column(s): " + ", ".join(missing))

    out: list[dict] = []
    for row in reader:
        if len(out) >= MAX_PASSWORD_CSV_ROWS:
            break
        if not row:
            continue
        raw_url = row.get("url")
        url = raw_url.strip() if isinstance(raw_url, str) else ""
        if not url:
            continue
        raw_password = row.get("password")
        password = raw_password if isinstance(raw_password, str) else ""
        if not password:
            continue
        if not _valid_http_url(url):
            continue
        raw_username = row.get("username")
        username = raw_username.strip() if isinstance(raw_username, str) else ""
        out.append({"url": url, "username": username, "password": password})
    return out


def parse_password_csv(path) -> list[dict]:
    """Parse a Chromium password CSV file."""
    file_path = _path_str(path)
    if not os.path.isfile(file_path):
        raise ValueError(f"Password CSV file not found: {file_path}")
    try:
        if os.path.getsize(file_path) > MAX_PASSWORD_CSV_BYTES:
            raise ValueError("Password CSV file is too large to import")
        with open(file_path, "r", encoding="utf-8-sig", errors="replace", newline="") as handle:
            text = handle.read()
    except OSError as exc:
        raise ValueError(f"Password CSV file could not be read: {file_path}") from exc
    return parse_password_csv_text(text)


def _password_dedupe_key(url, username) -> tuple[str, str]:
    """Normalized (origin, username) key used to avoid duplicate credentials."""
    url_text = url.strip() if isinstance(url, str) else ""
    normalized = ""
    try:
        normalized = password_manager._normalize_origin(url_text) or ""
    except Exception:  # noqa: BLE001 - never let normalization break an import
        normalized = ""
    if not normalized:
        normalized = url_text.lower()
    user_text = username if isinstance(username, str) else ""
    return normalized, user_text


@profile_transaction
def import_passwords(base_dir, entries, master_password) -> int:
    """Encrypt parsed password entries into Mei's vault; return count added.

    Raises ``ValueError`` when no master password (or no crypto backend) is
    available, ``VaultUnlockError`` when a vault exists that this master
    password cannot unlock (the vault bytes are left untouched), and
    ``RuntimeError`` when the merged vault cannot be saved.
    """
    if not master_password or not password_manager.HAS_CRYPTO:
        raise ValueError("A master password is required to encrypt imported passwords")

    status, existing = password_manager.load_passwords_status(base_dir, master_password)
    if status == "locked":
        raise password_manager.VaultUnlockError(
            "The saved password vault could not be unlocked with this master password. "
            "Nothing was changed. Check the password and try again."
        )
    if status not in ("missing", "ok"):
        raise password_manager.VaultUnlockError(
            "The saved password vault could not be opened. Nothing was changed."
        )

    merged = [dict(item) for item in (existing or []) if isinstance(item, dict)]
    seen: set[tuple[str, str]] = set()
    for item in merged:
        seen.add(_password_dedupe_key(item.get("url", ""), item.get("username", "")))

    added = 0
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        url = _valid_http_url(entry.get("url"))
        password = entry.get("password")
        if not url or not isinstance(password, str) or not password:
            continue
        raw_username = entry.get("username")
        username = raw_username if isinstance(raw_username, str) else ""
        key = _password_dedupe_key(url, username)
        if key in seen:
            continue
        seen.add(key)
        merged.append({"url": url, "username": username, "password": password})
        added += 1

    if not added:
        return 0
    if not password_manager.save_passwords(base_dir, merged, master_password):
        raise RuntimeError("Could not save the password vault")
    return added


# ---------------------------------------------------------------------------
# One-call profile import
# ---------------------------------------------------------------------------

def _section_error(section: str, exc: Exception) -> str:
    # Never echo arbitrary exception text from the password section: a CSV or
    # vault error could otherwise carry user data.  Our own ValueError and
    # VaultUnlockError messages are fixed strings that contain no secrets.
    if isinstance(exc, (ValueError, password_manager.VaultUnlockError)):
        detail = str(exc)
    else:
        detail = type(exc).__name__
    return f"{section}: {detail}"


def import_from_chromium_profile(
    base_dir,
    profile_path,
    *,
    include_bookmarks: bool = True,
    include_history: bool = True,
    include_passwords: bool = False,
    master_password: str = "",
    password_csv_path: str = "",
) -> dict:
    """Import the selected data from one Chromium profile folder.

    Each section is isolated: failures are collected in ``errors`` while the
    other sections still import.  Returns
    ``{"bookmarks": int, "history": int, "passwords": int, "errors": [str]}``.
    """
    summary = {"bookmarks": 0, "history": 0, "passwords": 0, "errors": []}
    try:
        profile_dir = _path_str(profile_path)
    except ValueError as exc:
        summary["errors"].append(_section_error("Profile", exc))
        return summary
    if not profile_dir or not os.path.isdir(profile_dir):
        summary["errors"].append(f"Profile folder not found: {profile_dir}")
        return summary

    if include_bookmarks:
        try:
            entries = parse_chromium_bookmarks(default_chromium_bookmarks_path(profile_dir))
            summary["bookmarks"] = import_bookmarks(base_dir, entries)
        except Exception as exc:  # noqa: BLE001 - reported per section
            summary["errors"].append(_section_error("Bookmarks", exc))

    if include_history:
        try:
            entries = parse_chromium_history(default_chromium_history_path(profile_dir))
            summary["history"] = import_history(base_dir, entries)
        except Exception as exc:  # noqa: BLE001 - reported per section
            summary["errors"].append(_section_error("History", exc))

    if include_passwords:
        if not password_csv_path:
            summary["errors"].append("Passwords: no password CSV file was provided")
        elif not master_password:
            summary["errors"].append(
                "Passwords: A master password is required to encrypt imported passwords"
            )
        else:
            try:
                entries = parse_password_csv(password_csv_path)
                summary["passwords"] = import_passwords(base_dir, entries, master_password)
            except Exception as exc:  # noqa: BLE001 - reported per section
                summary["errors"].append(_section_error("Passwords", exc))

    return summary
