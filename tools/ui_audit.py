"""Offline UI audit: screenshot every Mei workspace and report layout overflow.

The product QA harness (``tools/product_qa.py``) proves behaviour; this one is
the design loop: boot a real ``AppShell`` on a disposable profile, paint each
workspace at desktop widths, save PNGs and print any page whose scroll content
is wider than its viewport.  No request ever leaves the machine, and no real
profile is read.

Usage (from the repository root)::

    .venv/Scripts/python.exe tools/ui_audit.py baseline
    .venv/Scripts/python.exe tools/ui_audit.py after

Images land in ``docs/reports/ui-audit/<label>/`` together with a
``gallery.html`` the Preview panel can open directly.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu --no-sandbox"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import litebrowser  # noqa: E402,F401  activates the Qt compatibility shim
from litebrowser.qt import QtCore, QtGui, QtWidgets, QtWebEngineCore  # noqa: E402
from litebrowser.core import prefs  # noqa: E402
from litebrowser.services import (  # noqa: E402
    life_service,
    personal_plan,
    personal_service,
    security,
)
from litebrowser.ui.app_shell import AppShell  # noqa: E402

# Every surface the master brief names, in shell order.
PAGES = (
    ("home", None),
    ("browser", None),
    ("history", None),
    ("ai", None),
    ("library", None),
    ("settings", None),
    ("overview", "overview"),
    ("notes", "notes"),
    ("plan", "plan"),
    ("tasks", "tasks"),
    ("review", "review"),
    ("calendar", "calendar"),
    ("boards", "boards"),
    ("files", "files"),
    ("sites", "sites"),
)
SIZES = ((1600, 980), (1200, 800), (900, 720))


class OfflineOnly(QtWebEngineCore.QWebEngineUrlRequestInterceptor):
    """Fail closed: the audit never renders a remote page."""

    def interceptRequest(self, info):
        if info.requestUrl().scheme() in ("http", "https"):
            info.block(True)


def _install_offline(shell):
    blockers = []
    for profile in shell.findChildren(QtWebEngineCore.QWebEngineProfile):
        blocker = OfflineOnly(profile)
        profile.setUrlRequestInterceptor(blocker)
        blockers.append(blocker)
    return blockers


def _seed_profile(base):
    """Genuine records through the real services (never fake widget text)."""
    personal_service.create_note(base, "Reading notes", "# Reading\n\nA quiet page for the chapter on attention.")
    life_service.add_task(base, "Finish the attention chapter")
    life_service.add_task(base, "Reply to the seminar thread")
    life_service.add_saved_page(base, "The Quiet Web", "https://example.org/quiet-web")
    life_service.add_board(base, "Creative workspace")
    personal_plan.create_item(base, "Skim the lecture slides", duration_minutes=25)


def _local_page(temp):
    page = Path(temp) / "local-audit.html"
    page.write_text(
        "<!doctype html><title>Local audit page</title>"
        "<body style='margin:0;background:#111;color:#eee;font:20px sans-serif'>"
        "<h1 style='padding:40px'>Local audit page</h1></body>",
        encoding="utf-8",
    )
    return page


def _current_page(shell):
    widget = shell.stack.currentWidget()
    for attr in ("personal_page", "settings_page", "library_page", "history_page"):
        candidate = getattr(shell, attr, None)
        if candidate is widget:
            return candidate
    return widget


def _overflow(page_widget):
    """Worst horizontal overflow among the page's visible scroll areas (0 = clean)."""
    worst = 0
    for area in page_widget.findChildren(QtWidgets.QScrollArea):
        inner = area.widget()
        if inner is None or not area.isVisible() or area.viewport().width() <= 0:
            continue
        worst = max(worst, inner.width() - area.viewport().width())
    return worst


def _capture(shell, app, output, width, tag, records, only=None):
    shell.resize(width, 980 if width == 1600 else (800 if width == 1200 else 720))
    app.processEvents()
    for name, sub in PAGES:
        if only and name not in only:
            continue
        print(f"CAPTURE {sub or name} @{width}", flush=True)
        shell.nav_buttons["personal" if sub else name].click()
        if sub:
            shell.personal_page._switch_page(sub)
        _pump(app, 0.8 if name == "browser" else 0.35)
        page = _current_page(shell)
        image = shell.grab()
        if name == "browser":
            # QWidget.grab can miss the native WebEngine child; compose its own grab.
            browser = shell.browser_page
            try:
                child = browser.current_browser()
                painter = QtGui.QPainter(image)
                painter.drawPixmap(child.mapTo(shell, QtCore.QPoint(0, 0)), child.grab())
                painter.end()
            except Exception as exc:  # noqa: BLE001 - evidence capture is best effort
                print(f"NOTE browser child grab failed: {exc}", flush=True)
        overlap = _overflow(page)
        filename = f"{sub or name}-{width}{tag}.png"
        image.save(str(output / filename))
        records.append({"page": sub or name, "width": width, "tag": tag, "file": filename, "overflow": overlap})
        if overlap > 2:
            print(f"WARN overflow {sub or name} @{width}: content is {overlap}px wider than the viewport", flush=True)


def _pump(app, seconds=0.3):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        app.processEvents()
        time.sleep(0.01)


def _gallery(output, records, label):
    rows = []
    for item in records:
        rows.append(
            f'<figure><figcaption>{item["page"]} · {item["width"]}px'
            f'{" · overflow +" + str(item["overflow"]) + "px" if item["overflow"] > 2 else ""}'
            f'</figcaption><img src="{item["file"]}" alt="{item["page"]} {item["width"]}"></figure>'
        )
    html = """<!doctype html><meta charset="utf-8"><title>Mei UI audit — %(label)s</title>
<style>
body{margin:0;padding:28px;background:#F7F3EA;color:#302D27;font:14px "Segoe UI",Arial,sans-serif}
h1{font:600 26px Georgia,serif;margin:0 0 6px}
p.meta{color:#6B6459;margin:0 0 22px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:22px}
figure{margin:0;background:#FCF9F2;border:1px solid #E3DACA;border-radius:14px;padding:10px}
figcaption{font-size:12px;color:#6B6459;margin:2px 4px 8px}
img{width:100%%;display:block;border:1px solid #EFE8DB;border-radius:10px}
</style>
<h1>Mei UI audit — %(label)s</h1>
<p class="meta">%(count)d screenshots · standard light palette · nothing loaded from the network</p>
<div class="grid">%(rows)s</div>
""" % {"label": label, "count": len(records), "rows": "\n".join(rows)}
    (output / "gallery.html").write_text(html, encoding="utf-8")


def _run(app, base, temp, output, tag, records, widths, local_page, only=None):
    with (
        mock.patch.object(AppShell, "_startup_update_check"),
        mock.patch.object(AppShell, "_init_tray"),
        mock.patch.object(AppShell, "_init_global_hotkey"),
        # No passcode on the audit profile: private pages are readable, and the
        # setup prompt (a modal exec that would block a headless run) is skipped.
        mock.patch.object(security, "ensure_unlocked", return_value=True),
    ):
        shell = AppShell(base, app_dir=temp, window_slot="secondary")
        _install_offline(shell)
        shell.show()
        _pump(app, 1.0)
        shell.browser_page.add_new_tab(QtCore.QUrl.fromLocalFile(str(local_page)), "Local audit page")
        _pump(app, 1.2)
        for width in widths:
            _capture(shell, app, output, width, tag, records, only)
        shell.close()
        shell.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        _pump(app, 0.3)


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "after"
    only = None
    for arg in sys.argv[2:]:
        if arg.startswith("--only="):
            only = {part.strip() for part in arg.split("=", 1)[1].split(",") if part.strip()}
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["mei-ui-audit"])
    app.setQuitOnLastWindowClosed(False)
    font = QtGui.QFont("Segoe UI", 10)
    font.setFamilies(["Segoe UI", "Segoe UI Symbol", "Segoe UI Emoji", "Arial"])
    app.setFont(font)
    output = ROOT / "docs" / "reports" / "ui-audit" / label
    output.mkdir(parents=True, exist_ok=True)
    records = []
    with tempfile.TemporaryDirectory(prefix="mei-ui-audit-", ignore_cleanup_errors=True) as temp:
        local_page = _local_page(temp)
        empty_base = prefs.ensure_profile_layout(str(Path(temp) / "empty"))
        prefs.save_pref(empty_base, "onboarding_done", True)
        prefs.set_auto_theme(empty_base, False)
        _run(app, empty_base, temp, output, "", records, [width for width, _h in SIZES], local_page, only)

        filled_base = prefs.ensure_profile_layout(str(Path(temp) / "filled"))
        prefs.save_pref(filled_base, "onboarding_done", True)
        prefs.set_auto_theme(filled_base, False)
        _seed_profile(filled_base)
        _run(app, filled_base, temp, output, "-filled", records, [1600], local_page, only)
    _gallery(output, records, label)
    (output / "geometry.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    problems = [row for row in records if row["overflow"] > 2]
    print(f"SUMMARY {len(records)} screenshots · {len(problems)} overflow warnings", flush=True)
    for row in problems:
        print(f"OVERFLOW {row['page']} @{row['width']}: +{row['overflow']}px", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
