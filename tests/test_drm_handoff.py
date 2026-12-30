"""DRM/EME failure detection: observer script, capture action, and handoff."""
from __future__ import annotations

import unittest
from unittest import mock

from litebrowser.browser.browser_page import build_drm_watch_js
from litebrowser.qt import QtWidgets
from litebrowser.services import highlight_service
from litebrowser.ui.main_window.window_webtools_mixins import WebToolsMixin


class TestDrmWatcherScript(unittest.TestCase):
    def test_script_observes_eme_without_spoofing_apis(self):
        js = build_drm_watch_js()
        self.assertIn("addEventListener('encrypted'", js)
        self.assertIn("mediaKeys", js)
        self.assertIn("mei-capture://drm", js)
        self.assertIn("window.top !== window", js)
        self.assertNotIn("navigator", js)
        self.assertNotIn("requestMediaKeySystemAccess", js)
        self.assertNotIn("Widevine", js)

    def test_drm_capture_action_is_parsed(self):
        parsed = highlight_service.parse_capture_action(
            "mei-capture://drm?reason=eme-encrypted&text=blocked&title=Movie&url=https%3A%2F%2Fexample.com%2Fwatch"
        )
        self.assertEqual(parsed.get("action"), "drm")
        self.assertEqual(parsed.get("url"), "https://example.com/watch")
        self.assertEqual(parsed.get("title"), "Movie")
        self.assertTrue(parsed.get("text"))
        self.assertEqual(highlight_service.parse_capture_action("mei-capture://drm")["action"], "drm")

    def test_unknown_capture_action_is_still_rejected(self):
        self.assertEqual(highlight_service.parse_capture_action("mei-capture://delete?text=x"), {})


class _DrmHost(WebToolsMixin):
    def __init__(self):
        self.flashed = []
        self.opened = []
        self._drm_notified_urls = set()

    def current_browser(self):
        return None

    def _flash_status(self, message):
        self.flashed.append(message)

    def open_url_in_external_browser(self, url):
        self.opened.append(url)


class TestDrmHandoff(unittest.TestCase):
    def test_handler_offers_external_browser_once_per_url(self):
        host = _DrmHost()
        with mock.patch(
            "litebrowser.ui.main_window.window_webtools_mixins.QMessageBox.question",
            return_value=QtWidgets.QMessageBox.Yes,
        ) as ask:
            WebToolsMixin._on_page_capture_action(
                host,
                "mei-capture://drm?reason=eme-encrypted&text=blocked&title=Movie&url=https%3A%2F%2Fexample.com%2Fwatch",
            )
            WebToolsMixin._on_page_capture_action(
                host,
                "mei-capture://drm?reason=eme-encrypted&text=blocked&title=Movie&url=https%3A%2F%2Fexample.com%2Fwatch",
            )
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(host.opened, ["https://example.com/watch"])
        self.assertTrue(any("DRM" in line for line in host.flashed))

    def test_declining_the_prompt_does_not_open_anything(self):
        host = _DrmHost()
        with mock.patch(
            "litebrowser.ui.main_window.window_webtools_mixins.QMessageBox.question",
            return_value=QtWidgets.QMessageBox.No,
        ):
            WebToolsMixin._offer_drm_handoff(host, "https://example.com/video", "Video")
        self.assertEqual(host.opened, [])
        self.assertEqual(len(host.flashed), 1)

    def test_non_http_urls_are_ignored(self):
        host = _DrmHost()
        with mock.patch(
            "litebrowser.ui.main_window.window_webtools_mixins.QMessageBox.question"
        ) as ask:
            WebToolsMixin._offer_drm_handoff(host, "javascript:alert(1)", "")
            WebToolsMixin._offer_drm_handoff(host, "", "")
        ask.assert_not_called()
        self.assertEqual(host.opened, [])


if __name__ == "__main__":
    unittest.main()
