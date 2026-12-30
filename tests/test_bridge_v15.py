"""Bridge v1.5: extension quick actions and per-device extension pairing.

Covers the new ingest actions the extension 1.5 popup/context-menu calls
(save_reading_list, save_highlight, create_bookmark, save_selection as
highlight) and the pairing code that registers/rotates its own device token.
"""
from __future__ import annotations

import os
import tempfile
import unittest

from litebrowser.core import prefs
from litebrowser.services import (
    android_bridge_service,
    device_registry,
    highlight_service,
    history_service,
    life_service,
    personal_plan,
    personal_service,
    study_session,
    sync_service,
)


class TestBridgeV15Actions(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))

    def tearDown(self):
        self._tmp.cleanup()

    def _ingest(self, action, payload):
        return android_bridge_service.dispatch_ingest(
            self.base,
            {
                "action": action,
                "source": "extension.tab-window-bridge",
                "timestamp": "2026-01-01T00:00:00Z",
                "payload": payload,
            },
        )

    def test_capabilities_advertise_the_new_actions(self):
        actions = set(android_bridge_service.SUPPORTED_ACTIONS)
        for action in ("save_reading_list", "save_highlight", "create_bookmark"):
            self.assertIn(action, actions)

    def test_save_reading_list_adds_saved_page_with_summary_and_tags(self):
        out = self._ingest(
            "save_reading_list",
            {
                "url": "https://example.com/read",
                "title": "Read me",
                "summary": "Worth reading",
                "tags": ["reading", "later"],
            },
        )
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["result"]["url"], "https://example.com/read")
        pages = life_service.load_saved_pages(self.base)
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0]["title"], "Read me")
        self.assertIn("Worth reading", pages[0]["summary"])
        self.assertIn("# reading", pages[0]["summary"])

    def test_save_reading_list_rejects_non_http_urls(self):
        out = self._ingest("save_reading_list", {"url": "javascript:alert(1)", "title": "bad"})
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "invalid_payload")
        self.assertEqual(life_service.load_saved_pages(self.base), [])

    def test_save_highlight_stores_colored_excerpt(self):
        out = self._ingest(
            "save_highlight",
            {
                "url": "https://example.com/article",
                "title": "Article",
                "text": "An important sentence.",
                "color": "green",
                "tags": "study, biology",
            },
        )
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["result"]["color"], "green")
        items = highlight_service.list_highlights(self.base)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["text"], "An important sentence.")
        self.assertEqual(items[0]["color"], "green")
        self.assertEqual(items[0]["tags"], ["study", "biology"])

    def test_save_highlight_requires_text_and_http_url(self):
        out = self._ingest("save_highlight", {"url": "https://example.com", "text": "   "})
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "invalid_payload")
        out = self._ingest("save_highlight", {"url": "file:///etc/passwd", "text": "x"})
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "invalid_payload")

    def test_save_selection_as_highlight_uses_same_store(self):
        out = self._ingest(
            "save_selection",
            {
                "text": "Selected quote",
                "as": "highlight",
                "url": "https://example.com/p",
                "title": "Page",
                "color": "blue",
            },
        )
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["result"]["color"], "blue")
        items = highlight_service.list_highlights(self.base)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["text"], "Selected quote")

    def test_create_bookmark_adds_once_and_dedupes(self):
        out = self._ingest(
            "create_bookmark",
            {"url": "https://example.com/bookmark", "title": "Bookmark me"},
        )
        self.assertTrue(out["ok"], out)
        self.assertTrue(out["result"]["created"])
        bookmarks = prefs.load_bookmarks(self.base)
        self.assertEqual(len(bookmarks), 1)
        self.assertEqual(bookmarks[0]["url"], "https://example.com/bookmark")
        self.assertEqual(bookmarks[0]["title"], "Bookmark me")
        again = self._ingest(
            "create_bookmark",
            {"url": "https://example.com/bookmark", "title": "Different title"},
        )
        self.assertTrue(again["ok"])
        self.assertFalse(again["result"]["created"])
        self.assertEqual(len(prefs.load_bookmarks(self.base)), 1)
        self.assertTrue(any(e.get("kind") == "bookmark" for e in history_service.list_activity(self.base)))

    def test_create_bookmark_rejects_non_http_urls(self):
        out = self._ingest("create_bookmark", {"url": "chrome://settings", "title": "Settings"})
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "invalid_payload")
        self.assertEqual(prefs.load_bookmarks(self.base), [])


class TestStudySessionActions(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))
        self.item = personal_plan.create_item(
            self.base, "Learn the Krebs cycle", duration_minutes=30
        )

    def tearDown(self):
        self._tmp.cleanup()

    def _ingest(self, action, payload):
        return android_bridge_service.dispatch_ingest(
            self.base,
            {
                "action": action,
                "source": "android.mei_remote",
                "timestamp": "2026-01-01T00:00:00Z",
                "payload": payload,
            },
        )

    def test_start_and_stop_a_study_session_for_a_planner_item(self):
        started = self._ingest("study_session_start", {"item_id": self.item["id"], "minutes": 25})
        self.assertTrue(started["ok"], started)
        self.assertTrue(started["result"]["running"])
        self.assertEqual(started["result"]["minutes"], 25)
        self.assertEqual(started["result"]["item_id"], self.item["id"])
        active = study_session.active_session(self.base)
        self.assertTrue(active["running"])
        self.assertEqual(active["item"]["id"], self.item["id"])

        stopped = self._ingest("study_session_stop", {"complete": True})
        self.assertTrue(stopped["ok"], stopped)
        self.assertFalse(stopped["result"]["running"])
        self.assertIn("credited", stopped["result"])
        self.assertFalse(study_session.active_session(self.base)["running"])

    def test_start_rejects_unknown_item_and_out_of_range_minutes(self):
        missing = self._ingest("study_session_start", {"item_id": "does-not-exist"})
        self.assertFalse(missing["ok"])
        self.assertEqual(missing["error"]["code"], "invalid_payload")
        too_long = self._ingest(
            "study_session_start", {"item_id": self.item["id"], "minutes": 999}
        )
        self.assertFalse(too_long["ok"])
        self.assertEqual(too_long["error"]["code"], "invalid_payload")
        neither = self._ingest("study_session_start", {"minutes": 25})
        self.assertFalse(neither["ok"])
        self.assertEqual(neither["error"]["code"], "invalid_payload")

    def test_stop_abandon_requires_boolean_complete(self):
        self.assertTrue(self._ingest("study_session_start", {"item_id": self.item["id"]})["ok"])
        bad = self._ingest("study_session_stop", {"complete": "yes"})
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["error"]["code"], "invalid_payload")
        abandoned = self._ingest("study_session_stop", {"complete": False})
        self.assertTrue(abandoned["ok"])
        self.assertEqual(abandoned["result"]["credited"], 0)


class TestSyncSnapshotAndApply(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "source"))
        self.dest = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "dest"))

    def tearDown(self):
        self._tmp.cleanup()

    def test_snapshot_merges_into_an_empty_profile(self):
        personal_service.create_note(self.base, "Krebs", "citrate")
        highlight_service.add_highlight(
            self.base, "https://example.com/a", "A", "An excerpt", color="green"
        )
        life_service.add_task(self.base, "Read chapter 2")
        bundle = sync_service._bundle(self.base)
        out = android_bridge_service.sync_apply(self.dest, bundle)
        self.assertTrue(out["ok"], out)
        self.assertIn(out["status"], ("APPLIED", "UNCHANGED"))
        self.assertTrue(out["applied"])
        self.assertEqual(
            [n["title"] for n in personal_service.list_notes(self.dest)], ["Krebs"]
        )
        self.assertEqual(
            [t["title"] for t in life_service.load_tasks(self.dest)], ["Read chapter 2"]
        )
        self.assertEqual(len(highlight_service.list_highlights(self.dest)), 1)

    def test_invalid_or_oversized_snapshot_is_refused_without_writing(self):
        bad = android_bridge_service.sync_apply(self.dest, {"tasks": "not-a-list"})
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["error"]["code"], "invalid_payload")
        huge = android_bridge_service.sync_apply(
            self.dest,
            {"notes": [{"id": "General/x.md", "title": "x"}] * (sync_service.MAX_BUNDLE_ROWS + 1)},
        )
        self.assertFalse(huge["ok"])
        self.assertEqual(huge["error"]["code"], "invalid_payload")
        self.assertEqual(life_service.load_tasks(self.dest), [])


class TestExtensionDevicePairing(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))

    def tearDown(self):
        self._tmp.cleanup()

    def test_pairing_code_carries_a_registered_device_token(self):
        code = android_bridge_service.pairing_code_for_device(self.base, lan_ip="192.168.1.9")
        parsed = android_bridge_service.parse_pairing_code(code)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["host"], "192.168.1.9")
        legacy = prefs.ensure_mobile_bridge_token(self.base)
        self.assertNotEqual(parsed["token"], legacy)
        device = device_registry.find_active_device(self.base, parsed["token"])
        self.assertIsNotNone(device)
        self.assertEqual(device["name"], "Mei Bridge extension")
        self.assertEqual(len(device_registry.list_devices(self.base)), 1)

    def test_second_code_rotates_the_extension_device_instead_of_adding_one(self):
        first = android_bridge_service.parse_pairing_code(
            android_bridge_service.pairing_code_for_device(self.base, lan_ip="127.0.0.1")
        )
        second = android_bridge_service.parse_pairing_code(
            android_bridge_service.pairing_code_for_device(self.base, lan_ip="127.0.0.1")
        )
        self.assertNotEqual(first["token"], second["token"])
        self.assertEqual(len(device_registry.list_devices(self.base)), 1)
        self.assertIsNone(device_registry.find_active_device(self.base, first["token"]))
        self.assertIsNotNone(device_registry.find_active_device(self.base, second["token"]))

    def test_revoking_the_extension_leaves_the_legacy_token_working(self):
        legacy = prefs.ensure_mobile_bridge_token(self.base)
        parsed = android_bridge_service.parse_pairing_code(
            android_bridge_service.pairing_code_for_device(self.base, lan_ip="127.0.0.1")
        )
        device = device_registry.find_active_device(self.base, parsed["token"])
        device_registry.revoke_device(self.base, device["id"])
        self.assertIsNone(device_registry.find_active_device(self.base, parsed["token"]))
        self.assertTrue(
            android_bridge_service._auth_ok(self.base, f"Bearer {legacy}")
        )
        self.assertFalse(
            android_bridge_service._auth_ok(self.base, f"Bearer {parsed['token']}")
        )


if __name__ == "__main__":
    unittest.main()
