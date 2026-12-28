"""Scheduled chores for the app shell (R4 extraction from ``app_shell``).

Moved verbatim; ``AppShell`` mixes this in, so every caller and patch site
sees the same methods on the same class.
"""
import threading
import time

from litebrowser.qt import QtCore

QTimer = QtCore.QTimer
QUrl = QtCore.QUrl

from litebrowser.core import prefs
from litebrowser.services import backup_scheduler


class RoutinesMixin:
    """Backup sweeps, the routines timer, and study/break reminders."""

    def _maybe_scheduled_backup(self):
        """Ask the scheduler off the GUI thread; one attempt at a time."""
        if self._closing:
            return

        def work():
            try:
                result = self._backup_scheduler.run_if_due()
            except Exception as exc:  # visible in the status strip, never silent
                result = backup_scheduler.SchedulerResult("failed", error=str(exc))
            if not self._closing:
                self.scheduled_backup_done.emit(result)

        threading.Thread(target=work, name="mei-backup-scheduler", daemon=True).start()

    def _finish_scheduled_backup(self, result):
        if self._closing:
            return
        status = getattr(result, "status", "failed")
        if status == "created":
            self.lbl_sync_pill.setText("Backup saved")
            self.lbl_sync_pill.setToolTip("A scheduled backup was verified and saved.")
            if hasattr(self, "storage_banner"):
                self.storage_banner.refresh()
        elif status == "failed":
            self.lbl_sync_pill.setText("Backup failed")
            self.lbl_sync_pill.setToolTip(
                getattr(result, "error", "") or "Scheduled backup failed"
            )

    def _init_routines_timer(self):
        """30s scheduler tick — fires due routines once per day each."""
        self._routines_timer = QTimer(self)
        self._routines_timer.setInterval(30 * 1000)
        self._routines_timer.timeout.connect(self._tick_routines)
        self._routines_timer.start()

    def _tick_routines(self):
        from litebrowser.services import routines_service

        for routine in routines_service.due_routines(self.profile_dir):
            routines_service.mark_fired(self.profile_dir, routine["id"], time.strftime("%Y-%m-%d"))
            self.system_notify("Routine: " + routine["name"], " · ".join(routine["actions"][:3]))
            for action in routine["actions"]:
                if action.startswith("/"):
                    self.omnibar.setText(action)
                    self.handle_omnibar()
                elif " " not in action and "." in action:
                    url = action if action.startswith("http") else "https://" + action
                    self.browser_page.add_new_tab(QUrl(url), routine["name"], is_active=False)

    def _init_study_reminder(self):
        """The loop, out loud: Mei starts the recommendation instead of waiting.

        The break timer watches the pour; this one watches the *day* and asks
        ``study_flow`` whether anything is worth a native toast. Prefs hold the
        gap (0 disables it); quiet hours and the silence during a running pour
        are the loop's own rules, so every surface keeps the same manners.
        """
        self._last_study_nudge = 0.0
        self._study_reminder_timer = QTimer(self)
        self._study_reminder_timer.setInterval(60 * 1000)
        self._study_reminder_timer.timeout.connect(self._check_study_reminder)
        self._study_reminder_timer.start()

    def _check_study_reminder(self):
        try:
            minutes = prefs.get_study_reminder_minutes(self.profile_dir)
            if not minutes:
                return
            from litebrowser.services import study_flow

            nudge = study_flow.reminder(
                self.profile_dir, last_sent=self._last_study_nudge, min_gap_minutes=minutes
            )
            if not nudge:
                return
            self._last_study_nudge = time.time()
            self.system_notify(nudge.get("title", "Study loop"), nudge.get("message", ""))
        except Exception as exc:
            # A timer slot that raises can abort the whole process on PyQt5, and a
            # reminder is never worth that: log it and stay quiet until the next tick.
            from litebrowser.core.log import get_logger

            get_logger("app_shell").debug("study reminder failed: %s", exc)

    def _init_break_reminders(self):
        """20-20-20 eye rest + a nudge when a focus pour ends (30s check)."""
        self._break_timer = QTimer(self)
        self._break_timer.setInterval(30 * 1000)
        self._break_timer.timeout.connect(self._check_breaks)
        self._break_timer.start()
        self._last_break_nudge = 0

    def _check_breaks(self):
        from litebrowser.services import focus_service

        now = time.time()
        session = focus_service.focus_status(self.profile_dir)
        if session.get("running"):
            remaining = int(session.get("remaining", 0) or 0)
            # A 20-20-20 nudge every 20 minutes inside a long pour.
            if 0 < remaining and (remaining % 1200) < 30 and now - self._last_break_nudge > 300:
                self._last_break_nudge = now
                self.system_notify("Eye break ☕", "Look 20 feet away for 20 seconds.")
        # Pour just finished → celebrate + suggest a stand-up break.
        if getattr(self, "_pour_was_running", False) and not session.get("running"):
            self.system_notify("Pour finished ☕", "Stand up, stretch, refill your cup.")
        self._pour_was_running = bool(session.get("running"))
