"""Real-site compatibility matrix for Mei's QtWebEngine.

Loads a list of public URLs in an off-the-record QtWebEngine page (offscreen,
no real profile touched), waits for loadFinished or a timeout, then records a
small set of page facts (title, readyState, body size, media/EME/WebAuthn API
presence).  It is a smoke matrix, not WebPlatformTests: each row is evidence
from this machine and network, and failures are reported as failures.

Usage (from the repository root)::

    python tools/site_matrix.py
    python tools/site_matrix.py --urls https://example.com,https://github.com
    python tools/site_matrix.py --urls-file tools/sites.txt --timeout 25 --output docs/reports/site-matrix.json

Offline/deterministic helper functions (``normalize_sites``, ``summarize``,
``render_markdown``) are covered by unit tests; running the CLI touches the
network on purpose.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DEFAULT_SITES = (
    "https://example.com",
    "https://en.wikipedia.org/wiki/Web_browser",
    "https://github.com",
    "https://www.youtube.com",
    "https://accounts.google.com",
    "https://www.netflix.com",
)

PROBE_JS = r"""
(function () {
  try {
    var video = document.createElement('video');
    return JSON.stringify({
      title: document.title || '',
      readyState: document.readyState || '',
      bodyChars: document.body ? (document.body.innerText || '').length : 0,
      forms: document.forms ? document.forms.length : 0,
      mediaElements: document.querySelectorAll('video,audio').length,
      h264: video.canPlayType('video/mp4; codecs="avc1.42E01E"') || '',
      widevineApi: Boolean(navigator.requestMediaKeySystemAccess && window.MediaKeys),
      webauthnApi: typeof PublicKeyCredential !== 'undefined',
      secureContext: Boolean(window.isSecureContext),
      serviceWorker: 'serviceWorker' in navigator,
      pictureInPicture: Boolean(document.pictureInPictureEnabled),
      pdfViewer: Boolean(navigator.pdfViewerEnabled),
      viewport: {w: window.innerWidth || 0, h: window.innerHeight || 0}
    });
  } catch (e) {
    return JSON.stringify({error: String(e && (e.message || e))});
  }
})();
"""


def normalize_sites(values) -> list[str]:
    """Clean a list/file of URLs: http(s) only, dedupe, keep order."""
    seen = set()
    out: list[str] = []
    if isinstance(values, str):
        values = values.replace(",", "\n").splitlines()
    for raw in values or []:
        text = str(raw or "").strip()
        if not text or text.startswith("#"):
            continue
        if not text.lower().startswith(("http://", "https://")):
            text = "https://" + text.lstrip("/")
        if text in seen:
            continue
        seen.add(text)
        out.append(text)
    return out


def summarize(results: list[dict]) -> dict:
    """Count statuses and collect failed URLs for a matrix report."""
    counts = {"loaded": 0, "timeout": 0, "error": 0}
    failed = []
    for row in results or []:
        status = str(row.get("status") or "error")
        if status not in counts:
            status = "error"
        counts[status] += 1
        if status != "loaded":
            failed.append({
                "url": row.get("url", ""),
                "status": status,
                "error": row.get("error", ""),
            })
    return {
        "total": len(results or []),
        "counts": counts,
        "failed": failed,
    }


def render_markdown(report: dict) -> str:
    """Render a compact Markdown table for issues/PR evidence."""
    rows = report.get("results", []) or []
    lines = [
        "# Mei site compatibility matrix",
        "",
        f"Generated: {report.get('generated_at', '')}",
        f"Engine: QtWebEngine {report.get('engine', {}).get('qtwebengine', '?')} "
        f"(Chromium {report.get('engine', {}).get('chromium', '?')})",
        "",
        "| Site | Status | Title | Body chars | Media | H.264 | EME API | WebAuthn API | PiP |",
        "|---|---|---|---:|---:|---|---|---|---|",
    ]
    for row in rows:
        facts = row.get("facts") or {}
        title = str(facts.get("title") or "").replace("|", "\\|")[:60]
        lines.append(
            "| {url} | {status} | {title} | {body} | {media} | {h264} | {eme} | {wa} | {pip} |".format(
                url=row.get("url", ""),
                status=row.get("status", ""),
                title=title,
                body=facts.get("bodyChars", ""),
                media=facts.get("mediaElements", ""),
                h264=("yes" if facts.get("h264") else "no") if facts else "",
                eme=("yes" if facts.get("widevineApi") else "no") if facts else "",
                wa=("yes" if facts.get("webauthnApi") else "no") if facts else "",
                pip=("yes" if facts.get("pictureInPicture") else "no") if facts else "",
            )
        )
    summary = report.get("summary") or summarize(rows)
    lines.extend([
        "",
        f"Summary: {summary.get('counts', {}).get('loaded', 0)}/{summary.get('total', 0)} loaded; "
        f"timeouts {summary.get('counts', {}).get('timeout', 0)}; "
        f"errors {summary.get('counts', {}).get('error', 0)}.",
        "",
    ])
    return "\n".join(lines)


def _engine_versions() -> dict:
    from litebrowser.browser.engine_identity import chromium_version
    from litebrowser.qt import QtWebEngineCore

    try:
        _major, full = chromium_version()
    except Exception:
        full = ""
    try:
        ask = getattr(QtWebEngineCore, "qWebEngineVersion", None)
        webengine = str(ask() or "") if callable(ask) else ""
    except Exception:
        webengine = ""
    return {"qtwebengine": webengine, "chromium": full}


def probe_site(app, profile, url: str, timeout_s: float = 20.0) -> dict:
    """Load one URL and return status + facts; never raises on network errors."""
    from litebrowser.qt import QtCore, QtWebEngineCore

    page = QtWebEngineCore.QWebEnginePage(profile)
    loop = QtCore.QEventLoop()
    state = {"done": False, "ok": False, "status": "error", "error": ""}

    def finish(status: str, ok: bool = False, error: str = ""):
        if state["done"]:
            return
        state["done"] = True
        state["status"] = status
        state["ok"] = ok
        state["error"] = error
        loop.quit()

    def on_loaded(ok):
        finish("loaded" if ok else "error", bool(ok), "" if ok else "loadFinished(false)")

    timer = QtCore.QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(lambda: finish("timeout", False, "timeout"))
    page.loadFinished.connect(on_loaded)
    timer.start(int(max(1.0, timeout_s) * 1000))
    page.setUrl(QtCore.QUrl(url))
    loop.exec()
    timer.stop()
    row = {
        "url": url,
        "status": state["status"],
        "error": state["error"],
        "facts": {},
    }
    if state["status"] == "loaded":
        probe_loop = QtCore.QEventLoop()
        holder = {}

        def got(raw):
            holder["raw"] = raw
            probe_loop.quit()

        QtCore.QTimer.singleShot(400, lambda: page.runJavaScript(PROBE_JS, got))
        guard = QtCore.QTimer()
        guard.setSingleShot(True)
        guard.timeout.connect(probe_loop.quit)
        guard.start(4000)
        probe_loop.exec()
        guard.stop()
        try:
            row["facts"] = json.loads(holder.get("raw") or "{}")
        except (TypeError, ValueError):
            row["facts"] = {"error": "unreadable probe result"}
    try:
        page.deleteLater()
    except Exception:
        pass
    return row


def run_matrix(urls: list[str], timeout_s: float = 20.0) -> dict:
    from litebrowser.qt import QtWidgets, QtWebEngineCore

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["mei-site-matrix"])
    app.setQuitOnLastWindowClosed(False)
    profile = QtWebEngineCore.QWebEngineProfile()
    results = []
    for url in urls:
        started = time.monotonic()
        row = probe_site(app, profile, url, timeout_s)
        row["elapsed_s"] = round(time.monotonic() - started, 2)
        results.append(row)
        print(f"{row['status']:7s} {row['url']} ({row['elapsed_s']}s)", flush=True)
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "engine": _engine_versions(),
        "results": results,
        "summary": summarize(results),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--urls", help="Comma/newline separated URLs")
    parser.add_argument("--urls-file", help="Text file of URLs (one per line)")
    parser.add_argument("--timeout", type=float, default=20.0, help="Per-site timeout in seconds")
    parser.add_argument("--output", help="Write the JSON report here")
    parser.add_argument("--markdown", help="Write a Markdown report here")
    args = parser.parse_args(argv)
    raw = []
    if args.urls_file:
        raw.extend(Path(args.urls_file).read_text(encoding="utf-8").splitlines())
    if args.urls:
        raw.extend(args.urls.replace(",", "\n").splitlines())
    urls = normalize_sites(raw) if raw else list(DEFAULT_SITES)
    report = run_matrix(urls, timeout_s=args.timeout)
    print(render_markdown(report), flush=True)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Wrote {output}", flush=True)
    if args.markdown:
        markdown = Path(args.markdown)
        markdown.parent.mkdir(parents=True, exist_ok=True)
        markdown.write_text(render_markdown(report), encoding="utf-8")
        print(f"Wrote {markdown}", flush=True)
    return 0 if report["summary"]["counts"]["error"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
