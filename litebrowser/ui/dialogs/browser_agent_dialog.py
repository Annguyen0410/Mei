"""Human-approval control panel for the agentic browser controller."""
from __future__ import annotations

from litebrowser.qt import QtCore, QtWidgets
from litebrowser.core import prefs
from litebrowser.services import browser_agent_service
from litebrowser.ui import theme
from litebrowser.ui.browser_agent_controller import BrowserAgentController
from litebrowser.ui.dialogs.common import dialog_footer, primary_button, quiet_button

Qt = QtCore.Qt
QDialog = QtWidgets.QDialog
QLabel = QtWidgets.QLabel
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QPushButton = QtWidgets.QPushButton
QLineEdit = QtWidgets.QLineEdit
QCheckBox = QtWidgets.QCheckBox
QPlainTextEdit = QtWidgets.QPlainTextEdit
QMessageBox = QtWidgets.QMessageBox


class BrowserAgentDialog(QDialog):
    """Plan -> review every step -> approve -> run with stop/undo controls."""

    def __init__(self, base_dir: str, controller=None, parent=None):
        super().__init__(parent)
        self.base_dir = base_dir
        self.controller = controller or BrowserAgentController(base_dir, parent, parent=self)
        self.plan = None
        self.last_summary = None
        self._running = False
        self.setWindowTitle("Browser agent")
        self.setModal(True)
        self.setMinimumWidth(620)
        self.setStyleSheet(theme.dialog_qss(prefs.resolved_auto_theme(base_dir), prefs.get_accent(base_dir)))

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        heading = QLabel("Browser agent — approval first")
        heading.setObjectName("DialogTitle")
        layout.addWidget(heading)
        intro = QLabel(
            "Describe a goal, review every proposed action, then approve what may run. "
            "Passwords and file:// pages are blocked, and every action is logged."
        )
        intro.setObjectName("MutedLabel")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        settings_box = QtWidgets.QFrame()
        settings_box.setObjectName("DialogCard")
        settings_layout = QtWidgets.QVBoxLayout(settings_box)
        settings_layout.setContentsMargins(12, 10, 12, 10)
        settings_layout.setSpacing(6)
        self.chk_enabled = QCheckBox("Allow the browser agent to control tabs in this profile")
        self.chk_enabled.setChecked(browser_agent_service.is_agent_enabled(base_dir))
        self.chk_enabled.toggled.connect(self._on_enabled_toggled)
        settings_layout.addWidget(self.chk_enabled)
        domains_row = QtWidgets.QHBoxLayout()
        domains_row.setSpacing(6)
        domains_label = QLabel("Allowed domains")
        domains_row.addWidget(domains_label)
        self.ed_domains = QLineEdit()
        self.ed_domains.setAccessibleName("Allowed domains")
        self.ed_domains.setToolTip("Comma-separated hostnames, e.g. docs.python.org, wikipedia.org. Use * for any public site.")
        self.ed_domains.setText(", ".join(browser_agent_service.get_allowed_domains(base_dir)))
        self.ed_domains.editingFinished.connect(self._save_domains)
        domains_row.addWidget(self.ed_domains, 1)
        settings_layout.addLayout(domains_row)
        self.lbl_domain_hint = QLabel("Use * for any public http(s) site, or list domains to restrict navigation.")
        self.lbl_domain_hint.setObjectName("MutedLabel")
        self.lbl_domain_hint.setWordWrap(True)
        settings_layout.addWidget(self.lbl_domain_hint)
        layout.addWidget(settings_box)

        goal_label = QLabel("Goal")
        layout.addWidget(goal_label)
        self.ed_goal = QLineEdit()
        self.ed_goal.setPlaceholderText("e.g. Open example.com, extract the text, then save it as a note")
        self.ed_goal.setAccessibleName("Browser agent goal")
        self.ed_goal.returnPressed.connect(self._plan_goal)
        layout.addWidget(self.ed_goal)
        plan_row = QtWidgets.QHBoxLayout()
        plan_row.setSpacing(8)
        self.btn_plan = primary_button("Plan actions", "Ask Mei to propose browser steps for this goal")
        self.btn_plan.clicked.connect(self._plan_goal)
        plan_row.addWidget(self.btn_plan)
        self.lbl_status = QLabel("Idle")
        self.lbl_status.setObjectName("MutedLabel")
        self.lbl_status.setWordWrap(True)
        plan_row.addWidget(self.lbl_status, 1)
        layout.addLayout(plan_row)

        plan_label = QLabel("Proposed actions (untick anything you do not approve)")
        layout.addWidget(plan_label)
        self.list_plan = QListWidget()
        self.list_plan.setObjectName("LedgerList")
        self.list_plan.setMinimumHeight(130)
        layout.addWidget(self.list_plan)

        action_row = QtWidgets.QHBoxLayout()
        action_row.setSpacing(8)
        self.btn_run = primary_button("Approve selected & run", "Run only the ticked, allowed actions")
        self.btn_run.setEnabled(False)
        self.btn_run.clicked.connect(self._approve_and_run)
        action_row.addWidget(self.btn_run)
        self.btn_stop = quiet_button("Stop", "Stop the running plan before its next action")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._stop)
        action_row.addWidget(self.btn_stop)
        self.btn_undo = quiet_button("Undo last", "Undo the last reversible browser action")
        self.btn_undo.setEnabled(False)
        self.btn_undo.clicked.connect(self._undo)
        action_row.addWidget(self.btn_undo)
        action_row.addStretch(1)
        layout.addLayout(action_row)

        log_label = QLabel("Recent action log")
        layout.addWidget(log_label)
        self.list_log = QListWidget()
        self.list_log.setObjectName("LedgerList")
        self.list_log.setMaximumHeight(110)
        layout.addWidget(self.list_log)
        dialog_footer(layout, close=True)
        self._refresh_log()
        self._sync_enabled_state()

    # -- settings -----------------------------------------------------------
    def _on_enabled_toggled(self, checked):
        browser_agent_service.set_agent_enabled(self.base_dir, bool(checked))
        self._sync_enabled_state()

    def _save_domains(self):
        domains = browser_agent_service.set_allowed_domains(self.base_dir, self.ed_domains.text())
        self.ed_domains.setText(", ".join(domains.get("allowed_domains", ["*"])))
        self.lbl_status.setText("Allowlist saved: " + ", ".join(domains.get("allowed_domains", ["*"])))

    def _sync_enabled_state(self):
        enabled = self.chk_enabled.isChecked()
        self.btn_plan.setEnabled(enabled and not self._running)
        self.btn_run.setEnabled(bool(self.plan and self.plan.get("valid") and not self._running and enabled))
        self.btn_stop.setEnabled(self._running)
        self.btn_undo.setEnabled(bool(getattr(self.controller, "_undo_stack", [])) and not self._running)
        if not enabled:
            self.lbl_status.setText("Browser agent is off. Tick the box above to enable it for this profile.")

    # -- planning -----------------------------------------------------------
    def _plan_goal(self):
        if self._running:
            return
        if not browser_agent_service.is_agent_enabled(self.base_dir):
            self.lbl_status.setText("Enable the browser agent first.")
            return
        goal = (self.ed_goal.text() or "").strip()
        if not goal:
            self.lbl_status.setText("Type a goal first.")
            return
        self.lbl_status.setText("Reading the current tab and planning...")
        self.btn_plan.setEnabled(False)
        self.btn_run.setEnabled(False)
        self.plan = None
        QtWidgets.QApplication.processEvents()

        def with_context(context):
            context = context if isinstance(context, dict) else {}
            try:
                plan = browser_agent_service.plan_browser_goal(
                    self.base_dir,
                    goal,
                    page_context=context.get("text", ""),
                    current_url=context.get("url", ""),
                )
            except Exception as exc:  # noqa: BLE001 - show the error, never crash the dialog
                self.lbl_status.setText(f"Planning failed: {exc}")
                self.btn_plan.setEnabled(True)
                return
            self._show_plan(plan)

        try:
            self.controller.capture_context(with_context)
        except Exception:  # noqa: BLE001
            with_context({})

    def _show_plan(self, plan: dict):
        self.plan = plan
        self.list_plan.clear()
        for step in plan.get("steps", []):
            text = f"{int(step.get('index', 0)) + 1}. {browser_agent_service.describe_step(step)}"
            reason = step.get("reason")
            if reason:
                text += f"\n    {reason}"
            if not step.get("allowed"):
                text += f"\n    BLOCKED: {step.get('blocked_reason', 'not allowed')}"
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, int(step.get("index", 0)))
            if step.get("allowed"):
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked)
            else:
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            self.list_plan.addItem(item)
        if plan.get("valid"):
            count = len(plan.get("steps", []))
            planner = plan.get("planner", "rules")
            self.lbl_status.setText(f"Plan ready ({count} step{'s' if count != 1 else ''}, {planner}). Review and approve.")
        else:
            reasons = "; ".join(item.get("reason", "") for item in plan.get("errors", []))
            self.lbl_status.setText("Plan blocked: " + (reasons or "invalid plan"))
        self.btn_plan.setEnabled(self.chk_enabled.isChecked())
        self.btn_run.setEnabled(bool(plan.get("valid")) and self.chk_enabled.isChecked())

    # -- execution ----------------------------------------------------------
    def _selected_indices(self):
        indices = []
        for row in range(self.list_plan.count()):
            item = self.list_plan.item(row)
            if item.flags() & Qt.ItemIsUserCheckable and item.checkState() == Qt.Checked:
                indices.append(int(item.data(Qt.UserRole)))
        return indices

    def _approve_and_run(self):
        if self._running or not self.plan or not self.plan.get("valid"):
            return
        indices = self._selected_indices()
        if not indices:
            self.lbl_status.setText("Tick at least one proposed action to run.")
            return
        answer = QMessageBox.question(
            self,
            "Approve browser actions",
            f"Run {len(indices)} approved browser action{'s' if len(indices) != 1 else ''}?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            self.lbl_status.setText("Cancelled — nothing was run.")
            return
        self._running = True
        self._sync_enabled_state()
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.lbl_status.setText("Running approved actions...")
        started = self.controller.execute_plan(
            self.plan,
            step_indices=indices,
            on_progress=self._on_progress,
            on_done=self._on_done,
        )
        if not started:
            # Controller may call on_done synchronously for disabled/invalid plans.
            if self._running:
                self._running = False
                self._sync_enabled_state()

    def _on_progress(self, event: dict):
        if not isinstance(event, dict):
            return
        status = event.get("status")
        if status == "running":
            self.lbl_status.setText(f"Running: {browser_agent_service.describe_step({'action': event.get('action', '')})}...")
        elif status == "done":
            self.lbl_status.setText(f"Done: {event.get('result') or event.get('action', '')}")
        elif status == "failed":
            self.lbl_status.setText(f"Failed: {event.get('error') or 'action failed'}")
        self._refresh_log()

    def _on_done(self, summary: dict):
        self._running = False
        self.last_summary = summary
        self._sync_enabled_state()
        self.btn_run.setEnabled(bool(self.plan and self.plan.get("valid")) and self.chk_enabled.isChecked())
        if summary.get("stopped"):
            self.lbl_status.setText("Stopped. Completed actions are in the log.")
        elif summary.get("ok"):
            count = len(summary.get("results", []))
            self.lbl_status.setText(f"Finished {count} action{'s' if count != 1 else ''}.")
        else:
            self.lbl_status.setText("Run failed: " + str(summary.get("error") or "unknown error"))
        self._refresh_log()

    def _stop(self):
        self.controller.stop()
        self.lbl_status.setText("Stopping after the current action...")

    def _undo(self):
        if self.controller.undo_last():
            self.lbl_status.setText("Undid the last reversible action.")
        else:
            self.lbl_status.setText("Nothing reversible to undo.")
        self._sync_enabled_state()
        self._refresh_log()

    def _refresh_log(self):
        self.list_log.clear()
        try:
            entries = list(reversed(browser_agent_service.load_action_log(self.base_dir, 20)))
        except Exception:
            entries = []
        for entry in entries:
            when = ""
            try:
                import time

                when = time.strftime("%H:%M:%S", time.localtime(int(entry.get("ts") or 0)))
            except (TypeError, ValueError, OverflowError, OSError):
                when = ""
            line = f"{when}  {entry.get('action', '')}  [{entry.get('status', '')}]"
            result = entry.get("result") or entry.get("error")
            if result:
                line += f" — {str(result)[:120]}"
            self.list_log.addItem(line)
