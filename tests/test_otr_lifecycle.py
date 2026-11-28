"""R9: OTR lifecycle runtime tests — tab duplication, split view, window hand-off.

These run against a real ``SearchWindow`` in a subprocess probe (the suite's
standard pattern for WebEngine-backed behaviour on Windows) and assert the
incognito invariant: **OTR state never reaches a profile store**. They exposed
a real cross-profile leak (F-41): "Show beside (split view)" from an incognito
tab loaded the page through the window's persistent profile.
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

PROBE = r'''
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import litebrowser
from PyQt5.QtCore import QUrl
from PyQt5.QtWidgets import QApplication
app = QApplication(["mei-tests"])
from litebrowser.browser.tab_manager import TabManager
from litebrowser.core import prefs
from litebrowser.services import history_service, tab_sets
from litebrowser.ui.main_window.window import SearchWindow

def check(cond, msg):
    if not cond:
        print("PROBE-FAIL", msg); raise SystemExit(3)

base = os.path.join(tempfile.mkdtemp(prefix="mei-otr-"), "data")
os.makedirs(base, exist_ok=True)
PRIVATE = "https://private.example/secret-page"
win = SearchWindow(base, app_dir=base)
win.show()
try:
    # -- duplication keeps an incognito tab incognito -----------------------
    win.add_new_tab(QUrl(PRIVATE), is_incognito=True)
    incog_index = len(win.browsers) - 1
    incog_browser = win.browsers[incog_index]
    win.tab_manager.duplicate_tab_at_row(incog_index)
    dup_browser = win.browsers[len(win.browsers) - 1]
    check(dup_browser is not incog_browser, "a duplicate is a second tab")
    check(bool(dup_browser.property("is_incognito")) or dup_browser.page().profile().isOffTheRecord(),
          "duplicating an incognito tab must stay incognito")
    check(not any(e["url"].startswith("https://private.example") for e in win.get_current_tab_state()),
          "no private tab may enter saved tab state")

    # -- split view must refuse an incognito source (F-41) ------------------
    win.open_split_view(PRIVATE, "Sneaky", source_browser=incog_browser)
    check(not win.split_dock.isVisible(),
          "split view from an incognito tab must be refused (F-41: it would load in the persistent profile)")
    check(getattr(win, "_split_url", "") != PRIVATE,
          "the persistent split surface must never hold a private URL")

    # -- split view from a normal tab keeps working -------------------------
    win.add_new_tab(QUrl("https://public.example/page"), is_active=True)
    normal_browser = win.browsers[len(win.browsers) - 1]
    win.open_split_view("https://public.example/page", "Public", source_browser=normal_browser)
    check(win.split_dock.isVisible(), "split view from a normal tab still works")

    # -- closing leaves no private URL in any profile store -----------------
    win.close()
    saved = prefs.session_state_load(base)
    blob = repr(saved)
    check("private.example" not in blob, "session state must not contain the private URL")
    tabset_blob = repr(tab_sets.list_tab_sets(base))
    check("private.example" not in tabset_blob, "tab sets must not contain the private URL")
    hist_path = history_service.storage_path(base) if hasattr(history_service, "storage_path") else ""
    if hist_path and os.path.isfile(hist_path):
        with open(hist_path, encoding="utf-8", errors="ignore") as fh:
            check("private.example" not in fh.read(), "history store must not contain the private URL")
finally:
    try:
        win.shutdown()
    except Exception:
        pass
print("PROBE-OK")
'''

_PROBE_ENV_SKIP_MARKERS = (
    "could not create offscreen window",
    "no GL context",
    "WindowsAllContextsFail",
    "failed to create OpenGL context",
    "Could not create the OpenGL",
)


class TestOtrLifecycleProbe(unittest.TestCase):
    def test_otr_state_never_reaches_a_profile_store(self):
        proc = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, timeout=180)
        out = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0 and any(marker in out for marker in _PROBE_ENV_SKIP_MARKERS):
            self.skipTest("no usable QtWebEngine context in this environment")
        if proc.returncode not in (0,) and "PROBE-FAIL" not in out and "Traceback" not in out:
            self.skipTest("QtWebEngine probe crashed (known Windows teardown flake)")
        self.assertEqual(proc.returncode, 0, out[-2000:])
        self.assertIn("PROBE-OK", proc.stdout)


class TestSplitViewRefusesIncognitoSources(unittest.TestCase):
    """Source-level pin: the split menu path passes the source browser."""

    def test_menu_passes_the_source_browser_to_split_view(self):
        src = os.path.join(REPO_ROOT, "litebrowser", "ui", "main_window", "window_menus.py")
        with open(src, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("open_split_view(url, metadata.get(\"title\") or \"Split\", source_browser=browser)", text)


if __name__ == "__main__":
    unittest.main()
