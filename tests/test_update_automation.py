"""Regression tests for automatic, loop-free self-updates.

The previous updater rolled back forever on a PyInstaller onefile build because
the bootloader parent process kept ``Mei.exe`` locked for a moment after the
Python child pid exited. The swap script copied immediately, hit a sharing
violation, restored the old build, and every launch offered the same update.
It also swapped ``web_support`` into the throwaway ``_MEIPASS`` directory, so
the next launch downloaded the same bundle again.

The public sites are now embedded in ``Mei.exe`` and mirrored into the
persistent data root (``%LOCALAPPDATA%\\Mei\\runtime_data\\web_support``), so a
fresh download is one file and no ``web_support`` folder appears beside it.
"""
from __future__ import annotations

import base64
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from litebrowser.browser import local_content_policy  # noqa: E402
from litebrowser.core import app_paths, app_version, product  # noqa: E402
from litebrowser.services import update_service  # noqa: E402
from litebrowser.ui import app_shell_update  # noqa: E402


class TestFrozenWebSupportRoot(unittest.TestCase):
    def _env(self, tmp):
        data_dir = os.path.join(tmp, "data")
        return data_dir, {
            "LITEBROWSER_WEB_SUPPORT_DIR": "",
            "LITEBROWSER_DATA_DIR": data_dir,
        }

    def _frozen(self, tmp, *, with_bundle=False):
        app_dir = os.path.join(tmp, "app")
        os.makedirs(app_dir, exist_ok=True)
        meipass = os.path.join(tmp, "_MEI123")
        bundled = os.path.join(meipass, "web_support")
        os.makedirs(bundled, exist_ok=True)
        if with_bundle:
            hub = os.path.join(bundled, "hub")
            os.makedirs(hub, exist_ok=True)
            with open(os.path.join(hub, "index.html"), "w", encoding="utf-8") as handle:
                handle.write("BUNDLED")
        fake_exe = os.path.join(app_dir, product.ASSET_NAME)
        return app_dir, meipass, fake_exe

    def test_persistent_data_root_bundle_is_used_not_a_folder_beside_the_exe(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir, meipass, fake_exe = self._frozen(tmp, with_bundle=True)
            data_dir, env = self._env(tmp)
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(app_paths.sys, "frozen", True, create=True), \
                    mock.patch.object(app_paths.sys, "executable", fake_exe), \
                    mock.patch.object(app_paths.sys, "_MEIPASS", meipass, create=True):
                self.assertEqual(
                    app_paths.web_support_root(),
                    os.path.join(data_dir, "web_support"),
                )
            self.assertFalse(os.path.exists(os.path.join(app_dir, "web_support")))

    def test_path_is_returned_even_when_not_created_yet(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir, meipass, fake_exe = self._frozen(tmp)
            data_dir, env = self._env(tmp)
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(app_paths.sys, "frozen", True, create=True), \
                    mock.patch.object(app_paths.sys, "executable", fake_exe), \
                    mock.patch.object(app_paths.sys, "_MEIPASS", meipass, create=True):
                expected = os.path.join(data_dir, "web_support")
                self.assertEqual(app_paths.web_support_root(), expected)
                self.assertFalse(os.path.isdir(expected))

    def test_mirror_seeds_data_root_from_the_bundled_exe_copy_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir, meipass, fake_exe = self._frozen(tmp, with_bundle=True)
            data_dir, env = self._env(tmp)
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(app_paths.sys, "frozen", True, create=True), \
                    mock.patch.object(app_paths.sys, "executable", fake_exe), \
                    mock.patch.object(app_paths.sys, "_MEIPASS", meipass, create=True):
                app_paths.ensure_frozen_web_support_mirrored()
                dest = os.path.join(data_dir, "web_support")
                hub = os.path.join(dest, "hub", "index.html")
                with open(hub, encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), "BUNDLED")
                self.assertEqual(
                    app_paths._web_support_bundle_version(dest), product.APP_VERSION
                )
                self.assertFalse(
                    os.path.exists(os.path.join(app_dir, "web_support")),
                    "no web_support folder may be created beside Mei.exe",
                )
                # Same build on the next launch keeps the mirrored copy untouched.
                with open(hub, "w", encoding="utf-8") as handle:
                    handle.write("LOCAL")
                app_paths.ensure_frozen_web_support_mirrored()
                with open(hub, encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), "LOCAL")

    def test_installed_web_support_update_without_marker_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            _app_dir, meipass, fake_exe = self._frozen(tmp, with_bundle=True)
            data_dir, env = self._env(tmp)
            dest = os.path.join(data_dir, "web_support")
            hub = os.path.join(dest, "hub")
            os.makedirs(hub)
            updated = os.path.join(hub, "index.html")
            with open(updated, "w", encoding="utf-8") as handle:
                handle.write("UPDATED_SITE_BUNDLE")
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(app_paths.sys, "frozen", True, create=True), \
                    mock.patch.object(app_paths.sys, "executable", fake_exe), \
                    mock.patch.object(app_paths.sys, "_MEIPASS", meipass, create=True):
                app_paths.ensure_frozen_web_support_mirrored()
                with open(updated, encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), "UPDATED_SITE_BUNDLE")
                self.assertEqual(
                    app_paths._web_support_bundle_version(dest), product.APP_VERSION
                )

    def test_new_app_version_refreshes_the_mirrored_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            _app_dir, meipass, fake_exe = self._frozen(tmp, with_bundle=True)
            data_dir, env = self._env(tmp)
            dest = os.path.join(data_dir, "web_support")
            hub = os.path.join(dest, "hub")
            os.makedirs(hub)
            with open(os.path.join(hub, "index.html"), "w", encoding="utf-8") as handle:
                handle.write("OLD_BUNDLE")
            app_paths._mark_web_support_bundle_version(dest, "1.0.0.0")
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(app_paths.sys, "frozen", True, create=True), \
                    mock.patch.object(app_paths.sys, "executable", fake_exe), \
                    mock.patch.object(app_paths.sys, "_MEIPASS", meipass, create=True):
                app_paths.ensure_frozen_web_support_mirrored()
            with open(os.path.join(hub, "index.html"), encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "BUNDLED")

    def test_bundled_sites_resolve_from_the_exe_and_are_trusted_when_mirror_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir, meipass, fake_exe = self._frozen(tmp)
            link = os.path.join(meipass, "web_support", "link")
            os.makedirs(link)
            index = os.path.join(link, "index.html")
            with open(index, "w", encoding="utf-8") as handle:
                handle.write("<html></html>")
            data_dir, env = self._env(tmp)
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(app_paths.sys, "frozen", True, create=True), \
                    mock.patch.object(app_paths.sys, "executable", fake_exe), \
                    mock.patch.object(app_paths.sys, "_MEIPASS", meipass, create=True):
                self.assertEqual(
                    app_paths.bundled_site_index_path("linklumina"),
                    index,
                )
                roots = local_content_policy.trusted_local_roots(None, ())
                self.assertIn(
                    os.path.normcase(os.path.realpath(os.path.join(meipass, "web_support"))),
                    roots,
                )
            self.assertFalse(os.path.exists(os.path.join(app_dir, "web_support")))


class TestUpdateScriptWaitsForOnefileLock(unittest.TestCase):
    def test_script_waits_for_processes_and_file_lock_before_copy(self):
        script = update_service._update_script_text(
            r"C:\apps\Mei.exe",
            r"C:\tmp\Mei-1.0.6.0.exe",
            42,
            health_file=r"C:\tmp\mei-updater-x\startup.ok",
            health_token="token",
        )
        self.assertIn("function Test-TargetBusy", script)
        self.assertIn("FileShare]::None", script)
        self.assertIn("GetFullPath($p.Path)", script)
        self.assertIn("(Get-Item -LiteralPath $backup).LastWriteTime = Get-Date", script)
        copy_at = script.index("Copy-Item -LiteralPath $source -Destination $target -Force")
        wait_at = script.index("while ((Test-TargetBusy $target)")
        self.assertLess(wait_at, copy_at)

    def test_script_restores_and_cleans_web_support_with_the_exe(self):
        script = update_service._update_script_text(
            r"C:\apps\Mei.exe",
            r"C:\tmp\pkg.exe",
            7,
            health_file=r"C:\tmp\mei-updater-x\startup.ok",
            health_token="token",
            web_support_target=r"C:\apps\web_support",
            web_support_backup=r"C:\apps\web_support.__mei_bak",
        )
        self.assertIn("function Restore-WebSupport", script)
        self.assertIn("$wsTarget = 'C:\\apps\\web_support'", script)
        self.assertIn("$wsBackup = 'C:\\apps\\web_support.__mei_bak'", script)
        self.assertGreaterEqual(script.count("Restore-WebSupport"), 4)
        self.assertIn("Remove-Item -LiteralPath $wsBackup -Recurse -Force", script)
        success_cleanup = script.index("Remove-Item -LiteralPath $wsBackup -Recurse -Force")
        self.assertGreater(success_cleanup, script.index("if (-not $healthy)"))

    def test_install_passes_persistent_web_support_paths_to_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = os.path.join(tmp, product.ASSET_NAME)
            with open(package, "wb") as handle:
                handle.write(b"MZ" + b"\0" * product.MIN_PACKAGE_BYTES)
            data_dir = os.path.join(tmp, "data")
            env = {
                "LITEBROWSER_WEB_SUPPORT_DIR": "",
                "LITEBROWSER_DATA_DIR": data_dir,
            }
            with mock.patch.object(update_service.sys, "frozen", True, create=True), \
                    mock.patch.object(update_service.sys, "executable", package), \
                    mock.patch.object(app_paths.sys, "_MEIPASS", os.path.join(tmp, "_MEI"), create=True), \
                    mock.patch.dict(os.environ, env), \
                    mock.patch.object(update_service.subprocess, "Popen") as popen:
                update_service.install_downloaded_update(package)
            encoded = popen.call_args[0][0][-1]
            script = base64.b64decode(encoded).decode("utf-16le")
        expected_ws = os.path.join(data_dir, "web_support")
        self.assertIn(f"$wsTarget = '{expected_ws}'", script)
        self.assertIn(f"$wsBackup = '{expected_ws}{update_service.WEB_SUPPORT_BACKUP_SUFFIX}'", script)
        self.assertNotIn("_MEI", script)


class TestDownloadCacheReuse(unittest.TestCase):
    def _cached_exe(self, tmp: str, version: str = "9.9.9.0") -> str:
        folder = os.path.join(tmp, app_version.APP_NAME, "updates")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{app_version.APP_NAME}-{version}.exe")
        with open(path, "wb") as handle:
            handle.write(b"MZ" + b"\0" * product.MIN_PACKAGE_BYTES)
        return path

    def test_verified_package_is_reused_without_downloading(self):
        with tempfile.TemporaryDirectory() as tmp:
            cached = self._cached_exe(tmp)
            digest = update_service.file_sha256(cached)
            size = os.path.getsize(cached)
            seen = []
            with mock.patch.object(update_service.tempfile, "gettempdir", return_value=tmp), \
                    mock.patch.object(update_service.urllib.request, "urlopen") as urlopen:
                result = update_service.download_update_package(
                    "https://example.invalid/releases/Mei.exe",
                    "9.9.9.0",
                    digest,
                    size,
                    progress_callback=lambda received, total: seen.append((received, total)),
                )
            urlopen.assert_not_called()
            self.assertEqual(result, cached)
            self.assertEqual(seen, [(0, size), (size, size)])

    def test_cached_package_with_wrong_hash_is_replaced_not_trusted(self):
        with tempfile.TemporaryDirectory() as tmp:
            cached = self._cached_exe(tmp)
            drop_dir = os.path.join(tmp, "drop")
            os.makedirs(drop_dir)
            local = os.path.join(drop_dir, product.ASSET_NAME)
            with open(local, "wb") as handle:
                handle.write(b"MZ" + b"\x01" * product.MIN_PACKAGE_BYTES)
            digest = update_service.file_sha256(local)
            with mock.patch.object(update_service.tempfile, "gettempdir", return_value=tmp):
                result = update_service.download_update_package(local, "9.9.9.0", digest)
            self.assertEqual(result, cached)
            self.assertEqual(update_service.file_sha256(cached), digest)

    def test_verified_web_support_bundle_is_reused_without_downloading(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, app_version.APP_NAME, "updates")
            os.makedirs(folder, exist_ok=True)
            cached = os.path.join(folder, f"{app_version.APP_NAME}-9.9.9.0-web_support.zip")
            with open(cached, "wb") as handle:
                handle.write(b"PK" + b"\0" * 4096)
            digest = update_service.file_sha256(cached)
            size = os.path.getsize(cached)
            update = update_service.UpdateInfo(
                current_version="1.0.0.0",
                latest_version="9.9.9.0",
                download_url="https://example.invalid/Mei.exe",
                notes="",
                published_at="",
                has_update=True,
                web_support_url="https://example.invalid/Mei-9.9.9.0-web_support.zip",
                web_support_sha256=digest,
                web_support_size=size,
            )
            with mock.patch.object(update_service.tempfile, "gettempdir", return_value=tmp), \
                    mock.patch.object(update_service.urllib.request, "urlopen") as urlopen:
                result = update_service.download_web_support_package(update)
            urlopen.assert_not_called()
            self.assertEqual(result, cached)


class TestCleanupUpdaterSupportDirs(unittest.TestCase):
    def test_stale_updater_folders_are_swept_and_fresh_ones_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws_root = os.path.join(tmp, "web_support")
            os.makedirs(ws_root)
            stale = os.path.join(tmp, "mei-updater-old")
            fresh = os.path.join(tmp, "mei-updater-new")
            os.makedirs(stale)
            os.makedirs(fresh)
            with open(os.path.join(stale, "swap.log"), "w", encoding="utf-8") as handle:
                handle.write("old failure")
            old = time.time() - 10_000
            os.utime(stale, (old, old))
            with mock.patch.object(update_service.tempfile, "gettempdir", return_value=tmp), \
                    mock.patch.object(app_paths, "web_support_root", return_value=ws_root):
                result = update_service.cleanup_old_artifacts("", min_age_seconds=600)
            self.assertIn(stale, result["removed"])
            self.assertFalse(os.path.exists(stale))
            self.assertTrue(os.path.isdir(fresh))
            self.assertEqual(result["errors"], [])


class _FakeFuture:
    def __init__(self, result):
        self._result = result

    def result(self):
        return self._result


class _UpdateStub(app_shell_update.UpdateHandlingMixin):
    def __init__(self):
        self._closing = False
        self._update_check_running = True
        self._update_install_running = True
        self._pending_update_info = None
        self._update_install_automatic = False
        self.update_status_text = ""
        self.refreshed = 0
        self.persisted = 0
        self.shutdown_called = 0

    def refresh_shell(self):
        self.refreshed += 1

    def persist_state(self):
        self.persisted += 1
        return True

    def shutdown(self):
        self.shutdown_called += 1
        self._closing = True


class TestAutomaticUpdateFlow(unittest.TestCase):
    def _info(self):
        return update_service.UpdateInfo(
            current_version="1.0.0.0",
            latest_version="9.9.9.0",
            download_url="https://example.invalid/Mei.exe",
            notes="",
            published_at="",
            has_update=True,
        )

    def test_startup_check_starts_automatic_install_without_prompting(self):
        stub = _UpdateStub()
        stub._install_available_update = mock.Mock()
        with mock.patch.object(app_shell_update.QMessageBox, "question") as question:
            stub._finish_update_check(_FakeFuture(self._info()), manual=False)
        question.assert_not_called()
        stub._install_available_update.assert_called_once_with(automatic=True)

    def test_manual_check_still_asks_the_user(self):
        stub = _UpdateStub()
        stub.install_available_update = mock.Mock()
        with mock.patch.object(app_shell_update.QMessageBox, "question", return_value=app_shell_update.QMessageBox.Yes) as question:
            stub._finish_update_check(_FakeFuture(self._info()), manual=True)
        question.assert_called_once()
        stub.install_available_update.assert_called_once_with()

    def test_automatic_install_restarts_without_a_modal_info_box(self):
        stub = _UpdateStub()
        stub._update_install_automatic = True
        fake_app = mock.Mock()
        with mock.patch.object(app_shell_update.QApplication, "topLevelWidgets", return_value=[stub]), \
                mock.patch.object(app_shell_update.QApplication, "instance", return_value=fake_app), \
                mock.patch.object(update_service, "install_downloaded_update") as install, \
                mock.patch.object(app_shell_update.QMessageBox, "information") as information, \
                mock.patch.object(update_service, "local_channel_packages", return_value=[]):
            stub._finish_downloaded_update(_FakeFuture(r"C:\tmp\Mei.exe"), self._info())
        install.assert_called_once()
        information.assert_not_called()
        self.assertEqual(stub.persisted, 1)
        self.assertEqual(stub.shutdown_called, 1)
        fake_app.quit.assert_called_once()

    def test_manual_install_shows_info_then_shuts_down_and_quits(self):
        stub = _UpdateStub()
        stub._update_install_automatic = False
        fake_app = mock.Mock()
        with mock.patch.object(app_shell_update.QApplication, "topLevelWidgets", return_value=[stub]), \
                mock.patch.object(app_shell_update.QApplication, "instance", return_value=fake_app), \
                mock.patch.object(update_service, "install_downloaded_update"), \
                mock.patch.object(app_shell_update.QMessageBox, "information") as information, \
                mock.patch.object(update_service, "local_channel_packages", return_value=[]):
            stub._finish_downloaded_update(_FakeFuture(r"C:\tmp\Mei.exe"), self._info())
        information.assert_called_once()
        self.assertEqual(stub.shutdown_called, 1)
        fake_app.quit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
