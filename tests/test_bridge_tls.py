"""Bridge TLS mode: self-signed cert, SPKI pin, MEI2 pairing, HTTPS listener."""
import json
import os
import socket
import ssl
import tempfile
import unittest
import urllib.request

from litebrowser.core import prefs
from litebrowser.services import android_bridge_service, bridge_tls


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class TestBridgeTlsCertificates(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))
        android_bridge_service.stop()

    def tearDown(self):
        android_bridge_service.stop()
        self._tmp.cleanup()

    def test_certificate_is_stable_and_pin_matches_spki(self):
        first = bridge_tls.ensure_certificate(self.base)
        second = bridge_tls.ensure_certificate(self.base)
        self.assertEqual(first["pin"], second["pin"])
        self.assertEqual(len(first["pin"]), 43)
        self.assertRegex(first["pin"], r"^[A-Za-z0-9_-]{43}$")
        self.assertEqual(
            first["pin"],
            bridge_tls.spki_pin_for_certificate(first["cert_path"]),
        )
        self.assertTrue(os.path.isfile(first["cert_path"]))
        self.assertTrue(os.path.isfile(first["key_path"]))

    def test_corrupt_certificate_is_regenerated(self):
        first = bridge_tls.ensure_certificate(self.base)
        with open(first["cert_path"], "w", encoding="utf-8") as handle:
            handle.write("not a certificate")
        second = bridge_tls.ensure_certificate(self.base)
        self.assertNotEqual(first["pin"], second["pin"])
        self.assertEqual(
            second["pin"],
            bridge_tls.spki_pin_for_certificate(second["cert_path"]),
        )

    def test_mei2_pairing_code_carries_pin_and_validates(self):
        prefs.set_mobile_bridge_token(self.base, "tok-tls")
        prefs.set_mobile_bridge_tls(self.base, True)
        code = android_bridge_service.pairing_code(self.base, lan_ip="192.168.1.8")
        parsed = android_bridge_service.parse_pairing_code(code)
        self.assertIsNotNone(parsed)
        self.assertTrue(code.startswith("MEI2|192.168.1.8|"))
        self.assertEqual(parsed["host"], "192.168.1.8")
        self.assertEqual(parsed["token"], "tok-tls")
        self.assertEqual(parsed["pin"], bridge_tls.ensure_certificate(self.base)["pin"])
        self.assertNotIn("pin", android_bridge_service.parse_pairing_code("MEI1|h|18444|tok"))
        self.assertIsNone(android_bridge_service.parse_pairing_code(code.rsplit("|", 1)[0]))
        self.assertIsNone(android_bridge_service.parse_pairing_code(code + "x"))
        self.assertIsNone(
            android_bridge_service.parse_pairing_code(
                "MEI2|h|18444|tok|" + "A" * 42
            )
        )
        self.assertIsNone(
            android_bridge_service.parse_pairing_code(
                "MEI2|h|18444|tok|" + "A" * 42 + "="
            )
        )

    def test_extension_device_pairing_also_uses_mei2_in_tls_mode(self):
        prefs.set_mobile_bridge_tls(self.base, True)
        code = android_bridge_service.pairing_code_for_device(
            self.base, lan_ip="127.0.0.1"
        )
        parsed = android_bridge_service.parse_pairing_code(code)
        self.assertIsNotNone(parsed)
        self.assertIn("pin", parsed)
        self.assertTrue(code.startswith("MEI2|127.0.0.1|"))

    def test_https_listener_serves_ping_with_matching_spki(self):
        prefs.set_mobile_bridge_enabled(self.base, True)
        prefs.set_mobile_bridge_host(self.base, "127.0.0.1")
        prefs.set_mobile_bridge_port(self.base, _pick_free_port())
        prefs.set_mobile_bridge_token(self.base, "secret-tls")
        prefs.set_mobile_bridge_tls(self.base, True)
        self.assertTrue(android_bridge_service.start(self.base))
        address = android_bridge_service.listen_address()
        self.assertIsNotNone(address)
        port = address[1]
        pin = bridge_tls.ensure_certificate(self.base)["pin"]
        context = ssl._create_unverified_context()
        request = urllib.request.Request(
            f"https://127.0.0.1:{port}/api/mobile/ping",
            headers={"Authorization": "Bearer secret-tls"},
        )
        with urllib.request.urlopen(request, timeout=5, context=context) as response:
            self.assertEqual(response.status, 200)
            body = json.loads(response.read().decode("utf-8"))
            self.assertTrue(body["ok"])

        # The TLS handshake must present the same SPKI the MEI2 pin advertises.
        with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
            with context.wrap_socket(raw, server_hostname="127.0.0.1") as tls:
                der = tls.getpeercert(binary_form=True)
        self.assertTrue(der)
        import base64
        import hashlib
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization

        cert = x509.load_der_x509_certificate(der)
        spki = cert.public_key().public_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        digest = hashlib.sha256(spki).digest()
        got_pin = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
        self.assertEqual(got_pin, pin)


if __name__ == "__main__":
    unittest.main()
