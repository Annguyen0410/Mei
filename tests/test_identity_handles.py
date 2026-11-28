"""R9: typed identity handles for workspace ids vs profile ids.

The two identities were interchangeable strings. ``litebrowser.core.ids``
introduces distinct NewType handles with shape validation while keeping the
JSON shapes unchanged (they are plain strings at runtime). These pins failed
before the fix (no such module, ``add_workspace`` returned an unvalidated raw
string).
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)


class TestIdentityHandles(unittest.TestCase):
    def test_workspace_and_profile_ids_are_distinct_handles(self):
        from litebrowser.core import ids

        self.assertIsNot(ids.WorkspaceId, ids.ProfileId)

    def test_valid_ids_are_accepted_and_stay_strings(self):
        from litebrowser.core.ids import parse_profile_id, parse_workspace_id

        self.assertEqual(parse_workspace_id("ws1"), "ws1")
        self.assertEqual(parse_workspace_id("w_deadbeef"), "w_deadbeef")
        self.assertIsInstance(parse_profile_id("default"), str)

    def test_malformed_ids_are_refused(self):
        from litebrowser.core.ids import parse_workspace_id

        for bad in ("", "  ", "a/b", "..", "a b", "x" * 65, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    parse_workspace_id(bad)


class TestWorkspaceManagerAdoptsTheHandles(unittest.TestCase):
    def test_add_workspace_returns_a_validated_id(self):
        from litebrowser.core.ids import parse_workspace_id
        from litebrowser.services import workspace_manager

        base = tempfile.mkdtemp(prefix="mei-ws-id-")
        wid = workspace_manager.add_workspace(base, "Test ws")
        self.assertEqual(wid, parse_workspace_id(wid), "generated ids pass validation")

    def test_current_id_falls_back_instead_of_raising_on_junk(self):
        from litebrowser.services import workspace_manager

        base = tempfile.mkdtemp(prefix="mei-ws-id2-")
        workspace_manager.save(base, {"workspaces": [{"id": "ws1", "name": "W1"}], "current_id": "../evil"})
        self.assertEqual(workspace_manager.get_current_id(base), workspace_manager.PRIMARY_WORKSPACE_ID)


if __name__ == "__main__":
    unittest.main()
