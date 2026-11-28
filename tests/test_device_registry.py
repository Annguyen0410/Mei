"""Per-device identity, revocation, rotation, and the replay deprecation path
(R7 / ADR-0009).

Pins: tokens are stored hashed and listed without material; revocation cuts a
device off immediately; rotation invalidates the old token; the legacy shared
token keeps working for 1.x clients (compat directive); clients advertising
>= 2.0 MUST send replay headers while 1.x keeps the optional mode.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from litebrowser.services import android_bridge_service as bridge  # noqa: E402
from litebrowser.services import device_registry  # noqa: E402


class TestDeviceRegistry(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="mei-devreg-")

    def test_register_returns_the_plaintext_token_once(self):
        row = device_registry.register_device(self.base, "Pixel")
        self.assertTrue(row["token"])
        listed = device_registry.list_devices(self.base)
        self.assertEqual(len(listed), 1)
        self.assertNotIn("token", listed[0])
        self.assertNotIn("token_sha256", listed[0])

    def test_token_is_stored_hashed(self):
        row = device_registry.register_device(self.base, "Pixel")
        with open(os.path.join(self.base, "bridge_devices.json"), encoding="utf-8") as fh:
            blob = fh.read()
        self.assertNotIn(row["token"], blob, "the registry never stores the plaintext token")

    def test_active_token_authenticates_and_touches(self):
        row = device_registry.register_device(self.base, "Pixel")
        found = device_registry.find_active_device(self.base, row["token"])
        self.assertIsNotNone(found)
        device_registry.touch_device(self.base, found["id"])
        listed = device_registry.list_devices(self.base)
        self.assertGreater(listed[0]["last_seen"], 0)

    def test_revoked_device_stops_authenticating(self):
        row = device_registry.register_device(self.base, "Pixel")
        self.assertTrue(device_registry.revoke_device(self.base, row["id"]))
        self.assertIsNone(device_registry.find_active_device(self.base, row["token"]))
        self.assertFalse(device_registry.revoke_device(self.base, row["id"]), "double revoke is a no-op")

    def test_rotation_invalidates_the_old_token(self):
        row = device_registry.register_device(self.base, "Pixel")
        new_token = device_registry.rotate_device_token(self.base, row["id"])
        self.assertNotEqual(new_token, row["token"])
        self.assertIsNone(device_registry.find_active_device(self.base, row["token"]))
        self.assertIsNotNone(device_registry.find_active_device(self.base, new_token))

    def test_unknown_and_junk_tokens_never_match(self):
        self.assertIsNone(device_registry.find_active_device(self.base, ""))
        self.assertIsNone(device_registry.find_active_device(self.base, "guess"))
        device_registry.register_device(self.base, "Pixel")
        self.assertIsNone(device_registry.find_active_device(self.base, "guess"))

    def test_device_cap_and_name_bounds(self):
        for i in range(device_registry.MAX_DEVICES):
            device_registry.register_device(self.base, f"d{i}")
        with self.assertRaises(ValueError):
            device_registry.register_device(self.base, "one too many")

    def test_names_are_sanitised(self):
        row = device_registry.register_device(self.base, "Evil\r\nName" + "z" * 200)
        self.assertNotIn("\n", row["name"])
        self.assertLessEqual(len(row["name"]), device_registry.MAX_NAME_CHARS)


class TestBridgeAuthAcceptsDevices(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="mei-devauth-")

    def test_device_token_authenticates(self):
        row = device_registry.register_device(self.base, "Pixel")
        self.assertTrue(bridge._auth_ok(self.base, f"Bearer {row['token']}"))

    def test_revoked_device_token_is_refused(self):
        row = device_registry.register_device(self.base, "Pixel")
        device_registry.revoke_device(self.base, row["id"])
        self.assertFalse(bridge._auth_ok(self.base, f"Bearer {row['token']}"))

    def test_legacy_shared_token_keeps_working_for_1x(self):
        from litebrowser.core import prefs

        prefs.ensure_mobile_bridge_token(self.base)
        legacy = prefs.get_mobile_bridge_token(self.base)
        self.assertTrue(bridge._auth_ok(self.base, f"Bearer {legacy}"), "1.x compat is a directive")

    def test_garbage_is_refused(self):
        self.assertFalse(bridge._auth_ok(self.base, None))
        self.assertFalse(bridge._auth_ok(self.base, "Bearer "))
        self.assertFalse(bridge._auth_ok(self.base, "Basic abc"))


class TestReplayDeprecationPath(unittest.TestCase):
    def test_unknown_clients_count_as_1x(self):
        self.assertEqual(bridge.client_version({}), (1, 0))
        self.assertFalse(bridge.replay_required({}))

    def test_clients_advertising_2_0_require_replay_headers(self):
        headers = {bridge.CLIENT_VERSION_HEADER: "Mei-Android/2.0"}
        self.assertTrue(bridge.replay_required(headers))
        self.assertEqual(bridge.client_version({"X-Mei-Client": "3.1"}), (3, 1))
        self.assertTrue(bridge.replay_required({"X-Mei-Client": "3.1"}))

    def test_1x_client_keeps_the_optional_mode(self):
        state = bridge._replay_state({})
        self.assertEqual(state, "missing", "1.x sends no headers and is accepted as optional")

    def test_mandated_clients_with_missing_headers_are_rejected(self):
        """The 2.0 contract: no headers -> refused, not silently optional."""
        headers = {bridge.CLIENT_VERSION_HEADER: "Mei-Android/2.0"}
        self.assertEqual(bridge._replay_state(headers), "missing")
        self.assertTrue(
            bridge.replay_required(headers),
            "the handler must turn (missing, required) into a refusal",
        )


if __name__ == "__main__":
    unittest.main()
