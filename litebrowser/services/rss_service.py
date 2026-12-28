"""RSS/Atom mini-reader: subscribe in feeds.json, fetch on demand.

``_parse_feed_entries`` uses expat with DTD/entity protections and builds
RSS2/RSS1 (<item>) and Atom (<entry>) entries through ElementTree; feeds
refresh on the shell executor so a slow feed never touches the GUI thread.
A rejected or failed refresh never overwrites cached items or ``fetched_at``.
Free, no dependencies, no cloud.
"""
from __future__ import annotations

import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import xml.parsers.expat as expat

from litebrowser.core.log import get_logger
from litebrowser.core.profile_lock import profile_locked
from litebrowser.core.storage_utils import read_json, write_json

_log = get_logger("rss_service")

_TTL = 30 * 60  # considered fresh for 30 min
_FEED_SCHEMES = ("http", "https")
_MAX_FEED_BYTES = 1024 * 1024


class FeedParseError(ValueError):
    """A fetched feed is malformed or uses forbidden XML features."""


class _SafeFeedBuilder:
    """Build an ElementTree from expat callbacks without resolving DTDs."""

    def __init__(self):
        self.root = None
        self._stack = []

    @staticmethod
    def _clark_name(name: str) -> str:
        # ParserCreate(namespace_separator="}") yields "uri}local".
        if "}" in name:
            return "{" + name
        return name

    def start(self, name, attrs):
        element = ET.Element(
            self._clark_name(name),
            {self._clark_name(key): value for key, value in attrs.items()},
        )
        if self._stack:
            self._stack[-1].append(element)
        else:
            self.root = element
        self._stack.append(element)

    def end(self, _name):
        if self._stack:
            self._stack.pop()

    def data(self, text):
        if self._stack and text:
            self._stack[-1].text = (self._stack[-1].text or "") + text


def _normalize_xml_bytes(xml_bytes: bytes) -> bytes:
    """Normalize UTF-32 feeds to UTF-8 because expat does not read UTF-32.

    Expat handles UTF-8 and UTF-16 (with or without BOM) itself, enforcing the
    XML encoding rules. UTF-32 is decoded explicitly and re-encoded as UTF-8,
    rewriting only the XML declaration's encoding attribute.
    """
    raw = bytes(xml_bytes)
    codec = None
    if raw.startswith(b"\xff\xfe\x00\x00"):
        codec = "utf-32-le"
    elif raw.startswith(b"\x00\x00\xfe\xff"):
        codec = "utf-32-be"
    elif raw.startswith(b"\x3c\x00\x00\x00"):
        codec = "utf-32-le"
    elif raw.startswith(b"\x00\x00\x00\x3c"):
        codec = "utf-32-be"
    if codec is None:
        return raw
    try:
        text = raw.decode(codec)
    except UnicodeDecodeError as exc:
        raise FeedParseError(f"invalid UTF-32 feed XML: {exc}") from exc
    if text.startswith("\ufeff"):
        text = text[1:]
    text = re.sub(
        r'^(\s*<\?xml\b[^>]*?)\bencoding\s*=\s*(["\'])[^"\']*\2',
        r'\1encoding="utf-8"',
        text,
        count=1,
    )
    return text.encode("utf-8")


def _parse_feed_entries(xml_bytes: bytes, limit: int = 20) -> list[dict]:
    """Parse RSS2/RSS1/Atom entries; raise :class:`FeedParseError` on refusal.

    Security is enforced by expat itself rather than a byte regex:

    * DOCTYPEs with an internal subset are rejected (no internal entities).
    * SYSTEM-only external DTDs are rejected; public RSS 0.91/0.92 DTD
      declarations are accepted as declarations only.
    * External entity resolution is disabled and no external DTD is loaded.
    * Entity declaration callbacks reject any entity definition.
    """
    if not isinstance(xml_bytes, (bytes, bytearray)):
        raise FeedParseError("feed payload is not bytes")
    payload = _normalize_xml_bytes(bytes(xml_bytes))
    parser = expat.ParserCreate(namespace_separator="}")
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    builder = _SafeFeedBuilder()

    def _reject_entity(*_args):
        raise FeedParseError("XML entity declarations are not allowed in feeds")

    def _reject_external(*_args):
        raise FeedParseError("XML external entities are not allowed in feeds")

    def _check_doctype(_name, _system_id, public_id, has_internal_subset):
        if has_internal_subset:
            raise FeedParseError("feed XML must not contain an internal DTD subset")
        if not public_id:
            raise FeedParseError("feed XML external DTD declarations are not allowed")

    parser.StartElementHandler = builder.start
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.data
    parser.StartDoctypeDeclHandler = _check_doctype
    parser.EntityDeclHandler = _reject_entity
    parser.UnparsedEntityDeclHandler = _reject_entity
    parser.NotationDeclHandler = _reject_entity
    parser.ExternalEntityRefHandler = _reject_external
    try:
        parser.Parse(payload, True)
    except FeedParseError:
        raise
    except expat.ExpatError as exc:
        raise FeedParseError(f"invalid feed XML: {exc}") from exc

    root = builder.root
    if root is None:
        raise FeedParseError("feed XML is empty")
    root_name = root.tag.split("}")[-1].lower()
    if root_name not in ("rss", "feed", "rdf"):
        raise FeedParseError("feed XML is not an RSS or Atom document")

    items = []
    for tag in ("item", "{http://www.w3.org/2005/Atom}entry"):
        for node in root.iter(tag):
            title = link = summary = ""
            for child in node:
                name = child.tag.split("}")[-1].lower()
                if name == "title" and not title:
                    title = (child.text or "").strip()[:200]
                elif name == "link":
                    link = (child.get("href") or (child.text or "").strip()) or link
                elif name in ("description", "summary", "content") and not summary:
                    summary = re.sub(r"<[^>]+>", " ", child.text or "").strip()[:300]
            if title:
                items.append({"title": title, "url": link, "summary": summary})
            if len(items) >= limit:
                return items
    return items


def _path(base_dir: str) -> str:
    return os.path.join(base_dir, "feeds.json")


def load_feeds(base_dir: str) -> list[dict]:
    data = read_json(_path(base_dir), {"version": 1, "feeds": []})
    feeds = data.get("feeds") if isinstance(data, dict) else None
    return [f for f in feeds if isinstance(f, dict)] if isinstance(feeds, list) else []


def save_feeds(base_dir: str, feeds: list[dict]) -> None:
    with profile_locked(base_dir):
        write_json(_path(base_dir), {"version": 1, "feeds": feeds})


def add_feed(base_dir: str, url: str, title: str = "") -> dict:
    feeds = load_feeds(base_dir)
    for f in feeds:
        if f.get("url") == url:
            return f
    feed = {"url": url, "title": (title or url)[:100], "items": [], "fetched_at": 0}
    feeds.append(feed)
    save_feeds(base_dir, feeds)
    return feed


def remove_feed(base_dir: str, url: str) -> bool:
    feeds = load_feeds(base_dir)
    kept = [f for f in feeds if f.get("url") != url]
    if len(kept) == len(feeds):
        return False
    save_feeds(base_dir, kept)
    return True


def _fetch(url: str, timeout: float = 15.0) -> bytes:
    if urllib.parse.urlparse(str(url or "")).scheme.lower() not in _FEED_SCHEMES:
        raise ValueError("only http and https feeds are supported")
    req = urllib.request.Request(url, headers={"User-Agent": "Mei/6 feed-reader"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(_MAX_FEED_BYTES)


def _parse_entries(xml_bytes: bytes, limit: int = 20) -> list[dict]:
    """Backward-compatible parse helper: refused feeds read as no entries."""
    try:
        return _parse_feed_entries(xml_bytes, limit)
    except FeedParseError:
        return []


def refresh_feed(base_dir: str, feed_url: str) -> tuple[int, str]:
    """Fetch + parse one feed; persists items. Returns (count, error).

    A fetch/parse failure is reported as an error and leaves the previously
    cached items and their ``fetched_at`` timestamp untouched. Only a valid
    feed document replaces the cache (a valid empty feed may legitimately do
    so).
    """
    feeds = load_feeds(base_dir)
    for feed in feeds:
        if feed.get("url") != feed_url:
            continue
        if time.time() - int(feed.get("fetched_at", 0) or 0) < _TTL and feed.get("items"):
            return len(feed.get("items", [])), ""
        try:
            payload = _fetch(feed_url)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            _log.debug("feed refresh failed for %s: %s", feed_url, exc)
            return 0, str(exc)
        try:
            items = _parse_feed_entries(payload)
        except FeedParseError as exc:
            _log.debug("feed parse refused for %s: %s", feed_url, exc)
            return 0, str(exc)
        feed["items"] = items
        feed["fetched_at"] = int(time.time())
        save_feeds(base_dir, feeds)
        return len(items), ""
    return 0, "feed not found"
