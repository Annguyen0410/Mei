"""Update handling for the app shell (R4 extraction from ``app_shell``).

Moved verbatim; ``AppShell`` mixes this in, so every caller and patch site
sees the same methods on the same class.
"""
import sys
import webbrowser

from litebrowser.qt import QtWidgets

QApplication = QtWidgets.QApplication
QMessageBox = QtWidgets.QMessageBox

from litebrowser.core import app_version
from litebrowser.core.log import get_logger
from litebrowser.services import update_service

_log = get_logger("app_shell")


class UpdateHandlingMixin:
    """Self-update flow: channel poll, download progress, install on restart."""

    def _startup_update_check(self):
        # A self-update keeps the previous build as ``.bak`` and downloads a
        # ~170 MB copy of the installer. Sweep both before polling the channel so
        # an update is space-neutral instead of slowly eating the disk.
        try:
            update_service.cleanup_old_artifacts()
        except Exception as exc:
            _log.debug("old update artifacts could not be cleaned up: %s", exc)
        self.run_update_check(manual=False)

    def open_release_page(self, url: str | None = None):
        target = (url or app_version.RELEASES_PAGE_URL or "").strip()
        if not target:
            QMessageBox.information(
                self,
                "Updates",
                "No release page is configured in this build. "
                "Set LITEBROWSER_RELEASES_PAGE_URL when publishing a fork.",
            )
            return
        webbrowser.open(target)

    def run_update_check(self, manual: bool = False):
        if self._update_check_running:
            if manual:
                QMessageBox.information(self, "Update", "Mei is already checking for updates. Please wait a few seconds and try again.")
            return
        self._update_check_running = True
        self.update_status_text = "Checking for updates..."
        self.refresh_shell()
        future = self._executor.submit(update_service.check_for_updates)
        future.add_done_callback(lambda done: self.update_checked.emit(done, manual))

    def install_available_update(self):
        info = self._pending_update_info
        if not info or not info.has_update:
            QMessageBox.information(self, "Update", "There is no update package ready to install yet.")
            return
        if self._update_install_running:
            QMessageBox.information(self, "Update", "Mei is already downloading the update.")
            return
        if not getattr(sys, "frozen", False):
            QMessageBox.information(
                self,
                "Update",
                "Auto-update that replaces the executable only works in a built .exe. The Python version can only open the release page.",
            )
            self.open_release_page(info.release_url or info.download_url)
            return
        self._update_install_running = True
        self.update_status_text = f"Downloading {info.latest_version} — verifying before install..."
        self.refresh_shell()
        future = self._executor.submit(
            update_service.download_and_stage_update,
            info,
            progress_callback=lambda received, total: self.update_progress.emit(received, total),
        )
        future.add_done_callback(lambda done: self.update_downloaded.emit(done, info))

    def _on_update_progress(self, received: int, total: int):
        if self._closing:
            return
        received = max(0, int(received or 0))
        total = max(0, int(total or 0))
        if not received and not total:
            return
        if total:
            percent = min(100, int(received * 100 / total))
            text = (
                f"Downloading update — {percent}% "
                f"({received / (1024 * 1024):.1f} of {total / (1024 * 1024):.1f} MB). "
                "Verifying after download."
            )
        else:
            text = (
                f"Downloading update — {received / (1024 * 1024):.1f} MB. "
                "Verifying after download."
            )
        if text != self.update_status_text:
            self.update_status_text = text
            self.refresh_shell()

    def _finish_update_check(self, future, manual: bool):
        if self._closing:
            return
        self._update_check_running = False
        try:
            info = future.result() if future is not None else None
        except Exception as exc:
            self.update_status_text = update_service.format_error(exc)
            self.refresh_shell()
            if manual:
                QMessageBox.warning(self, "Update", self.update_status_text)
            return
        if info is None:
            return

        if info.has_update:
            self._pending_update_info = info
            published = f"\nPublished: {info.published_at}" if info.published_at else ""
            notes = f"\n\nNotes:\n{info.notes}" if info.notes else ""
            safe_url = update_service.redact_url(info.download_url)
            self.update_status_text = f"A new version {info.latest_version} is available. You are on {info.current_version}."
            self.refresh_shell()
            # Startup checks are automatic: default to "No" so a stray Enter can
            # never start replacing the executable. Only an explicit
            # "Check for updates" pre-selects Yes.
            default_button = QMessageBox.Yes if manual else QMessageBox.No
            result = QMessageBox.question(
                self,
                "Update available",
                f"Mei {info.latest_version} is available.{published}\nDownload: {safe_url}{notes}\n\nDownload and install now?",
                QMessageBox.Yes | QMessageBox.No,
                default_button,
            )
            if result == QMessageBox.Yes:
                self.install_available_update()
            return

        self._pending_update_info = info
        self.update_status_text = f"You are on the latest version ({info.current_version})."
        self.refresh_shell()
        if manual:
            QMessageBox.information(self, "Update", self.update_status_text)

    def _finish_downloaded_update(self, future, info):
        if self._closing:
            return
        self._update_install_running = False
        try:
            package_path = future.result() if future is not None else None
        except Exception as exc:
            self.update_status_text = update_service.format_error(exc)
            self.refresh_shell()
            QMessageBox.warning(self, "Update", self.update_status_text)
            return
        if package_path is None:
            return

        windows = [window for window in QApplication.topLevelWidgets() if isinstance(window, type(self)) and not window._closing]
        if not all(window.persist_state() for window in windows):
            self.update_status_text = "Update downloaded. Save your pending edits before installing."
            return
        self.update_status_text = f"Update {info.latest_version} verified. Applying update..."
        self.refresh_shell()
        try:
            update_service.install_downloaded_update(
                package_path, update_service.local_channel_packages(), info.sha256, info.size
            )
        except Exception as exc:
            # The web_support bundle (if any) is already swapped in; an exe
            # failure must not leave sites newer than the build (R2).
            update_service.rollback_web_support()
            self.update_status_text = update_service.format_error(exc)
            self.refresh_shell()
            QMessageBox.warning(self, "Update", self.update_status_text)
            return

        QMessageBox.information(
            self,
            "Update",
            "Mei will close to replace the new .exe, then reopen automatically. Your current session will be saved before quitting.",
        )
        QApplication.instance().quit()
