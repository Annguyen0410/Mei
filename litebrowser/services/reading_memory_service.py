"""Local Reading Memory: a private, on-device full-text memory of pages read.

Unlike browser history (which stores only titles and URLs), Mei can keep a
bounded plain-text copy of pages the user reads so they can search the content
of their browsing later, entirely offline.  The store belongs to one profile:

* ``reading_memory.json`` — metadata index and the opt-out switch.
* ``reading_memory/<id>.txt`` — capped visible page text.

Privacy rules:
* Private/off-record profiles never call this module, and ``remember_page``
  refuses calls marked ``private=True``.
* Sensitive URLs (login, auth, checkout, tokens in query strings) are skipped.
* The UI extraction script returns nothing when the page has a password field
  and never reads form input values.
* Existing entries are kept when the feature is switched off; only new
  captures stop.  Any page, or all pages, can be forgotten at any time.
"""
from __future__ import annotations

import os
import re
import time
import uuid
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from litebrowser.core.profile_lock import profile_locked
from litebrowser.core.storage_utils import read_json, write_json, write_text_atomic

MAX_PAGES = 500
MAX_TEXT_CHARS = 60000
MAX_TITLE_CHARS = 300
MAX_URL_CHARS = 2048
MIN_TEXT_CHARS = 80
EXCERPT_CHARS = 240
_ID_RE = re.compile(r"^[a-f0-9]{8,40}$")
_SENSITIVE_PATH_PARTS = (
    "login",
    "signin",
    "sign-in",
    "signup",
    "sign-up",
    "logout",
    "auth",
    "oauth",
    "checkout",
    "payment",
    "billing",
    "reset-password",
    "forgot-password",
    "verify",
)
_SENSITIVE_QUERY_KEYS = {
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "code",
    "key",
    "api_key",
    "apikey",
    "secret",
    "password",
    "passwd",
    "pwd",
    "session",
    "sessionid",
    "auth",
    "jwt",
    "sig",
    "signature",
    "state",
}
_TRACKING_QUERY_KEYS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
}

# Collect only visible body text.  Password fields (login/register/checkout
# forms) suppress capture entirely, and form control values are never read.
MEMORY_CAPTURE_JS = """
(function () {
  try {
    if (!document.body) return '';
    var pwd = document.querySelectorAll('input[type="password"]');
    if (pwd && pwd.length) return '';
    var text = (document.body.innerText || '').replace(/\\s+/g, ' ').trim();
    return text.slice(0, %d);
  } catch (err) {
    return '';
  }
})();
""" % MAX_TEXT_CHARS


def memory_path(base_dir: str) -> str:
    return os.path.join(base_dir, "reading_memory.json")


def memory_dir(base_dir: str) -> str:
    path = os.path.join(base_dir, "reading_memory")
    os.makedirs(path, exist_ok=True)
    return path


def _read_data(base_dir: str) -> dict:
    data = read_json(memory_path(base_dir), {"version": 1, "enabled": True, "pages": []})
    if not isinstance(data, dict):
        data = {"version": 1, "enabled": True, "pages": []}
    if not isinstance(data.get("pages"), list):
        data["pages"] = []
    if not isinstance(data.get("enabled"), bool):
        data["enabled"] = True
    return data


def _write_data(base_dir: str, data: dict) -> None:
    with profile_locked(base_dir):
        write_json(
            memory_path(base_dir),
            {
                "version": 1,
                "enabled": bool(data.get("enabled", True)),
                "pages": list(data.get("pages") or []),
            },
        )


def _clean_id(value) -> str:
    raw = str(value or "").strip().lower()
    return raw if _ID_RE.fullmatch(raw) else ""


def _clean_text(value: str, limit: int) -> str:
    return " ".join(str(value or "").replace("\x00", "").split())[:limit]


def _parse_url(url: str):
    try:
        parsed = urlsplit(str(url or "").strip())
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    return parsed


def _is_sensitive_url(parsed) -> bool:
    path = (parsed.path or "").lower()
    segments = [part for part in path.split("/") if part]
    for segment in segments:
        if segment in _SENSITIVE_PATH_PARTS:
            return True
        if segment.startswith("login") or segment.startswith("signin"):
            return True
    for key, _value in parse_qsl(parsed.query, keep_blank_values=True):
        if key.lower() in _SENSITIVE_QUERY_KEYS:
            return True
    return False


def _canonical_url(url: str) -> str:
    parsed = _parse_url(url)
    if parsed is None:
        return ""
    if _is_sensitive_url(parsed):
        return ""
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in _TRACKING_QUERY_KEYS
    ]
    host = (parsed.hostname or "").lower()
    netloc = host
    if parsed.port and not (
        (parsed.scheme == "http" and parsed.port == 80)
        or (parsed.scheme == "https" and parsed.port == 443)
    ):
        netloc = f"{host}:{parsed.port}"
    path = parsed.path or "/"
    return urlunsplit((parsed.scheme.lower(), netloc, path, urlencode(query), ""))[:MAX_URL_CHARS]


def _domain_of(url: str) -> str:
    parsed = _parse_url(url)
    if parsed is None:
        return ""
    host = (parsed.hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def is_rememberable_url(url: str) -> bool:
    """Return True when this URL may be captured into local reading memory."""
    return bool(_canonical_url(url))


def is_memory_enabled(base_dir: str) -> bool:
    return bool(_read_data(base_dir).get("enabled", True))


def set_memory_enabled(base_dir: str, enabled: bool) -> None:
    data = _read_data(base_dir)
    data["enabled"] = bool(enabled)
    _write_data(base_dir, data)


def list_memory_pages(base_dir: str) -> list[dict]:
    directory = memory_dir(base_dir)
    pages = []
    for item in _read_data(base_dir).get("pages") or []:
        if not isinstance(item, dict) or not _clean_id(item.get("id")):
            continue
        name = os.path.basename(str(item.get("text_file") or ""))
        if not name or not os.path.isfile(os.path.join(directory, name)):
            continue
        pages.append(dict(item))
    return sorted(pages, key=lambda row: -int(row.get("last_seen") or 0))


def get_memory_page(base_dir: str, page_id: str) -> dict | None:
    target = _clean_id(page_id)
    if not target:
        return None
    return next((item for item in list_memory_pages(base_dir) if item.get("id") == target), None)


def find_memory_for_url(base_dir: str, url: str) -> dict | None:
    target = _canonical_url(url)
    if not target:
        return None
    return next((item for item in list_memory_pages(base_dir) if item.get("url") == target), None)


def read_memory_text(base_dir: str, page_id: str) -> str:
    item = get_memory_page(base_dir, page_id)
    if item is None:
        return ""
    name = os.path.basename(str(item.get("text_file") or ""))
    if not name:
        return ""
    try:
        with open(os.path.join(memory_dir(base_dir), name), "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(MAX_TEXT_CHARS)
    except OSError:
        return ""


def _remove_text_file(base_dir: str, item: dict) -> None:
    name = os.path.basename(str(item.get("text_file") or ""))
    if not name:
        return
    try:
        os.remove(os.path.join(memory_dir(base_dir), name))
    except OSError:
        pass


def remember_page(
    base_dir: str,
    url: str,
    title: str,
    text: str,
    *,
    private: bool = False,
    now: int | None = None,
) -> dict | None:
    """Store or update one page in local reading memory.

    Returns the stored metadata record, or ``None`` when the page is skipped
    (private mode, disabled memory, sensitive URL, or too little text).
    """
    if private or not is_memory_enabled(base_dir):
        return None
    clean_url = _canonical_url(url)
    if not clean_url:
        return None
    body = " ".join(str(text or "").replace("\x00", "").split())[:MAX_TEXT_CHARS]
    if len(body) < MIN_TEXT_CHARS:
        return None
    title_clean = _clean_text(title, MAX_TITLE_CHARS) or _domain_of(clean_url) or clean_url
    timestamp = int(now if now is not None else time.time())
    data = _read_data(base_dir)
    pages = [dict(item) for item in data.get("pages") or [] if isinstance(item, dict)]
    existing = next((item for item in pages if item.get("url") == clean_url), None)
    page_id = _clean_id(existing.get("id")) if existing else ""
    if not page_id:
        page_id = uuid.uuid4().hex[:16]
    file_name = f"{page_id}.txt"
    write_text_atomic(os.path.join(memory_dir(base_dir), file_name), body)
    record = {
        "id": page_id,
        "url": clean_url,
        "title": title_clean,
        "domain": _domain_of(clean_url),
        "excerpt": body[:EXCERPT_CHARS],
        "first_seen": int(existing.get("first_seen") or timestamp) if existing else timestamp,
        "last_seen": timestamp,
        "visit_count": (int(existing.get("visit_count") or 0) + 1) if existing else 1,
        "word_count": len(body.split()),
        "text_chars": len(body),
        "text_file": file_name,
    }
    remaining = [item for item in pages if item.get("url") != clean_url]
    remaining.insert(0, record)
    if len(remaining) > MAX_PAGES:
        for stale in remaining[MAX_PAGES:]:
            _remove_text_file(base_dir, stale)
        remaining = remaining[:MAX_PAGES]
    data["pages"] = remaining
    _write_data(base_dir, data)
    return record


def search_memory(base_dir: str, query: str, limit: int = 20) -> list[dict]:
    """Case-insensitive ranked search over titles, URLs, and stored page text."""
    needle = " ".join(str(query or "").strip().lower().split())
    if not needle:
        return []
    terms = [term for term in needle.split(" ") if term][:8]
    if not terms:
        return []
    directory = memory_dir(base_dir)
    results = []
    for item in list_memory_pages(base_dir):
        title = str(item.get("title") or "").lower()
        url = str(item.get("url") or "").lower()
        text_name = os.path.basename(str(item.get("text_file") or ""))
        body = ""
        if text_name:
            try:
                with open(os.path.join(directory, text_name), "r", encoding="utf-8", errors="replace") as handle:
                    body = handle.read(MAX_TEXT_CHARS)
            except OSError:
                body = ""
        lower_body = body.lower()
        haystack = f"{title}\n{url}\n{lower_body}"
        if not all(term in haystack for term in terms):
            continue
        score = 0
        for term in terms:
            score += 10 if term in title else 0
            score += 4 if term in url else 0
            score += min(lower_body.count(term), 8)
        anchor = lower_body.find(terms[0])
        if anchor < 0:
            anchor = haystack.find(terms[0])
            source = f"{item.get('title') or ''} — {item.get('url') or ''}"
            start = max(0, anchor - 60)
            snippet = " ".join(source[start : anchor + 180].split())
        else:
            start = max(0, anchor - 80)
            snippet = " ".join(body[start : anchor + 220].split())
        result = dict(item)
        result["snippet"] = snippet[:320]
        result["score"] = score
        results.append(result)
    results.sort(key=lambda row: (-int(row.get("score") or 0), -int(row.get("last_seen") or 0)))
    return results[: max(1, int(limit or 20))]


def delete_memory_page(base_dir: str, page_id: str) -> bool:
    target = _clean_id(page_id)
    if not target:
        return False
    data = _read_data(base_dir)
    pages = [dict(item) for item in data.get("pages") or [] if isinstance(item, dict)]
    kept = [item for item in pages if item.get("id") != target]
    if len(kept) == len(pages):
        return False
    for item in pages:
        if item.get("id") == target:
            _remove_text_file(base_dir, item)
    data["pages"] = kept
    _write_data(base_dir, data)
    return True


def forget_memory_domain(base_dir: str, domain: str) -> int:
    host = str(domain or "").strip().lower()
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return 0
    data = _read_data(base_dir)
    pages = [dict(item) for item in data.get("pages") or [] if isinstance(item, dict)]
    kept = []
    removed = 0
    for item in pages:
        if str(item.get("domain") or "").lower() == host:
            _remove_text_file(base_dir, item)
            removed += 1
        else:
            kept.append(item)
    if removed:
        data["pages"] = kept
        _write_data(base_dir, data)
    return removed


def clear_memory(base_dir: str) -> int:
    data = _read_data(base_dir)
    pages = [dict(item) for item in data.get("pages") or [] if isinstance(item, dict)]
    for item in pages:
        _remove_text_file(base_dir, item)
    if pages:
        data["pages"] = []
        _write_data(base_dir, data)
    return len(pages)


def memory_stats(base_dir: str) -> dict:
    data = _read_data(base_dir)
    pages = list_memory_pages(base_dir)
    directory = memory_dir(base_dir)
    text_bytes = 0
    for item in pages:
        name = os.path.basename(str(item.get("text_file") or ""))
        if name:
            try:
                text_bytes += os.path.getsize(os.path.join(directory, name))
            except OSError:
                pass
    index_bytes = 0
    try:
        index_bytes = os.path.getsize(memory_path(base_dir))
    except OSError:
        pass
    return {
        "enabled": bool(data.get("enabled", True)),
        "pages": len(pages),
        "bytes": text_bytes + index_bytes,
        "last_seen": max((int(item.get("last_seen") or 0) for item in pages), default=0),
    }
