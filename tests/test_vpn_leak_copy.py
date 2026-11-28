"""R8 / Issue 18: the VPN leak check must not overclaim what it verifies.

The check compares the browser-visible IP against the direct connection only.
It does NOT run DNS or WebRTC leak tests, so neither the menu label nor the
verdict copy may imply otherwise. These pins failed before the fix ("Run DNS
leak test" label, "No obvious leak" verdict with no scope statement).
"""
from __future__ import annotations

import os
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VPN_HUB = os.path.join(REPO_ROOT, "litebrowser", "ui", "dialogs", "vpn_hub.py")


def _source() -> str:
    with open(VPN_HUB, encoding="utf-8") as fh:
        return fh.read()


class TestLeakCheckCopyIsHonest(unittest.TestCase):
    def test_menu_label_does_not_claim_a_dns_leak_test(self):
        src = _source()
        self.assertNotIn("Run DNS leak test", src, "the check is not a DNS leak test")
        self.assertIn("visible vs direct", src, "the label must state what is compared")

    def test_verdict_states_its_scope(self):
        src = _source()
        self.assertNotIn("No obvious leak", src, "that verdict implies coverage the check does not have")
        self.assertIn("does not detect DNS or WebRTC leaks", src,
                      "every verdict must state the limits of the comparison")

    def test_verdict_texts_carry_the_scope_sentence(self):
        # The disclaimer must sit in the same verdict surface the user reads.
        src = _source()
        scope = "does not detect DNS or WebRTC leaks"
        self.assertGreaterEqual(src.count(scope), 2,
                                "both verdict branches must carry the scope sentence")


if __name__ == "__main__":
    unittest.main()
