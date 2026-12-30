"""Inline translation, selection translation, media mini-player and fullscreen."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
import urllib.parse
from unittest import mock

from litebrowser.browser import browser_page
from litebrowser.core import prefs
from litebrowser.qt import QtWidgets
from litebrowser.services import translation_service
from litebrowser.ui.main_window.window_tools import (
    _format_media_time,
    _media_control_js,
    _parse_media_state,
)
from litebrowser.ui.main_window.window_webtools_mixins import WebToolsMixin, _split_edge_whitespace

NODE = shutil.which("node")
_QAPP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestTranslationService(unittest.TestCase):
    def test_batch_builds_url_and_parses_entries(self):
        seen = []

        def fake_fetch(url):
            seen.append(url)
            parsed = urllib.parse.urlparse(url)
            query = urllib.parse.parse_qs(parsed.query)
            self.assertEqual(query["client"], ["gtx"])
            self.assertEqual(query["tl"], ["en"])
            self.assertEqual(query["sl"], ["auto"])
            texts = query["q"]
            return json.dumps([[f"en:{text}", "en"] for text in texts]).encode("utf-8")

        out = translation_service.translate_batch(["Hello", "", "World"], fetcher=fake_fetch)
        self.assertEqual(out, ["en:Hello", "", "en:World"])
        self.assertEqual(len(seen), 1)

    def test_long_batches_are_split_by_count_and_chars(self):
        calls = []

        def fake_fetch(url):
            calls.append(url)
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            return json.dumps([[text.upper(), "en"] for text in query["q"]]).encode()

        texts = [f"word{i}" for i in range(45)]
        out = translation_service.translate_batch(texts, fetcher=fake_fetch)
        self.assertEqual(out, [text.upper() for text in texts])
        self.assertGreaterEqual(len(calls), 3)
        big = ["x" * 900, "y" * 900]
        calls.clear()
        translation_service.translate_batch(big, fetcher=fake_fetch)
        self.assertEqual(len(calls), 2, "a batch over MAX_BATCH_CHARS must split")

    def test_invalid_responses_and_oversized_segments_raise(self):
        with self.assertRaises(RuntimeError):
            translation_service.translate_batch(["a"], fetcher=lambda url: b"not json")
        with self.assertRaises(RuntimeError):
            translation_service.translate_batch(["a"], fetcher=lambda url: b"[]")
        with self.assertRaises(RuntimeError):
            translation_service.translate_batch(
                ["a"], fetcher=lambda url: json.dumps([{"nope": 1}]).encode()
            )
        with self.assertRaises(ValueError):
            translation_service.translate_batch(["x" * (translation_service.MAX_TEXT_CHARS + 1)])
        with self.assertRaises(ValueError):
            translation_service.translate_batch(["a"] * 201)
        self.assertEqual(translation_service.translate_text("", fetcher=lambda url: b"[]"), "")

    def test_timeout_is_forwarded_to_default_fetch(self):
        with mock.patch.object(translation_service, "_http_fetch", return_value=b'[["ok","en"]]') as fetch:
            translation_service.translate_batch(["a"], timeout=3.5)
        fetch.assert_called_once()
        self.assertEqual(fetch.call_args.args[1], 3.5)


class TestTranslationUiHelpers(unittest.TestCase):
    def test_split_edge_whitespace(self):
        self.assertEqual(_split_edge_whitespace("  Hello  "), ("  ", "Hello", "  "))
        self.assertEqual(_split_edge_whitespace("\n\tHi"), ("\n\t", "Hi", ""))
        self.assertEqual(_split_edge_whitespace("   "), ("   ", "", ""))
        self.assertEqual(_split_edge_whitespace(""), ("", "", ""))

    def test_prefs_roundtrip_for_inline_translation(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = prefs.ensure_profile_layout(os.path.join(tmp, "profile"))
            self.assertFalse(prefs.get_inline_translate_ack(base))
            self.assertEqual(prefs.get_translate_target_language(base), "en")
            prefs.set_inline_translate_ack(base, True)
            prefs.set_translate_target_language(base, "ja")
            self.assertTrue(prefs.get_inline_translate_ack(base))
            self.assertEqual(prefs.get_translate_target_language(base), "ja")

    def test_js_builders_avoid_html_injection_and_parse_under_node(self):
        collect = browser_page.build_inline_translate_collect_js()
        apply_js = browser_page.build_inline_translate_apply_js({"1": "</script><b>x</b>"})
        restore = browser_page.build_inline_translate_restore_js()
        sel_collect = browser_page.build_selection_translate_collect_js()
        bubble = browser_page.build_selection_translate_bubble_js(
            "</script><img src=x onerror=1>", "xin chào"
        )
        self.assertIn("__meiTrId", collect)
        self.assertIn("data-mei-tr-skip", collect)
        self.assertIn("__meiTrOrig", apply_js)
        self.assertNotIn("</script>", apply_js)
        self.assertIn("__meiTrActive = false", restore)
        self.assertIn("window.getSelection", sel_collect)
        self.assertIn("textContent", bubble)
        self.assertIn("role', 'dialog'", bubble)
        self.assertNotIn("innerHTML", bubble)
        if NODE:
            for index, source in enumerate((collect, apply_js, restore, sel_collect, bubble)):
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as handle:
                    handle.write(source)
                    path = handle.name
                try:
                    done = subprocess.run([NODE, "--check", path], capture_output=True, text=True, timeout=30)
                    self.assertEqual(done.returncode, 0, f"script {index}: {done.stderr}")
                finally:
                    os.unlink(path)

    def test_apply_inline_translation_preserves_edge_whitespace_and_dedupes(self):
        class _Host(WebToolsMixin):
            def __init__(self):
                self.flashed = []
                self.page = mock.Mock()

            def _flash_status(self, message):
                self.flashed.append(message)

        host = _Host()
        browser = mock.Mock()
        browser.page.return_value = host.page
        items = [
            {"id": "n1", "text": "  Hello "},
            {"id": "n2", "text": "Hello"},
            {"id": "n3", "text": "   "},
        ]
        WebToolsMixin._apply_inline_translation(host, browser, items, ["Hello"], ["Xin chào"])
        call_args = host.page.runJavaScript.call_args.args
        applied_js = call_args[0]
        self.assertIn("  Xin chào ", applied_js)
        self.assertIn('"n2"', applied_js)
        call_args[1](2)
        browser.setProperty.assert_called_with("translate_active", True)

    def test_consent_prompts_once_unless_private(self):
        class _Host(WebToolsMixin):
            def __init__(self, base):
                self.base_dir = base
                self.browser = mock.Mock()

            def current_browser(self):
                return self.browser

            def _flash_status(self, message):
                pass

        class _Profile:
            def __init__(self, private):
                self._private = private

            def isOffTheRecord(self):
                return self._private

        class _Page:
            def __init__(self, private):
                self._profile = _Profile(private)

            def profile(self):
                return self._profile

        class _Browser:
            def __init__(self, private):
                self._page = _Page(private)

            def page(self):
                return self._page

        with tempfile.TemporaryDirectory() as tmp:
            base = prefs.ensure_profile_layout(os.path.join(tmp, "profile"))
            host = _Host(base)
            host.browser = _Browser(False)
            with mock.patch(
                "litebrowser.ui.main_window.window_webtools_mixins.QMessageBox.question",
                return_value=QtWidgets.QMessageBox.Yes,
            ) as ask:
                self.assertTrue(WebToolsMixin._ensure_inline_translate_consent(host, host.browser))
                self.assertTrue(WebToolsMixin._ensure_inline_translate_consent(host, host.browser))
            self.assertEqual(ask.call_count, 1)
            self.assertTrue(prefs.get_inline_translate_ack(base))
        with tempfile.TemporaryDirectory() as tmp:
            private_base = prefs.ensure_profile_layout(os.path.join(tmp, "profile"))
            private_host = _Host(private_base)
            private_host.browser = _Browser(True)
            with mock.patch(
                "litebrowser.ui.main_window.window_webtools_mixins.QMessageBox.question",
                return_value=QtWidgets.QMessageBox.Yes,
            ):
                self.assertTrue(
                    WebToolsMixin._ensure_inline_translate_consent(private_host, private_host.browser)
                )
            self.assertFalse(
                prefs.get_inline_translate_ack(private_base),
                "a private tab must not persist the translation consent",
            )


class TestMediaMiniPlayerAndFullscreen(unittest.TestCase):
    def test_media_control_js_and_state_parsing(self):
        js = _media_control_js("toggle")
        self.assertIn("video,audio", js)
        self.assertIn("media.play()", js)
        self.assertIn("media.pause()", js)
        self.assertIn("seek_fraction", _media_control_js("seek_fraction", 0.5))
        state = _parse_media_state(json.dumps({
            "found": True,
            "paused": False,
            "muted": True,
            "currentTime": 65.2,
            "duration": 180.0,
            "title": "Clip",
        }))
        self.assertTrue(state["found"])
        self.assertFalse(state["paused"])
        self.assertTrue(state["muted"])
        self.assertEqual(_format_media_time(state["currentTime"]), "1:05")
        self.assertEqual(_format_media_time(state["duration"]), "3:00")
        self.assertEqual(_parse_media_state("not json")["found"], False)

    def test_mini_player_widget_updates_controls(self):
        class _Host:
            def __init__(self):
                self.actions = []

            def _media_action(self, action, value=None):
                self.actions.append((action, value))

            def _media_refresh_player(self, player):
                player.update_state({"found": False})

        from litebrowser.ui.main_window.window_tools import MediaMiniPlayer

        host = _Host()
        player = MediaMiniPlayer(host)
        try:
            player.update_state({
                "found": True,
                "paused": False,
                "muted": False,
                "currentTime": 30,
                "duration": 120,
                "title": "My song",
            })
            self.assertEqual(player.btn_play.text(), "⏸")
            self.assertEqual(player.lbl_time.text(), "0:30 / 2:00")
            self.assertEqual(player.lbl_title.text(), "My song")
            self.assertEqual(player.slider.value(), 250)
            player.btn_back.click()
            player.btn_fwd.click()
            self.assertEqual(host.actions, [("back", None), ("fwd", None)])
        finally:
            player.close()
            player.deleteLater()
            _QAPP.processEvents()

    def test_fullscreen_helper_restores_previous_window_state(self):
        class _Host(WebToolsMixin):
            def __init__(self):
                self.calls = []
                self.full = False
                self.maximized = True

            def showFullScreen(self):
                self.calls.append("fullscreen")
                self.full = True

            def showMaximized(self):
                self.calls.append("maximized")
                self.full = False
                self.maximized = True

            def showNormal(self):
                self.calls.append("normal")
                self.full = False
                self.maximized = False

            def isFullScreen(self):
                return self.full

            def isMaximized(self):
                return self.maximized

        host = _Host()
        WebToolsMixin.set_html_fullscreen(host, True)
        self.assertTrue(host.full)
        WebToolsMixin.set_html_fullscreen(host, False)
        self.assertEqual(host.calls, ["fullscreen", "maximized"])


if __name__ == "__main__":
    unittest.main()
