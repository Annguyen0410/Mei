"""Sign-in / passkey diagnostics for Mei (evidence, not a sign-in claim).

Two kinds of checks:

* **offline** (default): verifies the loopback OAuth PKCE configuration, the
  opt-in Client Hints allowlist, and what QtWebEngine actually reports for
  WebAuthn/passkey APIs in an off-the-record page;
* **live** (``--live``): loads ``accounts.google.com`` in an off-the-record
  QtWebEngine page and classifies the response as a sign-in form, a
  ``disallowed_useragent``/embedded-browser block, or unknown.

A tool cannot prove that a real Google account signs in or that a platform
passkey completes: those need a person, credentials and a Windows Hello prompt.
The report keeps that distinction explicit in ``manual_checks``.
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BLOCK_MARKERS = (
    "browser or app may not be secure",
    "this browser or app may not be secure",
    "disallowed_useragent",
    "couldn't sign you in",
    "could not sign you in",
    "unsupported browser",
)
PROMPT_MARKERS = (
    "sign in",
    "email or phone",
    "enter your email",
    "create account",
    "forgot email",
)

WEBAUTHN_PROBE_JS = r"""
(async function () {
  const out = {
    secureContext: Boolean(window.isSecureContext),
    publicKeyCredential: typeof PublicKeyCredential !== 'undefined',
    credentialsApi: Boolean(navigator.credentials),
    platformAuthenticator: null,
    conditionalMediation: null,
    userAgent: navigator.userAgent || '',
    chromeCompat: Boolean(navigator.userAgentData && Array.isArray(navigator.userAgentData.brands)),
  };
  try {
    if (out.publicKeyCredential && typeof PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable === 'function') {
      out.platformAuthenticator = await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();
    }
  } catch (error) {
    out.platformAuthenticator = false;
  }
  try {
    if (out.publicKeyCredential && PublicKeyCredential.isConditionalMediationAvailable) {
      out.conditionalMediation = await PublicKeyCredential.isConditionalMediationAvailable();
    }
  } catch (error) {
    out.conditionalMediation = false;
  }
  return JSON.stringify(out);
})()
"""

_APP = None


def _ensure_app():
    """Keep one QApplication alive for the whole probe process."""
    global _APP
    from litebrowser.qt import QtWidgets

    _APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["mei-auth-diagnostics"])
    _APP.setQuitOnLastWindowClosed(False)
    return _APP


def classify_signin_page(title: str, text: str, url: str = "") -> str:
    """Classify a Google sign-in response from its visible text/title."""
    haystack = f"{title or ''}\n{text or ''}".lower()
    if any(marker in haystack for marker in BLOCK_MARKERS):
        return "blocked"
    if any(marker in haystack for marker in PROMPT_MARKERS):
        return "sign_in_page"
    if "accounts.google.com" in (url or "").lower() and "google" in (title or "").lower():
        return "google_page_unknown_form"
    return "unknown"


def config_report(profile_dir: str = "") -> dict:
    """Loopback PKCE + compatibility-host configuration without exposing secrets."""
    from litebrowser.browser.engine_identity import SIGN_IN_COMPAT_HOSTS
    from litebrowser.services import google_auth

    try:
        auth_url = google_auth.build_authorization_url(
            "diagnostic-client-id.apps.googleusercontent.com",
            state="diagnostic-state",
            code_challenge="diagnostic-challenge",
            scopes=google_auth.SCOPES,
        )
    except Exception as exc:
        auth_url = ""
        build_error = str(exc)
    else:
        build_error = ""
    redirect_host = (google_auth.REDIRECT_URI.split("://", 1)[-1].split(":", 1)[0]).lower()
    report = {
        "auth_endpoint": google_auth.AUTH_ENDPOINT,
        "token_endpoint": google_auth.TOKEN_ENDPOINT,
        "device_endpoint": google_auth.DEVICE_ENDPOINT,
        "redirect_uri": google_auth.REDIRECT_URI,
        "redirect_is_loopback": redirect_host in google_auth.LOOPBACK_HOSTS,
        "scopes": google_auth.SCOPES,
        "pkce_url_builds": bool(auth_url),
        "pkce_url_has_code_challenge": "code_challenge=" in auth_url,
        "pkce_url_has_method_s256": "code_challenge_method=S256" in auth_url,
        "pkce_build_error": build_error,
        "compat_hosts": list(SIGN_IN_COMPAT_HOSTS),
    }
    if profile_dir:
        from litebrowser.core import prefs

        report.update({
            "profile_supplied": True,
            "client_id_configured": bool(prefs.get_google_oauth_client_id(profile_dir)),
            "chrome_compat_shim_enabled": bool(prefs.get_chrome_compat_shim(profile_dir)),
            "signed_in_account_present": bool(prefs.get_google_account(profile_dir)),
            "token_cache_present": bool(prefs.get_google_token_cache(profile_dir)),
        })
    return report


def probe_webauthn(timeout_s: float = 8.0) -> dict:
    """Probe WebAuthn/passkey API facts on a local secure-context page."""
    from litebrowser.qt import QtCore, QtWebEngineCore

    _ensure_app()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"<!doctype html><title>Mei auth probe</title><p>probe</p>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    profile = QtWebEngineCore.QWebEngineProfile()
    page = QtWebEngineCore.QWebEnginePage(profile)
    loop = QtCore.QEventLoop()
    state = {"loaded": False}

    def loaded(ok):
        state["loaded"] = bool(ok)
        loop.quit()

    page.loadFinished.connect(loaded)
    timer = QtCore.QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(int(timeout_s * 1000))
    page.setUrl(QtCore.QUrl(f"http://127.0.0.1:{server.server_port}/"))
    loop.exec()
    timer.stop()
    result = {"loaded": state["loaded"], "facts": {}}
    if state["loaded"]:
        probe_loop = QtCore.QEventLoop()
        holder = {}

        def apply_result(raw_json):
            try:
                payload = json.loads(raw_json or "{}")
            except (TypeError, ValueError):
                payload = {}
            holder["payload"] = payload if isinstance(payload, dict) else {}
            probe_loop.quit()

        page.runJavaScript(
            WEBAUTHN_PROBE_JS + ".then(function(v){ window.__meiAuthDiag = v; }); "
            "'started';",
        )
        QtCore.QTimer.singleShot(300, lambda: _poll_probe(page, probe_loop, holder))
        guard = QtCore.QTimer()
        guard.setSingleShot(True)
        guard.timeout.connect(probe_loop.quit)
        guard.start(int(timeout_s * 1000))
        probe_loop.exec()
        guard.stop()
        result["facts"] = holder.get("payload", {})
    try:
        page.deleteLater()
    except Exception:
        pass
    server.shutdown()
    server.server_close()
    return result


def _poll_probe(page, loop, holder, deadline_s: float = 6.0) -> None:
    from litebrowser.qt import QtCore

    start = time.monotonic()

    def check():
        if loop.isRunning() is False:
            return

        def got(raw):
            if raw:
                try:
                    holder["payload"] = json.loads(raw)
                except (TypeError, ValueError):
                    holder["payload"] = {}
                loop.quit()
            elif time.monotonic() - start < deadline_s:
                QtCore.QTimer.singleShot(100, check)
            else:
                loop.quit()

        page.runJavaScript("window.__meiAuthDiag || ''", got)

    check()


def live_signin_probe(url: str = "https://accounts.google.com/ServiceLogin?hl=en", timeout_s: float = 20.0) -> dict:
    """Load the Google sign-in page in an off-the-record page and classify it."""
    from litebrowser.qt import QtCore, QtWebEngineCore

    _ensure_app()
    profile = QtWebEngineCore.QWebEngineProfile()
    page = QtWebEngineCore.QWebEnginePage(profile)
    loop = QtCore.QEventLoop()
    state = {"ok": False, "timeout": False}

    def loaded(ok):
        state["ok"] = bool(ok)
        loop.quit()

    page.loadFinished.connect(loaded)
    timer = QtCore.QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(lambda: (state.update(timeout=True), loop.quit()))
    timer.start(int(timeout_s * 1000))
    page.setUrl(QtCore.QUrl(url))
    loop.exec()
    timer.stop()
    result = {
        "requested_url": url,
        "loaded": state["ok"],
        "timeout": state["timeout"],
        "final_url": page.url().toString() if hasattr(page.url(), "toString") else str(page.url()),
        "title": page.title(),
        "classification": "timeout" if state["timeout"] else "error",
        "has_email_input": False,
        "excerpt": "",
    }
    if state["ok"]:
        probe_loop = QtCore.QEventLoop()
        holder = {}

        def got(raw):
            holder["raw"] = raw
            probe_loop.quit()

        js = (
            "(function(){var t=document.body?document.body.innerText.slice(0,3000):'';"
            "return JSON.stringify({text:t,email:Boolean(document.querySelector('input[type=email],input[type=text]'))});})();"
        )
        QtCore.QTimer.singleShot(400, lambda: page.runJavaScript(js, got))
        guard = QtCore.QTimer()
        guard.setSingleShot(True)
        guard.timeout.connect(probe_loop.quit)
        guard.start(4000)
        probe_loop.exec()
        guard.stop()
        try:
            payload = json.loads(holder.get("raw") or "{}")
        except (TypeError, ValueError):
            payload = {}
        text = str(payload.get("text") or "")
        result["has_email_input"] = bool(payload.get("email"))
        result["excerpt"] = text[:600]
        result["classification"] = classify_signin_page(result["title"], text, result["final_url"])
    try:
        page.deleteLater()
    except Exception:
        pass
    return result


def offline_report(profile_dir: str = "") -> dict:
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "config": config_report(profile_dir),
        "webauthn_probe": probe_webauthn(),
        "manual_checks": [
            "Complete a real Google sign-in inside Mei with a test account (or OAuth Desktop client ID) and record the result.",
            "Register and use a passkey with Windows Hello on a site you control; a positive API probe does not prove a completed ceremony.",
            "Install a Chrome extension from the Chrome Web Store in Mei; that store install path is not implemented.",
            "Play a Widevine title in Mei; Widevine is not bundled, so the honest result is handoff to Chrome/Edge.",
        ],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="", help="Optional profile dir to report config flags (no secrets)")
    parser.add_argument("--live", action="store_true", help="Load accounts.google.com and classify the page")
    parser.add_argument("--url", default="https://accounts.google.com/ServiceLogin?hl=en")
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--output", help="Write JSON report here")
    args = parser.parse_args(argv)
    report = offline_report(args.profile)
    if args.live:
        report["live_signin"] = live_signin_probe(args.url, timeout_s=args.timeout)
    print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Wrote {output}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
