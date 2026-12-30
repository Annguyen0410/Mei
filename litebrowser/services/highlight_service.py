"""Persistent web highlights and annotations.

Highlights are stored per profile in ``highlights.json`` and can be filtered by
page, research desk, tag/topic, or free text.  Everything here is additive over
existing stores (notes and flashcards are created through their own services).
Private browsing never calls this module: the UI checks the page profile first.
"""
from __future__ import annotations

import os
import time
import uuid
from urllib.parse import urlsplit

from litebrowser.core.page_url import canonical_page_url, page_url_key
from litebrowser.core.profile_lock import profile_transaction
from litebrowser.core.storage_utils import read_json, write_json

COLORS = ("yellow", "green", "blue", "pink", "purple")
KINDS = ("web", "pdf", "quote")
MAX_TEXT = 4000
MAX_NOTE = 4000
MAX_TAGS = 12
MAX_URL = 2048


def highlights_path(base_dir: str) -> str:
    return os.path.join(base_dir, "highlights.json")


def _clean_text(value, limit: int) -> str:
    return str(value or "").replace("\x00", "").strip()[:limit]


def _clean_url(value) -> str:
    url = _clean_text(value, MAX_URL)
    if not url:
        return ""
    try:
        parsed = urlsplit(url)
        if parsed.scheme in ("http", "https") and parsed.hostname:
            return canonical_page_url(url)[:MAX_URL]
        if parsed.scheme == "file" and parsed.path:
            return url
    except ValueError:
        pass
    return ""


def _normalize_tags(tags) -> list[str]:
    if isinstance(tags, str):
        tags = tags.split(",")
    if not isinstance(tags, (list, tuple, set)):
        return []
    cleaned = []
    for raw in tags:
        tag = _clean_text(raw, 40)
        if tag and tag not in cleaned:
            cleaned.append(tag)
        if len(cleaned) >= MAX_TAGS:
            break
    return cleaned


def _normalize_color(color) -> str:
    value = _clean_text(color, 20).lower()
    return value if value in COLORS else COLORS[0]


def _normalize_kind(kind) -> str:
    value = _clean_text(kind, 20).lower()
    return value if value in KINDS else "web"


def normalize_highlight(raw: dict) -> dict | None:
    """Return a clean highlight record preserving safe additive fields."""
    if not isinstance(raw, dict):
        return None
    text = _clean_text(raw.get("text"), MAX_TEXT)
    if not text:
        return None
    now = int(time.time())
    color = _normalize_color(raw.get("color"))
    kind = _normalize_kind(raw.get("kind"))
    url = _clean_url(raw.get("url"))
    record = dict(raw)
    record.update(
        {
            "id": _clean_text(raw.get("id"), 80) or uuid.uuid4().hex,
            "url": url,
            "title": _clean_text(raw.get("title"), 300) or url or "Highlight",
            "text": text,
            "note": _clean_text(raw.get("note"), MAX_NOTE),
            "color": color,
            "tags": _normalize_tags(raw.get("tags")),
            "kind": kind,
            "desk": _clean_text(raw.get("desk"), 160),
            "desk_id": _clean_text(raw.get("desk_id"), 80),
            "note_id": _clean_text(raw.get("note_id"), 80),
            "card_id": _clean_text(raw.get("card_id"), 80),
            "created_at": int(raw.get("created_at") or now),
            "updated_at": int(raw.get("updated_at") or now),
        }
    )
    page = raw.get("page")
    if page is not None and str(page).strip():
        try:
            record["page"] = max(0, int(page))
        except (TypeError, ValueError, OverflowError):
            record.pop("page", None)
    else:
        record.pop("page", None)
    return record


def load_highlights(base_dir: str) -> list[dict]:
    data = read_json(highlights_path(base_dir), {"version": 1, "items": []})
    raw_items = data.get("items") if isinstance(data, dict) else None
    items = []
    for raw in raw_items if isinstance(raw_items, list) else []:
        record = normalize_highlight(raw)
        if record is not None:
            items.append(record)
    return items


def save_highlights(base_dir: str, items: list[dict]) -> None:
    normalized = []
    for item in items or []:
        record = normalize_highlight(item)
        if record is not None:
            normalized.append(record)
    write_json(highlights_path(base_dir), {"version": 1, "items": normalized})


@profile_transaction
def add_highlight(
    base_dir: str,
    url: str,
    title: str,
    text: str,
    *,
    note: str = "",
    color: str = "yellow",
    tags=None,
    kind: str = "web",
    page=None,
    desk: str = "",
    desk_id: str = "",
) -> dict:
    """Add one highlight; raises ``ValueError`` when the excerpt is empty."""
    now = int(time.time())
    record = normalize_highlight(
        {
            "id": uuid.uuid4().hex,
            "url": _clean_url(url),
            "title": title,
            "text": text,
            "note": note,
            "color": color,
            "tags": tags,
            "kind": kind,
            "page": page,
            "desk": desk,
            "desk_id": desk_id,
            "created_at": now,
            "updated_at": now,
        }
    )
    if record is None:
        raise ValueError("A highlight needs some selected text.")
    items = load_highlights(base_dir)
    items.insert(0, record)
    save_highlights(base_dir, items)
    return record


@profile_transaction
def update_highlight(base_dir: str, highlight_id: str, **changes) -> dict | None:
    target = str(highlight_id or "").strip()
    if not target:
        return None
    items = load_highlights(base_dir)
    updated = None
    for index, item in enumerate(items):
        if item.get("id") != target:
            continue
        candidate = dict(item)
        for key in ("url", "title", "text", "note", "color", "tags", "kind", "page", "desk", "desk_id", "note_id", "card_id"):
            if key in changes:
                candidate[key] = changes[key]
        if "url" in candidate:
            candidate["url"] = _clean_url(candidate["url"])
        candidate["updated_at"] = int(time.time())
        updated = normalize_highlight(candidate)
        if updated is None:
            raise ValueError("A highlight needs some selected text.")
        items[index] = updated
        break
    if updated is not None:
        save_highlights(base_dir, items)
    return updated


@profile_transaction
def delete_highlight(base_dir: str, highlight_id: str) -> bool:
    target = str(highlight_id or "").strip()
    items = load_highlights(base_dir)
    kept = [item for item in items if item.get("id") != target]
    if len(kept) == len(items):
        return False
    save_highlights(base_dir, kept)
    from litebrowser.services import link_service

    link_service.delete_links_for(base_dir, "highlight", target)
    return True


def list_highlights(
    base_dir: str,
    *,
    url: str = "",
    desk: str = "",
    tag: str = "",
    color: str = "",
    query: str = "",
) -> list[dict]:
    """Filter highlights by page, desk, topic/tag, color, or free text."""
    target_url = str(url or "").strip()
    target_desk = str(desk or "").strip().lower()
    target_tag = str(tag or "").strip().lower()
    target_color = str(color or "").strip().lower()
    needle = str(query or "").strip().lower()
    results = []
    for item in load_highlights(base_dir):
        if target_url and item.get("url") != target_url:
            continue
        if target_desk and item.get("desk", "").strip().lower() != target_desk:
            continue
        if target_tag and target_tag not in [str(t).lower() for t in item.get("tags", [])]:
            continue
        if target_color and item.get("color", "").lower() != target_color:
            continue
        if needle:
            haystack = " ".join(
                [
                    item.get("text", ""),
                    item.get("note", ""),
                    item.get("title", ""),
                    item.get("url", ""),
                    item.get("desk", ""),
                    " ".join(item.get("tags", [])),
                ]
            ).lower()
            if needle not in haystack:
                continue
        results.append(item)
    return sorted(results, key=lambda x: -int(x.get("updated_at") or x.get("created_at") or 0))


def highlights_for_url(base_dir: str, url: str) -> list[dict]:
    target = page_url_key(url)
    if not target:
        return []
    return [item for item in load_highlights(base_dir) if page_url_key(item.get("url", "")) == target]


def highlight_pages(base_dir: str) -> list[dict]:
    pages = {}
    for item in load_highlights(base_dir):
        key = item.get("url") or item.get("title") or ""
        entry = pages.setdefault(key, {"url": item.get("url", ""), "title": item.get("title", "") or key, "count": 0})
        entry["count"] += 1
    return sorted(pages.values(), key=lambda x: (-x["count"], x["title"].lower()))


def highlight_topics(base_dir: str) -> list[dict]:
    topics = {}
    for item in load_highlights(base_dir):
        for tag in item.get("tags", []):
            topics[tag] = topics.get(tag, 0) + 1
    return [{"tag": tag, "count": count} for tag, count in sorted(topics.items(), key=lambda kv: (-kv[1], kv[0].lower()))]


def highlight_desks(base_dir: str) -> list[dict]:
    desks = {}
    for item in load_highlights(base_dir):
        desk = (item.get("desk") or "").strip()
        if not desk:
            continue
        desks[desk] = desks.get(desk, 0) + 1
    return [{"desk": desk, "count": count} for desk, count in sorted(desks.items(), key=lambda kv: (-kv[1], kv[0].lower()))]


def highlight_to_note(base_dir: str, highlight_id: str) -> dict | None:
    """Create a note quoting the highlighted excerpt and link it back."""
    from litebrowser.services import personal_service

    item = next((h for h in load_highlights(base_dir) if h.get("id") == highlight_id), None)
    if item is None:
        return None
    title = (item.get("title") or item.get("url") or "Highlight").strip()[:80]
    lines = [f"> {item.get('text', '')}", ""]
    if item.get("note"):
        lines += [item["note"], ""]
    source = item.get("url") or ""
    if source:
        lines.append(f"Source: {item.get('title', '')} - {source}".strip())
    if item.get("tags"):
        lines.append("Tags: " + ", ".join(item["tags"]))
    note = personal_service.create_note(base_dir, title, "\n".join(lines).strip(), category="Highlights")
    updated = update_highlight(base_dir, highlight_id, note_id=str(note.get("id") or ""))
    from litebrowser.services import link_service

    if note.get("id"):
        link_service.add_link(base_dir, "highlight", highlight_id, "note", str(note["id"]), label="quote")
    return note if updated is not None else note


def highlight_to_card(base_dir: str, highlight_id: str, back: str = "") -> dict | None:
    """Turn a highlight into a flashcard (front = excerpt, back = note/source)."""
    from litebrowser.services import flashcard_service

    item = next((h for h in load_highlights(base_dir) if h.get("id") == highlight_id), None)
    if item is None:
        return None
    front = item.get("text", "").strip()[:500]
    if not front:
        return None
    answer = (back or item.get("note") or "").strip()
    if not answer:
        source = item.get("url") or item.get("title") or "highlight"
        answer = f"Recalled from: {source}"
    card = flashcard_service.new_card(front, answer)
    card["source_url"] = item.get("url", "")
    card["source_title"] = item.get("title", "")
    card["source_highlight_id"] = item.get("id", "")
    added = flashcard_service.add_cards(base_dir, [card])
    stored = added[0] if added else card
    update_highlight(base_dir, highlight_id, card_id=str(stored.get("id") or card.get("id") or ""))
    from litebrowser.services import link_service

    if stored.get("id"):
        link_service.add_link(base_dir, "highlight", highlight_id, "flashcard", str(stored["id"]), label="quote")
    return stored


def build_page_highlights_js(highlights: list[dict]) -> str:
    """Return JS that paints saved highlights onto the current document.

    It clears previous Mei marks first so reloading/re-injecting is idempotent.
    Text matching is a safe DOM text-node walk (never innerHTML).
    """
    import json

    payload = [
        {
            "id": item.get("id", ""),
            "text": item.get("text", ""),
            "color": item.get("color", "yellow"),
            "note": item.get("note", ""),
        }
        for item in highlights or []
        if isinstance(item, dict) and item.get("text")
    ]
    data = json.dumps(payload, ensure_ascii=False)
    return r"""
    (function() {
        'use strict';
        var items = %s;
        function clearMarks() {
            try {
                var marks = document.querySelectorAll('mark[data-mei-highlight-id]');
                for (var i = marks.length - 1; i >= 0; i--) {
                    var mark = marks[i];
                    var parent = mark.parentNode;
                    if (!parent) continue;
                    while (mark.firstChild) parent.insertBefore(mark.firstChild, mark);
                    parent.removeChild(mark);
                    parent.normalize();
                }
            } catch (e) {}
        }
        function ensureStyle() {
            if (document.getElementById('mei-highlight-style')) return;
            var style = document.createElement('style');
            style.id = 'mei-highlight-style';
            style.textContent =
                'mark[data-mei-highlight-id]{border-radius:2px;padding:0 1px;cursor:pointer;}' +
                'mark[data-mei-highlight-color="yellow"]{background:rgba(245,185,66,.55);color:inherit;}' +
                'mark[data-mei-highlight-color="green"]{background:rgba(126,196,134,.50);color:inherit;}' +
                'mark[data-mei-highlight-color="blue"]{background:rgba(116,164,224,.48);color:inherit;}' +
                'mark[data-mei-highlight-color="pink"]{background:rgba(234,140,177,.48);color:inherit;}' +
                'mark[data-mei-highlight-color="purple"]{background:rgba(176,142,224,.48);color:inherit;}';
            (document.head || document.documentElement).appendChild(style);
        }
        function shouldSkip(node) {
            try {
                var el = node.parentElement;
                if (!el) return true;
                var tag = (el.tagName || '').toLowerCase();
                if (['script','style','noscript','textarea','input','select','option','mark'].indexOf(tag) >= 0) return true;
                if (el.closest && el.closest('mark[data-mei-highlight-id]')) return true;
            } catch (e) {}
            return false;
        }
        function markItem(item) {
            var needle = (item.text || '').replace(/\s+/g, ' ').trim();
            if (needle.length < 2) return 0;
            var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null, false);
            var nodes = [];
            var node;
            while ((node = walker.nextNode())) {
                if (!shouldSkip(node)) nodes.push(node);
            }
            var count = 0;
            var lowerNeedle = needle.toLowerCase();
            for (var i = 0; i < nodes.length && count < 8; i++) {
                var textNode = nodes[i];
                var value = textNode.nodeValue || '';
                if (!value) continue;
                var compact = value.replace(/\s+/g, ' ');
                var index = compact.toLowerCase().indexOf(lowerNeedle);
                if (index < 0) continue;
                // Map the match back to the original node by finding the first
                // word of the source excerpt; this avoids rewriting whitespace.
                var firstWord = needle.split(/\s+/)[0];
                var start = value.toLowerCase().indexOf(firstWord.toLowerCase());
                if (start < 0) continue;
                var end = Math.min(value.length, start + value.slice(start).length);
                // For common single-occurrence excerpts, highlight to the end
                // of the matched compact segment when lengths line up.
                if (compact.length === value.length) {
                    start = index;
                    end = start + needle.length;
                }
                if (end <= start) continue;
                try {
                    var range = document.createRange();
                    range.setStart(textNode, start);
                    range.setEnd(textNode, end);
                    var mark = document.createElement('mark');
                    mark.setAttribute('data-mei-highlight-id', item.id || '');
                    mark.setAttribute('data-mei-highlight-color', item.color || 'yellow');
                    if (item.note) mark.title = item.note;
                    range.surroundContents(mark);
                    count += 1;
                    nodes = [];
                    // Re-collect because surroundContents split the text node.
                    walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null, false);
                    while ((node = walker.nextNode())) {
                        if (!shouldSkip(node)) nodes.push(node);
                    }
                    i = -1;
                } catch (e) {}
            }
            return count;
        }
        try {
            ensureStyle();
            clearMarks();
            var applied = 0;
            for (var j = 0; j < items.length; j++) applied += markItem(items[j]);
            return applied;
        } catch (e) {
            return 0;
        }
    })();
    """ % data


def parse_capture_action(target: str) -> dict:
    """Decode a ``mei-capture://`` action URL emitted by the selection bubble."""
    from urllib.parse import parse_qs, unquote, urlsplit

    raw = str(target or "").strip()
    if not raw:
        return {}
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return {}
    if parsed.scheme.lower() != "mei-capture":
        return {}
    action = (parsed.netloc or parsed.path.lstrip("/")).strip().lower()
    if action not in ("highlight", "note", "card", "task", "desk", "copy", "drm", "translate"):
        return {}
    query = parse_qs(parsed.query, keep_blank_values=False)
    text = unquote((query.get("text") or [""])[0]).strip()[:MAX_TEXT]
    translated = unquote((query.get("translated") or [""])[0]).strip()[:12000]
    title = unquote((query.get("title") or [""])[0]).strip()[:300]
    url = unquote((query.get("url") or [""])[0]).strip()[:MAX_URL]
    reason = unquote((query.get("reason") or [""])[0]).strip()[:80]
    return {
        "action": action,
        "text": text,
        "translated": translated,
        "title": title,
        "url": _clean_url(url) or url,
        "reason": reason,
    }
