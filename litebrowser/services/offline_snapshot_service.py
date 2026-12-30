"""Offline page snapshots and full-text search for saved pages.

Snapshots live inside the profile under ``snapshots/``.  An HTML snapshot is
captured from the visible page DOM (with a ``<base>`` so relative assets still
resolve) and a plain-text copy is stored next to it so the Library search can
find words inside offline pages too.  All writes are per-profile and atomic.
"""
from __future__ import annotations

import html as html_lib
import os
import re
import time
import uuid
from urllib.parse import urlsplit

from litebrowser.core.page_url import canonical_page_url, page_url_key
from litebrowser.core.profile_lock import profile_locked
from litebrowser.core.storage_utils import read_json, write_json, write_text_atomic

MAX_HTML_BYTES = 5 * 1024 * 1024
MAX_TEXT_CHARS = 2 * 1024 * 1024
_ID_RE = re.compile(r"^[a-f0-9]{8,40}$")


def snapshots_dir(base_dir: str) -> str:
    path = os.path.join(base_dir, "snapshots")
    os.makedirs(path, exist_ok=True)
    return path


def index_path(base_dir: str) -> str:
    return os.path.join(base_dir, "snapshots.json")


def _index_path(base_dir: str) -> str:
    return index_path(base_dir)


def _valid_url(url: str) -> bool:
    try:
        parsed = urlsplit(str(url or "").strip())
        return parsed.scheme in ("http", "https") and bool(parsed.hostname)
    except ValueError:
        return False


def _clean_id(value) -> str:
    raw = str(value or "").strip().lower()
    return raw if _ID_RE.fullmatch(raw) else ""


def _read_index(base_dir: str) -> list[dict]:
    data = read_json(_index_path(base_dir), {"version": 1, "items": []})
    rows = data.get("items") if isinstance(data, dict) else None
    return [dict(item) for item in rows if isinstance(item, dict)] if isinstance(rows, list) else []


def _write_index(base_dir: str, items: list[dict]) -> None:
    with profile_locked(base_dir):
        write_json(_index_path(base_dir), {"version": 1, "items": items})


def list_snapshots(base_dir: str) -> list[dict]:
    items = []
    for item in _read_index(base_dir):
        if not _clean_id(item.get("id")):
            continue
        if not os.path.isfile(os.path.join(snapshots_dir(base_dir), str(item.get("file") or ""))):
            continue
        items.append(item)
    return sorted(items, key=lambda x: -int(x.get("created_at") or 0))


def get_snapshot(base_dir: str, snapshot_id: str) -> dict | None:
    target = _clean_id(snapshot_id)
    if not target:
        return None
    return next((item for item in list_snapshots(base_dir) if item.get("id") == target), None)


def find_snapshot_for_url(base_dir: str, url: str) -> dict | None:
    target = page_url_key(url)
    if not target:
        return None
    for item in list_snapshots(base_dir):
        if page_url_key(item.get("url", "")) == target:
            return item
    return None


def _inject_base(html: str, url: str) -> str:
    base_tag = f'<base href="{html_lib.escape(url, quote=True)}">'
    text = str(html or "")
    if re.search(r"<base[\s>]", text, re.IGNORECASE):
        return text
    head_match = re.search(r"<head[^>]*>", text, re.IGNORECASE)
    if head_match:
        return text[: head_match.end()] + "\n" + base_tag + text[head_match.end() :]
    html_match = re.search(r"<html[^>]*>", text, re.IGNORECASE)
    if html_match:
        return text[: html_match.end()] + "\n<head>" + base_tag + "</head>" + text[html_match.end() :]
    return f"<!doctype html><html><head>{base_tag}</head><body>{text}</body></html>"


def save_html_snapshot(base_dir: str, url: str, title: str, html: str, text: str = "") -> dict:
    """Persist one HTML snapshot atomically and return its index record."""
    clean_url = canonical_page_url(url)
    if not _valid_url(clean_url):
        raise ValueError("Only http:// and https:// pages can be saved offline.")
    raw_html = str(html or "")
    if not raw_html.strip():
        raise ValueError("The page did not return any HTML to save offline.")
    encoded = raw_html.encode("utf-8", errors="replace")
    if len(encoded) > MAX_HTML_BYTES:
        raw_html = raw_html[: MAX_HTML_BYTES // 2]
        encoded = raw_html.encode("utf-8", errors="replace")
    rendered = _inject_base(raw_html, clean_url)
    snapshot_id = uuid.uuid4().hex[:16]
    directory = snapshots_dir(base_dir)
    file_name = f"{snapshot_id}.html"
    text_name = f"{snapshot_id}.txt"
    file_path = os.path.join(directory, file_name)
    text_path = os.path.join(directory, text_name)
    write_text_atomic(file_path, rendered)
    plain_text = str(text or "").strip()[:MAX_TEXT_CHARS]
    write_text_atomic(text_path, plain_text)
    now = int(time.time())
    record = {
        "id": snapshot_id,
        "url": clean_url,
        "title": str(title or "").strip()[:300] or clean_url,
        "file": file_name,
        "text_file": text_name,
        "created_at": now,
        "size": len(encoded),
        "text_chars": len(plain_text),
    }
    items = [item for item in _read_index(base_dir) if item.get("id") != snapshot_id]
    items.insert(0, record)
    _write_index(base_dir, items[:300])
    return record


def attach_snapshot(base_dir: str, url: str, title: str, html: str, text: str = "") -> dict:
    """Save an offline copy and link it to its Library/Read Later record."""
    from litebrowser.services import life_service, link_service

    record = save_html_snapshot(base_dir, url, title, html, text)
    clean_url = record["url"]
    saved = life_service.add_saved_page(base_dir, record["title"], clean_url)
    pages = life_service.load_saved_pages(base_dir)
    changed = False
    target_page_id = str((saved or {}).get("id") or "")
    for page in pages:
        if page_url_key(page.get("url", "")) == page_url_key(clean_url):
            page["snapshot_id"] = record["id"]
            page["offline_available"] = True
            page["updated_at"] = int(time.time())
            target_page_id = str(page.get("id") or target_page_id)
            changed = True
            break
    if changed:
        life_service.save_saved_pages(base_dir, pages)
    if target_page_id:
        link_service.add_link(base_dir, "snapshot", record["id"], "saved_page", target_page_id, label="offline")
    return record


def read_snapshot_html(base_dir: str, snapshot_id: str) -> str:
    item = get_snapshot(base_dir, snapshot_id)
    if item is None:
        return ""
    name = os.path.basename(str(item.get("file") or ""))
    if not name:
        return ""
    path = os.path.join(snapshots_dir(base_dir), name)
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(MAX_HTML_BYTES)
    except OSError:
        return ""


def read_snapshot_text(base_dir: str, snapshot_id: str) -> str:
    """Return the plain-text copy of an offline snapshot (for search/index)."""
    item = get_snapshot(base_dir, snapshot_id)
    if item is None:
        return ""
    name = os.path.basename(str(item.get("text_file") or ""))
    if not name:
        return ""
    path = os.path.join(snapshots_dir(base_dir), name)
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(MAX_TEXT_CHARS)
    except OSError:
        return ""

def search_snapshots(base_dir: str, query: str, limit: int = 20) -> list[dict]:
    """Case-insensitive full-text search across saved offline pages."""
    needle = str(query or "").strip().lower()
    if not needle:
        return []
    results = []
    directory = snapshots_dir(base_dir)
    for item in list_snapshots(base_dir):
        hay_parts = [str(item.get("title") or ""), str(item.get("url") or "")]
        text_name = os.path.basename(str(item.get("text_file") or ""))
        if text_name:
            try:
                with open(os.path.join(directory, text_name), "r", encoding="utf-8", errors="replace") as handle:
                    body = handle.read(MAX_TEXT_CHARS)
                hay_parts.append(body)
            except OSError:
                body = ""
        else:
            body = ""
        haystack = "\n".join(hay_parts)
        index = haystack.lower().find(needle)
        if index < 0:
            continue
        start = max(0, index - 60)
        snippet = " ".join(haystack[start : index + len(needle) + 120].split())
        result = dict(item)
        result["snippet"] = snippet[:240]
        results.append(result)
        if len(results) >= max(1, int(limit or 20)):
            break
    return results


def delete_snapshot(base_dir: str, snapshot_id: str) -> bool:
    target = _clean_id(snapshot_id)
    if not target:
        return False
    items = _read_index(base_dir)
    kept = [item for item in items if item.get("id") != target]
    if len(kept) == len(items):
        return False
    directory = snapshots_dir(base_dir)
    for item in items:
        if item.get("id") != target:
            continue
        for key in ("file", "text_file"):
            name = os.path.basename(str(item.get(key) or ""))
            if name:
                try:
                    os.remove(os.path.join(directory, name))
                except OSError:
                    pass
    _write_index(base_dir, kept)
    from litebrowser.services import link_service

    link_service.delete_links_for(base_dir, "snapshot", target)
    return True
