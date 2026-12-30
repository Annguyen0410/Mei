"""Reader toggle, MHTML save, privacy prefs, adaptive hibernation and crash budget."""
import json
import os
import tempfile
import unittest

from litebrowser.browser import hibernation_policy
from litebrowser.browser.browser_page import build_reader_mode_js
from litebrowser.core import prefs
from litebrowser.services import extension_runtime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _source(relative):
    with open(os.path.join(ROOT, "litebrowser", relative), encoding="utf-8-sig") as handle:
        return handle.read()


class TestReaderModeJs(unittest.TestCase):
    def test_reader_on_injects_style_with_theme_colors(self):
        js = build_reader_mode_js(True, "#101010", "#f0f0f0")
        self.assertIn("mei-reader-style", js)
        self.assertIn("#101010", js)
        self.assertIn("#f0f0f0", js)
        self.assertIn("display:none !important", js)
        self.assertIn("max-width:760px", js)

    def test_reader_off_removes_the_style(self):
        js = build_reader_mode_js(False)
        self.assertIn("removeChild", js)
        self.assertNotIn("display:none", js)

    def test_colors_that_are_not_hex_fall_back_safely(self):
        js = build_reader_mode_js(True, "red; background:url(x)", "#fff")
        self.assertNotIn("url(x)", js)
        self.assertIn("#fbf7ef", js)

    def test_toggle_is_wired_and_restores(self):
        text = _source("ui/main_window/window_webtools_mixins.py")
        self.assertIn("build_reader_mode_js", text)
        self.assertIn('browser.setProperty("reader_active", active)', text)
        self.assertIn("Reader mode off", text)


class TestMhtmlSave(unittest.TestCase):
    def test_mhtml_save_uses_page_save_and_mime_format(self):
        text = _source("ui/main_window/window_webtools_mixins.py")
        self.assertIn("def save_page_mhtml(self)", text)
        self.assertIn("page.save(file_path", text)
        self.assertIn("MimeHtmlSaveFormat", text)
        self.assertIn("MHTML Archive", text)

    def test_menu_and_shortcut_and_hotkey_list_are_wired(self):
        self.assertIn("save_page_mhtml", _source("ui/main_window/window_menus.py"))
        self.assertIn('Ctrl+Alt+S', _source("ui/main_window/window.py"))
        self.assertIn("save_page_mhtml", _source("ui/main_window/window.py"))
        self.assertIn("MHTML", _source("ui/dialogs/hotkeys.py"))


class TestPrivacyPrefs(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))

    def tearDown(self):
        self._tmp.cleanup()

    def test_webrtc_public_only_defaults_on_and_roundtrips(self):
        self.assertTrue(prefs.get_webrtc_public_only(self.base))
        prefs.set_webrtc_public_only(self.base, False)
        self.assertFalse(prefs.get_webrtc_public_only(self.base))
        profile_src = _source("ui/main_window/window_profile_mixins.py")
        self.assertIn("WebRTCPublicInterfacesOnly", profile_src)
        self.assertIn("get_webrtc_public_only", profile_src)

    def test_spellcheck_pref_roundtrips_and_configures_profile(self):
        self.assertTrue(prefs.get_web_spellcheck_enabled(self.base))
        prefs.set_web_spellcheck_enabled(self.base, False)
        self.assertFalse(prefs.get_web_spellcheck_enabled(self.base))
        profile_src = _source("ui/main_window/window_profile_mixins.py")
        self.assertIn("setSpellCheckEnabled", profile_src)
        self.assertIn("setSpellCheckLanguages", profile_src)
        self.assertIn('["en-US"]', profile_src)
        privacy_src = _source("ui/dialogs/profiles_privacy.py")
        self.assertIn("chk_webrtc_public", privacy_src)
        self.assertIn("chk_spellcheck", privacy_src)

    def test_adaptive_hibernation_pref_defaults_off_and_roundtrips(self):
        self.assertFalse(prefs.get_adaptive_hibernation(self.base))
        prefs.set_adaptive_hibernation(self.base, True)
        self.assertTrue(prefs.get_adaptive_hibernation(self.base))
        self.assertIn("get_adaptive_hibernation", _source("browser/tab_manager.py"))


class TestAdaptiveHibernationPolicy(unittest.TestCase):
    def test_unlimited_and_unknown_rss_keep_the_limit(self):
        self.assertEqual(hibernation_policy.adaptive_live_tab_limit(99, 2000), 99)
        self.assertEqual(hibernation_policy.adaptive_live_tab_limit(6, None), 6)
        self.assertEqual(hibernation_policy.adaptive_live_tab_limit(6, "oops"), 6)

    def test_memory_pressure_trims_and_low_memory_expands(self):
        self.assertEqual(hibernation_policy.adaptive_live_tab_limit(6, 100), 8)
        self.assertEqual(hibernation_policy.adaptive_live_tab_limit(11, 100), 12)
        self.assertEqual(hibernation_policy.adaptive_live_tab_limit(6, 700), 5)
        self.assertEqual(hibernation_policy.adaptive_live_tab_limit(6, 1200), 4)
        self.assertEqual(hibernation_policy.adaptive_live_tab_limit(2, 1200), 2)
        self.assertEqual(hibernation_policy.adaptive_live_tab_limit(3, 700), 2)

    def test_rss_probe_returns_a_sane_value_or_none(self):
        rss = hibernation_policy.current_process_rss_mb()
        if rss is not None:
            self.assertGreaterEqual(rss, 0)


class TestCrashReloadBudget(unittest.TestCase):
    def test_first_crash_gets_one_reload(self):
        self.assertTrue(hibernation_policy.crash_reload_allowed(0, 1))
        self.assertFalse(hibernation_policy.crash_reload_allowed(1, 1))

    def test_crash_loop_stops_even_after_successful_reloads(self):
        self.assertFalse(hibernation_policy.crash_reload_allowed(0, 4))
        self.assertFalse(hibernation_policy.crash_reload_allowed(-1, 0))
        self.assertFalse(hibernation_policy.crash_reload_allowed(0, -1))

    def test_tab_manager_wires_crash_times_and_budget(self):
        src = _source("browser/tab_manager.py")
        self.assertIn("crash_reload_allowed", src)
        self.assertIn("crash_times", src)
        self.assertIn("crash loop detected", src)


class TestExtensionStorageCaptureChannel(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ext_dir = os.path.join(self._tmp.name, "Extensions")
        self.source = os.path.join(self._tmp.name, "src")
        os.makedirs(self.ext_dir)
        os.makedirs(self.source)
        with open(os.path.join(self.source, "manifest.json"), "w", encoding="utf-8") as handle:
            json.dump({"manifest_version": 3, "name": "Probe", "version": "1.0", "permissions": ["storage"]}, handle)
        extension_runtime.install_extension(self.ext_dir, self.source)

    def tearDown(self):
        self._tmp.cleanup()

    def test_capture_action_routes_storage_message_to_extension_file(self):
        from litebrowser.ui.main_window.window_webtools_mixins import WebToolsMixin

        class _Profile:
            def isOffTheRecord(self):
                return False

        class _Page:
            _mei_ext_token = "page-token"

            def profile(self):
                return _Profile()

        class _Host:
            ext_path = self.ext_dir
            _handle_extension_storage_message = WebToolsMixin._handle_extension_storage_message
            _on_page_capture_action = WebToolsMixin._on_page_capture_action

            def __init__(self):
                self.page = _Page()

            def sender(self):
                return self.page

        host = _Host()
        url = extension_runtime.build_storage_message_url(
            "probe", "page-token", "set", data=json.dumps({"seen": 42})
        )
        host._on_page_capture_action(url)
        self.assertEqual(extension_runtime.extension_storage(self.ext_dir, "probe"), {"seen": 42})

    def test_wrong_token_or_private_tab_does_not_write(self):
        from litebrowser.ui.main_window.window_webtools_mixins import WebToolsMixin

        class _Profile:
            def __init__(self, private):
                self.private = private

            def isOffTheRecord(self):
                return self.private

        class _Page:
            _mei_ext_token = "expected-token"

            def __init__(self, private=False):
                self.private = private

            def profile(self):
                return _Profile(self.private)

        class _Host:
            ext_path = self.ext_dir
            _handle_extension_storage_message = WebToolsMixin._handle_extension_storage_message

            def __init__(self, token, private=False):
                self.page = _Page(private)
                self.page._mei_ext_token = token

            def sender(self):
                return self.page

        bad = extension_runtime.build_storage_message_url(
            "probe", "wrong-token", "set", data=json.dumps({"x": 1})
        )
        self.assertFalse(_Host("expected-token")._handle_extension_storage_message(bad))
        good_url = extension_runtime.build_storage_message_url(
            "probe", "expected-token", "set", data=json.dumps({"x": 1})
        )
        self.assertFalse(_Host("expected-token", private=True)._handle_extension_storage_message(good_url))
        self.assertEqual(extension_runtime.extension_storage(self.ext_dir, "probe"), {})


if __name__ == "__main__":
    unittest.main()
