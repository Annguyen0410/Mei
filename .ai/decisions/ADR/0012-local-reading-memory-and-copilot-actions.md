# ADR-0012 — Local Reading Memory and offline Copilot browser actions

- Status: Accepted (2026-12-30)

## Context

Mei 1.2 differentiates the browser from mainstream browsers by remembering what
the user has read locally and by turning the docked page-aware sidebar into a
working Copilot that produces artifacts without requiring a cloud AI provider:
local key points, multi-tab research digests, Study Builder, the approval-first
browser agent, offline snapshots, and a Reading Memory manager. These features
introduce a new per-profile text store and new browser/UI wiring, so their data
ownership, privacy rules, and failure bounds are recorded here.

## Decision

1. **Reading Memory is a bounded per-profile store owned by one service.**
   - `services/reading_memory_service.py` owns `reading_memory.json` (v1,
     `enabled` flag plus metadata records) and `reading_memory/<id>.txt` visible
     text files. Writes are atomic under the profile lock.
   - Canonical URLs are http(s)-only, reject embedded credentials, strip the
     fragment and common tracking query parameters, and are refused when the path
     contains login/auth/checkout/verify segments or the query contains token-like
     keys (`token`, `code`, `key`, `secret`, `password`, `session`, `jwt`, …).
   - Capture text is whitespace-collapsed visible `document.body.innerText`,
     capped at 60,000 characters. The script returns nothing when any
     `input[type="password"]` exists and never reads form control values.
   - Storage is capped at 500 pages; older entries and their text files are
     evicted when the cap is exceeded. The switch defaults to on per profile;
     turning it off stops new captures while keeping existing entries until the
     user forgets them. Forget page, forget site, and clear all are exposed in
     `MemoryDialog`.

2. **Private browsing never writes memory, notes, or digests.**
   - `NavLifecycleMixin.on_load_finished` calls `_schedule_memory_capture` only
     for regular http(s) tabs with memory enabled and a rememberable URL. A
     single-shot 2.2 s timer lets the page settle; `_capture_memory_now` rechecks
     the current URL, private state, and URL policy before running the script, and
     the JavaScript callback rechecks private state and the URL before calling
     `remember_page` (which also refuses `private=True`).
   - Copilot **Key points** on a private tab displays the extractive summary in
     the sidebar only and writes no note. **Study set** is refused on private
     tabs. **Digest tabs** excludes private tabs and skips hibernated tabs.

3. **Copilot actions live in the UI layer over pure services.**
   - `services/browser_digest_service.py` has no Qt, network, or AI dependency:
     `extract_key_points` is deterministic frequency/position scoring,
     `build_tab_digest` composes Markdown with sources, and note persistence goes
     through `personal_service.create_note` (unique files; never overwrites user
     edits). New code uses `from litebrowser.qt import ...`.
   - `ui/main_window/window_ai_context.py` implements the six Copilot actions and
     the memory status line; `window.py` adds the action grid and status label to
     the existing `ai_dock`. No existing AI Workspace button or page menu action is
     removed.
   - `ui/dialogs/tab_digest_dialog.py` extracts selected tabs sequentially through
     `page().runJavaScript` with a 4.5 s per-tab timeout, caps selection at 12
     tabs, previews Markdown, saves to Notes → Research, copies Markdown, or opens
     `StudyBuilderDialog` with the digest as source text.
   - Library adds a **Memory** button and includes `search_memory` hits in
     full-text search (`kind: "memory"`); `AppShell.open_library_item` resolves the
     memory id and opens its URL through `_open_url_in_browser`.

4. **No new security control is removed or weakened.** Existing permission,
   navigation, private-profile, and capture boundaries are unchanged; the shared
   capture script reuses the same password-field guard for memory and key points.

## Consequences

- Reading memory stores plain text in the profile folder. Like notes and history,
  it is local data the user controls; it is not encrypted at rest and is not yet
  listed in the legacy backup/sync store catalog (`storage_catalog.py`). Existence
  is optional for older profiles: missing or malformed files load as an empty
  memory with the feature enabled, and disabling/clearing leaves other stores
  untouched.
- Page-load capture adds one small JavaScript read after a 2.2 s settle delay per
  finished regular page; extraction failures or password pages simply produce no
  entry. The captured text is not added to browser history or AI context.
- Copilot key points and tab digests require no AI provider or network call, so
  they remain available offline and keep page content on-device. Notes created
  from pages/highlights/digests keep source URLs/titles inside the user's own
  profile.

## Verification

`tests/test_reading_memory.py` (service bounds, sensitive URL filtering, private
refusal, disabling retention, forget/clear, profile isolation, MemoryDialog) and
`tests/test_browser_digest.py` (key points, Markdown digest, note persistence,
TabDigestDialog privacy/timeout/caps, Copilot action handlers and memory capture
hooks), plus `tests/test_capability_ledger.py`, `tests/test_architecture_boundaries.py`,
`tests/test_qt_facade.py`, `tests/test_release_hardening.py`, and the full suite.
