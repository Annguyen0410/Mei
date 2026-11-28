"""R13: the adblock settings must state the supported rule subset honestly.

Cosmetic filters, ``$`` options, and regex rules are unsupported by design.
That limitation has to appear in the adblock UI copy (not only in audit docs).
These pins failed before the fix (the settings page described only the
supported format, never the ignored rule classes).
"""
from __future__ import annotations

import os
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI_FILE = os.path.join(REPO_ROOT, "litebrowser", "ui", "dialogs", "profiles_privacy.py")


def _source() -> str:
    with open(UI_FILE, encoding="utf-8") as fh:
        return fh.read()


class TestAdblockUiStatesItsLimits(unittest.TestCase):
    def test_settings_copy_names_the_unsupported_rule_classes(self):
        src = _source()
        self.assertIn("Cosmetic filters", src)
        self.assertIn("regex rules", src)
        self.assertIn("$ options", src)

    def test_settings_copy_says_they_are_ignored(self):
        src = _source()
        self.assertIn("are not applied", src, "the copy must say what happens to unsupported rules")


if __name__ == "__main__":
    unittest.main()
