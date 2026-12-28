"""RSS/Atom parser safety, encoding support and cache preservation."""
from __future__ import annotations

import codecs
import time
import urllib.error
from unittest import mock

import pytest

import litebrowser  # noqa: F401
from litebrowser.core import prefs
from litebrowser.services import rss_service

RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel>
  <item><title>First</title><link>https://a.example/1</link>
  <description>&lt;p&gt;Hello &amp; welcome&lt;/p&gt;</description></item>
  <item><title>Second</title><link>https://a.example/2</link><description>Plain</description></item>
</channel></rss>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry><title>Atom one</title><link href="https://b.example/1"/><summary>Sum</summary></entry>
</feed>"""

LEGACY_PUBLIC = """<?xml version="1.0"?>
<!DOCTYPE rss PUBLIC "-//Netscape Communications//DTD RSS 0.91//EN" "http://127.0.0.1:9/rss-0.91.dtd">
<rss version="0.91"><channel>
  <item><title>Legacy item</title><link>https://legacy.example/1</link></item>
</channel></rss>"""

INTERNAL_SUBSET = """<?xml version="1.0"?>
<!DOCTYPE rss [<!ENTITY x "y">]>
<rss version="2.0"><channel><item><title>&x;</title></item></channel></rss>"""

BOMB_ENTITIES = """<?xml version="1.0"?>
<!DOCTYPE rss [
  <!ENTITY a "aaaaaaaaaa">
  <!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">
]>
<rss version="2.0"><channel><item><title>&b;</title></item></channel></rss>"""

SYSTEM_DTD = """<?xml version="1.0"?>
<!DOCTYPE rss SYSTEM "http://127.0.0.1:9/evil.dtd">
<rss version="2.0"><channel><item><title>t</title></item></channel></rss>"""


@pytest.fixture()
def base(tmp_path):
    return prefs.ensure_profile_layout(str(tmp_path / "profile"))


def _encoded(xml_bytes: bytes, encoding: str) -> bytes:
    text = xml_bytes.decode("utf-8")
    if encoding == "utf-8":
        return xml_bytes
    if encoding == "utf-16":
        text = text.replace('encoding="utf-8"', 'encoding="utf-16"')
        return text.encode("utf-16")
    if encoding == "utf-16-le-bom":
        text = text.replace('encoding="utf-8"', 'encoding="utf-16"')
        return codecs.BOM_UTF16_LE + text.encode("utf-16-le")
    if encoding == "utf-16-be-bom":
        text = text.replace('encoding="utf-8"', 'encoding="utf-16"')
        return codecs.BOM_UTF16_BE + text.encode("utf-16-be")
    if encoding in ("utf-32", "utf-32-le-bom", "utf-32-be-bom"):
        text = text.replace('encoding="utf-8"', 'encoding="utf-32"')
        if encoding == "utf-32":
            return text.encode("utf-32")
        if encoding == "utf-32-le-bom":
            return codecs.BOM_UTF32_LE + text.encode("utf-32-le")
        return codecs.BOM_UTF32_BE + text.encode("utf-32-be")
    raise AssertionError(encoding)


@pytest.mark.parametrize(
    "encoding",
    ["utf-8", "utf-16", "utf-16-le-bom", "utf-16-be-bom", "utf-32", "utf-32-le-bom", "utf-32-be-bom"],
)
def test_rss_and_atom_parse_in_all_supported_encodings(encoding):
    rss_items = rss_service._parse_feed_entries(_encoded(RSS.encode("utf-8"), encoding))
    assert [item["title"] for item in rss_items] == ["First", "Second"]
    assert rss_items[0]["url"] == "https://a.example/1"
    assert rss_items[0]["summary"] == "Hello & welcome"
    atom_items = rss_service._parse_feed_entries(_encoded(ATOM.encode("utf-8"), encoding))
    assert atom_items == [{"title": "Atom one", "url": "https://b.example/1", "summary": "Sum"}]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "utf-32"])
def test_legitimate_rss_public_doctype_is_accepted_without_loading_it(encoding):
    items = rss_service._parse_feed_entries(_encoded(LEGACY_PUBLIC.encode("utf-8"), encoding))
    assert items == [{"title": "Legacy item", "url": "https://legacy.example/1", "summary": ""}]
    # The compatibility helper shares the same safe parser.
    assert rss_service._parse_entries(_encoded(LEGACY_PUBLIC.encode("utf-8"), encoding)) == items


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "utf-32"])
@pytest.mark.parametrize(
    "payload,message",
    [
        (INTERNAL_SUBSET, "internal DTD subset"),
        (BOMB_ENTITIES, "internal DTD subset"),
        (SYSTEM_DTD, "external DTD"),
    ],
)
def test_dtd_and_entity_attacks_are_refused_in_every_encoding(base, encoding, payload, message):
    raw = _encoded(payload.encode("utf-8"), encoding)
    with pytest.raises(rss_service.FeedParseError) as exc:
        rss_service._parse_feed_entries(raw)
    assert message in str(exc.value)
    assert rss_service._parse_entries(raw) == []


@pytest.mark.parametrize(
    "payload",
    [b"", b"not xml", b"<rss><channel>", b"<html><body>not a feed</body></html>"],
)
def test_malformed_and_non_feed_documents_are_handled(payload):
    with pytest.raises(rss_service.FeedParseError):
        rss_service._parse_feed_entries(payload)
    assert rss_service._parse_entries(payload) == []


def test_valid_empty_feed_parses_as_empty_not_an_error():
    assert rss_service._parse_feed_entries(b"<rss><channel></channel></rss>") == []


def _seed_cache(base, items, fetched_at):
    rss_service.add_feed(base, "https://a.example/feed", "Cached")
    feeds = rss_service.load_feeds(base)
    feeds[0]["items"] = items
    feeds[0]["fetched_at"] = fetched_at
    rss_service.save_feeds(base, feeds)
    return feeds[0]


def _stale_ts():
    return int(time.time()) - 4 * 60 * 60


def test_refused_refresh_keeps_cached_items_timestamp_and_file_bytes(base, monkeypatch):
    cached = [{"title": "Keep me", "url": "https://keep.example", "summary": "cached"}]
    fetched_at = _stale_ts()
    _seed_cache(base, cached, fetched_at)
    path = rss_service._path(base)
    before = open(path, "rb").read()
    for payload in (INTERNAL_SUBSET.encode("utf-8"), _encoded(INTERNAL_SUBSET.encode("utf-8"), "utf-16")):
        monkeypatch.setattr(rss_service, "_fetch", lambda *_a, _p=payload, **_k: _p)
        count, message = rss_service.refresh_feed(base, "https://a.example/feed")
        assert count == 0
        assert message and "DTD" in message
        feed = rss_service.load_feeds(base)[0]
        assert feed["items"] == cached
        assert feed["fetched_at"] == fetched_at
        assert open(path, "rb").read() == before


def test_refused_fetch_error_keeps_cached_items(base, monkeypatch):
    cached = [{"title": "Offline copy", "url": "https://keep.example", "summary": ""}]
    fetched_at = _stale_ts()
    _seed_cache(base, cached, fetched_at)
    monkeypatch.setattr(rss_service, "_fetch", mock.Mock(side_effect=urllib.error.URLError("offline")))
    count, message = rss_service.refresh_feed(base, "https://a.example/feed")
    assert count == 0 and message
    feed = rss_service.load_feeds(base)[0]
    assert feed["items"] == cached
    assert feed["fetched_at"] == fetched_at


def test_successful_refresh_replaces_cache_and_empty_valid_feed_is_success(base, monkeypatch):
    cached = [{"title": "Old", "url": "https://old.example", "summary": ""}]
    fetched_at = _stale_ts()
    _seed_cache(base, cached, fetched_at)
    monkeypatch.setattr(rss_service, "_fetch", lambda *_a, **_k: RSS.encode("utf-8"))
    assert rss_service.refresh_feed(base, "https://a.example/feed") == (2, "")
    feed = rss_service.load_feeds(base)[0]
    assert [item["title"] for item in feed["items"]] == ["First", "Second"]
    assert feed["fetched_at"] > fetched_at

    # A valid feed with no items is a legitimate empty refresh, not an error.
    feeds = rss_service.load_feeds(base)
    feeds[0]["fetched_at"] = _stale_ts()
    rss_service.save_feeds(base, feeds)
    monkeypatch.setattr(
        rss_service, "_fetch", lambda *_a, **_k: b"<rss version='2.0'><channel></channel></rss>"
    )
    assert rss_service.refresh_feed(base, "https://a.example/feed") == (0, "")
    feed = rss_service.load_feeds(base)[0]
    assert feed["items"] == []
    assert feed["fetched_at"] > 0


def test_legacy_public_doctype_refresh_stores_entries(base, monkeypatch):
    rss_service.add_feed(base, "https://legacy.example/feed")
    monkeypatch.setattr(rss_service, "_fetch", lambda *_a, **_k: LEGACY_PUBLIC.encode("utf-8"))
    assert rss_service.refresh_feed(base, "https://legacy.example/feed") == (1, "")
    assert rss_service.load_feeds(base)[0]["items"] == [
        {"title": "Legacy item", "url": "https://legacy.example/1", "summary": ""}
    ]


def test_parse_limit_is_still_honoured_and_http_only_fetch_guard_remains():
    assert len(rss_service._parse_feed_entries(RSS.encode("utf-8"), limit=1)) == 1
    with pytest.raises(ValueError):
        rss_service._fetch("file:///C:/Windows/win.ini")
