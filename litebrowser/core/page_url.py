"""One canonical URL identity for pages stored across Mei.

Reading Memory, Highlights, Offline Snapshots and Saved Pages all refer to the
same web page.  They used to compare raw URL strings, so a trailing fragment or
a tracking query parameter made the same article look like three different
pages.  This module normalizes the page identity without changing the visible
page URL stored for display:

* lowercase scheme/host and drop default ports;
* keep the path (defaulting to ``/``);
* drop fragments (servers never receive them);
* remove common tracking query keys.

It intentionally does not reject sensitive URLs; callers such as Reading
Memory keep their own stricter policy.
"""
from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_QUERY_KEYS = frozenset(
    {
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
)
MAX_URL_CHARS = 2048


def canonical_page_url(url: str) -> str:
    """Return a stable identity for an http(s) page URL.

    Non-http(s) values (for example ``file:`` highlights) are returned stripped
    and length-capped, matching the previous per-store behaviour.
    """
    raw = str(url or "").strip()[:MAX_URL_CHARS]
    if not raw:
        return ""
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return raw
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return raw
    if parsed.username is not None or parsed.password is not None:
        # Keep credential-bearing URLs untouched instead of silently rewriting
        # them; the stores that must reject them do so explicitly.
        return raw
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in TRACKING_QUERY_KEYS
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


def page_url_key(url: str) -> str:
    """Comparison key: canonical URL, lower-cased for case-insensitive hosts."""
    return canonical_page_url(url).lower()


__all__ = ["MAX_URL_CHARS", "TRACKING_QUERY_KEYS", "canonical_page_url", "page_url_key"]
