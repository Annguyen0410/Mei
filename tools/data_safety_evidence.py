"""Synthetic-profile data-safety evidence for the release checklist.

Runs backup, verification, preview, confirmed restore, rollback recovery,
record restore, corrupt-store quarantine, storage-health warnings, conflict
deduplication and scheduled backup checks against temporary profiles. Real GUI
interaction, disk-full, power-loss and live two-device sync are explicitly
recorded as NOT TESTED because they cannot be exercised headlessly here.

Run:
    python tools/data_safety_evidence.py --out docs/reports/data-safety-evidence.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from litebrowser.core import prefs, storage_catalog, storage_health, storage_utils  # noqa: E402
from litebrowser.services import (  # noqa: E402
    backup_scheduler,
    backup_service,
    conflict_service,
    life_service,
    personal_plan,
    record_restore_service,
    restore_service,
    sync_service,
)


def _canonical(path: str) -> str:
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


def _read_bytes(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def build_report() -> dict:
    checks: list[dict] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    with tempfile.TemporaryDirectory(prefix="mei-datasafety-") as tmp:
        def new_base(name: str) -> str:
            path = prefs.ensure_profile_layout(os.path.join(tmp, name, "profile"))
            dest = os.path.join(tmp, name, "backups")
            os.makedirs(dest, exist_ok=True)
            return path, dest

        # 1. Backup verification and forbidden-content exclusion.
        base, dest = new_base("backup")
        life_service.add_task(base, "Synthetic task")
        prefs.save_bookmarks(
            base, [{"title": "Synthetic bookmark", "url": "https://example.test/safe"}]
        )
        for decoy, body in (
            ("secrets.dat", b"decoy-secret-bytes"),
            ("proxy_config.json", b'{"password":"decoy"}'),
        ):
            with open(os.path.join(base, decoy), "wb") as handle:
                handle.write(body)
        os.makedirs(os.path.join(base, "BrowserData"), exist_ok=True)
        with open(os.path.join(base, "BrowserData", "Cookies"), "wb") as handle:
            handle.write(b"decoy-cookie")

        created = backup_service.create_backup(base, destination=dest)
        verified = backup_service.verify_backup(created.path) if created.ok else {"ok": False}
        manifest_files = verified.get("manifest", {}).get("files", [])
        arc_names = {str(row.get("path") or row.get("arcname") or "") for row in manifest_files}
        leaked = [
            name
            for name in arc_names
            if name in {"secrets.dat", "proxy_config.json"} or name.startswith("BrowserData")
        ]
        record(
            "backup_created_and_verified_manifest",
            bool(created.ok)
            and bool(verified.get("ok"))
            and bool(manifest_files)
            and not leaked,
            f"path={os.path.basename(created.path)} files={len(manifest_files)} leaked={leaked}",
        )

        # 2. Restore refuses without confirmation and previews without writing.
        life_service.add_task(base, "Current task")
        preview = restore_service.preview(base, created.path, categories=["tasks"])
        unconfirmed_refused = False
        try:
            restore_service.restore(base, created.path, categories=["tasks"], confirm=False)
        except restore_service.RestoreError as exc:
            unconfirmed_refused = "confirmation" in str(exc).lower()
        record(
            "restore_preview_ok_and_unconfirmed_refused",
            bool(preview.get("ok"))
            and preview.get("status") == "ready"
            and unconfirmed_refused
            and any(row.get("title") == "Current task" for row in life_service.load_tasks(base)),
            f"preview_status={preview.get('status')} unconfirmed_refused={unconfirmed_refused}",
        )

        # 3. Confirmed restore creates a verified pre-restore backup and journal.
        restored = restore_service.restore(base, created.path, categories=["tasks"], confirm=True)
        titles_after = [row.get("title") for row in life_service.load_tasks(base)]
        pre_ok = bool(restored.pre_restore_backup) and os.path.isfile(restored.pre_restore_backup)
        pre_verified = backup_service.verify_backup(restored.pre_restore_backup) if pre_ok else {}
        journal = {}
        if restored.journal_path and os.path.isfile(restored.journal_path):
            with open(restored.journal_path, encoding="utf-8") as handle:
                journal = json.load(handle)
        record(
            "confirmed_restore_with_pre_restore_backup_and_journal",
            bool(restored.ok)
            and titles_after == ["Synthetic task"]
            and pre_ok
            and bool(pre_verified.get("ok"))
            and journal.get("state") in {"COMMITTED", "RESOLVED"},
            f"ok={restored.ok} titles={titles_after} pre_restore_verified={bool(pre_verified.get('ok'))} "
            f"journal_state={journal.get('state')}",
        )

        # 4. Interrupted restore rolls back to the verified original bytes.
        base_rb, dest_rb = new_base("rollback")
        life_service.add_task(base_rb, "Original")
        rb_backup = backup_service.create_backup(base_rb, destination=dest_rb)
        life_service.add_task(base_rb, "Current after backup")
        tasks_path = os.path.join(base_rb, "tasks.json")
        before = _read_bytes(tasks_path)
        target = _canonical(tasks_path)
        real_write = restore_service._write_bytes_atomic
        seen = {"writes": 0}

        def _crash_after_first_write(path, data):
            real_write(path, data)
            if _canonical(path) == target:
                seen["writes"] += 1
                if seen["writes"] >= 1:
                    raise KeyboardInterrupt("simulated process termination")

        crashed = False
        with mock.patch.object(restore_service, "_write_bytes_atomic", side_effect=_crash_after_first_write):
            try:
                restore_service.restore(base_rb, rb_backup.path, categories=["tasks"], confirm=True)
            except KeyboardInterrupt:
                crashed = True
        recovered = restore_service.recover_interrupted(base_rb)
        after = _read_bytes(tasks_path)
        rb_journal = {}
        if os.path.isfile(restore_service.journal_path(base_rb)):
            with open(restore_service.journal_path(base_rb), encoding="utf-8") as handle:
                rb_journal = json.load(handle)
        record(
            "interrupted_restore_rolls_back",
            crashed
            and seen["writes"] == 1
            and recovered.get("status") == "rolled_back"
            and after == before
            and rb_journal.get("state") == "ROLLED_BACK",
            f"crashed={crashed} recovered={recovered.get('status')} "
            f"bytes_restored={after == before} journal={rb_journal.get('state')}",
        )

        # 5. Record restore: preview, confirmation required, as_new refusal.
        base_rec, dest_rec = new_base("record")
        task = life_service.add_task(base_rec, "Recover me")
        rec_backup = backup_service.create_backup(base_rec, destination=dest_rec)
        life_service.remove_task(base_rec, task["id"])
        rec_preview = record_restore_service.preview(base_rec, rec_backup.path, "tasks", task["id"])
        unconfirmed_raised = False
        try:
            record_restore_service.restore(base_rec, rec_backup.path, "tasks", task["id"])
        except record_restore_service.RecordRestoreError:
            unconfirmed_raised = True
        rec_restored = record_restore_service.restore(
            base_rec, rec_backup.path, "tasks", task["id"], confirm=True
        )
        rows_changed = life_service.load_tasks(base_rec)
        for row in rows_changed:
            if row.get("id") == task["id"]:
                row["title"] = "Edited after restore"
        life_service.save_tasks(base_rec, rows_changed)
        as_new = record_restore_service.restore(
            base_rec, rec_backup.path, "tasks", task["id"], mode="as_new", confirm=True
        )
        tasks_now = life_service.load_tasks(base_rec)
        original_ids = [row.get("id") for row in tasks_now if row.get("id") == task["id"]]
        new_ids = [
            row.get("id")
            for row in tasks_now
            if row.get("id") not in {task["id"]}
        ]
        record(
            "record_restore_confirmation_and_as_new_does_not_overwrite",
            bool(rec_preview.get("ok"))
            and rec_preview.get("exists") is False
            and unconfirmed_raised
            and bool(rec_restored.get("ok"))
            and len(original_ids) == 1
            and bool(as_new.get("ok"))
            and as_new.get("record_id") not in {None, task["id"]}
            and len(new_ids) == 1,
            f"preview_ok={rec_preview.get('ok')} unconfirmed_refused={unconfirmed_raised} "
            f"restored={rec_restored.get('ok')} as_new_ok={as_new.get('ok')} "
            f"as_new_id_distinct={as_new.get('record_id') != task['id']} count={len(tasks_now)}",
        )

        # 6. Corrupt store: visible health warning, preserved backup, write refused.
        base_corrupt, _ = new_base("corrupt")
        life_service.save_tasks(base_corrupt, [])
        corrupt_path = os.path.join(base_corrupt, "tasks.json")
        with open(corrupt_path, "w", encoding="utf-8") as handle:
            handle.write("{broken")
        checked = storage_health.read_json_checked(corrupt_path)
        # A normal app read goes through storage_utils.read_json, which preserves
        # the corrupt bytes before marking the store write-blocked.
        storage_utils.read_json(corrupt_path, [])
        write_refused = False
        try:
            storage_utils.write_json(corrupt_path, [])
        except OSError:
            write_refused = True
        preserved = [
            name for name in os.listdir(base_corrupt) if ".corrupt-" in name and name.endswith(".bak")
        ]
        unavailable = [row.get("name") for row in storage_health.unavailable_stores(base_corrupt)]
        summary = storage_health.health_summary(base_corrupt)
        record(
            "corrupt_store_warning_and_preserved_backup",
            not checked.ok
            and checked.status == "malformed_json"
            and write_refused
            and bool(preserved)
            and open(corrupt_path, encoding="utf-8").read() == "{broken"
            and "tasks.json" in unavailable
            and summary.get("healthy") is False,
            f"status={checked.status} write_refused={write_refused} preserved={len(preserved)} "
            f"unavailable={unavailable} healthy={summary.get('healthy')}",
        )

        # 7. Migration coverage is explicit (3 journaled / 22 legacy of 25).
        coverage = storage_catalog.migration_coverage()
        journaled = int(coverage.get("journaled") or 0)
        total = int(coverage.get("total") or 0)
        record(
            "migration_coverage_3_of_25_journaled",
            total == 25 and journaled == 3 and total - journaled == 22,
            f"journaled={journaled} total={total} legacy={total - journaled}",
        )

        # 8. Scheduled backup runs once, marks success, and blocks on review.
        base_sched, dest_sched = new_base("scheduler")
        life_service.add_task(base_sched, "Scheduled task")
        prefs.save_pref(
            base_sched,
            "backup_policy",
            {
                "destination": dest_sched,
                "enabled": True,
                "frequency": "daily",
                "scheduled_protection": "plaintext",
                "plaintext_acknowledged": True,
                "daily_keep": 7,
                "weekly_keep": 4,
                "monthly_keep": 6,
            },
        )
        scheduler = backup_scheduler.BackupScheduler(base_sched, clock=lambda: 1_700_000_000)
        first = scheduler.run_if_due(now=1_700_000_000)
        second = scheduler.run_if_due(now=1_700_000_100)
        sched_status = scheduler.status(now=1_700_000_100)
        record(
            "scheduled_backup_runs_once",
            first.status == "created"
            and os.path.isfile(first.path)
            and second.status == "not_due"
            and sched_status.get("last_success_at") == 1_700_000_000,
            f"first={first.status} second={second.status} last_success={sched_status.get('last_success_at')}",
        )

        # 9. Failure does not advance last success.
        base_fail, dest_fail = new_base("scheduler_fail")
        prefs.save_pref(
            base_fail,
            "backup_policy",
            {
                "destination": dest_fail,
                "enabled": True,
                "frequency": "daily",
                "scheduled_protection": "plaintext",
                "plaintext_acknowledged": True,
            },
        )
        failing = backup_service.BackupResult(False, error="simulated failure")
        with mock.patch.object(backup_service, "create_backup", return_value=failing):
            failed = backup_scheduler.BackupScheduler(base_fail).run_if_due(now=1_700_000_000)
        failed_status = backup_scheduler.BackupScheduler(base_fail).status(now=1_700_000_000)
        record(
            "scheduled_failure_does_not_advance_success",
            failed.status == "failed"
            and failed_status.get("last_success_at") == 0
            and "simulated failure" in str(failed_status.get("last_error") or ""),
            f"status={failed.status} last_success={failed_status.get('last_success_at')}",
        )

        # 10. RECOVERY_REQUIRED restore journal blocks scheduling.
        base_review, dest_review = new_base("scheduler_review")
        prefs.save_pref(
            base_review,
            "backup_policy",
            {
                "destination": dest_review,
                "enabled": True,
                "frequency": "daily",
                "scheduled_protection": "plaintext",
                "plaintext_acknowledged": True,
            },
        )
        os.makedirs(os.path.dirname(restore_service.journal_path(base_review)), exist_ok=True)
        with open(restore_service.journal_path(base_review), "w", encoding="utf-8") as handle:
            json.dump({"state": "RECOVERY_REQUIRED", "files": []}, handle)
        blocked = backup_scheduler.BackupScheduler(base_review).run_if_due(now=1_700_000_000)
        record(
            "recovery_required_blocks_scheduler",
            blocked.status == "blocked_restore_review" and os.listdir(dest_review) == [],
            f"status={blocked.status} backups={os.listdir(dest_review)}",
        )

        # 11. Sync conflict archive deduplicated and resolution history recorded.
        base_conf, _ = new_base("conflict")
        course = personal_plan.create_course(base_conf, "Course")
        item = personal_plan.create_item(base_conf, "Local item", course_id=course["id"])
        local = {
            "id": item["id"],
            "title": "Local item",
            "course_id": course["id"],
            "updated_at": 100,
        }
        plan = personal_plan.load_plan(base_conf)
        plan["items"] = [local]
        personal_plan.save_plan(base_conf, plan)
        remote = dict(local, title="Remote item", updated_at=200)
        sync_service._apply_bundle(base_conf, {"personal_plan": {"items": [remote]}})
        first_conflicts = conflict_service.list_conflicts(base_conf)
        sync_service._apply_bundle(base_conf, {"personal_plan": {"items": [remote]}})
        second_conflicts = conflict_service.list_conflicts(base_conf)
        resolution = (
            conflict_service.resolve_conflict(
                base_conf, first_conflicts[0]["id"], "keep_remote", confirm=True
            )
            if first_conflicts
            else None
        )
        history = conflict_service.history(base_conf)
        record(
            "conflict_archive_deduplicated_and_history_recorded",
            len(first_conflicts) == 1
            and len(second_conflicts) == 1
            and resolution is not None
            and resolution.ok
            and len(history) >= 1,
            f"archives={len(first_conflicts)}/{len(second_conflicts)} "
            f"resolution_ok={bool(resolution and resolution.ok)} history={len(history)}",
        )

    not_tested = [
        "real_gui_click_interaction",
        "real_disk_full",
        "real_power_loss",
        "live_two_device_sync",
        "real_user_profile_migration",
    ]
    report = {
        "tool": "tools/data_safety_evidence.py",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "profile_kind": "synthetic temporary profiles only",
        "checks": checks,
        "not_tested": not_tested,
        "ok": all(check["ok"] for check in checks),
    }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        default=os.path.join(ROOT, "docs", "reports", "data-safety-evidence.json"),
    )
    args = parser.parse_args(argv)
    report = build_report()
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    passed = sum(1 for check in report["checks"] if check["ok"])
    print(f"data-safety evidence: {passed}/{len(report['checks'])} checks passed; out={out_path}")
    for check in report["checks"]:
        if not check["ok"]:
            print(f"  FAIL {check['name']}: {check['detail']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
