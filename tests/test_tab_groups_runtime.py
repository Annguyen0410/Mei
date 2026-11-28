"""R15 — runtime coverage for the Chrome-style tab groups that ship today.

The parked-features sweep (Registry R15) found tab groups implemented
(``set_tab_group`` / ``toggle_group_collapse`` / ``group_tabs_action``) but
only pinned indirectly (a theme test holds ``_apply_group_visual``). These
tests exercise the behaviour directly: assignment and stripping, collapse
bookkeeping (members fold, the selected row stays), and the
``_apply_group_visual`` re-application path used after theme switches.

They use plain fakes rather than Qt widgets on purpose: the logic under test
is role bookkeeping and the visibility pass contract, and a real
``QListWidget`` built after importing ``litebrowser.browser.tab_manager``
provokes a native crash in this environment (pre-existing hazard, covered
elsewhere by the widget-level theme tests and probes).

Tab tear-off is NOT a shipped feature (no API, no advertisement anywhere in
the product surface — verified by grep across litebrowser/, docs/ and README),
so there is nothing to test for it; same for password export/import.
"""

from __future__ import annotations

import unittest

from litebrowser.browser import tab_manager as tm


class _FakeItem:
    def __init__(self) -> None:
        self._data = {}

    def data(self, role):
        return self._data.get(role)

    def setData(self, role, value):
        self._data[role] = value

    def setHidden(self, hidden):
        self._hidden = hidden

    def isHidden(self):
        return getattr(self, "_hidden", False)


class _FakeList:
    def __init__(self, rows: int) -> None:
        self._items = [_FakeItem() for _ in range(rows)]
        self._current = -1

    def count(self):
        return len(self._items)

    def item(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def currentRow(self):
        return self._current

    def setCurrentRow(self, i):
        self._current = i


def _stub_manager(rows: int):
    mgr = tm.TabManager.__new__(tm.TabManager)
    mgr.tab_list = _FakeList(rows)
    mgr._pal = {"ACCENT": "#123456"}
    mgr.update_tab_count = lambda: None  # real one reaches deeper UI

    class _Window:
        flashes = []

        def _apply_tab_list_visibility(self):
            # Mirrors the window-side pass: folded members hide, the current
            # row stays visible.
            for i in range(mgr.tab_list.count()):
                item = mgr.tab_list.item(i)
                folded = bool(item.data(tm.TAB_GROUP_COLLAPSED_ROLE))
                item.setHidden(folded and i != mgr.tab_list.currentRow())

        def _flash_status(self, text):
            self.flashes.append(text)

    mgr.window = _Window()
    return mgr


class TestTabGroupsRuntime(unittest.TestCase):
    def test_assign_and_strip_a_group(self):
        mgr = _stub_manager(3)
        mgr.set_tab_group(1, "research", "#ff0000")
        self.assertEqual(mgr.tab_list.item(1).data(tm.TAB_GROUP_ROLE), "research")
        self.assertEqual(mgr.tab_list.item(1).data(tm.TAB_GROUP_COLOR_ROLE), "#ff0000")
        self.assertEqual(mgr.tab_list.item(0).data(tm.TAB_GROUP_ROLE) or "", "")
        mgr.set_tab_group(1, "")
        self.assertEqual(mgr.tab_list.item(1).data(tm.TAB_GROUP_ROLE), "")

    def test_collapse_folds_members_and_keeps_the_selected_row(self):
        mgr = _stub_manager(3)
        mgr.set_tab_group(0, "g1")
        mgr.set_tab_group(2, "g1")
        mgr.tab_list.setCurrentRow(0)
        mgr.toggle_group_collapse("g1")
        self.assertTrue(mgr.tab_list.item(0).data(tm.TAB_GROUP_COLLAPSED_ROLE))
        self.assertTrue(mgr.tab_list.item(2).data(tm.TAB_GROUP_COLLAPSED_ROLE))
        self.assertFalse(mgr.tab_list.item(0).isHidden())  # selected stays visible
        self.assertTrue(mgr.tab_list.item(2).isHidden())  # member folded
        self.assertFalse(mgr.tab_list.item(1).isHidden())  # non-member untouched
        self.assertIn("folded", mgr.window.flashes[-1])
        mgr.toggle_group_collapse("g1")  # expanding restores every member
        self.assertFalse(mgr.tab_list.item(2).isHidden())
        self.assertIn("unfolded", mgr.window.flashes[-1])

    def test_apply_group_visual_reapplies_the_saved_group(self):
        mgr = _stub_manager(1)
        mgr.tab_list.item(0).setData(tm.TAB_GROUP_ROLE, "work")
        mgr.tab_list.item(0).setData(tm.TAB_GROUP_COLOR_ROLE, "#00ff00")
        mgr._apply_group_visual(0)  # must not raise; roles remain authoritative
        self.assertEqual(mgr.tab_list.item(0).data(tm.TAB_GROUP_ROLE), "work")


if __name__ == "__main__":
    unittest.main()
