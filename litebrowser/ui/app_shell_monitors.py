"""Page monitor wiring for the app shell (R4 extraction from ``app_shell``).

Moved verbatim; ``AppShell`` mixes this in, so every caller and patch site
sees the same methods on the same class.
"""
from litebrowser.qt import QtCore

QTimer = QtCore.QTimer


class PageMonitorMixin:
    """Background page-change monitors (price/stock watches) polled on a timer."""

    def _init_page_monitor(self):
        """Poll watched pages every 15 min on the executor (raw HTML hash)."""
        self._monitor_timer = QTimer(self)
        self._monitor_timer.setInterval(5 * 60 * 1000)
        self._monitor_timer.timeout.connect(self._check_page_monitors)
        self._monitor_timer.start()
        self._monitor_check_running = False

    def _check_page_monitors(self):
        """Check a small batch off the GUI thread; never queue overlapping runs."""
        if getattr(self, "_closing", False) or getattr(self, "_monitor_check_running", False):
            return
        from litebrowser.services import page_monitor

        due = page_monitor.due_monitors(self.profile_dir)
        if not due:
            return
        # A slow page must not make the timer stack workers: four per tick keeps
        # the executor free for sync/update work and the queue bounded.
        batch = due[:4]
        self._monitor_check_running = True

        def _run():
            outcomes = []
            for monitor in batch:
                result = page_monitor.check_monitor(self.profile_dir, monitor["id"])
                outcomes.append((monitor["title"], result))
            return outcomes

        # Marshal back to the GUI thread via a queued signal (same pattern as
        # update_checked); AppShell has no _worker_relay - that lives on the
        # browser window.
        future = self._executor.submit(_run)
        future.add_done_callback(lambda f: self.monitor_checked.emit(f))

    def _on_monitor_checked(self, future):
        self._monitor_check_running = False
        if self._closing:
            return
        try:
            outcomes = future.result() or []
        except Exception as exc:
            # A crashed worker must not leave the guard stuck forever.
            from litebrowser.core.log import get_logger

            get_logger("app_shell").debug("page monitor worker failed: %s", exc)
            return
        for title, result in outcomes:
            if result.get("status") == "changed":
                self.system_notify("Page changed 📄", title)
