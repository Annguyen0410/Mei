"""Regression tests for the favicon cache (F-31 / R5).

Pins the three fixes:
- cache key is the site *origin*, not the full URL (one favicon per site);
- the in-memory map is a bounded LRU (oldest evicted at the cap, never
  ``dict.clear()``-everything);
- the on-disk favicon directory is size-capped and prunes the oldest files.

These failed before the fix (key was the full URL, overflow cleared the whole
map, and the disk cache grew without bound).
"""
from __future__ import annotations

import os
import sys
import types
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)


def _dummy_manager(base_dir):
    return types.SimpleNamespace(base_dir=base_dir)


class TestFaviconCacheKey(unittest.TestCase):
    def test_key_is_the_origin_not_the_full_url(self):
        from litebrowser.browser.tab_manager import _favicon_cache_key

        self.assertEqual(_favicon_cache_key("https://example.com/a"), _favicon_cache_key("https://example.com/b?x=1"))
        self.assertNotEqual(_favicon_cache_key("https://example.com/"), _favicon_cache_key("https://other.org/"))
        self.assertNotEqual(_favicon_cache_key("https://example.com/"), _favicon_cache_key("http://example.com/"))

    def test_blank_and_junk_urls_share_the_blank_key(self):
        from litebrowser.browser.tab_manager import _favicon_cache_key

        self.assertEqual(_favicon_cache_key(""), _favicon_cache_key(None))
        self.assertEqual(_favicon_cache_key(""), "blank")

    def test_same_origin_urls_share_one_cache_path(self):
        import tempfile

        from litebrowser.browser import tab_manager

        base = tempfile.mkdtemp(prefix="mei-fav-key-")
        mgr = _dummy_manager(base)
        p1 = tab_manager.TabManager._favicon_path_for_url(mgr, "https://example.com/one")
        p2 = tab_manager.TabManager._favicon_path_for_url(mgr, "https://example.com/two/deep?q=1")
        p3 = tab_manager.TabManager._favicon_path_for_url(mgr, "https://other.org/page")
        self.assertEqual(p1, p2, "same origin must share one favicon path")
        self.assertNotEqual(p1, p3, "different origins must not share a favicon path")


class TestFaviconCacheBounded(unittest.TestCase):
    def setUp(self):
        import tempfile

        from litebrowser.browser import tab_manager

        self.tm = tab_manager
        self.base = tempfile.mkdtemp(prefix="mei-fav-lru-")
        self.mgr = _dummy_manager(self.base)
        tab_manager._FAVICON_CACHE.clear()

    def test_memory_cache_is_lru_and_capped(self):
        cap = self.tm._FAVICON_CACHE_MAX
        for i in range(cap + 50):
            self.tm.TabManager._favicon_path_for_url(self.mgr, f"https://site{i}.example/")
        self.assertLessEqual(len(self.tm._FAVICON_CACHE), cap, "memory cache must respect the cap")
        # The most recent key survives; the oldest was evicted (LRU, not clear-all).
        self.assertIn(_key(f"https://site{cap + 49}.example/"), self.tm._FAVICON_CACHE)
        self.assertNotIn(_key("https://site0.example/"), self.tm._FAVICON_CACHE)

    def test_lru_touch_keeps_recently_used_keys(self):
        cap = self.tm._FAVICON_CACHE_MAX
        self.tm.TabManager._favicon_path_for_url(self.mgr, "https://keepme.example/")
        for i in range(cap - 1):
            self.tm.TabManager._favicon_path_for_url(self.mgr, f"https://filler{i}.example/")
        # Re-touch keepme so it becomes the most recently used, then overflow.
        self.tm.TabManager._favicon_path_for_url(self.mgr, "https://keepme.example/page2")
        self.tm.TabManager._favicon_path_for_url(self.mgr, f"https://overflow.example/")
        self.assertIn(_key("https://keepme.example/"), self.tm._FAVICON_CACHE,
                      "recently used keys must survive overflow")

    def test_disk_cache_prunes_oldest_past_the_cap(self):
        import time

        fav_dir = self.tm.prefs.favicon_cache_dir(self.base)
        os.makedirs(fav_dir, exist_ok=True)
        cap = self.tm._FAVICON_DISK_MAX_FILES
        for i in range(cap + 20):
            p = os.path.join(fav_dir, f"{i:040d}.png")
            with open(p, "wb") as fh:
                fh.write(b"png")
            os.utime(p, (time.time() - (cap + 20 - i), time.time() - (cap + 20 - i)))
        self.tm._prune_favicon_disk_cache(self.base)
        left = sorted(os.listdir(fav_dir))
        self.assertLessEqual(len(left), cap, "disk cache must respect the file cap")
        # The newest files survive; the oldest were pruned.
        self.assertIn(f"{cap + 19:040d}.png", left)
        self.assertNotIn(f"{0:040d}.png", left)

    def test_resaving_an_origin_replaces_the_file(self):
        from litebrowser.browser import tab_manager

        path = tab_manager.TabManager._favicon_path_for_url(self.mgr, "https://example.com/old")
        with open(path, "wb") as fh:
            fh.write(b"v1")
        path2 = tab_manager.TabManager._favicon_path_for_url(self.mgr, "https://example.com/new")
        self.assertEqual(path, path2)
        with open(path, "wb") as fh:
            fh.write(b"v2")
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), b"v2", "same-origin writes replace the cached icon")


def _key(url):
    from litebrowser.browser.tab_manager import _favicon_cache_key

    return _favicon_cache_key(url)


if __name__ == "__main__":
    unittest.main()
