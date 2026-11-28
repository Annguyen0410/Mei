"""Isolated-world credential bridge protocol (R6, supersedes ADR-0006's freeze).

Threat model recap (ADR-0006): the page's MAIN world is hostile — any script on
the page can read its storage and hook its globals. The bridge therefore:

- captures in an ISOLATED world (``ApplicationWorld``), which shares the DOM but
  not the page's JavaScript globals;
- hands the credential to native code through a native ``runJavaScript`` pull
  whose return value only the native side sees;
- gates that pull on a per-document nonce generated natively and delivered
  only into the isolated world, so a hostile page cannot forge, replay, or
  trigger a capture;
- re-validates everything natively: origin-at-capture vs origin-at-save, POST
  forms only, strict field/size rules, top frame only.

This module is pure logic — no Qt — so every hostile case is pinned by plain
unit tests. The Qt wiring lives in ``browser/credential_capture.py``.
"""
from __future__ import annotations

import json
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

#: Hard input limits. A login form is small; anything larger is an attack.
MAX_USERNAME_BYTES = 320
MAX_PASSWORD_BYTES = 1024
MAX_PAYLOAD_BYTES = 4096
MAX_CAPTURE_AGE_SECONDS = 120

READY_PREFIX = "__MEI_CRED_READY__"


def new_nonce() -> str:
    """A per-document capture nonce. Unforgeable: 256 bits of randomness."""
    return secrets.token_urlsafe(32)


def capture_allowed(url: str) -> bool:
    """Capture is allowed for https pages and http on loopback only — the same
    boundary the autofill gesture uses."""
    try:
        parts = urlsplit(url or "")
    except ValueError:
        return False
    if parts.scheme == "https" and parts.hostname:
        return True
    return parts.scheme == "http" and (parts.hostname or "") in ("localhost", "127.0.0.1", "::1")


def origin_of(url: str) -> str:
    """``scheme://host[:port]`` for a URL, or '' when it has no origin."""
    try:
        parts = urlsplit(url or "")
    except ValueError:
        return ""
    if parts.scheme in ("http", "https") and parts.hostname:
        port = f":{parts.port}" if parts.port else ""
        return f"{parts.scheme}://{parts.hostname}{port}"
    return ""


@dataclass(frozen=True)
class CapturedCredential:
    """A credential that survived every native check. Advisory until the user
    confirms the save — the bridge NEVER writes to the vault on its own."""

    username: str
    password: str
    origin: str
    page_url: str


class CaptureRefused(ValueError):
    """A capture was refused. Carries a short reason code for logs (no values)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class CredentialBridgeSession:
    """Per-document bridge state: one nonce, one origin, one capture.

    The isolated-world script announces readiness with the nonce; the native
    side pulls the payload and runs :meth:`accept`. Everything is refused by
    default.
    """

    def __init__(self, nonce: str, document_origin: str):
        if not nonce or not document_origin:
            raise ValueError("bridge session needs a nonce and an origin")
        self.nonce = nonce
        self.document_origin = document_origin
        self._consumed = False

    @classmethod
    def for_page(cls, page_url: str) -> "CredentialBridgeSession":
        if not capture_allowed(page_url):
            raise CaptureRefused("origin-not-capturable")
        origin = origin_of(page_url)
        if not origin:
            raise CaptureRefused("no-origin-page")
        return cls(new_nonce(), origin)

    def ready_matches(self, announced_nonce: str) -> bool:
        """A console ping counts only for this document's nonce."""
        return bool(announced_nonce) and secrets.compare_digest(announced_nonce, self.nonce)

    def accept(self, raw_json: str, page_url_now: str) -> CapturedCredential:
        """Validate a pulled payload. Refuses everything that smells wrong."""
        if self._consumed:
            raise CaptureRefused("replay")
        if not isinstance(raw_json, str) or len(raw_json.encode("utf-8", "ignore")) > MAX_PAYLOAD_BYTES:
            raise CaptureRefused("payload-size")
        try:
            data = json.loads(raw_json)
        except (TypeError, ValueError):
            raise CaptureRefused("payload-not-json") from None
        if not isinstance(data, dict):
            raise CaptureRefused("payload-not-object")

        nonce = data.get("nonce")
        if not isinstance(nonce, str) or not self.ready_matches(nonce):
            raise CaptureRefused("forged-nonce")

        # GET forms put the secret in the URL/history: never capture them.
        method = str(data.get("form_method") or "").strip().lower()
        if method != "post":
            raise CaptureRefused("get-form")

        if not data.get("top_frame", False):
            raise CaptureRefused("not-top-frame")

        username = data.get("username")
        password = data.get("password")
        if not isinstance(password, str) or not password:
            raise CaptureRefused("empty-password")
        if not isinstance(username, str):
            raise CaptureRefused("bad-username")
        if len(username.encode("utf-8", "ignore")) > MAX_USERNAME_BYTES:
            raise CaptureRefused("username-size")
        if len(password.encode("utf-8", "ignore")) > MAX_PASSWORD_BYTES:
            raise CaptureRefused("password-size")

        ts = data.get("ts")
        if not isinstance(ts, (int, float)) or abs(time.time() - ts) > MAX_CAPTURE_AGE_SECONDS:
            raise CaptureRefused("stale-capture")

        # The isolated world reports its own origin; it must match the session
        # (page at capture) AND the page now (origin at save).
        origin_now = origin_of(page_url_now)
        if origin_now != self.document_origin:
            raise CaptureRefused("origin-changed")
        reported = data.get("origin")
        if reported != self.document_origin:
            raise CaptureRefused("origin-mismatch")

        self._consumed = True
        return CapturedCredential(
            username=username,
            password=password,
            origin=self.document_origin,
            page_url=str(data.get("url") or page_url_now),
        )


def build_ready_message(nonce: str) -> str:
    """The console ping format. The payload itself never travels this way."""
    return f"{READY_PREFIX}{nonce}"


def parse_ready_message(message: str) -> str:
    """Extract the announced nonce, or '' for anything else (incl. forgeries).

    The suffix must be a single token — a spaced or empty suffix never parses.
    """
    if not isinstance(message, str) or not message.startswith(READY_PREFIX):
        return ""
    suffix = message[len(READY_PREFIX):]
    if not suffix.strip() or any(ch.isspace() for ch in suffix):
        return ""
    return suffix
