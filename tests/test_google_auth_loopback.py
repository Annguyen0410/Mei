"""Google OAuth loopback PKCE flow (RFC 8252) for the system browser.

Google blocks sign-in inside embedded WebEngine views, so Mei signs in through
the user's default browser and receives only the one-time authorization code on
a 127.0.0.1 callback. These tests lock down the PKCE basics, state checking,
token exchange, the localhost listener lifecycle, and failure wording without
touching the network.
"""
import base64
import hashlib
import threading
import unittest
import urllib.request
from unittest import mock
from urllib.parse import parse_qs, urlparse

from litebrowser.services import google_auth


class TestPkceHelpers(unittest.TestCase):
    def test_pkce_pair_is_s256_and_within_rfc_bounds(self):
        verifier, challenge = google_auth._pkce_pair()
        self.assertGreaterEqual(len(verifier), 43)
        self.assertLessEqual(len(verifier), 128)
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        self.assertEqual(challenge, expected)
        self.assertNotEqual(verifier, challenge)

    def test_authorization_url_carries_pkce_state_and_offline_access(self):
        url = google_auth.build_authorization_url(
            "cid.apps.googleusercontent.com",
            redirect_uri="http://127.0.0.1:47923/oauth2/callback",
            state="state-1",
            code_challenge="challenge-1",
        )
        self.assertTrue(url.startswith(google_auth.AUTH_ENDPOINT + "?"))
        query = parse_qs(urlparse(url).query)
        self.assertEqual(query["response_type"], ["code"])
        self.assertEqual(query["client_id"], ["cid.apps.googleusercontent.com"])
        self.assertEqual(query["redirect_uri"], ["http://127.0.0.1:47923/oauth2/callback"])
        self.assertEqual(query["state"], ["state-1"])
        self.assertEqual(query["code_challenge"], ["challenge-1"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(query["access_type"], ["offline"])
        self.assertEqual(query["scope"], [google_auth.SCOPES])

    def test_exchange_posts_verifier_and_redirect_uri(self):
        captured = {}

        def fake_post(url, payload):
            captured["url"] = url
            captured["payload"] = dict(payload)
            return {"access_token": "tok", "refresh_token": "ref", "expires_in": 3600}

        with mock.patch.object(google_auth, "_json_post", side_effect=fake_post):
            result = google_auth.exchange_authorization_code(
                "cid", "auth-code", "verifier", "http://127.0.0.1:47923/oauth2/callback"
            )
        self.assertEqual(result["access_token"], "tok")
        self.assertEqual(captured["url"], google_auth.TOKEN_ENDPOINT)
        self.assertEqual(captured["payload"]["grant_type"], "authorization_code")
        self.assertEqual(captured["payload"]["code"], "auth-code")
        self.assertEqual(captured["payload"]["code_verifier"], "verifier")
        self.assertEqual(captured["payload"]["redirect_uri"], "http://127.0.0.1:47923/oauth2/callback")

    def test_exchange_error_raises_google_auth_error(self):
        with mock.patch.object(
            google_auth,
            "_json_post",
            return_value={"error": "invalid_grant", "error_description": "Bad code"},
        ):
            with self.assertRaises(google_auth.GoogleAuthError) as ctx:
                google_auth.exchange_authorization_code("cid", "bad", "verifier")
        self.assertIn("Bad code", str(ctx.exception))

    def test_exchange_empty_code_is_refused_before_network(self):
        with mock.patch.object(google_auth, "_json_post") as post:
            with self.assertRaises(google_auth.GoogleAuthError):
                google_auth.exchange_authorization_code("cid", "", "verifier")
        post.assert_not_called()


class TestLoopbackFlow(unittest.TestCase):
    def _run_flow(self, callback_query_builder, payload=None):
        payload = payload or {
            "account": {"email": "mei@example.com"},
            "tokens": {"access_token": "tok", "refresh_token": "ref", "expires_in": 3600},
        }
        seen = {}
        redirect_uri_holder = {"uri": ""}

        def opener(url):
            seen["auth_url"] = url
            query = parse_qs(urlparse(url).query)
            redirect_uri_holder["uri"] = query["redirect_uri"][0]
            state = query["state"][0]
            target = redirect_uri_holder["uri"] + callback_query_builder(state)
            # Deliver the browser callback from a helper thread so the flow
            # behaves like a real browser while the worker waits on the event.
            threading.Thread(target=lambda: urllib.request.urlopen(target, timeout=5), daemon=True).start()

        with mock.patch.object(google_auth, "exchange_authorization_code", return_value={"access_token": "tok"}) as exchange, mock.patch.object(
            google_auth, "_result_from_token", return_value=payload
        ) as from_token:
            result = google_auth.sign_in_via_loopback(
                "cid.apps.googleusercontent.com",
                redirect_uri="http://127.0.0.1:0/oauth2/callback",
                timeout=5,
                open_browser=opener,
            )
        return result, seen, exchange, from_token

    def test_successful_callback_is_exchanged_for_account(self):
        result, seen, exchange, from_token = self._run_flow(lambda state: f"?code=the-code&state={state}")
        self.assertEqual(result["account"]["email"], "mei@example.com")
        self.assertIn("code_challenge=", seen["auth_url"])
        exchange.assert_called_once()
        args = exchange.call_args[0]
        self.assertEqual(args[0], "cid.apps.googleusercontent.com")
        self.assertEqual(args[1], "the-code")
        self.assertTrue(args[2], "code_verifier must be sent")
        self.assertTrue(args[3].startswith("http://127.0.0.1:"), args[3])
        from_token.assert_called_once()

    def test_state_mismatch_is_rejected(self):
        with self.assertRaises(google_auth.GoogleAuthError) as ctx:
            self._run_flow(lambda state: "?code=the-code&state=wrong")
        self.assertIn("state", str(ctx.exception).lower())

    def test_access_denied_raises_denied(self):
        with self.assertRaises(google_auth.GoogleAuthDenied):
            self._run_flow(lambda state: f"?error=access_denied&state={state}")

    def test_timeout_raises_denied_without_callback(self):
        with self.assertRaises(google_auth.GoogleAuthDenied):
            google_auth.sign_in_via_loopback(
                "cid.apps.googleusercontent.com",
                redirect_uri="http://127.0.0.1:0/oauth2/callback",
                timeout=0.1,
                open_browser=lambda url: None,
            )

    def test_non_loopback_redirect_is_refused(self):
        with self.assertRaises(google_auth.GoogleAuthError):
            google_auth.sign_in_via_loopback(
                "cid.apps.googleusercontent.com",
                redirect_uri="https://evil.example/callback",
                open_browser=lambda url: None,
            )

    def test_missing_client_id_is_refused(self):
        with self.assertRaises(google_auth.GoogleAuthError):
            google_auth.sign_in_via_loopback("", redirect_uri="http://127.0.0.1:0/cb")


if __name__ == "__main__":
    unittest.main()
