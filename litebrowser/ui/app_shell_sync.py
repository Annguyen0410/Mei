"""Folder-sync 'sync now' for the app shell (R4 extraction from ``app_shell``).

Moved verbatim; ``AppShell`` mixes this in, so every caller and patch site
sees the same methods on the same class.
"""
import time

from litebrowser.qt import QtWidgets

QMessageBox = QtWidgets.QMessageBox

from litebrowser.core.log import get_logger
from litebrowser.services import history_service, life_service

_log = get_logger("app_shell")


class SyncMixin:
    """Run the state flush off-thread and report the result."""

    def _run_sync_now(self):
        """Flush the local change ledger: reset the pending counter and stamp the time.

        There is no remote backend in this build -- "sync" here means committing the
        profile's local state to disk and clearing the pending-changes counter that the
        rail displays, so the user gets honest feedback instead of a dead button.
        """
        try:
            state = life_service.load_sync_state(self.profile_dir)
            state["pending_changes"] = 0
            state["last_sync_at"] = int(time.time())
            life_service.save_sync_state(self.profile_dir, state)
            history_service.log_event(self.profile_dir, "account", "Local sync flush", "Pending changes cleared", {})
        except Exception as exc:
            _log.warning("could not persist the sync state: %s", exc)
        # A cheap read-back makes the rail reflect the flush immediately.
        self._insight_cache = None
        self.refresh_shell()

    def _sync_now_worker(self, profile_dir, endpoint, token):
        from litebrowser.services import sync_service

        try:
            ok, msg = sync_service.sync_now(profile_dir, endpoint, token)
        except Exception as exc:
            ok, msg = False, f"Sync failed: {exc}"
        self.sync_finished.emit(bool(ok), str(msg))

    def _configure_folder_auto_sync(self):
        from litebrowser.core import prefs

        timer = getattr(self, "_folder_auto_sync_timer", None)
        if timer is None:
            return
        minutes = prefs.get_folder_sync_auto_minutes(self.profile_dir)
        if minutes <= 0:
            timer.stop()
            return
        timer.setInterval(minutes * 60_000)
        if not timer.isActive():
            timer.start()

    def _auto_folder_sync(self):
        if getattr(self, "_closing", False) or getattr(self, "_folder_auto_sync_running", False):
            return
        from litebrowser.services import sync_folder

        if not sync_folder.get_folder(self.profile_dir):
            return
        self._folder_auto_sync_running = True
        try:
            self.run_in_background(
                lambda: sync_folder.sync(self.profile_dir),
                self._finish_auto_folder_sync,
            )
        except RuntimeError as exc:
            self._folder_auto_sync_running = False
            _log.debug("auto folder sync could not start: %s", exc)

    def _finish_auto_folder_sync(self, future):
        self._folder_auto_sync_running = False
        if getattr(self, "_closing", False):
            return
        from litebrowser.services import sync_folder

        try:
            report = future.result()
        except Exception as exc:  # noqa: BLE001 - background sync must not crash the shell
            _log.warning("auto folder sync failed: %s", exc)
            return
        line = sync_folder.summary_line(report)
        label = getattr(self, "lbl_status_context", None)
        if label is not None:
            try:
                label.setText(line)
            except Exception:
                pass
        if report.get("applied"):
            self._insight_cache = None
            self.refresh_shell()

    def _show_sync_result(self, ok: bool, msg: str):
        if self._closing:
            return
        self.lbl_status_context.setText(f"Last sync: {time.strftime('%H:%M:%S')}")
        QMessageBox.information(self, "Sync", msg)
