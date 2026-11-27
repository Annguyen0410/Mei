"""Browser-layer error surfacing (F-32): formerly silent failures now log.

Each test drives a failure that an `except ...: pass` used to hide and asserts
it leaves a trace through `core/log.py` without changing the fallback behavior.
"""
import logging
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

import pytest

import litebrowser  # noqa: F401  activates the Qt compatibility shim
from litebrowser.browser import adblock, browser_page
from litebrowser.ui.main_window import window_tools
from litebrowser.ui.shell import pages as shell_pages


class _Script:
    def __init__(self, name):
        self._name = name

    def name(self):
        return self._name

    def isNull(self):
        return False


class _Scripts:
    def __init__(self, existing, remove_error=None):
        self._existing = existing
        self._remove_error = remove_error

    def findScript(self, name):
        return self._existing if self._existing.name() == name else _Script("")

    def toList(self):
        return [self._existing]

    def remove(self, _script):
        if self._remove_error:
            raise self._remove_error


class _Profile:
    def __init__(self, scripts):
        self._scripts = scripts

    def scripts(self):
        return self._scripts


@contextmanager
def _capture(caplog, logger):
    logger.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.DEBUG, logger=logger.name):
            yield
    finally:
        logger.removeHandler(caplog.handler)


def test_removing_a_page_policy_script_failure_is_logged(caplog):
    profile = _Profile(_Scripts(_Script(browser_page._FORCED_DARK_SCRIPT_NAME), RuntimeError("gone")))
    with _capture(caplog, browser_page._log):
        browser_page.ensure_forced_dark_script(profile, False)
    assert "could not remove the forced-dark script" in caplog.text


def test_unreadable_page_policy_pref_is_logged(caplog):
    profile = _Profile(_Scripts(_Script("")))
    with _capture(caplog, browser_page._log), mock.patch(
        "litebrowser.core.prefs.effective_force_dark_web", side_effect=OSError("locked")
    ):
        # No script object exists, so this only exercises the pref fallback.
        browser_page.ensure_forced_dark_script(profile, None, base_dir="profile")
    assert "forced-dark pref unreadable" in caplog.text


def test_filter_cache_temp_cleanup_failure_is_logged(caplog, tmp_path):
    target = str(tmp_path / "cache.txt")
    with _capture(caplog, adblock._log), mock.patch.object(
        adblock.os, "replace", side_effect=OSError("disk full")
    ), mock.patch.object(adblock.os, "remove", side_effect=PermissionError("locked")):
        with pytest.raises(OSError):
            adblock._atomic_write_text(target, "body")
    assert "could not remove filter-cache temp" in caplog.text


def test_privacy_pref_reload_failure_is_logged_and_keeps_settings(caplog):
    blocker = SimpleNamespace(_base_dir="profile")
    blocker.strip_client_hints = True
    with _capture(caplog, adblock._log), mock.patch(
        "litebrowser.core.prefs.get_strip_client_hints", side_effect=OSError("locked")
    ):
        adblock.TrackingBlocker._reload_privacy_prefs(blocker)
    assert "could not reload privacy prefs" in caplog.text
    assert blocker.strip_client_hints is True, "a failed reload must not reset loaded settings"


def test_background_relay_failure_is_logged_not_swallowed(caplog):
    relay = window_tools._WorkerRelay()
    with _capture(caplog, window_tools._log):
        relay._exec(lambda: 1 / 0)
    assert "background task on the GUI thread failed" in caplog.text
    assert "ZeroDivisionError" in caplog.text, "the failure type is named even when the message is arbitrary"
    relay.deleteLater()


def test_ui_version_probe_failure_is_logged(caplog):
    # sys.modules[name] = None makes `from litebrowser.qt import ...` raise
    # ImportError, exercising the diagnostics fallback without breaking Qt.
    import sys

    with _capture(caplog, shell_pages._log), mock.patch.dict(sys.modules, {"litebrowser.qt": None}):
        info = shell_pages._ui_versions()
    assert info == {}
    assert "could not report the Qt binding version" in caplog.text
    assert "could not report the Chromium version" in caplog.text
