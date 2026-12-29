"""Selective Study Pack (.meipack) service and dialog checks."""
import io
import json
import os
import tempfile
import unittest
import zipfile
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --disable-software-rasterizer")

import litebrowser  # noqa: F401 - activate the supported Qt compatibility layer first
from litebrowser.core import prefs
from litebrowser.qt import QtCore, QtWidgets
from litebrowser.services import (
    flashcard_service,
    life_service,
    personal_plan,
    personal_service,
    study_pack_service,
    tab_sets,
)
from litebrowser.ui.dialogs.study_pack_dialog import StudyPackDialog

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["study-pack-tests"])


def _make_profile(root: str, name: str) -> str:
    return prefs.ensure_profile_layout(os.path.join(root, name))


def _seed_profile(base: str) -> dict:
    note_a = personal_service.create_note_with_id(
        base, "Course/Week1.md", "# Week 1\nPhotosynthesis notes"
    )
    note_b = personal_service.create_note_with_id(base, "Course/Week2.md", "# Week 2\nRespiration")
    task = life_service.add_task(base, "Read chapter 1", bucket="study")
    event = life_service.add_event(base, "Lecture", 1_800_000_000, bucket="study")
    page = life_service.add_saved_page(base, "Khan Academy", "https://example.test/khan", "summary")
    board = life_service.add_board(base, "Biology board")
    card = flashcard_service.add_card(base, "What is ATP?", "Energy currency", source_note_id="Course/Week1.md")
    tab_set = tab_sets.add_tab_set(
        base,
        "workspace",
        "Research workspace",
        [{"title": "Article", "url": "https://example.test/article"}],
    )
    course = personal_plan.create_course(base, "Biology")
    item = personal_plan.create_item(base, "Lab report", course_id=course["id"])
    block = personal_plan.create_time_block(base, "Study block", personal_plan._today(), 540)
    highlights_path = os.path.join(base, "highlights.json")
    with open(highlights_path, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "version": 1,
                "items": [
                    {"id": "h1", "text": "Important passage", "url": "https://example.test/article"},
                    {"id": "h2", "text": "Second passage", "url": "https://example.test/article"},
                ],
            },
            handle,
        )
    return {
        "notes": [note_a["id"].replace("\\", "/"), note_b["id"].replace("\\", "/")],
        "task": task["id"],
        "event": event["id"],
        "page": page["id"],
        "board": board["id"],
        "card": card["id"],
        "tab_set": tab_set["id"],
        "course": course["id"],
        "item": item["id"],
        "block": block["id"],
    }


class _ProfileCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.base = _make_profile(self.root, "profile-a")

    def tearDown(self):
        self._tmp.cleanup()


class TestStudyPackRoundTrip(_ProfileCase):
    def test_plain_round_trip_exports_and_imports_every_category(self):
        ids = _seed_profile(self.base)
        target = os.path.join(self.root, "pack-no-extension")
        summary = study_pack_service.export_study_pack(self.base, target)
        self.assertTrue(summary["path"].endswith(".meipack"))
        self.assertFalse(summary["encrypted"])
        self.assertEqual(summary["categories"], list(study_pack_service.CATEGORIES))
        self.assertEqual(summary["counts"]["notes"], 2)
        self.assertEqual(summary["counts"]["flashcards"], 1)
        self.assertEqual(summary["counts"]["tasks"], 1)
        self.assertEqual(summary["counts"]["events"], 1)
        self.assertEqual(summary["counts"]["saved_pages"], 1)
        self.assertEqual(summary["counts"]["boards"], 1)
        self.assertEqual(summary["counts"]["tab_sets"], 1)
        self.assertEqual(summary["counts"]["planner"], 3)
        self.assertEqual(summary["counts"]["highlights"], 2)
        self.assertEqual(summary["size"], os.path.getsize(summary["path"]))

        preview = study_pack_service.inspect_study_pack(summary["path"])
        self.assertEqual(preview["format"], "mei-study-pack")
        self.assertEqual(preview["version"], 1)
        self.assertFalse(preview["encrypted"])
        self.assertEqual(preview["categories"]["notes"]["count"], 2)
        self.assertEqual(preview["total_items"], sum(summary["counts"].values()))

        fresh = _make_profile(self.root, "profile-b")
        result = study_pack_service.import_study_pack(fresh, summary["path"])
        self.assertEqual(result["imported"], summary["counts"])
        self.assertEqual(result["total"], sum(summary["counts"].values()))
        self.assertEqual(
            sorted(note["id"].replace("\\", "/") for note in personal_service.list_notes(fresh)),
            sorted(ids["notes"]),
        )
        self.assertEqual(personal_service.read_note(fresh, "Course/Week1.md")["content"], "# Week 1\nPhotosynthesis notes")
        self.assertEqual(len(flashcard_service.load_cards(fresh)), 1)
        self.assertEqual(len(life_service.load_tasks(fresh)), 1)
        self.assertEqual(len(life_service.load_events(fresh)), 1)
        self.assertEqual(len(life_service.load_saved_pages(fresh)), 1)
        self.assertEqual(len(life_service.load_boards(fresh)), 1)
        self.assertEqual(len(tab_sets.list_tab_sets(fresh)), 1)
        plan = personal_plan.load_plan(fresh)
        self.assertEqual(len(plan["items"]), 1)
        self.assertEqual(len(plan["courses"]), 1)
        self.assertEqual(len(plan["time_blocks"]), 1)
        with open(os.path.join(fresh, "highlights.json"), encoding="utf-8") as handle:
            highlights = json.load(handle)
        self.assertEqual([row["id"] for row in highlights["items"]], ["h1", "h2"])

        # Preview against the profile that already has the data reports duplicates.
        duplicate_preview = study_pack_service.inspect_study_pack(summary["path"], base_dir=fresh)
        self.assertEqual(duplicate_preview["categories"]["notes"]["duplicate_count"], 2)
        self.assertEqual(duplicate_preview["categories"]["notes"]["new_count"], 0)

    def test_encrypted_round_trip_and_wrong_password(self):
        _seed_profile(self.base)
        target = os.path.join(self.root, "secret-pack.meipack")
        summary = study_pack_service.export_study_pack(self.base, target, password="correct horse battery")
        self.assertTrue(summary["encrypted"])
        with open(target, "rb") as handle:
            raw = handle.read()
        self.assertTrue(raw.startswith(study_pack_service.ENCRYPTED_MAGIC))
        self.assertNotIn(b"Photosynthesis", raw)
        self.assertNotIn(b"What is ATP", raw)

        with self.assertRaises(study_pack_service.StudyPackPasswordError):
            study_pack_service.inspect_study_pack(target)
        with self.assertRaises(study_pack_service.StudyPackPasswordError):
            study_pack_service.inspect_study_pack(target, password="wrong password")
        preview = study_pack_service.inspect_study_pack(target, password="correct horse battery")
        self.assertTrue(preview["encrypted"])
        self.assertEqual(preview["categories"]["notes"]["count"], 2)

        fresh = _make_profile(self.root, "encrypted-target")
        result = study_pack_service.import_study_pack(
            fresh, target, password="correct horse battery", include=["notes", "flashcards"]
        )
        self.assertEqual(result["imported"], {"notes": 2, "flashcards": 1})
        self.assertEqual(len(personal_service.list_notes(fresh)), 2)
        self.assertEqual(len(flashcard_service.load_cards(fresh)), 1)

        # Any modified ciphertext byte fails authentication.
        tampered = bytearray(raw)
        tampered[-20] ^= 0xFF
        bad_path = os.path.join(self.root, "tampered.meipack")
        with open(bad_path, "wb") as handle:
            handle.write(bytes(tampered))
        with self.assertRaises(study_pack_service.StudyPackPasswordError):
            study_pack_service.inspect_study_pack(bad_path, password="correct horse battery")

    def test_selective_categories_and_item_ids(self):
        ids = _seed_profile(self.base)
        target = os.path.join(self.root, "selected.meipack")
        summary = study_pack_service.export_study_pack(
            self.base,
            target,
            include=["notes", "flashcards"],
            item_ids={
                "notes": [ids["notes"][0]],
                "flashcards": [ids["card"]],
                "tasks": [ids["task"]],  # not included: ignored
            },
        )
        self.assertEqual(summary["categories"], ["notes", "flashcards"])
        self.assertEqual(summary["counts"], {"notes": 1, "flashcards": 1})
        preview = study_pack_service.inspect_study_pack(target)
        self.assertEqual(set(preview["categories"]), {"notes", "flashcards"})
        self.assertEqual(preview["selection"]["include"], ["notes", "flashcards"])
        self.assertEqual(preview["selection"]["item_ids"]["notes"], [ids["notes"][0]])

        fresh = _make_profile(self.root, "selected-target")
        result = study_pack_service.import_study_pack(fresh, target)
        self.assertEqual(result["imported"], {"notes": 1, "flashcards": 1})
        notes = personal_service.list_notes(fresh)
        self.assertEqual([note["id"].replace("\\", "/") for note in notes], [ids["notes"][0]])
        self.assertEqual(len(life_service.load_tasks(fresh)), 0)
        # Import-side item selection also limits what is merged.
        fresh2 = _make_profile(self.root, "selected-target-2")
        result2 = study_pack_service.import_study_pack(
            fresh2, target, item_ids={"notes": [ids["notes"][1]]}
        )
        self.assertEqual(result2["imported"], {"notes": 0, "flashcards": 1})

    def test_unknown_category_and_bad_arguments_are_rejected(self):
        with self.assertRaises(study_pack_service.StudyPackError):
            study_pack_service.export_study_pack(self.base, os.path.join(self.root, "x"), include=["secrets"])
        pack = os.path.join(self.root, "ok.meipack")
        study_pack_service.export_study_pack(self.base, pack, include=["notes"])
        with self.assertRaises(study_pack_service.StudyPackError):
            study_pack_service.inspect_study_pack(os.path.join(self.root, "missing.meipack"))
        with self.assertRaises(study_pack_service.StudyPackError):
            study_pack_service.import_study_pack(self.base, pack, merge="destroy")


class TestStudyPackSafety(_ProfileCase):
    def _valid_pack(self) -> str:
        personal_service.create_note_with_id(self.base, "Course/Note.md", "original body")
        pack = os.path.join(self.root, "valid.meipack")
        study_pack_service.export_study_pack(self.base, pack)
        return pack

    def _rewrite_zip(self, pack: str, mutate) -> str:
        with zipfile.ZipFile(pack, "r") as archive:
            entries = {name: archive.read(name) for name in archive.namelist()}
        mutate(entries)
        out = os.path.join(self.root, "rewritten.meipack")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in entries.items():
                archive.writestr(name, data)
        return out

    def test_payload_checksum_tamper_is_rejected(self):
        pack = self._valid_pack()

        def tamper_payload(entries):
            payload = json.loads(entries["payload/notes.json"].decode("utf-8"))
            payload[0]["content"] = "changed"
            entries["payload/notes.json"] = json.dumps(payload).encode("utf-8")

        tampered = self._rewrite_zip(pack, tamper_payload)
        with self.assertRaises(study_pack_service.StudyPackError) as ctx:
            study_pack_service.inspect_study_pack(tampered)
        self.assertIn("checksum", str(ctx.exception).lower())

    def test_manifest_tamper_is_rejected(self):
        pack = self._valid_pack()

        def tamper_manifest(entries):
            manifest = json.loads(entries["manifest.json"].decode("utf-8"))
            manifest["categories"]["notes"]["sha256"] = "0" * 64
            entries["manifest.json"] = json.dumps(manifest).encode("utf-8")

        tampered = self._rewrite_zip(pack, tamper_manifest)
        with self.assertRaises(study_pack_service.StudyPackError) as ctx:
            study_pack_service.inspect_study_pack(tampered)
        self.assertIn("checksum", str(ctx.exception).lower())

        def wrong_format(entries):
            manifest = json.loads(entries["manifest.json"].decode("utf-8"))
            manifest["format"] = "something-else"
            entries["manifest.json"] = json.dumps(manifest).encode("utf-8")

        with self.assertRaises(study_pack_service.StudyPackError):
            study_pack_service.inspect_study_pack(self._rewrite_zip(pack, wrong_format))

        def newer_version(entries):
            manifest = json.loads(entries["manifest.json"].decode("utf-8"))
            manifest["version"] = 99
            entries["manifest.json"] = json.dumps(manifest).encode("utf-8")

        with self.assertRaises(study_pack_service.StudyPackError):
            study_pack_service.inspect_study_pack(self._rewrite_zip(pack, newer_version))

    def test_unsafe_zip_entries_are_rejected_without_writing(self):
        pack = self._valid_pack()

        def add_traversal(entries):
            entries["../evil.txt"] = b"escape"

        unsafe = self._rewrite_zip(pack, add_traversal)
        with self.assertRaises(study_pack_service.StudyPackError) as ctx:
            study_pack_service.inspect_study_pack(unsafe)
        self.assertIn("unsafe", str(ctx.exception).lower())
        self.assertFalse(os.path.exists(os.path.join(self.root, "evil.txt")))

        def add_absolute(entries):
            entries["/tmp/evil.txt"] = b"escape"

        with self.assertRaises(study_pack_service.StudyPackError):
            study_pack_service.inspect_study_pack(self._rewrite_zip(pack, add_absolute))

        def add_extra(entries):
            entries["payload/extra.json"] = b"[]"

        with self.assertRaises(study_pack_service.StudyPackError):
            study_pack_service.inspect_study_pack(self._rewrite_zip(pack, add_extra))

        # A hand-built zip with a traversal entry and no manifest is also rejected.
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, "w") as archive:
            archive.writestr("../evil.txt", b"x")
            archive.writestr("manifest.json", b"{}")
        bad = os.path.join(self.root, "bad.meipack")
        with open(bad, "wb") as handle:
            handle.write(raw.getvalue())
        with self.assertRaises(study_pack_service.StudyPackError):
            study_pack_service.inspect_study_pack(bad)

    def test_invalid_files_and_corrupt_existing_store(self):
        not_zip = os.path.join(self.root, "notes.txt")
        with open(not_zip, "w", encoding="utf-8") as handle:
            handle.write("this is not a study pack")
        with self.assertRaises(study_pack_service.StudyPackError):
            study_pack_service.inspect_study_pack(not_zip)

        empty_zip = os.path.join(self.root, "empty.meipack")
        with zipfile.ZipFile(empty_zip, "w") as archive:
            archive.writestr("hello.txt", "hi")
        with self.assertRaises(study_pack_service.StudyPackError):
            study_pack_service.inspect_study_pack(empty_zip)

        self._valid_pack()
        # Corrupt the target profile's tasks store and try to import tasks.
        task_pack = os.path.join(self.root, "tasks.meipack")
        study_pack_service.export_study_pack(self.base, task_pack, include=["tasks"])
        fresh = _make_profile(self.root, "corrupt-target")
        tasks_path = life_service.tasks_path(fresh)
        with open(tasks_path, "w", encoding="utf-8") as handle:
            handle.write("{not valid json")
        with self.assertRaises(study_pack_service.StudyPackError) as ctx:
            study_pack_service.import_study_pack(fresh, task_pack)
        self.assertIn("corrupt", str(ctx.exception).lower())
        with open(tasks_path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "{not valid json")

    def test_no_secrets_or_prefs_are_exported(self):
        secret = "sk-FAKE-SECRET-API-KEY-1234567890"
        prefs.save_pref(self.base, "ai_api_key", secret)
        prefs.save_pref(self.base, "sync_token", "token-" + secret)
        personal_service.create_note_with_id(self.base, "Course/Note.md", "safe note")
        pack = os.path.join(self.root, "no-secrets.meipack")
        study_pack_service.export_study_pack(self.base, pack)
        with open(pack, "rb") as handle:
            raw = handle.read()
        self.assertNotIn(secret.encode("utf-8"), raw)
        self.assertNotIn(b"prefs.json", raw)
        self.assertNotIn(b"ai_api_key", raw)

    def test_export_refuses_corrupt_existing_store(self):
        with open(os.path.join(self.base, "tasks.json"), "w", encoding="utf-8") as handle:
            handle.write("[broken")
        with self.assertRaises(study_pack_service.StudyPackError) as ctx:
            study_pack_service.export_study_pack(self.base, os.path.join(self.root, "x.meipack"), include=["tasks"])
        self.assertIn("corrupt", str(ctx.exception).lower())


class TestStudyPackMerge(_ProfileCase):
    def _source_and_target(self):
        source = _make_profile(self.root, "source")
        target = _make_profile(self.root, "target")
        personal_service.create_note_with_id(source, "Course/Note.md", "pack content")
        personal_service.create_note_with_id(target, "Course/Note.md", "existing content")
        card = flashcard_service.add_card(source, "Pack front", "pack back")
        flashcard_service.save_cards(source, [dict(card, id="shared-card", custom_field="kept")])
        flashcard_service.save_cards(target, [flashcard_service.new_card("Existing front", "existing back")])
        existing_card = flashcard_service.load_cards(target)[0]
        flashcard_service.save_cards(target, [dict(existing_card, id="shared-card")])
        task = life_service.add_task(source, "Pack task")
        life_service.save_tasks(source, [dict(life_service.load_tasks(source)[0], id="shared-task")])
        existing_task = life_service.add_task(target, "Existing task")
        life_service.save_tasks(
            target,
            [
                dict(life_service.load_tasks(target)[0], id="shared-task"),
                existing_task,
            ],
        )
        pack = os.path.join(self.root, "merge.meipack")
        study_pack_service.export_study_pack(
            source, pack, include=["notes", "flashcards", "tasks"]
        )
        return pack, target, task

    def test_merge_skip_leaves_existing_untouched(self):
        pack, target, _task = self._source_and_target()
        result = study_pack_service.import_study_pack(target, pack, merge="skip")
        self.assertEqual(result["imported"], {"notes": 0, "flashcards": 0, "tasks": 0})
        self.assertEqual(result["skipped"], {"notes": 1, "flashcards": 1, "tasks": 1})
        self.assertEqual(personal_service.read_note(target, "Course/Note.md")["content"], "existing content")
        card = next(c for c in flashcard_service.load_cards(target) if c["id"] == "shared-card")
        self.assertEqual(card["front"], "Existing front")
        self.assertEqual(len(life_service.load_tasks(target)), 2)

    def test_merge_rename_adds_duplicates_with_new_ids(self):
        pack, target, _task = self._source_and_target()
        result = study_pack_service.import_study_pack(target, pack, merge="rename")
        self.assertEqual(result["imported"], {"notes": 1, "flashcards": 1, "tasks": 1})
        self.assertEqual(result["skipped"], {"notes": 0, "flashcards": 0, "tasks": 0})
        note_ids = sorted(note["id"].replace("\\", "/") for note in personal_service.list_notes(target))
        self.assertEqual(len(note_ids), 2)
        self.assertIn("Course/Note.md", note_ids)
        self.assertIn("Course/Note-2.md", note_ids)
        cards = flashcard_service.load_cards(target)
        self.assertEqual(len(cards), 2)
        self.assertTrue(any(c["id"] != "shared-card" and c["front"] == "Pack front" for c in cards))
        self.assertEqual(len(life_service.load_tasks(target)), 3)
        self.assertEqual(personal_service.read_note(target, "Course/Note.md")["content"], "existing content")

    def test_merge_overwrite_replaces_only_matching_ids(self):
        pack, target, _task = self._source_and_target()
        result = study_pack_service.import_study_pack(target, pack, merge="overwrite")
        self.assertEqual(result["imported"], {"notes": 1, "flashcards": 1, "tasks": 1})
        self.assertEqual(personal_service.read_note(target, "Course/Note.md")["content"], "pack content")
        cards = flashcard_service.load_cards(target)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["id"], "shared-card")
        self.assertEqual(cards[0]["front"], "Pack front")
        self.assertEqual(cards[0].get("custom_field"), "kept")
        tasks = life_service.load_tasks(target)
        self.assertEqual(len(tasks), 2)  # the unrelated existing task was not deleted
        shared = next(t for t in tasks if t["id"] == "shared-task")
        self.assertEqual(shared["title"], "Pack task")
        self.assertTrue(any(t["title"] == "Existing task" for t in tasks))


class TestStudyPackDialog(_ProfileCase):
    def test_dialog_export_and_import_smoke(self):
        ids = _seed_profile(self.base)
        dialog = StudyPackDialog(self.base)
        self.assertEqual(len(dialog.export_category_checks), len(study_pack_service.CATEGORIES))
        self.assertTrue(all(c.isChecked() for c in dialog.export_category_checks.values()))
        self.assertEqual(dialog.export_item_list.count(), 3)  # 2 notes + 1 flashcard
        self.assertEqual(dialog.import_merge_combo.currentData(), "skip")

        target = os.path.join(self.root, "dialog-export.meipack")
        with mock.patch.object(
            QtWidgets.QFileDialog,
            "getSaveFileName",
            return_value=(target, "Mei study pack (*.meipack)"),
        ), mock.patch.object(QtWidgets.QMessageBox, "information", return_value=0) as info, mock.patch.object(
            QtWidgets.QMessageBox, "warning", return_value=0
        ) as warning:
            dialog._do_export()
        self.assertTrue(os.path.isfile(target))
        self.assertIsNotNone(dialog.last_export_summary)
        self.assertEqual(dialog.last_export_path, target)
        self.assertEqual(info.call_count, 1)
        self.assertEqual(warning.call_count, 0)
        self.assertIn("Exported", dialog.lbl_export_status.text())
        dialog.deleteLater()
        _app.processEvents()

        # Target profile dialog imports the pack and calls on_imported.
        target_profile = _make_profile(self.root, "dialog-target")
        calls = []
        importer = StudyPackDialog(target_profile, on_imported=lambda: calls.append(1))
        with mock.patch.object(
            QtWidgets.QFileDialog,
            "getOpenFileName",
            return_value=(target, "Mei study pack (*.meipack)"),
        ), mock.patch.object(QtWidgets.QMessageBox, "warning", return_value=0) as warning, mock.patch.object(
            QtWidgets.QMessageBox, "information", return_value=0
        ):
            importer._choose_pack()
            self.assertIsNotNone(importer.last_preview)
            self.assertIn("notes", importer.import_category_checks)
            self.assertTrue(importer.import_category_checks["notes"].isChecked())
            self.assertTrue(importer.btn_import.isEnabled())
            importer.btn_import.click()
        self.assertEqual(warning.call_count, 0)
        self.assertIsNotNone(importer.last_import_summary)
        self.assertEqual(importer.last_import_summary["imported"]["notes"], 2)
        self.assertEqual(calls, [1])
        self.assertEqual(len(personal_service.list_notes(target_profile)), 2)
        self.assertEqual(len(flashcard_service.load_cards(target_profile)), 1)
        importer.deleteLater()
        _app.processEvents()
        _ = ids

    def test_dialog_unchecking_items_exports_only_checked_notes(self):
        ids = _seed_profile(self.base)
        dialog = StudyPackDialog(self.base)
        # Uncheck the first note row.
        for index in range(dialog.export_item_list.count()):
            item = dialog.export_item_list.item(index)
            if getattr(item, "_study_pack_category", "") == "notes":
                item.setCheckState(QtCore.Qt.CheckState.Unchecked)
                break
        target = os.path.join(self.root, "partial.meipack")
        with mock.patch.object(
            QtWidgets.QFileDialog,
            "getSaveFileName",
            return_value=(target, ""),
        ), mock.patch.object(QtWidgets.QMessageBox, "information", return_value=0):
            dialog._do_export()
        preview = study_pack_service.inspect_study_pack(target)
        self.assertEqual(preview["categories"]["notes"]["count"], 1)
        self.assertEqual(preview["categories"]["flashcards"]["count"], 1)
        dialog.deleteLater()
        _app.processEvents()
        _ = ids

    def test_dialog_shows_warning_for_wrong_password_and_bad_file(self):
        _seed_profile(self.base)
        encrypted = os.path.join(self.root, "locked.meipack")
        study_pack_service.export_study_pack(self.base, encrypted, password="open sesame")
        dialog = StudyPackDialog(self.base)
        dialog.selected_pack_path = encrypted
        dialog.import_password.setText("wrong")
        with mock.patch.object(QtWidgets.QMessageBox, "warning", return_value=0) as warning:
            result = dialog._preview_pack()
        self.assertIsNone(result)
        self.assertIsNone(dialog.last_preview)
        self.assertEqual(warning.call_count, 1)
        self.assertIn("wrong password", warning.call_args[0][2].lower())
        self.assertFalse(dialog.btn_import.isEnabled())

        bad = os.path.join(self.root, "bad.meipack")
        with open(bad, "w", encoding="utf-8") as handle:
            handle.write("garbage")
        dialog.selected_pack_path = bad
        with mock.patch.object(QtWidgets.QMessageBox, "warning", return_value=0) as warning:
            self.assertIsNone(dialog._preview_pack())
        self.assertEqual(warning.call_count, 1)
        # Importing without a valid preview must warn, not raise.
        with mock.patch.object(QtWidgets.QMessageBox, "warning", return_value=0) as warning:
            dialog._do_import()
        self.assertGreaterEqual(warning.call_count, 1)
        dialog.deleteLater()
        _app.processEvents()


if __name__ == "__main__":
    unittest.main()
