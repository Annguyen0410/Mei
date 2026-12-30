"""Integration-hardening regressions: backup coverage, unified search, links,
provenance, study-pack/sync additions and bridge refresh events."""
import os
import tempfile
import unittest
import zipfile

from litebrowser.core import prefs, storage_catalog
from litebrowser.services import (
    ai_service,
    backup_service,
    bridge_events,
    flashcard_service,
    highlight_service,
    integrity_service,
    life_service,
    link_service,
    offline_snapshot_service,
    personal_service,
    reading_memory_service,
    restore_service,
    review_advanced,
    study_builder,
    study_pack_service,
    sync_folder,
    sync_service,
    tab_sets,
)
from litebrowser.ui.dialogs import shell_palette
from litebrowser.ui.main_window.window_webtools_mixins import WebToolsMixin


class _ProfileCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.base = prefs.ensure_profile_layout(os.path.join(self.root, "profile"))

    def tearDown(self):
        self._tmp.cleanup()


class TestBackupCoverage(_ProfileCase):
    def test_catalog_lists_reading_stores_and_sidecars(self):
        names = {descriptor.name for descriptor in storage_catalog.STORES}
        for expected in (
            "highlights.json",
            "reading_memory.json",
            "snapshots.json",
            "review_history.json",
        ):
            self.assertIn(expected, names)
        sidecars = {sidecar.directory for sidecar in storage_catalog.SIDECAR_STORES}
        self.assertEqual(sidecars, {"reading_memory", "snapshots"})
        self.assertIn("highlights", storage_catalog.RESTORE_GROUPS)
        self.assertIn("reading_memory", storage_catalog.RESTORE_GROUPS)
        self.assertIn("snapshots", storage_catalog.RESTORE_GROUPS)
        self.assertIn("review_history", storage_catalog.RESTORE_GROUPS)

    def test_backup_restore_roundtrips_reading_data_and_sidecars(self):
        highlight = highlight_service.add_highlight(
            self.base, "https://example.test/lesson", "Lesson", "Important highlighted phrase"
        )
        memory = reading_memory_service.remember_page(
            self.base,
            "https://example.test/lesson",
            "Lesson",
            "Photosynthesis converts light energy into chemical energy inside chloroplasts "
            "while the Calvin cycle fixes carbon dioxide into sugar using ATP and NADPH.",
            now=10,
        )
        snapshot = offline_snapshot_service.save_html_snapshot(
            self.base,
            "https://example.test/lesson",
            "Lesson",
            "<html><body><p>Offline biology phrase</p></body></html>",
            "Offline biology phrase body text",
        )
        review_advanced.append_review_event(
            self.base,
            {"card_id": "card-1", "grade": "good", "reviewed_at": 1_700_000_000},
        )
        dest_dir = os.path.join(self.root, "backups")
        result = backup_service.create_backup(self.base, destination=dest_dir)
        self.assertTrue(result.ok, result.error)
        with zipfile.ZipFile(result.path, "r") as archive:
            names = set(archive.namelist())
        self.assertIn("highlights.json", names)
        self.assertIn("reading_memory.json", names)
        self.assertIn("snapshots.json", names)
        self.assertIn("review_history.json", names)
        self.assertTrue(any(name.startswith("reading_memory/") for name in names))
        self.assertTrue(any(name.startswith("snapshots/") for name in names))

        restored_base = prefs.ensure_profile_layout(os.path.join(self.root, "restored"))
        restored = restore_service.restore(restored_base, result.path, confirm=True)
        self.assertTrue(restored.ok, restored.error)
        self.assertEqual(highlight_service.load_highlights(restored_base)[0]["id"], highlight["id"])
        self.assertEqual(
            reading_memory_service.list_memory_pages(restored_base)[0]["id"], memory["id"]
        )
        self.assertIn(
            "Photosynthesis",
            reading_memory_service.read_memory_text(restored_base, memory["id"]),
        )
        self.assertIn(
            "Offline biology phrase",
            offline_snapshot_service.read_snapshot_text(restored_base, snapshot["id"]),
        )
        self.assertEqual(len(review_advanced.load_review_history(restored_base)), 1)

    def test_integrity_scan_accepts_idless_review_history(self):
        review_advanced.append_review_event(
            self.base,
            {"card_id": "card-1", "grade": "good", "reviewed_at": 1_700_000_000},
        )
        report = integrity_service.scan(self.base)
        findings = report.get("findings", [])
        self.assertFalse(
            any(
                finding.get("store") == "review_history.json"
                and finding.get("code") == "row_without_id"
                for finding in findings
            )
        )


class TestUnifiedSearch(_ProfileCase):
    def test_palette_and_ai_index_include_reading_artifacts(self):
        highlight_service.add_highlight(
            self.base, "https://example.test/lesson", "Lesson", "Krebs citrate unique marker"
        )
        reading_memory_service.remember_page(
            self.base, "https://example.test/lesson", "Lesson",
            "Krebs citrate remembered unique marker body with enough words to pass the "
            "minimum reading memory length threshold comfortably in this test.",
            now=10,
        )
        offline_snapshot_service.save_html_snapshot(
            self.base, "https://example.test/lesson", "Lesson",
            "<html><body>Krebs citrate snapshot unique marker</body></html>",
            "Krebs citrate snapshot unique marker",
        )
        for index in range(10):
            personal_service.create_note(
                self.base, f"Krebs citrate note {index}", "Krebs citrate repeated note content"
            )
        rows = shell_palette.content_entries(self.base, "Krebs citrate")
        kinds = {row["payload"]["kind"] for row in rows}
        self.assertIn("note", kinds)
        self.assertIn("highlight", kinds)
        self.assertIn("memory", kinds)
        self.assertIn("snapshot", kinds)

        kinds_in_index = {doc.source for doc in ai_service.collect_docs(self.base)}
        self.assertIn("highlight", kinds_in_index)
        self.assertIn("reading_memory", kinds_in_index)
        self.assertIn("snapshot", kinds_in_index)


class TestEntityLinksAndProvenance(_ProfileCase):
    def test_highlight_conversions_and_snapshot_create_links(self):
        highlight = highlight_service.add_highlight(
            self.base,
            "https://Example.test/article?utm_source=feed#part2",
            "Article",
            "Key quote",
            desk="",
            desk_id="research-1",
        )
        self.assertEqual(highlight["desk_id"], "research-1")
        note = highlight_service.highlight_to_note(self.base, highlight["id"])
        self.assertTrue(note)
        card = highlight_service.highlight_to_card(self.base, highlight["id"], back="answer")
        self.assertTrue(card)
        links = link_service.load_links(self.base)
        pairs = {(row["from_type"], row["to_type"]) for row in links}
        self.assertIn(("highlight", "note"), pairs)
        self.assertIn(("highlight", "flashcard"), pairs)
        target_card = next(
            row for row in links if row["from_type"] == "highlight" and row["to_type"] == "flashcard"
        )
        self.assertEqual(target_card["to_id"], card["id"])

        page = life_service.add_saved_page(
            self.base, "Read later", "https://example.test/read?utm_medium=email"
        )
        snapshot = offline_snapshot_service.attach_snapshot(
            self.base, "https://example.test/read", "Read later",
            "<html><body>offline</body></html>", "offline body",
        )
        snap_links = [
            row for row in link_service.load_links(self.base)
            if row["from_type"] == "snapshot" and row["from_id"] == snapshot["id"]
        ]
        self.assertEqual(len(snap_links), 1)
        self.assertEqual(snap_links[0]["to_type"], "saved_page")
        self.assertEqual(snap_links[0]["to_id"], page["id"])

        self.assertTrue(highlight_service.delete_highlight(self.base, highlight["id"]))
        remaining = link_service.load_links(self.base)
        self.assertFalse(any(row["from_type"] == "highlight" for row in remaining))

    def test_study_builder_links_cards_outline_and_plan(self):
        note = personal_service.create_note(
            self.base, "Photo notes",
            "Photosynthesis converts light energy into chemical energy.\n"
            "Chlorophyll absorbs light in the thylakoid membrane.\n"
            "The Calvin cycle fixes carbon dioxide into sugar.\n",
        )
        material = study_builder.generate_study_material(
            self.base, note["content"], title="Photo", mode="all", source_note_id=note["id"]
        )
        self.assertEqual(material["source_note_id"], note["id"])
        result = study_builder.apply_selected_study_items(
            self.base, material, {"cards": True, "quiz": False, "outline": True, "plan": [0]}
        )
        cards = flashcard_service.load_cards(self.base)
        self.assertTrue(cards)
        self.assertEqual(cards[0].get("source_note_id"), note["id"])
        links = link_service.load_links(self.base)
        pairs = {(row["from_type"], row["to_type"]) for row in links}
        self.assertIn(("flashcard", "note"), pairs)
        self.assertIn(("note", "note"), pairs)
        self.assertIn(("planner_item", "note"), pairs)
        self.assertIsNotNone(result["outline_note"])

    def test_workspace_context_resolves_highlight_and_planner_item_refs(self):
        workspace = tab_sets.add_tab_set(
            self.base, "workspace", "Lab workspace",
            [{"url": "https://example.test/lab", "title": "Lab"}],
        )
        highlight = highlight_service.add_highlight(
            self.base, "https://example.test/lab", "Lab", "Reference quote"
        )
        item = __import__("litebrowser.services.personal_plan", fromlist=["create_item"]).create_item(
            self.base, "Lab task"
        )
        self.assertTrue(tab_sets.set_active_research_workspace(self.base, workspace["id"]))
        self.assertTrue(
            tab_sets.add_research_reference(self.base, workspace["id"], "highlight", highlight["id"])
        )
        self.assertTrue(
            tab_sets.add_research_reference(self.base, workspace["id"], "planner_item", item["id"])
        )
        context = tab_sets.build_research_context(self.base)
        self.assertEqual(context["counts"]["highlights"], 1)
        self.assertEqual(context["counts"]["planner_items"], 1)


class TestSyncAndStudyPackCoverage(_ProfileCase):
    def test_study_pack_roundtrips_entity_links(self):
        note = personal_service.create_note(self.base, "Linked note", "body")
        highlight = highlight_service.add_highlight(
            self.base, "https://example.test/a", "A", "Quote"
        )
        link_service.add_link(
            self.base, "highlight", highlight["id"], "note", note["id"], label="quote"
        )
        pack = study_pack_service.export_study_pack(
            self.base, os.path.join(self.root, "pack")
        )
        self.assertIn("entity_links", study_pack_service.CATEGORIES)
        self.assertGreaterEqual(pack["counts"]["entity_links"], 1)
        fresh = prefs.ensure_profile_layout(os.path.join(self.root, "fresh"))
        result = study_pack_service.import_study_pack(fresh, pack["path"])
        self.assertEqual(result["imported"].get("entity_links"), pack["counts"]["entity_links"])
        self.assertTrue(link_service.load_links(fresh))

    def test_sync_folder_roundtrips_highlights_and_workspaces(self):
        folder = os.path.join(self.root, "shared")
        os.makedirs(folder, exist_ok=True)
        other = prefs.ensure_profile_layout(os.path.join(self.root, "machine-b"))
        for base in (self.base, other):
            sync_folder.set_folder(base, folder)
        highlight_service.add_highlight(
            self.base, "https://example.test/sync", "Sync", "Folders carry highlights"
        )
        tab_sets.add_tab_set(
            self.base, "workspace", "Shared workspace",
            [{"url": "https://example.test/sync", "title": "Sync"}],
        )
        report = sync_folder.sync(self.base)
        self.assertTrue(report["applied"])
        sync_folder.sync(other)
        self.assertEqual(
            [row["text"] for row in highlight_service.load_highlights(other)],
            ["Folders carry highlights"],
        )
        self.assertEqual(
            [row["title"] for row in tab_sets.list_tab_sets(other)],
            ["Shared workspace"],
        )

    def test_sync_service_registry_and_apply_include_tab_sets(self):
        entity = next(row for row in sync_service.SYNC_ENTITIES if row.key == "tab_sets")
        workspace = tab_sets.add_tab_set(
            self.base, "workspace", "Synced workspace",
            [{"url": "https://example.test/ws", "title": "WS"}],
        )
        self.assertEqual(entity.build(self.base)[0]["id"], workspace["id"])
        applied = sync_service._apply_bundle(
            self.base, {"tab_sets": [{"id": "remote-ws", "kind": "workspace", "title": "Remote workspace"}]}
        )
        self.assertEqual(applied["tab_sets"], 1)
        self.assertTrue(
            any(row["title"] == "Remote workspace" for row in tab_sets.list_tab_sets(self.base))
        )

    def test_bridge_events_drain_and_merge_into_ui_timer_queue(self):
        bridge_events.push_event(self.base, "ingest", action="create_note")
        bridge_events.push_event(self.base, "ingest", action="import_tabs_batch", tab_count=3)
        events = bridge_events.drain_events(self.base)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[1]["tab_count"], 3)
        self.assertEqual(bridge_events.drain_events(self.base), [])


class _TranslationHost(WebToolsMixin):
    def __init__(self, base):
        self.base_dir = base
        self.messages = []
        self.shell_refreshes = 0

    def _flash_status(self, message):
        self.messages.append(message)

    def _host_shell(self):
        return None


class TestTranslationIntegration(_ProfileCase):
    def test_capture_action_accepts_translate_payload(self):
        from urllib.parse import quote

        target = (
            "mei-capture://translate?text=" + quote("hello")
            + "&translated=" + quote("xin chào")
            + "&title=" + quote("Lesson")
            + "&url=" + quote("https://example.test/lesson")
        )
        parsed = highlight_service.parse_capture_action(target)
        self.assertEqual(parsed["action"], "translate")
        self.assertEqual(parsed["translated"], "xin chào")

    def test_save_translation_note_has_source_and_saved_page_link(self):
        host = _TranslationHost(self.base)
        page = life_service.add_saved_page(
            self.base, "Lesson", "https://example.test/lesson?utm_source=x"
        )
        ok = host._save_translation_note(
            "Lesson", "https://example.test/lesson", "hello", "xin chào"
        )
        self.assertTrue(ok)
        notes = [note for note in personal_service.list_notes(self.base) if note["category"] == "Translations"]
        self.assertEqual(len(notes), 1)
        self.assertIn("xin chào", notes[0]["content"])
        self.assertIn("https://example.test/lesson", notes[0]["content"])
        links = link_service.load_links(self.base)
        self.assertTrue(
            any(
                row["from_type"] == "note" and row["to_type"] == "saved_page" and row["to_id"] == page["id"]
                for row in links
            )
        )


if __name__ == "__main__":
    unittest.main()
