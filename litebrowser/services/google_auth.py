from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse

from litebrowser.core.log import get_logger

_log = get_logger("google_auth")

AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
DEVICE_ENDPOINT = "https://oauth2.googleapis.com/device/code"
USERINFO_ENDPOINT = "https://openidconnect.googleapis.com/v1/userinfo"
SCOPES = "openid email profile"
#: Loopback redirect for the Authorization Code + PKCE flow (RFC 8252).
#: Google treats a Desktop-app client as a public client: no client secret is
#: stored or needed, and the browser performs the sign-in instead of the
#: embedded WebEngine view (which Google blocks as an embedded browser).
REDIRECT_URI = "http://127.0.0.1:47923/oauth2/callback"
LOOPBACK_HOSTS = ("127.0.0.1", "localhost")


class GoogleAuthError(RuntimeError):
    pass


class GoogleAuthDenied(GoogleAuthError):
    """User denied the sign-in / device code expired / timeout."""


def _json_post(url: str, payload: dict) -> dict:
    body = urlencode(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        try:
            body_txt = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        except OSError as read_exc:
            _log.debug("could not read Google error body: %s", read_exc)
            body_txt = ""
        detail = body_txt.strip() or str(exc)
        raise GoogleAuthError(f"Google API refused (HTTP {exc.code}). Response: {detail[:600]}") from exc
    except URLError as exc:
        raise GoogleAuthError(f"Could not reach Google: {exc.reason}") from exc


def _pkce_pair() -> tuple[str, str]:
    """Return ``(code_verifier, code_challenge)`` using S256 (RFC 7636)."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_authorization_url(
    client_id: str,
    redirect_uri: str = REDIRECT_URI,
    state: str = "",
    code_challenge: str = "",
    scopes: str = SCOPES,
) -> str:
    """Build the Google OAuth consent URL for the loopback PKCE flow."""
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": scopes,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent",
    }
    return AUTH_ENDPOINT + "?" + urlencode(params)


def exchange_authorization_code(
    client_id: str,
    code: str,
    code_verifier: str,
    redirect_uri: str = REDIRECT_URI,
) -> dict:
    """Exchange an authorization code for tokens. Raises GoogleAuthError."""
    if not code:
        raise GoogleAuthError("No authorization code available.")
    result = _json_post(TOKEN_ENDPOINT, {
        "client_id": client_id,
        "code": code,
        "code_verifier": code_verifier,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    })
    if "error" in result:
        detail = result.get("error_description") or result["error"]
        raise GoogleAuthError(f"Token exchange failed: {detail}")
    if not result.get("access_token"):
        raise GoogleAuthError("Token exchange returned no access token.")
    return result


def _device_code_request(client_id: str) -> dict:
    return _json_post(DEVICE_ENDPOINT, {
        "client_id": client_id,
        "scope": SCOPES,
    })


def _poll_token(client_id: str, device_code: str) -> dict:
    return _json_post(TOKEN_ENDPOINT, {
        "client_id": client_id,
        "device_code": device_code,
        "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
    })


def refresh_access_token(client_id: str, refresh_token: str) -> dict:
    if not refresh_token:
        raise GoogleAuthError("No refresh token available. Sign in again.")
    data = _json_post(TOKEN_ENDPOINT, {
        "client_id": client_id,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    })
    if "error" in data:
        raise GoogleAuthError(f"Token refresh failed: {data.get('error_description', data['error'])}")
    return data


def ensure_valid_token(client_id: str, cached: dict | None) -> dict | None:
    if not cached:
        return None
    obtained_at = int(cached.get("obtained_at", 0) or 0)
    expires_in = int(cached.get("expires_in", 0) or 0)
    now = int(time.time())
    if obtained_at + expires_in - 60 > now:
        return cached
    refresh = cached.get("refresh_token", "")
    if not refresh:
        return None
    try:
        result = refresh_access_token(client_id, refresh)
        cached["access_token"] = result.get("access_token", cached["access_token"])
        if result.get("refresh_token"):
            cached["refresh_token"] = result["refresh_token"]
        cached["expires_in"] = int(result.get("expires_in", expires_in))
        cached["obtained_at"] = now
        return cached
    except GoogleAuthError:
        return None


def _result_from_token(result: dict) -> dict:
    """Turn a token-endpoint payload into the account+tokens shape the UI stores."""
    access_token = result.get("access_token", "")
    if not access_token:
        raise GoogleAuthError("Google returned no access token.")
    profile_req = urllib.request.Request(USERINFO_ENDPOINT, headers={"Authorization": f"Bearer {access_token}"})
    try:
        with urllib.request.urlopen(profile_req, timeout=30) as resp:
            profile = json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        raise GoogleAuthError(f"Google userinfo refused (HTTP {exc.code}).") from exc
    except URLError as exc:
        raise GoogleAuthError(f"Could not reach Google userinfo: {exc.reason}") from exc
    now = int(time.time())
    return {
        "account": {
            "sub": profile.get("sub", ""),
            "email": profile.get("email", ""),
            "email_verified": bool(profile.get("email_verified", False)),
            "name": profile.get("name", ""),
            "picture": profile.get("picture", ""),
            "given_name": profile.get("given_name", ""),
            "family_name": profile.get("family_name", ""),
            "updated_at": now,
        },
        "tokens": {
            "access_token": result.get("access_token", ""),
            "refresh_token": result.get("refresh_token", ""),
            "id_token": result.get("id_token", ""),
            "scope": result.get("scope", ""),
            "token_type": result.get("token_type", ""),
            "expires_in": int(result.get("expires_in", 0) or 0),
            "obtained_at": now,
        },
    }


def request_device_code(client_id: str) -> dict:
    """Step 1 (fast): ask Google for a device code. Raises GoogleAuthError."""
    device = _device_code_request(client_id)
    user_code = device.get("user_code", "")
    device_code = device.get("device_code", "")
    if not user_code or not device_code:
        raise GoogleAuthError("Failed to get device code from Google.")
    return device


def poll_device_token(client_id: str, device: dict) -> dict:
    """Step 2 (long): poll until the user completes sign-in.

    Runs on a worker thread — no Qt GUI objects may be touched here. Raises
    GoogleAuthDenied for user-facing cancellation outcomes.
    """
    import webbrowser

    verification_url = device.get("verification_url", "https://www.google.com/device")
    device_code = device.get("device_code", "")
    expires_in = int(device.get("expires_in", 1800) or 1800)
    interval = int(device.get("interval", 5) or 5)

    webbrowser.open(verification_url)

    deadline = time.time() + expires_in
    while time.time() < deadline:
        try:
            result = _poll_token(client_id, device_code)
        except GoogleAuthError as e:
            raise GoogleAuthError(str(e)) from e
        error = result.get("error", "")
        if error == "authorization_pending":
            time.sleep(interval)
            continue
        if error == "slow_down":
            interval = min(interval + 5, 30)
            time.sleep(interval)
            continue
        if error == "access_denied":
            raise GoogleAuthDenied("Sign-in was denied.")
        if error == "expired_token":
            raise GoogleAuthDenied("Device code expired. Please try again.")
        if result.get("access_token"):
            return _result_from_token(result)
    raise GoogleAuthDenied("Sign-in timed out. Please try again.")


class _LoopbackResult:
    """Shared state between the callback HTTP handler and the waiting worker."""

    def __init__(self) -> None:
        self.event = threading.Event()
        self.params: dict[str, str] | None = None


def _callback_handler(result: _LoopbackResult, expected_path: str):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - stdlib handler name
            parsed = urlparse(self.path)
            if parsed.path != expected_path:
                self.send_response(404)
                self.end_headers()
                return
            query = parse_qs(parsed.query)
            result.params = {key: values[0] for key, values in query.items() if values}
            result.event.set()
            body = (
                "<!doctype html><html><body><h3>Mei — Google sign-in received</h3>"
                "<p>You can close this tab and return to Mei.</p></body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):  # noqa: A002 - stdlib signature
            return

    return Handler


def sign_in_via_loopback(
    client_id: str,
    redirect_uri: str = REDIRECT_URI,
    timeout: int = 300,
    open_browser=None,
    scopes: str = SCOPES,
) -> dict:
    """Authorization Code + PKCE sign-in using the system browser.

    The user completes Google sign-in in Chrome/Edge/the default browser; Mei
    only receives the one-time authorization code on a loopback HTTP listener
    and exchanges it for tokens itself. This is the RFC 8252 flow for native
    apps and does not depend on Google accepting an embedded WebEngine view.

    Runs on a worker thread — no Qt GUI objects may be touched here.
    """
    if not client_id:
        raise GoogleAuthError("A Google OAuth Desktop Client ID is required.")
    parsed = urlparse(redirect_uri or REDIRECT_URI)
    host = (parsed.hostname or "127.0.0.1").lower()
    if host not in LOOPBACK_HOSTS:
        raise GoogleAuthError("Loopback sign-in redirect must point at 127.0.0.1 or localhost.")
    port = parsed.port if parsed.port is not None else 80
    path = parsed.path or "/"

    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(24)
    result = _LoopbackResult()
    handler = _callback_handler(result, path)
    try:
        server = HTTPServer((host, port), handler)
    except OSError as exc:
        raise GoogleAuthError(f"Could not open the loopback sign-in port {port}: {exc}") from exc
    actual_port = server.server_address[1]
    actual_redirect = redirect_uri if port else f"{parsed.scheme or 'http'}://{host}:{actual_port}{path}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = build_authorization_url(client_id, actual_redirect, state, challenge, scopes)
        opener = open_browser
        if opener is None:
            import webbrowser

            opener = webbrowser.open
        opener(url)
        if not result.event.wait(timeout):
            raise GoogleAuthDenied("Sign-in timed out. Please try again.")
        params = result.params or {}
        error = params.get("error", "")
        if error:
            if error == "access_denied":
                raise GoogleAuthDenied("Sign-in was denied.")
            detail = params.get("error_description") or error
            raise GoogleAuthError(f"Google refused sign-in: {detail}")
        received_state = params.get("state", "")
        if not received_state or not secrets.compare_digest(received_state, state):
            raise GoogleAuthError("Sign-in state did not match; the callback was ignored.")
        code = params.get("code", "")
        if not code:
            raise GoogleAuthError("Google did not return an authorization code.")
        tokens = exchange_authorization_code(client_id, code, verifier, actual_redirect)
        return _result_from_token(tokens)
    finally:
        try:
            server.shutdown()
        except Exception:
            pass
        try:
            server.server_close()
        except Exception:
            pass


def sign_in_via_device_code(client_id: str, parent_widget=None) -> dict | None:
    """Backward-compatible combined flow (blocking, no GUI calls)."""
    device = request_device_code(client_id)
    return poll_device_token(client_id, device)
