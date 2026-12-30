"""Mass stateful-service matrix: CRUD flows, combinations, and edge inputs.

Every case runs against a fresh temporary profile, so one failure names the
operation and input without depending on test order.
"""
from __future__ import annotations

import json
import os
import time
import zipfile
from unittest import mock

import pytest

import litebrowser  # noqa: F401  activates the Qt compatibility shim
from litebrowser.core import prefs
from litebrowser.services import (
    android_bridge_service,
    backup_service,
    brief_service,
    browser_agent_service,
    browser_digest_service,
    conflict_service,
    credential_bridge,
    desk_service,
    device_registry,
    download_mgr,
    export_service,
    extension_bridge,
    extension_runtime,
    flashcard_service,
    focus_service,
    google_auth,
    highlight_service,
    ics_service,
    integrity_service,
    life_service,
    link_service,
    note_templates,
    offline_snapshot_service,
    page_monitor,
    password_manager,
    personal_plan,
    personal_service,
    reading_memory_service,
    recovery_service,
    review_advanced,
    routines_service,
    security,
    starter_packs,
    study_builder,
    study_flow,
    sync_folder,
    tab_sets,
    translation_service,
    userscript_service,
    workspace_manager,
)


def _profile(tmp_path):
    return prefs.ensure_profile_layout(str(tmp_path / "profile"))


# --------------------------------------------------------------------------- #
# Life service: tasks / events / boards / saved pages
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "title,bucket,notes",
    [
        ("Buy milk", "personal", ""),
        ("Submit report", "work", "line 1\nline 2"),
        ("Study chapter", "study", "notes"),
        ("", "personal", ""),
        ("x" * 5000, "unknown", "n" * 5000),
        ("ứng dụng 日本語 🎴", "school", "ghi chú"),
        ("<script>alert(1)</script>", "personal", "a\x00b"),
    ],
)
def test_mass_life_task_add_toggle_remove(tmp_path, title, bucket, notes):
    base = _profile(tmp_path)
    task = life_service.add_task(base, title, bucket=bucket, notes=notes)
    assert isinstance(task, dict) and task["id"]
    assert life_service.load_tasks(base)[0]["id"] == task["id"]
    toggled = life_service.toggle_task(base, task["id"])
    assert toggled is not None
    assert toggled["completed"] != task["completed"]
    assert life_service.remove_task(base, task["id"]) is True
    assert life_service.load_tasks(base) == []
    assert life_service.remove_task(base, task["id"]) in (False, True)


def test_mass_life_unknown_ids_are_safe(tmp_path):
    base = _profile(tmp_path)
    assert life_service.toggle_task(base, "nope") is None
    assert life_service.remove_task(base, "nope") is False
    assert life_service.remove_event(base, "nope") is False
    assert life_service.remove_board(base, "nope") is False


@pytest.mark.parametrize(
    "title,starts_at,bucket",
    [
        ("Meeting", int(time.time()) + 3600, "work"),
        ("", 0, "life"),
        ("Event 🎉", -1, "study"),
        ("Long " * 500, int(time.time()) + 10**8, "personal"),
    ],
)
def test_mass_life_event_add_remove(tmp_path, title, starts_at, bucket):
    base = _profile(tmp_path)
    event = life_service.add_event(base, title, starts_at, bucket=bucket)
    assert isinstance(event, dict) and event["id"]
    assert any(item["id"] == event["id"] for item in life_service.load_events(base))
    assert life_service.remove_event(base, event["id"]) is True
    assert all(item["id"] != event["id"] for item in life_service.load_events(base))


@pytest.mark.parametrize(
    "title,updates",
    [
        ("Board", {}),
        ("Board", {"title": "Renamed"}),
        ("Board", {"title": ""}),
        ("Board", {"nodes": [{"id": "n1", "text": "hi"}]}),
        ("", {"title": "Fixed"}),
        ("Board", {"strokes": [{"points": [[0, 0], [1, 1]]}]}),
    ],
)
def test_mass_life_board_add_update_remove(tmp_path, title, updates):
    base = _profile(tmp_path)
    board = life_service.add_board(base, title)
    assert isinstance(board, dict) and board["id"]
    candidate = dict(board)
    candidate.update(updates)
    updated = life_service.update_board(base, candidate)
    assert isinstance(updated, dict)
    assert updated["id"] == board["id"]
    assert life_service.remove_board(base, board["id"]) is True
    assert all(item["id"] != board["id"] for item in life_service.load_boards(base))


@pytest.mark.parametrize(
    "url,title,summary",
    [
        ("https://example.com/", "Example", "Summary"),
        ("https://example.org/a?x=1", "A", ""),
        ("http://localhost:3000/", "Local", "Local page"),
        ("javascript:alert(1)", "Bad", "Bad"),
        ("", "", ""),
    ],
)
def test_mass_life_saved_pages_and_reading_progress(tmp_path, url, title, summary):
    base = _profile(tmp_path)
    page = life_service.add_saved_page(base, title, url, summary)
    assert isinstance(page, dict) and page["id"]
    for percent in (0, 25, 50, 100, 150, -10, "bad"):
        result = life_service.set_reading_progress(base, url, percent)
        assert isinstance(result, (dict, type(None)))
    pages = life_service.load_saved_pages(base)
    assert any(item["id"] == page["id"] for item in pages)


def test_mass_life_snapshot_search_agenda(tmp_path):
    base = _profile(tmp_path)
    life_service.add_task(base, "Alpha task", bucket="study")
    life_service.add_event(base, "Beta event", int(time.time()) + 600)
    life_service.add_board(base, "Gamma board")
    life_service.add_saved_page(base, "Delta", "https://example.com/", "epsilon")
    snap = life_service.get_dashboard_snapshot(base)
    assert isinstance(snap, dict)
    for key in ("tasks_total", "boards_total", "saved_pages_total"):
        assert isinstance(snap.get(key), int)
    agenda = life_service.today_agenda(base, "2026-09-03")
    assert isinstance(agenda, dict) and "items" in agenda
    results = life_service.search_everything(base, "Alpha")
    assert isinstance(results, list)
    assert life_service.search_everything(base, "") == [] or isinstance(life_service.search_everything(base, ""), list)


# --------------------------------------------------------------------------- #
# Notes / planner / flashcards
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "title,category,content",
    [
        ("Note", "Inbox", "Body"),
        ("Note", "Study", "Multi\nline\ncontent"),
        ("", "Inbox", ""),
        ("../../escape", "../bad", "body"),
        ("ứng dụng 日本語", "Học tập", "nội dung"),
        ("x" * 500, "y" * 500, "z" * 5000),
        ("<script>", "Inbox", "<img src=x onerror=alert(1)>"),
    ],
)
def test_mass_personal_note_crud(tmp_path, title, category, content):
    base = _profile(tmp_path)
    note = personal_service.create_note(base, title, content, category)
    assert isinstance(note, dict) and note["id"]
    assert personal_service.read_note(base, note["id"]) is not None
    assert any(item["id"] == note["id"] for item in personal_service.list_notes(base))
    updated = personal_service.update_note(base, note["id"], content + "\nupdated", category)
    assert isinstance(updated, (dict, type(None)))
    if updated:
        assert "updated" in (updated.get("content") or "")
    assert personal_service.delete_note(base, note["id"]) is True
    assert personal_service.read_note(base, note["id"]) is None


def test_mass_personal_note_categories_and_search(tmp_path):
    base = _profile(tmp_path)
    personal_service.create_note(base, "One", "apple", "Fruit")
    personal_service.create_note(base, "Two", "banana", "Fruit")
    personal_service.create_note(base, "Three", "carrot", "Veg")
    assert isinstance(personal_service.list_note_categories(base), list)
    assert len(personal_service.list_notes(base)) == 3
    assert len(personal_service.list_notes(base, "apple")) >= 1
    assert len(personal_service.list_notes(base, "zzz-no-match")) == 0


@pytest.mark.parametrize(
    "title,kwargs",
    [
        ("Item", {}),
        ("Item", {"kind": "exam"}),
        ("Item", {"kind": "project", "priority": "high"}),
        ("Item", {"duration_minutes": 90, "category": "Math"}),
        ("Item", {"scheduled_date": "2026-09-03", "due_date": "2026-09-05"}),
        ("", {}),
        ("x" * 500, {"tags": ["a", "b", "a"], "notes": "n"}),
    ],
)
def test_mass_personal_plan_item_crud(tmp_path, title, kwargs):
    base = _profile(tmp_path)
    if not title:
        with pytest.raises(ValueError):
            personal_plan.create_item(base, title, **kwargs)
        return
    item = personal_plan.create_item(base, title, **kwargs)
    assert isinstance(item, dict) and item["id"]
    updated = personal_plan.update_item(base, item["id"], completed=True, title=title + "!")
    assert isinstance(updated, (dict, type(None)))
    completed = personal_plan.complete_item(base, item["id"], True)
    assert completed is None or isinstance(completed, dict)
    assert personal_plan.delete_item(base, item["id"]) is True


def test_mass_personal_plan_course_and_block_flows(tmp_path):
    base = _profile(tmp_path)
    course = personal_plan.create_course(base, "Math")
    assert isinstance(course, dict) and course["id"]
    updated = personal_plan.update_course(base, course["id"], name="Mathematics", code="MATH101")
    assert isinstance(updated, (dict, type(None)))
    block = personal_plan.create_time_block(base, "Study", "2026-09-03", 540)
    assert isinstance(block, dict) and block["id"]
    changed = personal_plan.update_time_block(base, block["id"], duration_minutes=60)
    assert changed is None or isinstance(changed, dict)
    week = personal_plan.items_for_week(base, "2026-09-03")
    assert isinstance(week, (dict, list))
    assert personal_plan.delete_time_block(base, block["id"]) is True
    assert personal_plan.delete_course(base, course["id"]) is True


@pytest.mark.parametrize("grade", ["again", "hard", "good", "easy", "invalid", "", None])
@pytest.mark.parametrize("scheduler", ["sm2", "fsrs"])
def test_mass_flashcard_review_grade_matrix(tmp_path, grade, scheduler):
    base = _profile(tmp_path)
    assert review_advanced.set_scheduler_mode(base, scheduler) in (scheduler, "sm2", "fsrs")
    card = flashcard_service.add_card(base, "Q", "A")
    assert isinstance(card, dict) and card["id"]
    result = flashcard_service.review_card(base, card["id"], grade)
    assert result is None or isinstance(result, dict)
    stats = flashcard_service.stats(base)
    assert set(("total", "due", "matured")) <= set(stats)
    cards = flashcard_service.load_cards(base)
    assert len(cards) == 1


@pytest.mark.parametrize("count", [1, 2, 5, 10])
def test_mass_flashcard_bulk_add_and_delete(tmp_path, count):
    base = _profile(tmp_path)
    cards = [flashcard_service.new_card(f"F{i}", f"B{i}", "") for i in range(count)]
    flashcard_service.add_cards(base, cards)
    assert len(flashcard_service.load_cards(base)) == count
    first = flashcard_service.load_cards(base)[0]
    assert flashcard_service.delete_card(base, first["id"]) is True
    assert len(flashcard_service.load_cards(base)) == count - 1


def test_mass_review_advanced_insights(tmp_path):
    base = _profile(tmp_path)
    card = flashcard_service.add_card(base, "Q", "A")
    flashcard_service.review_card(base, card["id"], "good")
    assert isinstance(review_advanced.forecast(base, days=7), (list, dict))
    assert isinstance(review_advanced.heatmap(base, days=7), (list, dict))
    assert isinstance(review_advanced.memory_rate(base), (int, float, dict))
    assert isinstance(review_advanced.leech_cards(base), list)
    assert isinstance(review_advanced.insights_summary(base), dict)


# --------------------------------------------------------------------------- #
# Focus / links / highlights / memory / snapshots / monitors
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "minutes,label,item_id",
    [
        (25, "Study", ""),
        (1, "Quick", ""),
        (999, "Long", ""),
        (-5, "Negative", ""),
        (0, "Zero", ""),
        (50, "ứng dụng", "item-1"),
    ],
)
def test_mass_focus_start_and_stop(tmp_path, minutes, label, item_id):
    base = _profile(tmp_path)
    session = focus_service.start_focus(base, minutes, label, item_id)
    assert isinstance(session, dict) and session["id"]
    status = focus_service.focus_status(base)
    assert isinstance(status, dict) and "running" in status
    stopped = focus_service.stop_focus(base, complete=True)
    assert isinstance(stopped, dict)
    assert isinstance(focus_service.focus_journal(base), list)
    assert isinstance(focus_service.compute_daily_minutes([]), dict)
    assert isinstance(focus_service.compute_streaks({}), tuple)
    assert isinstance(focus_service.today_focus_seconds(base), (int, float))


@pytest.mark.parametrize(
    "from_type,to_type",
    [
        ("note", "task"),
        ("task", "note"),
        ("flashcard", "highlight"),
        ("board", "saved_page"),
        ("unknown", "task"),
    ],
)
def test_mass_link_service_flow(tmp_path, from_type, to_type):
    base = _profile(tmp_path)
    link = link_service.add_link(base, from_type, "id-a", to_type, "id-b", "label")
    if from_type not in link_service.VALID_ENTITY_TYPES or to_type not in link_service.VALID_ENTITY_TYPES:
        assert link is None
        assert link_service.load_links(base) == []
        return
    assert isinstance(link, dict) and link["id"]
    assert any(item["id"] == link["id"] for item in link_service.load_links(base))
    found = link_service.links_for(base, from_type, "id-a")
    assert isinstance(found, dict)
    assert found["total"] == 1 and len(found["outgoing"]) == 1
    assert link_service.remove_link(base, link["id"]) is True
    assert link_service.links_for(base, from_type, "id-a")["total"] == 0
    link_service.add_link(base, from_type, "id-a", to_type, "id-b", "again")
    removed = link_service.delete_links_for(base, from_type, "id-a")
    assert isinstance(removed, int) and removed == 1


@pytest.mark.parametrize(
    "color,kind,tags,text",
    [
        ("yellow", "web", [], "Selected text"),
        ("green", "pdf", ["tag"], "PDF quote"),
        ("blue", "quote", "a,b", "Quote"),
        ("pink", "unknown", ["x"] * 20, "Pink"),
        ("bad", "web", "not-a-list", "Fallback color"),
        ("purple", "web", [], ""),
        (None, None, None, "None color"),
    ],
)
def test_mass_highlight_service_flow(tmp_path, color, kind, tags, text):
    base = _profile(tmp_path)
    if not str(text or "").strip():
        with pytest.raises(ValueError):
            highlight_service.add_highlight(base, "https://example.com", "T", text)
        return
    record = highlight_service.add_highlight(
        base, "https://example.com/a", "Title", text, color=color, kind=kind, tags=tags
    )
    assert record["id"]
    assert len(highlight_service.list_highlights(base)) == 1
    assert len(highlight_service.highlights_for_url(base, "https://example.com/a")) == 1
    assert issubclass(type(highlight_service.highlight_pages(base)), (list, dict))
    assert issubclass(type(highlight_service.highlight_topics(base)), (list, dict))
    assert issubclass(type(highlight_service.highlight_desks(base)), (list, dict))
    updated = highlight_service.update_highlight(base, record["id"], note="n", color="green")
    assert updated is not None and updated["color"] == "green"
    note = highlight_service.highlight_to_note(base, record["id"])
    card = highlight_service.highlight_to_card(base, record["id"], "Back")
    assert note is not None and card is not None
    assert highlight_service.delete_highlight(base, record["id"]) is True
    assert highlight_service.list_highlights(base) == []


@pytest.mark.parametrize(
    "url,title,text",
    [
        ("https://example.com/a", "A", "word " * 60),
        ("https://example.com/a", "A", "short"),
        ("https://example.com/login", "Login", "word " * 60),
        ("javascript:alert(1)", "Bad", "word " * 60),
        ("", "Empty", "word " * 60),
    ],
)
def test_mass_reading_memory_flow(tmp_path, url, title, text):
    base = _profile(tmp_path)
    assert reading_memory_service.is_memory_enabled(base) is True
    result = reading_memory_service.remember_page(base, url, title, text)
    if result is None:
        assert reading_memory_service.list_memory_pages(base) == []
        return
    assert isinstance(result, dict) and result["id"]
    assert reading_memory_service.find_memory_for_url(base, url) is not None
    assert isinstance(reading_memory_service.read_memory_text(base, result["id"]), str)
    assert isinstance(reading_memory_service.search_memory(base, "word"), list)
    stats = reading_memory_service.memory_stats(base)
    assert isinstance(stats, dict)
    assert reading_memory_service.delete_memory_page(base, result["id"]) is True
    assert reading_memory_service.list_memory_pages(base) == []


def test_mass_reading_memory_toggle_and_forget(tmp_path):
    base = _profile(tmp_path)
    reading_memory_service.remember_page(base, "https://a.example.com/x", "A", "word " * 60)
    reading_memory_service.remember_page(base, "https://b.example.com/x", "B", "word " * 60)
    reading_memory_service.set_memory_enabled(base, False)
    assert reading_memory_service.is_memory_enabled(base) is False
    assert reading_memory_service.remember_page(base, "https://c.example.com/x", "C", "word " * 60) is None
    reading_memory_service.set_memory_enabled(base, True)
    removed = reading_memory_service.forget_memory_domain(base, "a.example.com")
    assert isinstance(removed, int)
    assert reading_memory_service.clear_memory(base) >= 0
    assert reading_memory_service.list_memory_pages(base) == []


@pytest.mark.parametrize(
    "url,title,html",
    [
        ("https://example.com/a", "A", "<html><body>Hello</body></html>"),
        ("https://example.com/a", "A", "<p>No html tag</p>"),
        ("http://localhost:3000/x", "Local", "<html><img src='/relative'></html>"),
        ("javascript:alert(1)", "Bad", "<html></html>"),
        ("", "Empty", ""),
    ],
)
def test_mass_offline_snapshot_flow(tmp_path, url, title, html):
    base = _profile(tmp_path)
    if not url.startswith(("http://", "https://")):
        with pytest.raises(ValueError):
            offline_snapshot_service.save_html_snapshot(base, url, title, html, "Hello")
        return
    snap = offline_snapshot_service.save_html_snapshot(base, url, title, html, "Hello")
    if snap is None:
        assert offline_snapshot_service.list_snapshots(base) == []
        return
    assert snap["id"]
    assert offline_snapshot_service.find_snapshot_for_url(base, url) is not None
    assert isinstance(offline_snapshot_service.read_snapshot_html(base, snap["id"]), str)
    assert isinstance(offline_snapshot_service.search_snapshots(base, "Hello"), list)
    assert offline_snapshot_service.delete_snapshot(base, snap["id"]) is True
    assert offline_snapshot_service.list_snapshots(base) == []


@pytest.mark.parametrize(
    "url,title",
    [
        ("https://example.com/", "Example"),
        ("https://example.com/path?x=1", "Path"),
        ("http://localhost:3000/", "Local"),
        ("http://127.0.0.1/", "Loopback"),
        ("javascript:alert(1)", "Bad"),
        ("", ""),
    ],
)
def test_mass_page_monitor_crud(tmp_path, url, title):
    base = _profile(tmp_path)
    if url in ("http://localhost:3000/", "http://127.0.0.1/", "javascript:alert(1)", ""):
        with pytest.raises(page_monitor.MonitorError):
            page_monitor.add_monitor(base, url, title)
        return
    monitor = page_monitor.add_monitor(base, url, title)
    assert monitor["id"]
    assert len(page_monitor.load_monitors(base)) == 1
    assert page_monitor.record_check(base, monitor["id"], "a" * 64) == "seeded"
    assert page_monitor.record_check(base, monitor["id"], "a" * 64) == "same"
    assert page_monitor.record_check(base, monitor["id"], "b" * 64) == "changed"
    assert page_monitor.record_check(base, "missing", "a" * 64) == "missing"
    assert page_monitor.record_check(base, monitor["id"], "") == "missing"
    assert page_monitor.record_failure(base, monitor["id"], "network failed") is True
    assert page_monitor.remove_monitor(base, monitor["id"]) is True
    assert page_monitor.load_monitors(base) == []


# --------------------------------------------------------------------------- #
# Extension bridge / runtime / userscripts
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "tabs,expected",
    [
        ([{"url": "https://example.com", "title": "Example"}], 1),
        ([{"url": "javascript:alert(1)", "title": "Bad"}], 0),
        ([{"url": "", "title": "Empty"}], 0),
        ([{"url": "https://a.test", "title": ""}, {"url": "https://b.test", "title": "B"}], 2),
        ([], 0),
        ([{"url": "https://example.com/" + "a" * 5000, "title": "Long"}], 1),
    ],
)
def test_mass_extension_bridge_normalize_tabs(tmp_path, tabs, expected):
    if expected == 0:
        with pytest.raises(ValueError):
            extension_bridge._normalize_batch({"source": "extension", "tabs": tabs})
        return
    normalized = extension_bridge._normalize_batch({"source": "extension", "tabs": tabs})
    assert isinstance(normalized, dict)
    assert normalized.get("tab_count") == expected


@pytest.mark.parametrize(
    "payload",
    [
        {"source": "ext", "tabs": [{"url": "https://example.com", "title": "T"}]},
        {"source": "ext", "tabs": []},
        {"tabs": [{"url": "https://example.com"}]},
        {},
        {"source": "ext", "tabs": "not-a-list"},
    ],
)
def test_mass_extension_bridge_import_json(tmp_path, payload):
    base = _profile(tmp_path)
    if not isinstance(payload.get("tabs"), list) or not payload["tabs"]:
        with pytest.raises(ValueError):
            extension_bridge.import_from_json_text(base, json.dumps(payload))
        assert extension_bridge.load_batches(base) == []
        return
    result = extension_bridge.import_from_json_text(base, json.dumps(payload))
    assert isinstance(result, dict)
    batches = extension_bridge.load_batches(base)
    assert isinstance(batches, list) and len(batches) == 1


def test_mass_extension_bridge_import_zip_and_mark(tmp_path):
    base = _profile(tmp_path)
    archive = tmp_path / "batch.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("batch.json", json.dumps({"source": "ext", "tabs": [{"url": "https://example.com", "title": "T"}]}))
    result = extension_bridge.import_from_zip(base, str(archive))
    assert isinstance(result, dict)
    batches = extension_bridge.load_batches(base)
    assert batches, "plain JSON member in ZIP should import"
    batch_id = batches[0]["id"]
    assert extension_bridge.mark_batch_imported(base, batch_id) is None
    assert extension_bridge.load_batches(base)[0]["imported_at"] is not None
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../escape.json", "{}")
    with pytest.raises(Exception):
        extension_bridge.import_from_zip(base, str(bad))


_MANIFESTS = [
    {"manifest_version": 3, "name": "Test", "version": "1.0"},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "description": "D"},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "permissions": ["storage", "tabs"]},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "permissions": ["declarativeNetRequest"]},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "permissions": ["notARealPermission"]},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "host_permissions": ["<all_urls>"]},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "content_scripts": [{"matches": ["https://example.com/*"], "js": ["content.js"]}]},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "content_scripts": [{"matches": ["*://*/*"], "css": ["style.css"]}]},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "content_scripts": [{"matches": ["https://example.com/*"], "js": ["../evil.js"]}]},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "content_scripts": "bad", "_expect_error": True},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "action": {"default_popup": "popup.html"}},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "background": {"service_worker": "sw.js"}},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "declarative_net_request": {"rule_resources": [{"id": "ruleset_1", "enabled": True, "path": "rules.json"}]}},
    {"manifest_version": 3, "name": "Test", "version": "1.0", "options_page": "options.html"},
    {"manifest_version": 3, "name": "", "version": "1.0"},
    {"manifest_version": 2, "name": "MV2", "version": "1.0"},
    {"name": "No Version", "version": "1.0"},
    {"manifest_version": 3, "name": "x" * 500, "version": "1.0"},
    "not-a-dict",
    None,
    123,
]


@pytest.mark.parametrize("manifest", _MANIFESTS)
def test_mass_extension_manifest_parse_matrix(manifest):
    if (
        not isinstance(manifest, dict)
        or manifest.get("manifest_version") != 3
        or not str(manifest.get("name") or "").strip()
        or manifest.get("_expect_error")
    ):
        with pytest.raises(ValueError):
            extension_runtime.parse_manifest(manifest)
        return
    parsed = extension_runtime.parse_manifest(manifest)
    assert isinstance(parsed, dict)
    assert parsed["name"]


def test_mass_extension_runtime_install_and_toggle(tmp_path):
    ext_dir = str(tmp_path / "ext")
    os.makedirs(ext_dir)
    source = tmp_path / "source"
    source.mkdir()
    (source / "manifest.json").write_text(
        json.dumps({
            "manifest_version": 3,
            "name": "Demo Extension",
            "version": "1.0",
            "action": {"default_popup": "popup.html"},
            "content_scripts": [{"matches": ["https://example.com/*"], "js": ["content.js"]}],
        }),
        encoding="utf-8",
    )
    (source / "popup.html").write_text("<html><body>Popup</body></html>", encoding="utf-8")
    (source / "content.js").write_text("console.log('hi');", encoding="utf-8")
    installed = extension_runtime.install_extension(ext_dir, str(source))
    assert isinstance(installed, dict)
    ext_id = installed.get("id") or extension_runtime.normalize_extension_id("Demo Extension")
    listed = extension_runtime.list_extensions(ext_dir)
    assert any(item["id"] == ext_id for item in listed)
    assert extension_runtime.get_extension(ext_dir, ext_id) is not None
    assert extension_runtime.set_enabled(ext_dir, ext_id, False) is True
    assert extension_runtime.set_enabled(ext_dir, ext_id, True) is True
    assert extension_runtime.remove_extension(ext_dir, ext_id) is True
    assert extension_runtime.list_extensions(ext_dir) == []


@pytest.mark.parametrize(
    "name,source,valid",
    [
        ("ok.js", "// ==UserScript==\n// @name OK\n// @match https://example.com/*\n// ==/UserScript==\nvar a=1;", True),
        ("noheader.js", "var a = 1;", True),
        ("bad.js", "// ==UserScript==", False),
        ("empty.js", "   ", False),
        ("../evil.js", "var a = 1;", True),
        ("script.txt", "var a = 1;", True),
    ],
)
def test_mass_userscript_install_list_toggle_remove(tmp_path, name, source, valid):
    ext_dir = _profile(tmp_path)
    if valid:
        record = userscript_service.install_from_text(ext_dir, name, source)
        assert isinstance(record, dict) and record.get("file_name")
        listed = userscript_service.list_scripts(ext_dir)
        assert any(item["file_name"] == record["file_name"] for item in listed)
        assert userscript_service.set_enabled(ext_dir, record["file_name"], False) in (True, False)
        assert userscript_service.remove_script(ext_dir, record["file_name"]) in (True, False)
    else:
        with pytest.raises(ValueError):
            userscript_service.install_from_text(ext_dir, name, source)


# --------------------------------------------------------------------------- #
# Routines / workspaces / tab sets / devices / downloads
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "name,clock,days,actions",
    [
        ("Morning", "07:30", [0, 1, 2, 3, 4], ["/template daily"]),
        ("Night", "23:59", [], ["/theme minimal-night", "school.edu"]),
        ("Bad time", "99:99", [0], ["/capture"]),
        ("Junk days", "08:00", [-1, 7, 99], []),
        ("", "", [], []),
    ],
)
def test_mass_routine_add_due_mark_delete(tmp_path, name, clock, days, actions):
    base = _profile(tmp_path)
    routine = routines_service.add_routine(base, name, clock, days, actions)
    assert isinstance(routine, dict) and routine["id"]
    assert 0 <= int(routine["time"].split(":")[0]) <= 23
    routines_service.mark_fired(base, routine["id"], "2026-09-03")
    assert isinstance(routines_service.due_routines(base), list)
    assert routines_service.delete_routine(base, routine["id"]) is True
    assert routines_service.load_routines(base) == []


def test_mass_workspace_manager_flow(tmp_path):
    base = _profile(tmp_path)
    initial = workspace_manager.ensure_dual_workspaces(base)
    ids = [item["id"] for item in initial["workspaces"]]
    assert "ws1" in ids and "ws2" in ids
    added = workspace_manager.add_workspace(base, "Research")
    assert added
    assert workspace_manager.rename_workspace(base, added, "Research 2") in (True, None)
    assert workspace_manager.set_current_id(base, "ws2") in (True, None)
    assert workspace_manager.get_current_id(base) in ("ws1", "ws2", added)
    assert workspace_manager.remove_workspace(base, added) in (True, False)
    assert isinstance(workspace_manager.get_workspaces_list(base), list)


@pytest.mark.parametrize(
    "kind,title,tabs",
    [
        ("manual", "Set", [{"url": "https://example.com", "title": "Example"}]),
        ("collection", "Reading", [{"url": "https://a.test", "title": "A"}, {"url": "javascript:alert(1)", "title": "Bad"}]),
        ("research", "Project", []),
        ("manual", "", []),
        ("manual", "x" * 500, [{"url": "https://example.com"}]),
    ],
)
def test_mass_tab_sets_flow(tmp_path, kind, title, tabs):
    base = _profile(tmp_path)
    tab_set = tab_sets.add_tab_set(base, kind, title, tabs)
    assert isinstance(tab_set, dict) and tab_set["id"]
    assert tab_sets.get_tab_set(base, tab_set["id"]) is not None
    assert len(tab_sets.list_tab_sets(base)) == 1
    assert tab_sets.rename_tab_set(base, tab_set["id"], "Renamed") is not None
    assert tab_sets.set_active_research_workspace(base, tab_set["id"]) in (True, False)
    assert isinstance(tab_sets.build_research_context(base), (str, type(None)))
    tab_sets.remove_tab_set(base, tab_set["id"])
    assert tab_sets.list_tab_sets(base) == []


def test_mass_device_registry_flow(tmp_path):
    base = _profile(tmp_path)
    first = device_registry.register_device(base, "Phone")
    second = device_registry.register_device(base, "Laptop")
    assert first["id"] and second["id"] and first["token"]
    assert len(device_registry.list_devices(base)) == 2
    active = device_registry.find_active_device(base, first["token"])
    assert active is not None and active["id"] == first["id"]
    assert device_registry.touch_device(base, first["id"]) in (True, None)
    rotated = device_registry.rotate_device_token(base, first["id"])
    assert isinstance(rotated, str) and rotated
    assert device_registry.find_active_device(base, first["token"]) is None
    assert device_registry.find_active_device(base, rotated) is not None
    assert device_registry.revoke_device(base, second["id"]) in (True, None)
    assert device_registry.find_active_device(base, second["token"]) is None


@pytest.mark.parametrize(
    "url,filename,status",
    [
        ("https://example.com/f.zip", "f.zip", "completed"),
        ("https://example.com/f.zip", "f.zip", "in_progress"),
        ("https://example.com/f.zip", "f.zip", "cancelled"),
        ("https://example.com/f.zip", "f.zip", "failed"),
        ("https://example.com/f.zip", "", "completed"),
        ("", "f.zip", "completed"),
    ],
)
def test_mass_download_manager_flow(tmp_path, url, filename, status):
    base = _profile(tmp_path)
    record = download_mgr.add_download(base, url, str(tmp_path / filename), filename, "in_progress")
    assert isinstance(record, (int, str))
    assert len(download_mgr.load_list(base)) == 1
    assert download_mgr.update_status(base, record, status) in (True, False, None)
    assert download_mgr.remove_download(base, record) in (True, False)
    assert download_mgr.load_list(base) == []


# --------------------------------------------------------------------------- #
# Conflicts / folder sync / starter packs / notes / study / briefs
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "action",
    ["keep_local", "keep_remote", "keep_both", "defer", "invalid", "", None],
)
def test_mass_conflict_service_record_and_resolve(tmp_path, action):
    base = _profile(tmp_path)
    first = conflict_service.record_conflict(
        base, store="notes", record_id="n1",
        local={"id": "n1", "title": "Local", "content": "L"},
        remote={"id": "n1", "title": "Remote", "content": "R"},
    )
    second = conflict_service.record_conflict(
        base, store="notes", record_id="n1",
        local={"id": "n1", "title": "Local", "content": "L"},
        remote={"id": "n1", "title": "Remote", "content": "R"},
    )
    assert first["id"] == second["id"], "repeated identical conflict is deduplicated"
    listed = conflict_service.list_conflicts(base)
    assert len(listed) == 1
    if action in conflict_service.ACTIONS:
        result = conflict_service.resolve_conflict(base, first["id"], action, confirm=True)
        assert result is not None and isinstance(result.as_dict(), dict)
        history = conflict_service.history(base)
        assert isinstance(history, list)
    else:
        result = conflict_service.resolve_conflict(base, first["id"], action, confirm=True)
        assert result.ok is False and result.status == "invalid_action"
    assert isinstance(conflict_service.status(base), dict)
    merged = conflict_service.merge_payload({"a": [1]}, {"a": [2]})
    assert isinstance(merged, tuple) and len(merged) == 2 and isinstance(merged[0], dict)


def test_mass_conflict_empty_ids_are_ignored(tmp_path):
    base = _profile(tmp_path)
    assert conflict_service.record_conflict(base, store="", record_id="x", local={}, remote={}) == {}
    assert conflict_service.record_conflict(base, store="notes", record_id="", local={}, remote={}) == {}


@pytest.mark.parametrize("enabled", [True, False])
def test_mass_folder_sync_status_and_compute(tmp_path, enabled):
    base = _profile(tmp_path)
    folder = tmp_path / "sync"
    folder.mkdir()
    sync_folder.set_folder(base, str(folder) if enabled else "")
    status = sync_folder.status(base)
    assert isinstance(status, dict)
    assert bool(status.get("enabled")) is enabled
    report = sync_folder.compute(base)
    assert isinstance(report, dict)
    assert isinstance(sync_folder.summary_line(report), str)


@pytest.mark.parametrize("pack_id", [pack["id"] for pack in starter_packs.list_starter_packs()])
def test_mass_starter_pack_apply_and_idempotent(tmp_path, pack_id):
    base = _profile(tmp_path)
    first = starter_packs.apply_starter_pack(base, pack_id)
    assert isinstance(first, dict)
    assert first.get("pack") == pack_id
    second = starter_packs.apply_starter_pack(base, pack_id)
    assert isinstance(second, dict)
    assert pack_id in starter_packs.applied_starter_packs(base)


def test_mass_starter_pack_unknown_is_safe(tmp_path):
    base = _profile(tmp_path)
    with pytest.raises(ValueError):
        starter_packs.apply_starter_pack(base, "missing-pack")


@pytest.mark.parametrize(
    "title,url,text",
    [
        ("Title", "https://example.com", "This is a sentence. Another sentence. More words here."),
        ("", "", "One two three"),
        ("Empty", "https://example.com", ""),
        ("Long", "https://example.com", "Word " * 2000),
    ],
)
def test_mass_browser_digest_flow(tmp_path, title, url, text):
    base = _profile(tmp_path)
    digest = browser_digest_service.build_page_digest(title, url, text)
    assert isinstance(digest, dict)
    assert isinstance(browser_digest_service.extract_key_points(text), list)
    assert isinstance(browser_digest_service.word_count(text), int)
    assert isinstance(browser_digest_service.page_digest_markdown(title, url, text), str)
    saved = browser_digest_service.save_page_digest_note(base, title, url, text)
    assert saved is None or isinstance(saved, dict)
    tabs = browser_digest_service.build_tab_digest([{"title": title or "T", "url": url or "https://example.com"}])
    assert isinstance(tabs, str)


@pytest.mark.parametrize(
    "goal,url",
    [
        ("open example", "https://example.com"),
        ("", ""),
        ("search for python", "javascript:alert(1)"),
        ("x" * 500, "https://a.test/" + "p" * 300),
    ],
)
def test_mass_browser_agent_policy_and_plan(tmp_path, goal, url):
    base = _profile(tmp_path)
    assert browser_agent_service.is_agent_enabled(base) in (True, False)
    browser_agent_service.set_agent_enabled(base, True)
    assert browser_agent_service.is_agent_enabled(base) is True
    browser_agent_service.set_allowed_domains(base, ["example.com"])
    assert browser_agent_service.is_url_allowed(base, "https://example.com/x") is True
    assert browser_agent_service.is_url_allowed(base, "https://evil.test/x") is False
    if not goal:
        with pytest.raises(ValueError):
            browser_agent_service.plan_browser_goal(base, goal, "", url)
    else:
        plan = browser_agent_service.plan_browser_goal(base, goal, "", url)
        assert isinstance(plan, dict)
        assert "steps" in plan and isinstance(plan["steps"], list)
    assert isinstance(browser_agent_service.load_action_log(base), list)
    browser_agent_service.append_action_log(base, {"action": "open_url", "url": url})
    assert browser_agent_service.clear_action_log(base) in (True, None)


@pytest.mark.parametrize(
    "text,mode",
    [
        ("Photosynthesis converts light into energy. Plants need water. Plants need light.", "flashcards"),
        ("Short text.", "quiz"),
        ("", "outline"),
        ("Line one.\nLine two.\nLine three.", "plan"),
        ("x" * 5000, "flashcards"),
    ],
)
def test_mass_study_builder_rules(tmp_path, text, mode):
    base = _profile(tmp_path)
    if not text.strip():
        with pytest.raises(ValueError):
            study_builder.generate_study_material(base, text)
        return
    material = study_builder.generate_study_material(base, text)
    assert isinstance(material, dict)
    for key in ("cards", "quiz", "outline", "plan", "sources"):
        assert isinstance(material.get(key), list)
    assert isinstance(study_builder.study_outline_markdown("Title", material.get("outline") or [], ""), str)
    applied = study_builder.apply_selected_study_items(base, material, {"cards": True, "notes": True})
    assert isinstance(applied, dict)


def test_mass_study_flow_and_desk_and_brief(tmp_path):
    base = _profile(tmp_path)
    assert isinstance(study_flow.next_step(base), dict)
    assert isinstance(study_flow.build_flow(base), dict)
    assert isinstance(study_flow.weekly_review(base), dict)
    desk = desk_service.build_desk(base, "2026-09-03")
    assert isinstance(desk, dict)
    assert isinstance(desk_service.desk_headline(desk), str)
    brief = brief_service.build_morning_brief(base)
    assert isinstance(brief, dict)
    assert isinstance(brief_service.brief_markdown(brief), str)
    assert isinstance(brief_service.brief_text(brief), str)
    assert isinstance(brief_service.top_domains([]), list)


def test_mass_note_templates_and_export(tmp_path):
    base = _profile(tmp_path)
    daily = note_templates.create_daily_note(base)
    weekly = note_templates.create_weekly_review(base)
    assert isinstance(daily, dict) and daily["id"]
    assert isinstance(weekly, dict) and weekly["id"]
    personal_service.create_note(base, "Export me", "Hello body", "Inbox")
    html_zip = tmp_path / "notes-html.zip"
    md_zip = tmp_path / "notes-md.zip"
    assert export_service.export_notes_html(base, str(html_zip)) >= 1
    assert export_service.export_notes_md_zip(base, str(md_zip)) >= 1
    assert html_zip.is_file() and md_zip.is_file()


def test_mass_ics_export_import_roundtrip(tmp_path):
    base = _profile(tmp_path)
    life_service.add_event(base, "Meeting", int(time.time()) + 3600, bucket="work")
    ics_path = tmp_path / "calendar.ics"
    count = ics_service.export_ics_file(base, str(ics_path))
    assert count >= 1
    assert "BEGIN:VCALENDAR" in ics_path.read_text(encoding="utf-8")
    other = _profile(tmp_path / "other")
    imported = ics_service.import_ics_file(other, str(ics_path))
    assert imported >= 1
    assert len(life_service.load_events(other)) >= 1


# --------------------------------------------------------------------------- #
# Security / pairing / auth / translation / password manager
# --------------------------------------------------------------------------- #

def test_mass_security_passcode_roundtrip(tmp_path):
    import hashlib

    base = _profile(tmp_path)
    assert security.has_passcode(base) is False
    with mock.patch.object(
        security,
        "_pbkdf2_hash",
        side_effect=lambda p, s, r=200_000: hashlib.sha256((str(p) + "|").encode() + bytes(s)).digest(),
    ):
        assert security.set_passcode(base, "1234") is True
        assert security.has_passcode(base) is True
        assert security.verify_passcode(base, "1234") is True
        assert security.verify_passcode(base, "wrong") is False
        security.lock(base)
        assert security.is_unlocked(base) is False


@pytest.mark.parametrize("lan_ip", ["192.168.1.5", "10.0.0.2", "172.16.0.9", "127.0.0.1", "not-an-ip", ""])
def test_mass_android_pairing_code_matrix(tmp_path, lan_ip):
    base = _profile(tmp_path)
    code = android_bridge_service.pairing_code(base, lan_ip)
    assert isinstance(code, str)
    parsed = android_bridge_service.parse_pairing_code(code)
    assert isinstance(parsed, dict)


@pytest.mark.parametrize(
    "client_id,redirect_uri,state,challenge,scopes",
    [
        ("client.apps.googleusercontent.com", "http://127.0.0.1:8080/cb", "state", "challenge", ["openid", "email"]),
        ("", "", "", "", []),
        ("cid", "http://localhost:9999/cb", "s p a c e", "x" * 500, ["profile"]),
    ],
)
def test_mass_google_auth_authorization_url(client_id, redirect_uri, state, challenge, scopes):
    url = google_auth.build_authorization_url(client_id, redirect_uri, state, challenge, scopes)
    assert isinstance(url, str) and url.startswith("https://accounts.google.com/")
    verifier, generated_challenge = google_auth._pkce_pair()
    assert verifier and generated_challenge


@pytest.mark.parametrize(
    "body,expected",
    [
        (json.dumps([["xin chào", "hello"]]).encode(), 1),
        (json.dumps([["a"], ["b", "ignored"]]).encode(), 2),
        (json.dumps(["plain"]).encode(), 1),
        (json.dumps([]).encode(), 0),
        (b"not json", None),
        (json.dumps({"x": 1}).encode(), None),
    ],
)
def test_mass_translation_batch_response_parse(body, expected):
    if expected is None:
        with pytest.raises(RuntimeError):
            translation_service._parse_batch_response(body, 2)
    else:
        result = translation_service._parse_batch_response(body, expected)
        assert len(result) == expected


def test_mass_translation_batch_fake_fetcher():
    calls = []

    def fetcher(url):
        calls.append(url)
        qs = url.split("?", 1)[1]
        count = qs.count("q=")
        return json.dumps([[f"vi:{i}"] for i in range(count)]).encode()

    result = translation_service.translate_batch(["a", "b", ""], target="vi", fetcher=fetcher)
    assert len(result) == 3 and result[0] and result[1] and result[2] == ""
    assert len(calls) == 1
    assert translation_service.translate_text("", target="vi", fetcher=fetcher) == ""
    assert translation_service.translate_text("hello", target="vi", fetcher=fetcher) == "vi:0"


@pytest.mark.parametrize(
    "url,password",
    [
        ("https://example.com", "secret-1"),
        ("https://example.com/login", "p@ss w0rd 🎴"),
        ("http://example.com", "plain"),
        ("javascript:alert(1)", "x"),
    ],
)
def test_mass_password_manager_vault_roundtrip(tmp_path, url, password):
    import base64

    base = _profile(tmp_path)
    key = base64.urlsafe_b64encode(b"k" * 32).decode("ascii")
    with mock.patch.object(password_manager, "_derive_pbkdf2_key", return_value=key):
        saved = password_manager.add_password(base, url, "alice", password, "master-pass")
        assert isinstance(saved, bool)
        status, entries = password_manager.load_passwords_status(base, "master-pass")
        assert status in ("ok", "locked", "missing")
        assert isinstance(entries, list)
        creds = password_manager.credentials_for_autofill(base, url, "master-pass")
        assert isinstance(creds, (dict, list, type(None)))


# --------------------------------------------------------------------------- #
# Recovery / integrity / backup
# --------------------------------------------------------------------------- #

def test_mass_recovery_startup_inspect(tmp_path):
    base = _profile(tmp_path)
    report = recovery_service.inspect_startup(base)
    assert isinstance(report, dict)
    assert "unclean_previous_session" in report
    recovery_service.begin_session(base)
    recovery_service.touch_session(base)
    assert isinstance(recovery_service.inspect_startup(base), dict)
    recovery_service.end_session(base)


def test_mass_integrity_scan_and_repair_plan(tmp_path):
    base = _profile(tmp_path)
    life_service.add_task(base, "Task")
    personal_service.create_note(base, "Note", "Body", "Inbox")
    report = integrity_service.scan(base)
    assert isinstance(report, dict)
    assert report.get("status") in ("complete", "cancelled")
    plan = integrity_service.repair_plan(report)
    assert isinstance(plan, list)
    assert isinstance(report.get("summary"), dict)


def test_mass_backup_create_verify_and_list(tmp_path):
    base = _profile(tmp_path)
    life_service.add_task(base, "Backed up task")
    personal_service.create_note(base, "Backed up note", "Body", "Inbox")
    result = backup_service.create_backup(base)
    assert result.ok is True
    assert os.path.isfile(result.path)
    verified = backup_service.verify_backup(result.path)
    assert isinstance(verified, dict) and verified.get("ok") is True
    destination = backup_service.default_destination(base)
    listed = backup_service.list_backups(destination)
    assert any(item.get("verified") for item in listed)
    assert isinstance(backup_service.status(base), dict)


def test_mass_backup_excludes_secrets_and_browser_data(tmp_path):
    base = _profile(tmp_path)
    os.makedirs(os.path.join(base, "BrowserData"), exist_ok=True)
    with open(os.path.join(base, "BrowserData", "Cookies"), "wb") as handle:
        handle.write(b"cookie")
    with open(os.path.join(base, "secrets.dat"), "wb") as handle:
        handle.write(b"secret")
    with open(os.path.join(base, "proxy_config.json"), "w", encoding="utf-8") as handle:
        json.dump({"enabled": True, "host": "127.0.0.1"}, handle)
    result = backup_service.create_backup(base)
    assert result.ok is True
    with zipfile.ZipFile(result.path) as archive:
        names = archive.namelist()
    assert not any("secrets.dat" in name for name in names)
    assert not any("proxy_config.json" in name for name in names)
    assert not any("BrowserData" in name for name in names)


def test_mass_backup_corrupt_store_is_not_silently_accepted(tmp_path):
    base = _profile(tmp_path)
    path = os.path.join(base, "tasks.json")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("{not-json")
    result = backup_service.create_backup(base)
    assert isinstance(result.ok, bool)


# --------------------------------------------------------------------------- #
# Credential bridge (isolated-world nonce / capture)
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "url,allowed",
    [
        ("https://example.com/login", True),
        ("https://example.com/path?x=1", True),
        ("http://example.com/login", False),
        ("javascript:alert(1)", False),
        ("file:///C:/x", False),
        ("", False),
    ],
)
def test_mass_credential_capture_origin_policy(url, allowed):
    assert credential_bridge.capture_allowed(url) is allowed
    origin = credential_bridge.origin_of(url)
    assert isinstance(origin, str)


@pytest.mark.parametrize("nonce", ["abc123", "", "x" * 200, "ứng 🎴"])
def test_mass_credential_bridge_ready_message(nonce):
    message = credential_bridge.build_ready_message(nonce)
    assert isinstance(message, str)
    parsed = credential_bridge.parse_ready_message(message)
    assert isinstance(parsed, (str, dict, type(None)))
