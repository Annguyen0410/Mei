"""Userscript header parsing, validation and URL-pattern matching.

The metadata block in a ``.js`` file in the profile's ``Extensions`` folder is
the Tampermonkey/Greasemonkey ``// ==UserScript==`` header.  This module is the
single parser for that header: the browser loader (``browser/extension_patterns``)
and the userscript manager service both read through it, so the dialog and the
injection path cannot disagree about what a script targets or where it runs.

Pure functions only: no Qt, no filesystem writes.  Unknown header keys are
ignored for compatibility; malformed values become explicit errors instead of
silently running a script on the wrong pages.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

MAX_SCRIPT_BYTES = 2 * 1024 * 1024
HEADER_START = "// ==UserScript=="
HEADER_END = "// ==/UserScript=="
_RUN_AT_VALUES = ("document-start", "document-end", "document-idle")
_WORLDS = ("isolated", "main")
_META_RE = re.compile(r"^\s*//\s*@(\S+)(?:\s+(.*))?$")
_WORLD_KEYS = ("mei-world", "world")
_SCHEME_RE = re.compile(r"^(?:\*|[A-Za-z][A-Za-z0-9+.-]*)$")
_HOST_RE = re.compile(r"^(?:\*|(?:\*\.)?[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?|\[[0-9A-Fa-f:]+\])$")
_GRANT_NONE = "none"


def _empty_details(source: str) -> dict:
    return {
        "has_header": False,
        "header_closed": True,
        "name": "",
        "namespace": "",
        "version": "",
        "description": "",
        "matches": [],
        "excludes": [],
        "run_at": "document-idle",
        "grants": [],
        "requires": [],
        "world": "main" if not source else "isolated",
        "_world_explicit": False,
        "errors": [],
        "warnings": [],
    }


def parse_user_script_details(source: str) -> dict:
    """Parse and validate a userscript's metadata.

    Returns a dict with the parsed fields plus ``errors`` (fatal: the script
    must not be injected) and ``warnings`` (non-fatal: shown in the manager).

    World rules:
    * ``@mei-world main|isolated`` is an explicit override.
    * ``@grant none`` follows the Tampermonkey convention of page context
      (main world) so scripts that patch page globals keep working.
    * Any script *with* a metadata header defaults to the isolated user world.
    * A legacy plain ``.js`` file without a header keeps the old main-world
      behaviour, because there is no header to opt into anything else.
    """
    text = source if isinstance(source, str) else ""
    details = _empty_details(text)
    if not text.strip():
        details["errors"].append("Script is empty.")
        return details
    if len(text.encode("utf-8", errors="ignore")) > MAX_SCRIPT_BYTES:
        details["errors"].append(
            f"Script is larger than {MAX_SCRIPT_BYTES // (1024 * 1024)} MB and was not loaded."
        )
        return details

    in_block = False
    seen_start = False
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith(HEADER_START):
            in_block = True
            seen_start = True
            details["has_header"] = True
            details["header_closed"] = False
            continue
        if stripped.startswith(HEADER_END):
            if in_block:
                in_block = False
                details["header_closed"] = True
            continue
        if not in_block:
            continue
        match = _META_RE.match(raw_line)
        if not match:
            continue
        key = match.group(1).lower()
        value = (match.group(2) or "").strip()
        if key == "name" and not details["name"]:
            details["name"] = value
        elif key == "namespace" and not details["namespace"]:
            details["namespace"] = value
        elif key == "version" and not details["version"]:
            details["version"] = value
        elif key == "description" and not details["description"]:
            details["description"] = value
        elif key == "match":
            details["matches"].append(value)
        elif key == "exclude":
            details["excludes"].append(value)
        elif key == "run-at":
            details["run_at"] = value.lower() or "document-idle"
        elif key == "grant":
            details["grants"].append(value.lower())
        elif key == "require" and value:
            details["requires"].append(value)
        elif key in _WORLD_KEYS and value:
            normalized = value.lower()
            if normalized in _WORLDS:
                details["world"] = normalized
                details["_world_explicit"] = True
            else:
                details["errors"].append(
                    f"@{key} must be 'isolated' or 'main' (got {value!r})."
                )

    if seen_start and not details["header_closed"]:
        details["errors"].append("Unclosed ==UserScript== header (missing // ==/UserScript==).")
    if seen_start and not details["name"]:
        details["warnings"].append("No @name in the header; the file name is used.")
    if details["run_at"] not in _RUN_AT_VALUES:
        details["warnings"].append(
            f"Unsupported @run-at {details['run_at']!r}; scripts inject after load (document-idle)."
        )
        details["run_at"] = "document-idle"
    if details["grants"] and _GRANT_NONE not in details["grants"]:
        details["warnings"].append(
            "GM_* APIs are not implemented; the script runs with DOM access only."
        )
    if details["requires"]:
        details["warnings"].append(
            "@require libraries are not downloaded automatically; paste the library inline."
        )
    for pattern in details["matches"] + details["excludes"]:
        error = validate_match_pattern(pattern)
        if error:
            details["errors"].append(f"Invalid pattern {pattern!r}: {error}")

    if not details["_world_explicit"]:
        if details["grants"] == [_GRANT_NONE]:
            details["world"] = "main"
        elif details["has_header"]:
            details["world"] = "isolated"
        else:
            details["world"] = "main"
    return details


def validate_match_pattern(pattern: str) -> str:
    """Return an error message for a malformed match pattern, else ``""``."""
    if not isinstance(pattern, str) or not pattern.strip():
        return "pattern is empty"
    if any(ch.isspace() for ch in pattern):
        return "pattern contains whitespace"
    if "://" not in pattern:
        return "expected scheme://host/path"
    scheme, rest = pattern.split("://", 1)
    if not _SCHEME_RE.match(scheme):
        return "unknown scheme"
    if "/" in rest:
        host, path = rest.split("/", 1)
        path = "/" + path
    else:
        host, path = rest, "/*"
    if not host or not _HOST_RE.match(host):
        return "invalid host"
    if host.startswith("*.") and len(host) <= 2:
        return "invalid wildcard host"
    if not path.startswith("/") and path != "*":
        return "path must start with /"
    return ""


def parse_user_script_metadata(source: str) -> tuple[list[str], list[str], str]:
    """Backward-compatible ``(matches, excludes, name)`` tuple for the loader."""
    details = parse_user_script_details(source)
    return list(details["matches"]), list(details["excludes"]), details["name"]


def _glob_to_regex(pattern: str) -> str:
    """Convert a GreasyMonkey ``*`` glob to an anchored regex."""
    return re.escape(pattern or "").replace(r"\*", ".*")


def _matches_host(host: str, pattern_host: str) -> bool:
    if pattern_host == "*":
        return True
    if pattern_host.startswith("*."):
        base = pattern_host[2:]
        return host == base or host.endswith("." + base)
    return host == pattern_host


def url_matches_pattern(url: str, pattern: str) -> bool:
    """Match a URL against a GreasyMonkey ``scheme://host/path`` glob pattern."""
    try:
        scheme, rest = pattern.split("://", 1)
    except ValueError:
        return False
    parsed = urlparse(url or "")
    url_scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    path = parsed.path or "/"
    if scheme != "*" and url_scheme and url_scheme != scheme.lower():
        return False
    if "/" in rest:
        pattern_host, pattern_path = rest.split("/", 1)
        pattern_path = "/" + pattern_path
    else:
        pattern_host, pattern_path = rest, "/*"
    if not _matches_host(host, pattern_host.lower()):
        return False
    return re.fullmatch(_glob_to_regex(pattern_path), path) is not None


def script_matches(url: str, matches: list[str], excludes: list[str]) -> bool:
    """True when a user script should run on ``url`` given its metadata."""
    if excludes and any(url_matches_pattern(url, pattern) for pattern in excludes):
        return False
    if not matches:
        return True
    return any(url_matches_pattern(url, pattern) for pattern in matches)
