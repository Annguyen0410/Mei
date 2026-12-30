"""Probe the real QtWebEngine engine for web-platform compatibility facts.

This boots one off-the-record ``QWebEnginePage`` offline (network requests are
blocked by an interceptor) and asks the page what it actually supports:
``navigator.userAgentData``, MediaSource/codec playType, encrypted media
(Widevine/PlayReady requestMediaKeySystemAccess), WebAuthn/PublicKeyCredential,
File System Access, WebGPU, WebGL, storage, and a few CSS/Intl features.

It is a *diagnostic*, not a compatibility promise: a ``false`` or ``unsupported``
row is the engine's honest answer on this machine, and the report says so.
Widevine is proprietary and is not bundled with QtWebEngine; a failed EME probe
is expected, not a bug to spoof.

Usage (from the repository root)::

    python tools/compat_suite.py
    python tools/compat_suite.py --output docs/reports/compat.json

No page content is fetched from the network and no real profile is touched.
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

import litebrowser  # noqa: E402,F401  activates the Qt compatibility shim
from litebrowser.qt import QtCore, QtWidgets, QtWebEngineCore  # noqa: E402

PROBE_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>Mei compat probe</title></head>
<body><p>offline probe</p></body></html>"""

PROBE_JS = r"""
(async function () {
  const out = {};
  const uaData = navigator.userAgentData || null;
  out.user_agent = navigator.userAgent || "";
  out.ua_brands = uaData && Array.isArray(uaData.brands)
    ? uaData.brands.map((b) => b.brand + " " + b.version)
    : [];
  out.ua_mobile = uaData ? Boolean(uaData.mobile) : null;
  out.ua_platform = uaData ? uaData.platform : null;
  out.language = navigator.language || "";
  out.languages_count = Array.isArray(navigator.languages) ? navigator.languages.length : 0;
  out.hardware_concurrency = navigator.hardwareConcurrency || null;
  out.device_memory = typeof navigator.deviceMemory === "number" ? navigator.deviceMemory : null;
  out.online = Boolean(navigator.onLine);
  out.cookie_enabled = Boolean(navigator.cookieEnabled);
  out.secure_context = Boolean(window.isSecureContext);

  out.local_storage = (function () {
    try {
      localStorage.setItem("__mei_probe", "1");
      const ok = localStorage.getItem("__mei_probe") === "1";
      localStorage.removeItem("__mei_probe");
      return ok;
    } catch (error) {
      return false;
    }
  })();
  out.session_storage = (function () {
    try {
      sessionStorage.setItem("__mei_probe", "1");
      const ok = sessionStorage.getItem("__mei_probe") === "1";
      sessionStorage.removeItem("__mei_probe");
      return ok;
    } catch (error) {
      return false;
    }
  })();
  out.indexed_db = typeof indexedDB !== "undefined";
  out.service_worker = "serviceWorker" in navigator;
  out.cache_storage = typeof caches !== "undefined";

  const video = document.createElement("video");
  out.codecs = {
    h264: video.canPlayType('video/mp4; codecs="avc1.42E01E"') || "",
    aac: video.canPlayType('audio/mp4; codecs="mp4a.40.2"') || "",
    webm_vp9: video.canPlayType('video/webm; codecs="vp9"') || "",
    webm_vp8: video.canPlayType('video/webm; codecs="vp8"') || "",
    opus: video.canPlayType('audio/webm; codecs="opus"') || "",
    hevc: video.canPlayType('video/mp4; codecs="hvc1.1.6.L93.B0"') || "",
  };
  const mse = window.MediaSource || null;
  out.mse = {
    present: Boolean(mse),
    h264: mse && typeof mse.isTypeSupported === "function"
      ? mse.isTypeSupported('video/mp4; codecs="avc1.42E01E"') : false,
    vp9: mse && typeof mse.isTypeSupported === "function"
      ? mse.isTypeSupported('video/webm; codecs="vp9"') : false,
  };

  out.eme_api = Boolean(navigator.requestMediaKeySystemAccess) && typeof window.MediaKeys !== "undefined";
  async function probeKeySystem(system) {
    if (!navigator.requestMediaKeySystemAccess) return "api_missing";
    try {
      const config = [{
        initDataTypes: ["cenc"],
        videoCapabilities: [{ contentType: 'video/mp4; codecs="avc1.42E01E"' }],
        audioCapabilities: [{ contentType: 'audio/mp4; codecs="mp4a.40.2"' }],
      }];
      await navigator.requestMediaKeySystemAccess(system, config);
      return "supported";
    } catch (error) {
      return "unsupported: " + (error && (error.name || error.message) || "error");
    }
  }
  out.eme = {
    widevine: await probeKeySystem("com.widevine.alpha"),
    playready: await probeKeySystem("com.microsoft.playready"),
  };

  out.webauthn = {
    public_key_credential: typeof PublicKeyCredential !== "undefined",
    credentials_api: Boolean(navigator.credentials),
    platform_authenticator_available: null,
  };
  if (typeof PublicKeyCredential !== "undefined" && typeof PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable === "function") {
    try {
      out.webauthn.platform_authenticator_available =
        await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();
    } catch (error) {
      out.webauthn.platform_authenticator_available = false;
    }
  }
  try {
    out.webauthn.conditional_mediation_supported = Boolean(
      typeof PublicKeyCredential !== "undefined" &&
      PublicKeyCredential.isConditionalMediationAvailable &&
      await PublicKeyCredential.isConditionalMediationAvailable()
    );
  } catch (error) {
    out.webauthn.conditional_mediation_supported = false;
  }

  out.file_system_access = Boolean(window.showOpenFilePicker);
  out.web_share = Boolean(navigator.share);
  out.clipboard = Boolean(navigator.clipboard);
  out.payment_request = typeof window.PaymentRequest !== "undefined";
  out.webgpu = Boolean(navigator.gpu);
  out.webgl = (function () {
    try {
      const canvas = document.createElement("canvas");
      return Boolean(canvas.getContext("webgl2") || canvas.getContext("webgl"));
    } catch (error) {
      return false;
    }
  })();
  out.picture_in_picture = Boolean(document.pictureInPictureEnabled);
  out.fullscreen = Boolean(document.fullscreenEnabled);
  out.css = {
    has: Boolean(window.CSS && CSS.supports),
    grid: Boolean(window.CSS && CSS.supports && CSS.supports("display", "grid")),
    has_selector: Boolean(window.CSS && CSS.supports && CSS.supports("selector(:has(*))")),
    container_queries: Boolean(window.CSS && CSS.supports && CSS.supports("container-type", "inline-size")),
  };
  out.intl_segments = typeof Intl !== "undefined" && typeof Intl.Segmenter === "function";
  out.dark_mode_media = false;
  try {
    out.dark_mode_media = window.matchMedia && matchMedia("(prefers-color-scheme: dark)").media.indexOf("dark") >= 0;
  } catch (error) {
    out.dark_mode_media = false;
  }
  out.status = "ok";
  return out;
})()
"""


class _OfflineBlocker(QtWebEngineCore.QWebEngineUrlRequestInterceptor):
    def __init__(self, allowed_origin: str, parent=None):
        super().__init__(parent)
        self._allowed_origin = allowed_origin

    def interceptRequest(self, info):
        url = info.requestUrl()
        if url.scheme() in ("http", "https"):
            origin = f"{url.scheme()}://{url.host()}:{url.port()}"
            if origin != self._allowed_origin:
                info.block(True)


class _ProbeHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            body = PROBE_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        return


def collect(timeout_ms: int = 20000) -> dict:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["mei-compat-suite"])
    app.setQuitOnLastWindowClosed(False)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _ProbeHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    profile = QtWebEngineCore.QWebEngineProfile()
    blocker = _OfflineBlocker(origin, profile)
    profile.setUrlRequestInterceptor(blocker)
    page = QtWebEngineCore.QWebEnginePage(profile)
    result = {"ok": False, "facts": {}, "error": None}
    deadline = [time.monotonic() + timeout_ms / 1000.0]

    def finish_error(message):
        if result["ok"]:
            return
        result["error"] = message
        app.quit()

    poll = QtCore.QTimer()
    poll.setInterval(120)

    def read_probe():
        def got(value):
            if isinstance(value, str) and value:
                try:
                    parsed = json.loads(value)
                except ValueError:
                    parsed = None
                if isinstance(parsed, dict):
                    result["facts"] = parsed
                    result["ok"] = parsed.get("status") == "ok"
                    if not result["ok"]:
                        result["error"] = parsed.get("error") or "probe script did not return a complete result"
                    poll.stop()
                    app.quit()
                    return
            if time.monotonic() >= deadline[0]:
                poll.stop()
                finish_error("probe script did not finish before the timeout")
                return
            # Keep polling until the async probe stores its JSON on the page.

        page.runJavaScript("window.__meiCompatResult || ''", got)

    def probe():
        # Qt's runJavaScript does not await a returned Promise, so the async
        # probe publishes its JSON on window and the timer polls for it.
        page.runJavaScript(
            "(async function(){ return (" + PROBE_JS + "); })()"
            ".then(function(v){ window.__meiCompatResult = JSON.stringify(v); })"
            ".catch(function(e){ window.__meiCompatResult = JSON.stringify({status:'error', error:String(e && (e.message || e))}); });"
            "'started';"
        )
        poll.start()

    def on_loaded(ok):
        if not ok:
            finish_error("probe document failed to load")
            return
        QtCore.QTimer.singleShot(250, probe)

    page.loadFinished.connect(on_loaded)
    # Loopback HTTP is a potentially trustworthy origin in Chromium, so secure
    # context APIs (storage, WebAuthn, EME, clipboard) report their real state
    # instead of all being hidden behind an insecure about:blank document.
    page.setUrl(QtCore.QUrl(origin + "/"))

    poll.timeout.connect(read_probe)
    timer = QtCore.QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(lambda: finish_error(f"timed out after {timeout_ms} ms"))
    timer.start(timeout_ms)

    # Safety net for an environment where loadFinished never fires.
    guard = QtCore.QTimer()
    guard.setSingleShot(True)
    guard.timeout.connect(lambda: finish_error("page never signalled loadFinished"))
    guard.start(5000)

    app.exec()
    timer.stop()
    guard.stop()
    try:
        page.deleteLater()
        profile.deleteLater()
        app.processEvents()
    except Exception:
        pass
    try:
        server.shutdown()
        server.server_close()
    except Exception:
        pass
    return result


def format_report(result: dict) -> str:
    lines = ["Mei web-platform compatibility probe", "=" * 36]
    if not result.get("ok"):
        lines.append(f"Probe failed: {result.get('error') or 'unknown error'}")
        return "\n".join(lines)
    facts = result.get("facts", {})
    lines.append(f"User-Agent: {facts.get('user_agent', '')}")
    lines.append(f"UA brands: {', '.join(facts.get('ua_brands') or []) or '(none)'}")
    codecs = facts.get("codecs") or {}
    lines.append(
        "Codecs: H.264=%s AAC=%s VP9=%s VP8=%s Opus=%s HEVC=%s"
        % tuple(codecs.get(key) or "no" for key in ("h264", "aac", "webm_vp9", "webm_vp8", "opus", "hevc"))
    )
    eme = facts.get("eme") or {}
    lines.append(f"EME API: {facts.get('eme_api')} | Widevine: {eme.get('widevine')} | PlayReady: {eme.get('playready')}")
    webauthn = facts.get("webauthn") or {}
    lines.append(
        "WebAuthn: PublicKeyCredential=%s platform_authenticator=%s conditional=%s"
        % (
            webauthn.get("public_key_credential"),
            webauthn.get("platform_authenticator_available"),
            webauthn.get("conditional_mediation_supported"),
        )
    )
    lines.append(
        "Storage: localStorage=%s IndexedDB=%s ServiceWorker=%s CacheAPI=%s"
        % (
            facts.get("local_storage"),
            facts.get("indexed_db"),
            facts.get("service_worker"),
            facts.get("cache_storage"),
        )
    )
    lines.append(
        "Features: WebGL=%s WebGPU=%s FS Access=%s Web Share=%s Clipboard=%s PiP=%s"
        % (
            facts.get("webgl"),
            facts.get("webgpu"),
            facts.get("file_system_access"),
            facts.get("web_share"),
            facts.get("clipboard"),
            facts.get("picture_in_picture"),
        )
    )
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", help="Write the JSON report to this path")
    args = parser.parse_args(argv)
    result = collect()
    print(format_report(result), flush=True)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {output}", flush=True)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
