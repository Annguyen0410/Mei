"""Characterization tests for ``litebrowser/ui/app_shell.py`` (R4 protocol §7.1).

Written BEFORE any app_shell decomposition. They pin the shell's public
identity: the signal surface and the public method signatures in-process, and
two runtime behaviours (background work reporting back through the signal,
workspace switching refusing unknown names) in a subprocess probe.

The probe runs out of process on purpose — building a full AppShell brings up
QtWebEngine, whose teardown races the interpreter exit and segfaults the
pytest process (the palette probe in ``test_textselect_palette_sites`` made
the same call).
"""
import inspect
import os
import subprocess
import sys
import textwrap
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401  activates the Qt compatibility shim

from litebrowser.ui.app_shell import AppShell

SIGNALS = (
    "update_checked",
    "update_progress",
    "update_downloaded",
    "sync_finished",
    "monitor_checked",
    "scheduled_backup_done",
    "background_done",
)

SIGNATURES = {
    "toggle_insights": "(self)",
    "refresh_shell": "(self, force_deep: bool = False)",
    "system_notify": "(self, title: str, message: str)",
    "run_in_background": "(self, work, on_done=None)",
    "open_release_page": "(self, url: str | None = None)",
    "run_update_check": "(self, manual: bool = False)",
    "install_available_update": "(self)",
    "set_sleeping_tabs": "(self, titles)",
    "switch_workspace": "(self, name: str) -> bool",
    "current_browser_widget": "(self)",
    "quick_task_dialog": "(self)",
    "open_quick_capture": "(self)",
    "handle_omnibar": "(self)",
    "open_library_item": "(self, data: dict)",
    "open_flow_step": "(self, action: dict)",
    "ask_ai_from_shell": "(self, scope: str = 'current', question: str | None = None)",
    "persist_state": "(self) -> bool",
    "shutdown": "(self)",
    "quit_application": "(self)",
}


class TestShellIdentity(unittest.TestCase):
    """No instance needed: the public surface is visible on the class."""

    def test_every_signal_keeps_its_name(self):
        for name in SIGNALS:
            with self.subTest(signal=name):
                self.assertTrue(hasattr(AppShell, name), name)

    def test_public_method_signatures_are_unchanged(self):
        for name, signature in SIGNATURES.items():
            with self.subTest(method=name):
                self.assertEqual(str(inspect.signature(getattr(AppShell, name))), signature)


class TestShellBehaviour(unittest.TestCase):
    """Runtime behaviours, via the subprocess probe shape the palette test uses."""

    _PROBE = textwrap.dedent(
        """
        import os, sys, tempfile, time
        from unittest import mock
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import litebrowser
        from PyQt5.QtWidgets import QApplication

        app = QApplication(["mei-tests"])
        from litebrowser.core import prefs
        from litebrowser.ui.app_shell import AppShell

        tmp = tempfile.mkdtemp(prefix="mei_appshell_probe_")
        base = prefs.ensure_profile_layout(os.path.join(tmp, "profile"))
        prefs.save_pref(base, "onboarding_done", True)
        with mock.patch.object(AppShell, "_startup_update_check"), mock.patch.object(
            AppShell, "_init_tray"
        ), mock.patch.object(AppShell, "_init_global_hotkey"):
            shell = AppShell(base, app_dir=tmp, window_slot="secondary")

        # run_in_background reports back through the background_done signal.
        seen = []
        future = shell.run_in_background(lambda: 41 + 1, on_done=lambda done: seen.append(done.result()))
        assert future.result(timeout=10) == 42
        deadline = time.monotonic() + 10
        while not seen and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert seen == [42], "on_done must arrive back on the GUI thread"

        # Unknown workspace names are refused, never raised.
        assert shell.switch_workspace("definitely-not-a-workspace") is False

        print("ALL_OK")
        """
    )

    def test_shell_behaviours_survive_the_probe(self):
        proc = subprocess.run(
            [sys.executable, "-c", self._PROBE],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=os.getcwd(),
        )
        # QtWebEngine needs a real GL context: without one the probe dies with
        # an access violation before any of our code runs — an environment
        # failure, not a regression.
        gl_failures = (-1073741819, 3221225477, -1073741795, 3221225595)
        gl_signature = ("Failed to create GLES", "ContextResult::kFatalFailure", "gpu_channel")
        if proc.returncode != 0 and (
            proc.returncode in gl_failures or any(sig in proc.stderr for sig in gl_signature)
        ):
            self.skipTest("no GL context for QtWebEngine here: %s" % proc.stderr.strip()[-160:])
        self.assertEqual(proc.returncode, 0, msg="probe failed:\n%s\n%s" % (proc.stdout, proc.stderr))
        self.assertIn("ALL_OK", proc.stdout)
