"""Selective Study Pack (``.meipack``) export and import.

A study pack is a self-describing ZIP archive (or, when a password is
supplied, an authenticated AES-256-GCM container wrapping that ZIP) holding
only the study/personal categories the user selected:

``notes``, ``tasks``, ``flashcards``, ``events``, ``saved_pages``,
``tab_sets``, ``boards``, ``planner``, ``highlights`` and ``entity_links``.

The archive carries a versioned ``manifest.json`` with item counts and the
SHA-256 digest of every category payload.  Nothing outside those categories is
ever collected (prefs, passwords, API keys and credentials never enter a
pack), and importing never extracts archive members to disk, never deletes
existing records and defaults to skipping duplicate IDs.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import struct
import time
import uuid
import zipfile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from litebrowser.core.product import APP_VERSION
from litebrowser.core.storage_utils import (
    _atomic_replace,
    tempfile_mkstemp_same_dir,
    write_json,
)
from litebrowser.services import (
    flashcard_service,
    life_service,
    link_service,
    personal_plan,
    personal_service,
    tab_sets,
)

FORMAT_NAME = "mei-study-pack"
FORMAT_VERSION = 1
EXTENSION = ".meipack"
ENCRYPTED_MAGIC = b"MEIPACK1"
CIPHER = "AES-256-GCM"
KDF = "scrypt"

# Category keys are the only data a pack may carry.  Keep this closed: an
# unknown manifest category is rejected rather than guessed at.
CATEGORIES = (
    "notes",
    "tasks",
    "flashcards",
    "events",
    "saved_pages",
    "tab_sets",
    "boards",
    "planner",
    "highlights",
    "entity_links",
)
CATEGORY_LABELS = {
    "notes": "Notes",
    "tasks": "Tasks",
    "flashcards": "Flashcards",
    "events": "Calendar events",
    "saved_pages": "Saved pages",
    "tab_sets": "Tab sets & research workspaces",
    "boards": "Boards",
    "planner": "Weekly planner",
    "highlights": "Highlights",
    "entity_links": "Entity links",
}

MAX_PACK_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_MANIFEST_BYTES = 1024 * 1024
MAX_ENTRIES = 64
MAX_PASSWORD_BYTES = 1024
SALT_BYTES = 16
NONCE_BYTES = 12
KEY_BYTES = 32
TAG_BYTES = 16
HEADER_MAX_BYTES = 64 * 1024
SCRYPT_N = 2**15
SCRYPT_R = 8
SCRYPT_P = 1

STORE_FILES = {
    "tasks": "tasks.json",
    "events": "calendar.json",
    "saved_pages": "saved_pages.json",
    "boards": "boards.json",
    "flashcards": "flashcards.json",
    "tab_sets": "tab_sets.json",
    "planner": "personal_plan.json",
    "highlights": "highlights.json",
    "entity_links": "entity_links.json",
}

LIST_CATEGORIES = ("notes", "tasks", "flashcards", "events", "saved_pages", "tab_sets", "boards", "entity_links")


class StudyPackError(ValueError):
    """A study pack cannot be exported, inspected or imported safely."""


class StudyPackPasswordError(StudyPackError):
    """A study pack is encrypted and the password is missing or wrong."""


# ---------------------------------------------------------------------------
# Small validation helpers
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _coerce_path(value, label: str) -> str:
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    if not isinstance(value, str) or not value.strip():
        raise StudyPackError(f"Choose a valid {label} path.")
    return value.strip()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _normalize_categories(include) -> list[str]:
    if include is None:
        return list(CATEGORIES)
    if isinstance(include, str):
        include = [include]
    try:
        values = list(include)
    except TypeError as exc:
        raise StudyPackError("The category selection must be a list of category names.") from exc
    result: list[str] = []
    for raw in values:
        key = str(raw or "").strip().lower()
        if key not in CATEGORIES:
            raise StudyPackError(f"Unknown study pack category: {raw!r}")
        if key not in result:
            result.append(key)
    return result


def _normalize_item_ids(item_ids) -> dict[str, set[str]]:
    if item_ids is None:
        return {}
    if not isinstance(item_ids, dict):
        raise StudyPackError("item_ids must map category names to lists of item IDs.")
    result: dict[str, set[str]] = {}
    for raw_category, ids in item_ids.items():
        category = str(raw_category or "").strip().lower()
        if category not in CATEGORIES:
            raise StudyPackError(f"Unknown study pack category in item_ids: {raw_category!r}")
        if ids is None:
            continue
        if isinstance(ids, str):
            ids = [ids]
        try:
            values = {str(value) for value in ids if value is not None and str(value) != ""}
        except TypeError as exc:
            raise StudyPackError(f"item_ids[{category!r}] must be a list of IDs.") from exc
        result[category] = values
    return result


def _validate_password(password) -> str:
    if password is None:
        return ""
    if not isinstance(password, str):
        raise StudyPackError("The study pack password must be text.")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise StudyPackError("The study pack password is too long.")
    return password


def _strict_int(value, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise StudyPackError(f"Study pack header field {label} is invalid.")
    return value


def _strict_hex(value, length: int, label: str) -> bytes:
    if not isinstance(value, str) or len(value) != length * 2:
        raise StudyPackError(f"Study pack header field {label} is invalid.")
    try:
        decoded = bytes.fromhex(value)
    except ValueError as exc:
        raise StudyPackError(f"Study pack header field {label} is invalid.") from exc
    if len(decoded) != length:
        raise StudyPackError(f"Study pack header field {label} is invalid.")
    return decoded


def _derive_key(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    if (n, r, p) != (SCRYPT_N, SCRYPT_R, SCRYPT_P):
        raise StudyPackError("The study pack requests an unsupported key-derivation configuration.")
    try:
        return Scrypt(salt=salt, length=KEY_BYTES, n=n, r=r, p=p).derive(password.encode("utf-8"))
    except (TypeError, ValueError, MemoryError) as exc:
        raise StudyPackError("The study pack encryption key could not be derived.") from exc


def _safe_arcname(name: str) -> bool:
    normalized = str(name or "")
    if not normalized or "\\" in normalized or normalized.startswith("/") or ":" in normalized:
        return False
    parts = normalized.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def _zip_member_is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0o170000
    return mode == 0o120000


# ---------------------------------------------------------------------------
# Payload shape helpers
# ---------------------------------------------------------------------------


def _highlight_container(data) -> tuple[dict | list, str | None, list]:
    """Return (container copy, list key for dict shapes, highlight rows)."""
    if isinstance(data, list):
        return list(data), None, list(data)
    if isinstance(data, dict):
        for key in ("highlights", "items"):
            rows = data.get(key)
            if isinstance(rows, list):
                copied = dict(data)
                return copied, key, list(rows)
        return dict(data), "highlights", []
    return [], None, []


def _payload_rows(category: str, payload):
    """Return the selectable rows of a category payload (``None`` for planner)."""
    if category == "planner":
        return None
    if category == "highlights":
        _container, _key, rows = _highlight_container(payload)
        return rows
    if isinstance(payload, list):
        return payload
    return []


def _payload_count(category: str, payload) -> int:
    if category == "planner":
        if not isinstance(payload, dict):
            return 0
        return sum(
            len(payload.get(key) or [])
            for key in ("items", "courses", "time_blocks")
            if isinstance(payload.get(key) or [], list)
        )
    rows = _payload_rows(category, payload)
    return len(rows) if isinstance(rows, list) else 0


def _validate_payload(category: str, payload) -> None:
    if category == "planner":
        if not isinstance(payload, dict):
            raise StudyPackError("The planner payload is not valid.")
        for key in ("items", "courses", "time_blocks"):
            rows = payload.get(key, [])
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                raise StudyPackError(f"The planner {key} payload is not valid.")
        return
    if category == "highlights":
        if isinstance(payload, list):
            rows = payload
        elif isinstance(payload, dict):
            rows = None
            for key in ("highlights", "items"):
                if isinstance(payload.get(key), list):
                    rows = payload[key]
                    break
            if rows is None:
                raise StudyPackError("The highlights payload is not valid.")
        else:
            raise StudyPackError("The highlights payload is not valid.")
        if any(not isinstance(row, dict) for row in rows):
            raise StudyPackError("The highlights payload is not valid.")
        return
    if not isinstance(payload, list):
        raise StudyPackError(f"The {category} payload is not a list.")
    for row in payload:
        if not isinstance(row, dict):
            raise StudyPackError(f"The {category} payload contains an invalid item.")
        if category in LIST_CATEGORIES and not str(row.get("id") or ""):
            raise StudyPackError(f"The {category} payload contains an item without an ID.")


def _preview_row(category: str, row: dict) -> dict:
    item_id = str(row.get("id") or "")
    if category == "flashcards":
        title = str(row.get("front") or "")
    elif category == "saved_pages":
        title = str(row.get("title") or row.get("url") or "")
    elif category == "entity_links":
        title = str(row.get("label") or f"{row.get('from_type', '')}:{row.get('from_id', '')} → {row.get('to_type', '')}:{row.get('to_id', '')}")
    elif category == "notes":
        title = str(row.get("title") or item_id)
    else:
        title = str(row.get("title") or row.get("name") or row.get("text") or row.get("quote") or item_id)
    preview = {"id": item_id, "title": title[:240]}
    if category == "notes":
        preview["category"] = str(row.get("category") or "General")
    if category == "saved_pages":
        preview["url"] = str(row.get("url") or "")[:500]
    if category == "flashcards":
        preview["back"] = str(row.get("back") or "")[:240]
    return preview


def _preview_items(category: str, payload) -> list[dict]:
    if category == "planner":
        rows = []
        for collection in ("items", "courses", "time_blocks"):
            for row in payload.get(collection, []):
                entry = _preview_row(category, row)
                entry["collection"] = collection
                rows.append(entry)
        return rows
    rows = _payload_rows(category, payload) or []
    return [_preview_row(category, row) for row in rows if isinstance(row, dict)]


def _payload_ids(category: str, payload) -> list[str]:
    if category == "planner":
        ids = []
        for collection in ("items", "courses", "time_blocks"):
            ids.extend(str(row.get("id")) for row in payload.get(collection, []) if row.get("id"))
        return ids
    return [str(row.get("id")) for row in (_payload_rows(category, payload) or []) if isinstance(row, dict) and row.get("id")]


def _filter_payload(category: str, payload, selected: set[str]):
    if category == "planner":
        filtered = dict(payload)
        for collection in ("items", "courses", "time_blocks"):
            filtered[collection] = [
                row
                for row in payload.get(collection, [])
                if isinstance(row, dict) and str(row.get("id") or "") in selected
            ]
        return filtered
    if category == "highlights":
        container, key, rows = _highlight_container(payload)
        kept = [row for row in rows if isinstance(row, dict) and str(row.get("id") or "") in selected]
        if isinstance(container, dict):
            container[key or "highlights"] = kept
            return container
        return kept
    if category == "notes":
        selected_keys = {_note_key(value) for value in selected}
        return [
            row
            for row in payload
            if isinstance(row, dict) and _note_key(str(row.get("id") or "")) in selected_keys
        ]
    return [
        row
        for row in payload
        if isinstance(row, dict) and str(row.get("id") or "") in selected
    ]


# ---------------------------------------------------------------------------
# Existing-store safety checks
# ---------------------------------------------------------------------------


def _load_existing_json(path: str, default, expected_type, label: str):
    if not os.path.exists(path):
        return default
    if not os.path.isfile(path):
        raise StudyPackError(f"The existing {label} store is not a file: {path}")
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except (OSError, ValueError, UnicodeError) as exc:
        raise StudyPackError(
            f"The existing {label} store is corrupt and cannot be merged safely ({path}): {exc}. "
            "Restore or repair it first; nothing was changed."
        ) from exc
    if not isinstance(data, expected_type):
        raise StudyPackError(
            f"The existing {label} store has an unexpected shape ({path}); nothing was changed."
        )
    return data


def _existing_ids(base_dir: str, category: str) -> set[str]:
    if category == "notes":
        notes_root = os.path.join(base_dir, "SafeVault", "notes")
        if not os.path.isdir(notes_root):
            return set()
        return {str(note.get("id") or "") for note in personal_service.list_notes(base_dir) if note.get("id")}
    if category == "highlights":
        data = _load_existing_json(
            os.path.join(base_dir, STORE_FILES["highlights"]), [], (list, dict), "highlights"
        )
        _container, _key, rows = _highlight_container(data)
        return {str(row.get("id")) for row in rows if isinstance(row, dict) and row.get("id")}
    if category == "entity_links":
        data = _load_existing_json(
            os.path.join(base_dir, STORE_FILES["entity_links"]), {"links": []}, dict, "entity links"
        )
        rows = data.get("links") if isinstance(data.get("links"), list) else []
        return {str(row.get("id")) for row in rows if isinstance(row, dict) and row.get("id")}
    path = os.path.join(base_dir, STORE_FILES[category])
    if category == "flashcards":
        data = _load_existing_json(path, {"cards": []}, dict, "flashcards")
        rows = data.get("cards") if isinstance(data.get("cards"), list) else []
        return {str(row.get("id")) for row in rows if isinstance(row, dict) and row.get("id")}
    if category == "tab_sets":
        data = _load_existing_json(path, {"sets": []}, dict, "tab sets")
        rows = data.get("sets") if isinstance(data.get("sets"), list) else []
        return {str(row.get("id")) for row in rows if isinstance(row, dict) and row.get("id")}
    if category == "planner":
        data = _load_existing_json(path, {}, dict, "planner")
        ids = set()
        for collection in ("items", "courses", "time_blocks"):
            rows = data.get(collection)
            if isinstance(rows, list):
                ids.update(str(row.get("id")) for row in rows if isinstance(row, dict) and row.get("id"))
        return ids
    data = _load_existing_json(path, [], list, category.replace("_", " "))
    return {str(row.get("id")) for row in data if isinstance(row, dict) and row.get("id")}


def _check_existing_stores(base_dir: str, categories: list[str]) -> None:
    """Validate all touched stores before the first write so failure changes nothing."""
    for category in categories:
        if category == "notes":
            notes_root = os.path.join(base_dir, "SafeVault", "notes")
            if os.path.exists(notes_root) and not os.path.isdir(notes_root):
                raise StudyPackError(f"The notes folder is not a directory: {notes_root}")
            continue
        path = os.path.join(base_dir, STORE_FILES[category])
        if category == "flashcards":
            data = _load_existing_json(path, {"cards": []}, dict, "flashcards")
            if "cards" in data and not isinstance(data.get("cards"), list):
                raise StudyPackError(f"The existing flashcards store has an unexpected shape ({path}); nothing was changed.")
        elif category == "tab_sets":
            data = _load_existing_json(path, {"sets": []}, dict, "tab sets")
            if "sets" in data and not isinstance(data.get("sets"), list):
                raise StudyPackError(f"The existing tab sets store has an unexpected shape ({path}); nothing was changed.")
        elif category == "planner":
            data = _load_existing_json(path, {}, dict, "planner")
            for key in ("items", "courses", "time_blocks"):
                if key in data and not isinstance(data.get(key), list):
                    raise StudyPackError(f"The existing planner store has an unexpected shape ({path}); nothing was changed.")
        elif category == "highlights":
            data = _load_existing_json(path, [], (list, dict), "highlights")
            if (
                isinstance(data, dict)
                and data
                and not any(isinstance(data.get(key), list) for key in ("highlights", "items"))
            ):
                raise StudyPackError(f"The existing highlights store has an unexpected shape ({path}); nothing was changed.")
        elif category == "entity_links":
            data = _load_existing_json(path, {"links": []}, dict, "entity links")
            if "links" in data and not isinstance(data.get("links"), list):
                raise StudyPackError(f"The existing entity links store has an unexpected shape ({path}); nothing was changed.")
        else:
            _load_existing_json(path, [], list, category.replace("_", " "))


# ---------------------------------------------------------------------------
# Export collection
# ---------------------------------------------------------------------------


def _collect_category(base_dir: str, category: str, selected_ids: set[str] | None):
    if category == "notes":
        notes_root = os.path.join(base_dir, "SafeVault", "notes")
        if not os.path.isdir(notes_root):
            return []
        notes = []
        for note in personal_service.list_notes(base_dir):
            notes.append(
                {
                    "id": str(note.get("id") or ""),
                    "title": str(note.get("title") or ""),
                    "category": str(note.get("category") or "General"),
                    "content": str(note.get("content") or ""),
                    "updated_at": str(note.get("updated_at") or ""),
                }
            )
        return notes
    if category == "tasks":
        return life_service.load_tasks(base_dir)
    if category == "events":
        return life_service.load_events(base_dir)
    if category == "saved_pages":
        return life_service.load_saved_pages(base_dir)
    if category == "boards":
        return life_service.load_boards(base_dir)
    if category == "flashcards":
        return flashcard_service.load_cards(base_dir)
    if category == "tab_sets":
        return tab_sets.load_tab_sets(base_dir).get("sets", [])
    if category == "planner":
        return personal_plan.load_plan(base_dir)
    if category == "highlights":
        path = os.path.join(base_dir, STORE_FILES["highlights"])
        if not os.path.isfile(path):
            return []
        data = _load_existing_json(path, [], (list, dict), "highlights")
        return data
    if category == "entity_links":
        return link_service.load_links(base_dir)
    raise StudyPackError(f"Unknown study pack category: {category}")


def _atomic_write_bytes(path: str, data: bytes) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    base_name = os.path.basename(path) or "study-pack"
    fd, temporary = tempfile_mkstemp_same_dir(parent, base_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _atomic_replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _build_inner_zip(manifest: dict, payload_bytes: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
        )
        for category in manifest["categories"]:
            info = zipfile.ZipInfo(f"payload/{category}.json", date_time=time.gmtime()[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            archive.writestr(info, payload_bytes[category])
    return buffer.getvalue()


def _encrypt_inner(inner: bytes, manifest: dict, password: str) -> bytes:
    salt = os.urandom(SALT_BYTES)
    nonce = os.urandom(NONCE_BYTES)
    key = _derive_key(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    header = {
        "kind": "mei.study_pack",
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "app_version": manifest["app_version"],
        "exported_at": manifest["exported_at"],
        "encrypted": True,
        "categories": manifest["categories"],
        "selection": manifest["selection"],
        "cipher": CIPHER,
        "kdf": KDF,
        "n": SCRYPT_N,
        "r": SCRYPT_R,
        "p": SCRYPT_P,
        "salt": salt.hex(),
        "nonce": nonce.hex(),
        "inner_size": len(inner),
        "inner_sha256": _sha256(inner),
    }
    raw_header = json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")
    length_prefix = struct.pack(">I", len(raw_header))
    aad = ENCRYPTED_MAGIC + length_prefix + raw_header
    encryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    encryptor.authenticate_additional_data(aad)
    ciphertext = encryptor.update(inner) + encryptor.finalize()
    return ENCRYPTED_MAGIC + length_prefix + raw_header + ciphertext + encryptor.tag


def export_study_pack(
    base_dir: str,
    target_path: str,
    include=None,
    password: str = "",
    item_ids: dict | None = None,
) -> dict:
    """Write a selective ``.meipack`` study pack and return its summary.

    ``include`` chooses categories (all by default).  ``item_ids`` optionally
    maps a category to the item IDs to include, making the export selective at
    item granularity.  A non-empty ``password`` encrypts the whole pack with
    AES-256-GCM using a scrypt-derived key.  The target file is written
    atomically and always gets the ``.meipack`` extension.
    """
    if not isinstance(base_dir, os.PathLike):
        base_dir = _coerce_path(base_dir, "profile folder")
    base_dir = os.fspath(base_dir)
    if not os.path.isdir(base_dir):
        raise StudyPackError(f"Profile folder not found: {base_dir!r}")
    target_path = _coerce_path(target_path, "study pack target")
    password = _validate_password(password)
    selected_categories = _normalize_categories(include)
    selected_ids = _normalize_item_ids(item_ids)

    target = target_path
    if not target.lower().endswith(EXTENSION):
        target = target + EXTENSION
    target = os.path.abspath(target)
    if os.path.isdir(target):
        raise StudyPackError("The study pack target path is a folder, not a file.")

    _check_existing_stores(base_dir, selected_categories)

    payloads: dict = {}
    payload_bytes: dict[str, bytes] = {}
    categories_meta: dict[str, dict] = {}
    counts: dict[str, int] = {}
    filtered_selection: dict[str, list[str]] = {}
    for category in selected_categories:
        payload = _collect_category(base_dir, category, selected_ids.get(category))
        if category in selected_ids:
            payload = _filter_payload(category, payload, selected_ids[category])
            filtered_selection[category] = sorted(selected_ids[category])
        _validate_payload(category, payload)
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        if len(data) > MAX_FILE_BYTES:
            raise StudyPackError(f"The {category} data is too large for a study pack.")
        count = _payload_count(category, payload)
        payloads[category] = payload
        payload_bytes[category] = data
        counts[category] = count
        categories_meta[category] = {
            "file": f"payload/{category}.json",
            "count": count,
            "size": len(data),
            "sha256": _sha256(data),
        }

    exported_at = _now_iso()
    encrypted = bool(password)
    manifest = {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "app_version": APP_VERSION,
        "exported_at": exported_at,
        "encrypted": encrypted,
        "categories": categories_meta,
        "selection": {
            "include": selected_categories,
            "item_ids": filtered_selection,
            "selective": bool(filtered_selection),
        },
    }
    inner = _build_inner_zip(manifest, payload_bytes)
    if encrypted:
        packed = _encrypt_inner(inner, manifest, password)
    else:
        packed = inner
    if len(packed) > MAX_PACK_BYTES:
        raise StudyPackError("The study pack is too large to write.")
    try:
        _atomic_write_bytes(target, packed)
    except OSError as exc:
        raise StudyPackError(f"Could not write the study pack: {exc}") from exc
    return {
        "path": target,
        "categories": list(selected_categories),
        "counts": counts,
        "sha256": _sha256(packed),
        "size": len(packed),
        "encrypted": encrypted,
        "exported_at": exported_at,
    }


# ---------------------------------------------------------------------------
# Reading and verifying a pack
# ---------------------------------------------------------------------------


def _read_bounded(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int, label: str) -> bytes:
    if info.file_size > limit:
        raise StudyPackError(f"The study pack entry {label!r} is too large.")
    digest = hashlib.sha256()
    chunks = []
    total = 0
    try:
        with archive.open(info, "r") as handle:
            while True:
                block = handle.read(256 * 1024)
                if not block:
                    break
                total += len(block)
                if total > limit:
                    raise StudyPackError(f"The study pack entry {label!r} expands beyond the size limit.")
                digest.update(block)
                chunks.append(block)
    except StudyPackError:
        raise
    except (OSError, zipfile.BadZipFile, RuntimeError, ValueError) as exc:
        raise StudyPackError(f"The study pack entry {label!r} could not be read: {exc}") from exc
    if total != info.file_size:
        raise StudyPackError(f"The study pack entry {label!r} has an inconsistent size.")
    return b"".join(chunks)


def _parse_and_verify_zip(inner: bytes, *, must_be_encrypted: bool) -> tuple[dict, dict]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(inner), "r")
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise StudyPackError(f"Not a valid Mei study pack archive: {exc}") from exc
    with archive:
        infos = archive.infolist()
        if not infos:
            raise StudyPackError("The study pack archive is empty.")
        if len(infos) > MAX_ENTRIES:
            raise StudyPackError("The study pack archive has too many entries.")
        names: list[str] = []
        by_name: dict[str, zipfile.ZipInfo] = {}
        total_declared = 0
        for info in infos:
            name = info.filename
            if not _safe_arcname(name):
                raise StudyPackError(f"Unsafe archive entry path: {name!r}")
            if name in by_name:
                raise StudyPackError(f"Duplicate archive entry: {name!r}")
            if info.is_dir():
                raise StudyPackError(f"Unexpected folder entry in study pack: {name!r}")
            if _zip_member_is_symlink(info):
                raise StudyPackError(f"Symlink entries are not allowed in a study pack: {name!r}")
            if info.flag_bits & 0x1:
                raise StudyPackError("Encrypted ZIP members are not supported; use a password-protected study pack.")
            if info.file_size > MAX_FILE_BYTES or info.compress_size > MAX_PACK_BYTES:
                raise StudyPackError(f"Archive entry {name!r} is too large.")
            total_declared += info.file_size
            if total_declared > MAX_TOTAL_BYTES:
                raise StudyPackError("The study pack expands beyond the safe size limit.")
            names.append(name)
            by_name[name] = info
        if "manifest.json" not in by_name:
            raise StudyPackError("The study pack has no manifest.")
        manifest_bytes = _read_bounded(archive, by_name["manifest.json"], MAX_MANIFEST_BYTES, "manifest.json")
        try:
            manifest = json.loads(manifest_bytes.decode("utf-8"))
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise StudyPackError("The study pack manifest is not valid JSON.") from exc
        if not isinstance(manifest, dict):
            raise StudyPackError("The study pack manifest is not an object.")
        if manifest.get("format") != FORMAT_NAME:
            raise StudyPackError("This file is not a Mei study pack.")
        version = manifest.get("version")
        if isinstance(version, bool) or not isinstance(version, int):
            raise StudyPackError("The study pack manifest version is invalid.")
        if version > FORMAT_VERSION:
            raise StudyPackError("This study pack was made by a newer version of Mei and cannot be opened here.")
        if version != FORMAT_VERSION:
            raise StudyPackError(f"Unsupported study pack version: {version}")
        if not isinstance(manifest.get("app_version"), str) or not isinstance(manifest.get("exported_at"), str):
            raise StudyPackError("The study pack manifest metadata is invalid.")
        if not isinstance(manifest.get("encrypted"), bool):
            raise StudyPackError("The study pack manifest encryption flag is invalid.")
        if bool(manifest.get("encrypted")) != bool(must_be_encrypted):
            raise StudyPackError("The study pack encryption metadata does not match its container.")
        selection = manifest.get("selection")
        if not isinstance(selection, dict):
            raise StudyPackError("The study pack selection metadata is invalid.")
        categories = manifest.get("categories")
        if not isinstance(categories, dict):
            raise StudyPackError("The study pack manifest has no category list.")
        payloads: dict = {}
        listed_files = set()
        for raw_category, meta in categories.items():
            category = str(raw_category)
            if category not in CATEGORIES:
                raise StudyPackError(f"Unknown study pack category in manifest: {raw_category!r}")
            if not isinstance(meta, dict):
                raise StudyPackError(f"The manifest metadata for {category!r} is invalid.")
            expected_file = f"payload/{category}.json"
            if meta.get("file") != expected_file:
                raise StudyPackError(f"The manifest path for {category!r} is invalid.")
            if expected_file not in by_name:
                raise StudyPackError(f"The study pack is missing its {category!r} payload.")
            expected_sha = meta.get("sha256")
            if not isinstance(expected_sha, str) or len(expected_sha) != 64:
                raise StudyPackError(f"The manifest checksum for {category!r} is invalid.")
            expected_count = meta.get("count")
            if isinstance(expected_count, bool) or not isinstance(expected_count, int) or expected_count < 0:
                raise StudyPackError(f"The manifest item count for {category!r} is invalid.")
            data = _read_bounded(archive, by_name[expected_file], MAX_FILE_BYTES, expected_file)
            if _sha256(data) != expected_sha:
                raise StudyPackError(
                    f"Checksum mismatch for category {category!r}: the study pack payload was modified or corrupted."
                )
            try:
                payload = json.loads(data.decode("utf-8"))
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise StudyPackError(f"The {category!r} payload is not valid JSON.") from exc
            _validate_payload(category, payload)
            if _payload_count(category, payload) != expected_count:
                raise StudyPackError(
                    f"Manifest item count mismatch for {category!r}: expected {expected_count}, "
                    f"found {_payload_count(category, payload)}."
                )
            payloads[category] = payload
            listed_files.add(expected_file)
        extras = set(names) - listed_files - {"manifest.json"}
        if extras:
            raise StudyPackError("The study pack contains archive entries not listed in its manifest.")
        return manifest, payloads


def _decrypt_container(raw: bytes, password: str) -> bytes:
    if len(raw) < len(ENCRYPTED_MAGIC) + 4 + TAG_BYTES:
        raise StudyPackError("The encrypted study pack is truncated.")
    if len(raw) > MAX_PACK_BYTES:
        raise StudyPackError("The study pack file is too large.")
    offset = len(ENCRYPTED_MAGIC)
    header_len = struct.unpack(">I", raw[offset : offset + 4])[0]
    offset += 4
    if header_len <= 0 or header_len > HEADER_MAX_BYTES or offset + header_len + TAG_BYTES > len(raw):
        raise StudyPackError("The encrypted study pack header is invalid.")
    raw_header = raw[offset : offset + header_len]
    try:
        header = json.loads(raw_header.decode("utf-8"))
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise StudyPackError("The encrypted study pack header is not valid JSON.") from exc
    if not isinstance(header, dict):
        raise StudyPackError("The encrypted study pack header is invalid.")
    if header.get("format") != FORMAT_NAME:
        raise StudyPackError("This file is not a Mei study pack.")
    version = header.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise StudyPackError("The study pack header version is invalid.")
    if version > FORMAT_VERSION:
        raise StudyPackError("This study pack was made by a newer version of Mei and cannot be opened here.")
    if version != FORMAT_VERSION:
        raise StudyPackError(f"Unsupported study pack version: {version}")
    if header.get("cipher") != CIPHER or header.get("kdf") != KDF:
        raise StudyPackError("Unsupported study pack encryption algorithm.")
    n = _strict_int(header.get("n"), "n")
    r = _strict_int(header.get("r"), "r")
    p = _strict_int(header.get("p"), "p")
    if (n, r, p) != (SCRYPT_N, SCRYPT_R, SCRYPT_P):
        raise StudyPackError("The study pack requests an unsupported key-derivation configuration.")
    salt = _strict_hex(header.get("salt"), SALT_BYTES, "salt")
    nonce = _strict_hex(header.get("nonce"), NONCE_BYTES, "nonce")
    inner_size = _strict_int(header.get("inner_size"), "inner_size")
    if inner_size <= 0 or inner_size > MAX_PACK_BYTES:
        raise StudyPackError("The encrypted study pack size is invalid.")
    inner_sha = header.get("inner_sha256")
    if not isinstance(inner_sha, str) or len(inner_sha) != 64:
        raise StudyPackError("The encrypted study pack checksum is invalid.")
    ciphertext_start = offset + header_len
    ciphertext = raw[ciphertext_start : len(raw) - TAG_BYTES]
    tag = raw[len(raw) - TAG_BYTES :]
    if len(ciphertext) != inner_size:
        raise StudyPackError("The encrypted study pack payload length does not match its header.")
    if not password:
        raise StudyPackPasswordError("This study pack is encrypted. Enter its password to continue.")
    key = _derive_key(password, salt, n, r, p)
    try:
        decryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).decryptor()
        decryptor.authenticate_additional_data(raw[:ciphertext_start])
        plain = decryptor.update(ciphertext)
        try:
            plain += decryptor.finalize_with_tag(tag)
        except InvalidTag as exc:
            raise StudyPackPasswordError(
                "Could not decrypt the study pack: wrong password or the file was modified."
            ) from exc
    finally:
        key = b""
    if _sha256(plain) != inner_sha:
        raise StudyPackError("The decrypted study pack checksum does not match its header.")
    return plain


def _load_pack(path: str, password: str = "") -> tuple[dict, dict, bool]:
    path = _coerce_path(path, "study pack file")
    password = _validate_password(password)
    if not os.path.isfile(path):
        raise StudyPackError(f"Study pack not found: {path}")
    try:
        size = os.path.getsize(path)
        if size > MAX_PACK_BYTES:
            raise StudyPackError("The study pack file is too large.")
        with open(path, "rb") as handle:
            raw = handle.read()
    except StudyPackError:
        raise
    except OSError as exc:
        raise StudyPackError(f"Could not read the study pack: {exc}") from exc
    if not raw:
        raise StudyPackError("The study pack file is empty.")
    encrypted = raw.startswith(ENCRYPTED_MAGIC)
    if encrypted:
        inner = _decrypt_container(raw, password)
    else:
        inner = raw
        if len(inner) > MAX_PACK_BYTES:
            raise StudyPackError("The study pack file is too large.")
    manifest, payloads = _parse_and_verify_zip(inner, must_be_encrypted=encrypted)
    return manifest, payloads, encrypted


def inspect_study_pack(path: str, password: str = "", base_dir: str | None = None) -> dict:
    """Verify a ``.meipack`` and return a preview without changing any profile.

    Checks archive safety, manifest format/version, payload SHA-256 digests and
    decryption (when encrypted).  With ``base_dir`` the preview also reports
    ``new_count`` / ``duplicate_count`` per category against the profile's
    current IDs.
    """
    manifest, payloads, encrypted = _load_pack(path, password)
    if base_dir is not None:
        base_dir = os.fspath(base_dir) if isinstance(base_dir, os.PathLike) else _coerce_path(base_dir, "profile folder")
    categories_preview: dict[str, dict] = {}
    total = 0
    for category, payload in payloads.items():
        meta = manifest["categories"][category]
        count = _payload_count(category, payload)
        total += count
        entry = {
            "count": count,
            "sha256": meta.get("sha256", ""),
            "items": _preview_items(category, payload),
        }
        if base_dir is not None:
            if not os.path.isdir(base_dir):
                raise StudyPackError(f"Profile folder not found: {base_dir!r}")
            existing = _existing_ids(base_dir, category)
            incoming_ids = _payload_ids(category, payload)
            if category == "notes":
                existing_keys = {_note_key(item_id) for item_id in existing}
                duplicates = sum(1 for item_id in incoming_ids if _note_key(item_id) in existing_keys)
            else:
                duplicates = sum(1 for item_id in incoming_ids if item_id in existing)
            entry["duplicate_count"] = duplicates
            entry["new_count"] = count - duplicates
        categories_preview[category] = entry
    return {
        "path": os.path.abspath(path),
        "format": FORMAT_NAME,
        "version": manifest["version"],
        "app_version": manifest["app_version"],
        "exported_at": manifest["exported_at"],
        "encrypted": encrypted,
        "selection": manifest["selection"],
        "categories": categories_preview,
        "total_items": total,
    }


# ---------------------------------------------------------------------------
# Import and merge
# ---------------------------------------------------------------------------


def _unique_id(used: set[str]) -> str:
    while True:
        candidate = uuid.uuid4().hex
        if candidate not in used:
            used.add(candidate)
            return candidate


def _merge_row_list(
    existing: list,
    incoming: list,
    merge: str,
    *,
    max_total: int | None = None,
) -> tuple[list, int, int]:
    rows = list(existing)
    index: dict[str, int] = {}
    used: set[str] = set()
    for position, row in enumerate(rows):
        if isinstance(row, dict) and row.get("id"):
            key = str(row["id"])
            index[key] = position
            used.add(key)
    imported = 0
    skipped = 0
    seen_incoming: set[str] = set()
    for raw in incoming:
        if not isinstance(raw, dict):
            skipped += 1
            continue
        item = dict(raw)
        raw_id = item.get("id")
        key = str(raw_id) if raw_id not in (None, "") else ""
        if key and key in seen_incoming:
            if merge == "rename":
                key = ""
                item.pop("id", None)
            else:
                skipped += 1
                continue
        if key:
            seen_incoming.add(key)
        if key and key in index:
            if merge == "skip":
                skipped += 1
                continue
            if merge == "overwrite":
                item["id"] = key
                rows[index[key]] = item
                imported += 1
                continue
            # rename: add the duplicate under a fresh ID.
            if max_total is not None and len(rows) >= max_total:
                skipped += 1
                continue
            item["id"] = _unique_id(used)
            rows.append(item)
            imported += 1
            continue
        if not key:
            item["id"] = _unique_id(used)
        else:
            used.add(key)
        if max_total is not None and len(rows) >= max_total:
            skipped += 1
            continue
        rows.append(item)
        if item.get("id"):
            index[str(item["id"])] = len(rows) - 1
        imported += 1
    return rows, imported, skipped


def _note_key(note_id: str) -> str:
    return str(note_id or "").replace("\\", "/").casefold()


def _unique_note_id(base_dir: str, note_id: str, used_keys: set[str]) -> str:
    folder, _, filename = note_id.replace("\\", "/").rpartition("/")
    stem, ext = os.path.splitext(filename)
    suffix = 2
    while True:
        candidate_name = f"{stem}-{suffix}{ext}"
        candidate = f"{folder}/{candidate_name}" if folder else candidate_name
        if _note_key(candidate) not in used_keys:
            return candidate
        suffix += 1


def _import_notes(base_dir: str, rows: list, merge: str) -> tuple[int, int]:
    existing = personal_service.list_notes(base_dir) if os.path.isdir(os.path.join(base_dir, "SafeVault", "notes")) else []
    existing_by_key = {}
    used_keys = set()
    for note in existing:
        note_id = str(note.get("id") or "")
        if note_id:
            key = _note_key(note_id)
            existing_by_key[key] = note_id
            used_keys.add(key)
    imported = 0
    skipped = 0
    for raw in rows:
        if not isinstance(raw, dict):
            skipped += 1
            continue
        note_id = str(raw.get("id") or "").replace("\\", "/")
        content = str(raw.get("content") or "")
        if not note_id:
            skipped += 1
            continue
        key = _note_key(note_id)
        target_id = note_id
        if key in existing_by_key:
            if merge == "skip":
                skipped += 1
                continue
            if merge == "overwrite":
                target_id = existing_by_key[key]
                try:
                    saved = personal_service.save_note(base_dir, target_id, content)
                except (OSError, ValueError) as exc:
                    raise StudyPackError(f"Could not overwrite note {target_id!r}: {exc}") from exc
                if not saved:
                    saved = personal_service.create_note_with_id(base_dir, target_id, content) is not None
                if saved:
                    imported += 1
                else:
                    skipped += 1
                continue
            # rename duplicate note
            target_id = _unique_note_id(base_dir, note_id, used_keys)
            key = _note_key(target_id)
        try:
            record = personal_service.create_note_with_id(base_dir, target_id, content)
        except (OSError, ValueError) as exc:
            raise StudyPackError(f"Could not create note {target_id!r}: {exc}") from exc
        if record is None:
            skipped += 1
            continue
        existing_by_key[key] = target_id
        used_keys.add(key)
        imported += 1
    return imported, skipped


def _merge_planner(existing: dict, incoming: dict, merge: str) -> tuple[dict, int, int]:
    merged = dict(existing)
    imported = 0
    skipped = 0
    for collection in ("items", "courses", "time_blocks"):
        current = merged.get(collection) if isinstance(merged.get(collection), list) else []
        rows, added, dup = _merge_row_list(current, incoming.get(collection) or [], merge)
        merged[collection] = rows
        imported += added
        skipped += dup
    # Keep the existing semester settings; only fill an empty semester from the pack.
    current_semester = merged.get("semester") if isinstance(merged.get("semester"), dict) else {}
    incoming_semester = incoming.get("semester") if isinstance(incoming.get("semester"), dict) else {}
    if incoming_semester and not any(str(current_semester.get(key) or "").strip() for key in ("name", "start_date", "end_date")):
        merged["semester"] = dict(incoming_semester)
    return merged, imported, skipped


def _import_highlights(base_dir: str, payload, merge: str) -> tuple[int, int]:
    path = os.path.join(base_dir, STORE_FILES["highlights"])
    existing_data = _load_existing_json(path, [], (list, dict), "highlights")
    existing_container, existing_key, existing_rows = _highlight_container(existing_data)
    _incoming_container, incoming_key, incoming_rows = _highlight_container(payload)
    rows, imported, skipped = _merge_row_list(existing_rows, incoming_rows, merge)
    if imported == 0:
        return 0, skipped
    if isinstance(existing_container, dict):
        existing_container[existing_key or incoming_key or "highlights"] = rows
        output = existing_container
    elif isinstance(payload, dict):
        container, key, _rows = _highlight_container(payload)
        container[key or "highlights"] = rows
        output = container
    else:
        output = rows
    try:
        write_json(path, output)
    except (OSError, ValueError) as exc:
        raise StudyPackError(f"Could not write the highlights store: {exc}") from exc
    return imported, skipped


def import_study_pack(
    base_dir: str,
    path: str,
    password: str = "",
    include=None,
    item_ids: dict | None = None,
    merge: str = "skip",
) -> dict:
    """Merge a verified ``.meipack`` into a profile without deleting anything.

    ``merge`` is ``"skip"`` (default: existing IDs stay untouched and are
    counted as skipped), ``"rename"`` (duplicates get a fresh ID and are
    added) or ``"overwrite"`` (only items whose ID already exists in the pack
    replace that existing record).  ``include`` and ``item_ids`` narrow the
    import the same way they narrow an export.
    """
    base_dir = os.fspath(base_dir) if isinstance(base_dir, os.PathLike) else _coerce_path(base_dir, "profile folder")
    if not os.path.isdir(base_dir):
        raise StudyPackError(f"Profile folder not found: {base_dir!r}")
    merge_mode = str(merge or "skip").strip().lower()
    if merge_mode not in ("skip", "rename", "overwrite"):
        raise StudyPackError(f"Unknown merge mode: {merge!r}. Use skip, rename or overwrite.")
    manifest, payloads, _encrypted = _load_pack(path, password)

    available = list(payloads.keys())
    if include is None:
        selected_categories = [category for category in available]
    else:
        requested = _normalize_categories(include)
        missing = [category for category in requested if category not in payloads]
        if missing:
            raise StudyPackError("This study pack does not contain: " + ", ".join(missing))
        selected_categories = requested
    selected_ids = _normalize_item_ids(item_ids)

    _check_existing_stores(base_dir, selected_categories)

    imported: dict[str, int] = {}
    skipped: dict[str, int] = {}

    for category in selected_categories:
        payload = payloads[category]
        if category in selected_ids:
            payload = _filter_payload(category, payload, selected_ids[category])
        if category == "notes":
            added, dup = _import_notes(base_dir, payload, merge_mode)
        elif category == "planner":
            existing_plan = personal_plan.load_plan(base_dir)
            merged_plan, added, dup = _merge_planner(existing_plan, payload, merge_mode)
            if added > 0:
                try:
                    personal_plan.save_plan(base_dir, merged_plan)
                except (OSError, ValueError) as exc:
                    raise StudyPackError(f"Could not write the planner store: {exc}") from exc
        elif category == "highlights":
            added, dup = _import_highlights(base_dir, payload, merge_mode)
        else:
            added, dup = _import_list_category(base_dir, category, payload, merge_mode)
        imported[category] = added
        skipped[category] = dup

    return {
        "path": os.path.abspath(path),
        "imported": imported,
        "skipped": skipped,
        "total": sum(imported.values()),
        "skipped_total": sum(skipped.values()),
        "merge": merge_mode,
        "encrypted": bool(manifest.get("encrypted")),
    }


def _import_list_category(base_dir: str, category: str, rows: list, merge: str) -> tuple[int, int]:
    if category == "tasks":
        existing = life_service.load_tasks(base_dir)
        merged, imported, skipped = _merge_row_list(existing, rows, merge)
        if imported:
            try:
                life_service.save_tasks(base_dir, merged)
            except (OSError, ValueError) as exc:
                raise StudyPackError(f"Could not write the tasks store: {exc}") from exc
        return imported, skipped
    if category == "events":
        existing = life_service.load_events(base_dir)
        merged, imported, skipped = _merge_row_list(existing, rows, merge)
        if imported:
            try:
                life_service.save_events(base_dir, merged)
            except (OSError, ValueError) as exc:
                raise StudyPackError(f"Could not write the events store: {exc}") from exc
        return imported, skipped
    if category == "saved_pages":
        existing = life_service.load_saved_pages(base_dir)
        merged, imported, skipped = _merge_row_list(existing, rows, merge)
        if imported:
            try:
                life_service.save_saved_pages(base_dir, merged)
            except (OSError, ValueError) as exc:
                raise StudyPackError(f"Could not write the saved pages store: {exc}") from exc
        return imported, skipped
    if category == "boards":
        existing = life_service.load_boards(base_dir)
        merged, imported, skipped = _merge_row_list(existing, rows, merge)
        if imported:
            try:
                life_service.save_boards(base_dir, merged)
            except (OSError, ValueError) as exc:
                raise StudyPackError(f"Could not write the boards store: {exc}") from exc
        return imported, skipped
    if category == "flashcards":
        existing = flashcard_service.load_cards(base_dir)
        merged, imported, skipped = _merge_row_list(existing, rows, merge)
        if imported:
            try:
                flashcard_service.save_cards(base_dir, merged)
            except (OSError, ValueError) as exc:
                raise StudyPackError(f"Could not write the flashcards store: {exc}") from exc
        return imported, skipped
    if category == "tab_sets":
        data = tab_sets.load_tab_sets(base_dir)
        existing = data.get("sets", []) if isinstance(data.get("sets"), list) else []
        # Never let the store's trim() silently drop existing sets: respect the cap
        # up front and skip additions that would exceed it.
        existing_auto = sum(1 for row in existing if isinstance(row, dict) and (row.get("auto") or str(row.get("title") or "").lower().startswith("search auto ")))
        incoming = list(rows)
        filtered = []
        dropped_auto = 0
        for row in incoming:
            is_auto = isinstance(row, dict) and (row.get("auto") or str(row.get("title") or "").lower().startswith("search auto "))
            if is_auto and existing_auto >= tab_sets.MAX_AUTO_TAB_SETS:
                dropped_auto += 1
                continue
            filtered.append(row)
        merged, imported, skipped = _merge_row_list(
            existing, filtered, merge, max_total=tab_sets.MAX_TAB_SETS
        )
        skipped += dropped_auto
        if imported:
            try:
                tab_sets.save_tab_sets(base_dir, {"sets": merged})
            except (OSError, ValueError) as exc:
                raise StudyPackError(f"Could not write the tab sets store: {exc}") from exc
        return imported, skipped
    if category == "entity_links":
        existing = link_service.load_links(base_dir)
        merged, imported, skipped = _merge_row_list(existing, rows, merge)
        if imported:
            try:
                link_service.save_links(base_dir, merged)
            except (OSError, ValueError) as exc:
                raise StudyPackError(f"Could not write the entity links store: {exc}") from exc
        return imported, skipped
    raise StudyPackError(f"Unknown study pack category: {category}")


__all__ = [
    "CATEGORIES",
    "CATEGORY_LABELS",
    "EXTENSION",
    "FORMAT_NAME",
    "FORMAT_VERSION",
    "StudyPackError",
    "StudyPackPasswordError",
    "export_study_pack",
    "import_study_pack",
    "inspect_study_pack",
]
