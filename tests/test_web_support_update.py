"""Regression tests for verified ``web_support`` bundle updates (R2).

Covers the required exit criteria:
- a manifest WITHOUT a ``web_support`` section stays valid (additive);
- a declared section is validated strictly (malformed hash / implausible size);
- verify-before-swap: a package with a wrong SHA-256 never touches the live
  directory;
- bounded extraction refuses traversal and absolute member names and enforces
  size budgets;
- the swap is atomic with a ``.bak`` copy and rolls back on failure;
- ``cleanup_old_artifacts`` sweeps stale web_support staging/backup directories.
"""
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from litebrowser.services import update_service  # noqa: E402


def _zip_with(members: dict[str, bytes], path: str) -> str:
    with zipfile.ZipFile(path, "w") as archive:
        for name, blob in members.items():
            archive.writestr(name, blob)
        # Keep test bundles above the bundle size floor without affecting the
        # member names each test cares about.
        archive.writestr("assets/pad.bin", b"x" * 2048)
    return path


def _sha(path: str) -> str:
    return update_service.file_sha256(path)


class TestWebSupportManifestParsing(unittest.TestCase):
    def _fields(self, metadata):
        return update_service._web_support_fields(metadata)

    def test_manifest_without_web_support_stays_valid(self):
        url, sha, size = self._fields({"version": "1.0.3.0", "download_url": "https://x/Mei.exe"})
        self.assertEqual((url, sha, size), ("", "", 0), "the section is optional and additive")

    def test_manifest_with_web_support_is_parsed(self):
        url, sha, size = self._fields({
            "web_support": {
                "download_url": "https://x/Mei-1.0.3.0-web_support.zip",
                "sha256": "a" * 64,
                "size": 123,
            }
        })
        self.assertEqual(url, "https://x/Mei-1.0.3.0-web_support.zip")
        self.assertEqual(sha, "a" * 64)
        self.assertEqual(size, 123)

    def test_malformed_web_support_hash_refuses_the_manifest(self):
        with self.assertRaises(ValueError):
            self._fields({"web_support": {"download_url": "https://x/a.zip", "sha256": "nothex"}})

    def test_implausible_web_support_size_refuses_the_manifest(self):
        with self.assertRaises(ValueError):
            self._fields({"web_support": {"download_url": "https://x/a.zip", "size": 10 ** 12}})

    def test_non_dict_web_support_section_is_refused(self):
        with self.assertRaises(ValueError):
            self._fields({"web_support": "https://x/a.zip"})


class TestVerifyBeforeSwap(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mei-ws-verify-")
        self.live = os.path.join(self.tmp, "web_support")
        os.makedirs(self.live)
        with open(os.path.join(self.live, "index.html"), "w", encoding="utf-8") as fh:
            fh.write("OLD")
        self.pkg = _zip_with({"index.html": b"NEW"}, os.path.join(self.tmp, "bundle.zip"))

    def test_wrong_hash_never_touches_the_live_directory(self):
        with self.assertRaises(ValueError):
            update_service.install_web_support_package(
                self.pkg, "b" * 64, web_support_dir=self.live
            )
        with open(os.path.join(self.live, "index.html"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "OLD", "live content must be untouched")
        self.assertFalse(os.path.isdir(self.live + update_service.WEB_SUPPORT_STAGING_SUFFIX))
        self.assertFalse(os.path.isdir(self.live + update_service.WEB_SUPPORT_BACKUP_SUFFIX))


class TestBoundedSwap(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mei-ws-swap-")
        self.live = os.path.join(self.tmp, "web_support")
        os.makedirs(self.live)
        with open(os.path.join(self.live, "index.html"), "w", encoding="utf-8") as fh:
            fh.write("OLD")

    def _install(self, members):
        pkg = _zip_with(members, os.path.join(self.tmp, "bundle.zip"))
        return update_service.install_web_support_package(
            pkg, _sha(pkg), web_support_dir=self.live
        )

    def test_swap_replaces_content_and_keeps_a_backup(self):
        result = self._install({"index.html": b"NEW", "nested/page.html": b"PAGE"})
        with open(os.path.join(self.live, "index.html"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "NEW")
        self.assertTrue(os.path.isfile(os.path.join(self.live, "nested", "page.html")))
        backup = result["backup"]
        with open(os.path.join(backup, "index.html"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "OLD", "the previous copy is kept for the rollback window")

    def test_traversal_member_is_refused(self):
        with self.assertRaises(ValueError):
            self._install({"../evil.txt": b"x"})
        with open(os.path.join(self.live, "index.html"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "OLD", "a refused bundle never touches the live directory")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "evil.txt")))

    def test_absolute_member_is_refused(self):
        with self.assertRaises(ValueError):
            self._install({"/abs.txt": b"x"})

    def test_member_budget_is_enforced(self):
        with mock.patch.object(update_service, "MAX_WEB_SUPPORT_MEMBER_BYTES", 8):
            with self.assertRaises(ValueError):
                self._install({"big.bin": b"0123456789"})

    def test_rollback_restores_the_previous_directory_on_swap_failure(self):
        real_rename = os.rename
        staging_suffix = update_service.WEB_SUPPORT_STAGING_SUFFIX

        def flaky_rename(src, dst, *args, **kwargs):
            if str(src).endswith(staging_suffix):
                raise OSError("simulated swap failure")
            return real_rename(src, dst, *args, **kwargs)

        with mock.patch.object(update_service.os, "rename", side_effect=flaky_rename):
            with self.assertRaises(OSError):
                self._install({"index.html": b"NEW"})
        with open(os.path.join(self.live, "index.html"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "OLD", "rollback must restore the previous content")
        self.assertFalse(os.path.isdir(self.live + staging_suffix))

    def test_rollback_helper_restores_the_backup(self):
        result = self._install({"index.html": b"NEW"})
        with open(os.path.join(result["backup"], "index.html"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "OLD")
        self.assertTrue(update_service.rollback_web_support(web_support_dir=self.live))
        with open(os.path.join(self.live, "index.html"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "OLD")


class TestCleanupSweepsWebSupportLeftovers(unittest.TestCase):
    def test_stale_staging_and_backup_directories_are_removed(self):
        tmp = tempfile.mkdtemp(prefix="mei-ws-clean-")
        ws_root = os.path.join(tmp, "web_support")
        os.makedirs(ws_root)
        for suffix in (update_service.WEB_SUPPORT_STAGING_SUFFIX, update_service.WEB_SUPPORT_BACKUP_SUFFIX):
            stale = ws_root + suffix
            os.makedirs(stale)
            with open(os.path.join(stale, "x.html"), "w", encoding="utf-8") as fh:
                fh.write("x")
        with mock.patch.object(update_service.app_paths, "web_support_root", return_value=ws_root):
            result = update_service.cleanup_old_artifacts(tmp, min_age_seconds=0, downloaded=False)
        self.assertFalse(os.path.isdir(ws_root + update_service.WEB_SUPPORT_STAGING_SUFFIX))
        self.assertFalse(os.path.isdir(ws_root + update_service.WEB_SUPPORT_BACKUP_SUFFIX))
        self.assertEqual(len(result["errors"]), 0, result["errors"])

    def test_fresh_backup_is_kept_for_the_rollback_window(self):
        tmp = tempfile.mkdtemp(prefix="mei-ws-keep-")
        ws_root = os.path.join(tmp, "web_support")
        os.makedirs(ws_root)
        backup = ws_root + update_service.WEB_SUPPORT_BACKUP_SUFFIX
        os.makedirs(backup)
        with mock.patch.object(update_service.app_paths, "web_support_root", return_value=ws_root):
            update_service.cleanup_old_artifacts(tmp, min_age_seconds=3600, downloaded=False)
        self.assertTrue(os.path.isdir(backup), "the current update's rollback window must survive cleanup")


class TestStageUpdateCoordinatesBothArtifacts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mei-ws-stage-")
        self.live = os.path.join(self.tmp, "web_support")
        os.makedirs(self.live)
        with open(os.path.join(self.live, "index.html"), "w", encoding="utf-8") as fh:
            fh.write("OLD")
        self.exe = os.path.join(self.tmp, "Mei.exe")
        with open(self.exe, "wb") as fh:
            fh.write(b"MZ" + b"0" * (1024 * 1024 + 5))  # MZ header + above the installer size floor
        self.bundle = _zip_with({"index.html": b"NEW"}, os.path.join(self.tmp, "bundle.zip"))

    def _update(self, ws_sha=""):
        return update_service.UpdateInfo(
            current_version="1.0.0.0",
            latest_version="1.0.3.0",
            download_url=self.exe,
            notes="",
            published_at="",
            has_update=True,
            sha256=_sha(self.exe),
            size=os.path.getsize(self.exe),
            manual_channel=True,
            channel_kind="local-manual",
            web_support_url=self.bundle,
            web_support_sha256=ws_sha or _sha(self.bundle),
            web_support_size=os.path.getsize(self.bundle),
        )

    def test_stage_swaps_the_bundle_and_returns_the_exe_package(self):
        import tempfile as _tempfile

        update = self._update()
        with mock.patch.object(
            update_service, "install_web_support_package",
            wraps=update_service.install_web_support_package,
        ) as wrapped:
            # Point the swap at the test's live dir via the web_support root.
            with mock.patch.object(update_service.app_paths, "web_support_root", return_value=self.live):
                with _tempfile.TemporaryDirectory() as empty_updates:
                    with mock.patch.object(update_service.tempfile, "gettempdir", return_value=empty_updates):
                        exe_path = update_service.download_and_stage_update(update)
                        self.assertTrue(os.path.isfile(exe_path))
        wrapped.assert_called_once()
        with open(os.path.join(self.live, "index.html"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "NEW", "the verified bundle is swapped in")

    def test_bad_bundle_hash_surfaces_and_keeps_the_live_content(self):
        import tempfile as _tempfile

        update = self._update(ws_sha="f" * 64)
        with mock.patch.object(update_service.app_paths, "web_support_root", return_value=self.live):
            with _tempfile.TemporaryDirectory() as empty_updates:
                with mock.patch.object(update_service.tempfile, "gettempdir", return_value=empty_updates):
                    with self.assertRaises(ValueError):
                        update_service.download_and_stage_update(update)
        with open(os.path.join(self.live, "index.html"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "OLD", "a rejected bundle never touches the live directory")


class TestDownloadedHashIsVerifiedOnDisk(unittest.TestCase):
    def test_streaming_hash_matches_the_manifest(self):
        tmp = tempfile.mkdtemp(prefix="mei-ws-hash-")
        pkg = _zip_with({"a.html": b"A"}, os.path.join(tmp, "bundle.zip"))
        with open(pkg, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        self.assertEqual(_sha(pkg), digest)


if __name__ == "__main__":
    unittest.main()
