"""Hostile-case tests for the isolated-world credential bridge protocol (R6).

Every case the ADR-0006 re-enable requirements name is pinned here: forged
nonce, wrong origin, GET-form trap, replay, oversized input, stale capture,
top-frame only, and the boundary that capture only happens for https (or http
on loopback). These are pure-logic tests; the page-level simulation lives in
``tests/test_credential_bridge_e2e.py``.
"""
from __future__ import annotations

import json
import os
import sys
import time
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from litebrowser.services import credential_bridge as cb  # noqa: E402

PAGE = "https://login.example/signin"
ORIGIN = "https://login.example"


def _payload(nonce, **over):
    data = {
        "nonce": nonce,
        "username": "alice",
        "password": "s3cret",
        "origin": ORIGIN,
        "url": PAGE,
        "form_method": "post",
        "top_frame": True,
        "ts": time.time(),
    }
    data.update(over)
    return json.dumps(data)


class TestSessionSetup(unittest.TestCase):
    def test_for_page_refuses_no_origin_pages(self):
        for url in ("about:blank", "file:///C:/x.html", "data:text/html,x", ""):
            with self.subTest(url=url):
                with self.assertRaises(cb.CaptureRefused):
                    cb.CredentialBridgeSession.for_page(url)

    def test_for_page_refuses_plain_http_away_from_loopback(self):
        with self.assertRaises(cb.CaptureRefused):
            cb.CredentialBridgeSession.for_page("http://login.example/x")

    def test_for_page_allows_https_and_loopback_http(self):
        cb.CredentialBridgeSession.for_page("https://login.example/x")
        cb.CredentialBridgeSession.for_page("http://127.0.0.1:8080/login")

    def test_nonce_is_unguessable_and_unique(self):
        a, b = cb.new_nonce(), cb.new_nonce()
        self.assertNotEqual(a, b)
        self.assertGreaterEqual(len(a), 32)


class TestHostileCaptures(unittest.TestCase):
    def setUp(self):
        self.session = cb.CredentialBridgeSession.for_page(PAGE)

    def test_happy_capture(self):
        cred = self.session.accept(_payload(self.session.nonce), PAGE)
        self.assertEqual(cred.username, "alice")
        self.assertEqual(cred.password, "s3cret")
        self.assertEqual(cred.origin, ORIGIN)

    def test_forged_nonce_is_refused(self):
        with self.assertRaises(cb.CaptureRefused) as ctx:
            self.session.accept(_payload("attacker-guess"), PAGE)
        self.assertEqual(ctx.exception.reason, "forged-nonce")

    def test_ready_ping_needs_the_right_nonce(self):
        self.assertFalse(self.session.ready_matches(""))
        self.assertFalse(self.session.ready_matches("forged"))
        self.assertTrue(self.session.ready_matches(self.session.nonce))

    def test_replay_is_refused(self):
        self.session.accept(_payload(self.session.nonce), PAGE)
        with self.assertRaises(cb.CaptureRefused) as ctx:
            self.session.accept(_payload(self.session.nonce), PAGE)
        self.assertEqual(ctx.exception.reason, "replay")

    def test_reported_origin_mismatch_is_refused(self):
        with self.assertRaises(cb.CaptureRefused) as ctx:
            self.session.accept(_payload(self.session.nonce, origin="https://evil.example"), PAGE)
        self.assertEqual(ctx.exception.reason, "origin-mismatch")

    def test_origin_change_between_capture_and_save_is_refused(self):
        with self.assertRaises(cb.CaptureRefused) as ctx:
            self.session.accept(_payload(self.session.nonce), "https://other.example/now")
        self.assertEqual(ctx.exception.reason, "origin-changed")

    def test_get_form_trap_is_refused(self):
        with self.assertRaises(cb.CaptureRefused) as ctx:
            self.session.accept(_payload(self.session.nonce, form_method="get"), PAGE)
        self.assertEqual(ctx.exception.reason, "get-form")

    def test_non_top_frame_is_refused(self):
        with self.assertRaises(cb.CaptureRefused) as ctx:
            self.session.accept(_payload(self.session.nonce, top_frame=False), PAGE)
        self.assertEqual(ctx.exception.reason, "not-top-frame")

    def test_stale_capture_is_refused(self):
        old = _payload(self.session.nonce, ts=time.time() - 3600)
        with self.assertRaises(cb.CaptureRefused) as ctx:
            self.session.accept(old, PAGE)
        self.assertEqual(ctx.exception.reason, "stale-capture")

    def test_oversized_inputs_are_refused(self):
        with self.assertRaises(cb.CaptureRefused):
            self.session.accept(_payload(self.session.nonce, password="x" * 2000), PAGE)
        fresh = cb.CredentialBridgeSession.for_page(PAGE)
        with self.assertRaises(cb.CaptureRefused):
            fresh.accept(_payload(fresh.nonce, username="x" * 1000), PAGE)

    def test_payload_size_cap_holds_even_before_parsing(self):
        junk = json.dumps({"nonce": self.session.nonce, "pad": "y" * (cb.MAX_PAYLOAD_BYTES + 10)})
        with self.assertRaises(cb.CaptureRefused) as ctx:
            self.session.accept(junk, PAGE)
        self.assertEqual(ctx.exception.reason, "payload-size")

    def test_junk_and_empty_values_are_refused(self):
        for raw_kind in ("not json", "[]", "null", "", "empty-pass"):
            sess = cb.CredentialBridgeSession.for_page(PAGE)
            raw = _payload(sess.nonce, password="") if raw_kind == "empty-pass" else raw_kind
            with self.subTest(raw=raw_kind):
                with self.assertRaises(cb.CaptureRefused):
                    sess.accept(raw, PAGE)


class TestReadyMessageParsing(unittest.TestCase):
    def test_only_the_exact_prefix_parses(self):
        self.assertEqual(cb.parse_ready_message(cb.build_ready_message("abc")), "abc")
        self.assertEqual(cb.parse_ready_message("__MEI_CRED_READY__ forged"), "")
        self.assertEqual(cb.parse_ready_message("MEI_CRED_READY_abc"), "")
        self.assertEqual(cb.parse_ready_message("hello world"), "")


if __name__ == "__main__":
    unittest.main()
