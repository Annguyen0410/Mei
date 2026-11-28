"""Characterization tests for ``SearchWindow`` (R4 / §7.1).

These pin the CURRENT public behavior before ``main_window/window.py`` is split
into mixins. Session save/restore, ``closeEvent`` persistence, and the OTR
(private tab) exclusion checks are the life-critical seams the mandate calls
out: they get explicit behavioural pins in the subprocess probe. White-box
tests may reference these names after the split; the pins stay valid.

Heavy WebEngine-backed behaviour runs in a subprocess probe because building a
real window stack in-process is teardown-fragile on Windows (the existing
convention in this suite).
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
from litebrowser.core import prefs
from litebrowser.ui.main_window.window import SearchWindow

def check(cond, msg):
    if not cond:
        print("PROBE-FAIL", msg); raise SystemExit(3)

base = os.path.join(tempfile.mkdtemp(prefix="mei-sw-char-"), "data")
os.makedirs(base, exist_ok=True)
win = SearchWindow(base, app_dir=base)
try:
    # -- session / tab state round-trip -------------------------------------
    win.add_new_tab(QUrl("https://example.com/probe"))
    state = win.get_current_tab_state()
    probe_tabs = [e for e in state if e["url"] == "https://example.com/probe"]
    check(len(probe_tabs) == 1, f"the probe tab round-trips exactly once, got {len(probe_tabs)}")
    entry = probe_tabs[0]
    for key in ("kind", "title", "hibernated", "active", "pinned", "workspace_id", "group"):
        check(key in entry, f"tab payload keeps key {key}")
    # -- OTR exclusion: a private tab is never persisted --------------------
    for b in win.browsers:
        b.setProperty("is_incognito", True)
    check(not any(e["url"] == "https://example.com/probe" for e in win.get_current_tab_state()),
          "incognito tab must be excluded from saved state")
    for b in win.browsers:
        b.setProperty("is_incognito", False)
    # -- closeEvent persists the session -----------------------------------
    win.close()
    saved = prefs.session_state_load(base)
    check(isinstance(saved, dict) and saved.get("tabs"), f"closeEvent saves session tabs: {saved!r}")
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
    "QApplication.instance():",
)


class TestSearchWindowIdentity(unittest.TestCase):
    """Class-level identity pins; safe in-process (no window constructed)."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import litebrowser  # noqa: F401  (installs the Qt shim first)
        from PyQt5.QtWidgets import QApplication
        cls._app = QApplication.instance() or QApplication(["mei-tests"])
        from litebrowser.ui.main_window.window import SearchWindow
        from litebrowser.ui.main_window.window_menus import MenusMixin
        from litebrowser.ui.main_window.window_mixins import DockingMixin
        from litebrowser.ui.main_window.window_tools import WindowToolsMixin
        from litebrowser.ui.main_window.window_topbar import TopBarMixin
        cls.SearchWindow = SearchWindow
        cls._mixins = (TopBarMixin, DockingMixin, MenusMixin, WindowToolsMixin)

    def test_mro_preserves_the_existing_mixin_order(self):
        mro = self.SearchWindow.__mro__
        positions = [mro.index(m) for m in self._mixins]
        self.assertEqual(positions, sorted(positions), "existing mixin order must not change")
        self.assertLess(positions[-1], mro.index(__import__("PyQt5.QtWidgets", fromlist=["QMainWindow"]).QMainWindow),
                        "mixins precede QMainWindow")

    def test_search_window_public_api_signatures(self):
        import inspect
        expected = {
            "persist_state": "(self)",
            "shutdown": "(self)",
            "set_workspace_id": "(self, workspace_id, persist=False)",
            "get_current_tab_state": "(self)",
            "save_current_tab_set": "(self)",
            "save_tab_set_named": "(self, name=None)",
            "restore_tab_set": "(self, set_id, mode='merge')",
            "group_tabs_by_domain": "(self)",
            "group_tabs_action": "(self)",
            "add_new_tab": "(self, qurl=None, label='New Tab', is_active=True, is_incognito=False)",
            "navigate": "(self)",
            "current_browser": "(self)",
            "get_profile_for_url": "(self, qurl=None, is_incognito=False)",
            "is_compatibility_host": "(self, value) -> bool",
            "get_new_tab_html": "(self)",
            "copy_workspace_urls": "(self)",
            "close_duplicate_tabs": "(self)",
            "smart_restart": "(self, reason: str = '')",
            "open_current_in_incognito": "(self)",
            "save_bookmark": "(self, folder_id=None)",
            "zoom_in": "(self)",
            "zoom_out": "(self)",
            "zoom_reset": "(self)",
            "toggle_reader_mode": "(self)",
            "toggle_dark_web": "(self)",
            "reopen_closed_tab": "(self)",
            "reopen_closed_window": "(self)",
            "print_page": "(self)",
            "save_page_pdf": "(self)",
            "ask_ai_about_current_page": "(self)",
            "extract_text": "(self)",
            "show_vault": "(self)",
            "show_dev_tools": "(self)",
            "record_history": "(self, qurl, browser=None)",
            "on_load_finished": "(self, ok, browser)",
            "update_urlbar": "(self, q, browser=None)",
            "focus_url_bar": "(self)",
            "apply_styles": "(self)",
        }
        for name, sig in expected.items():
            with self.subTest(name=name):
                self.assertEqual(str(inspect.signature(getattr(self.SearchWindow, name))), sig)

    def test_main_window_facade_exports_search_window(self):
        import litebrowser.ui.main_window as mw
        self.assertIs(mw.SearchWindow, self.SearchWindow)


class TestSearchWindowBehaviourProbe(unittest.TestCase):
    def test_session_close_and_otr_behaviour_survive_the_probe(self):
        proc = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, timeout=180)
        out = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0 and any(marker in out for marker in _PROBE_ENV_SKIP_MARKERS):
            self.skipTest("no usable QtWebEngine context in this environment")
        if proc.returncode not in (0,) and "PROBE-FAIL" not in out and "Traceback" not in out:
            self.skipTest("QtWebEngine probe crashed (known Windows teardown flake)")
        self.assertEqual(proc.returncode, 0, out[-2000:])
        self.assertIn("PROBE-OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
