# Data flow (storage, events, lifecycle)

All stores are per-profile JSON under the profile directory, written atomically while
holding the profile lock. There is no central database by design; `startup` reads are
bounded and every reader treats a malformed file as "skip this row", not "crash".

## Store ownership

| Data | File | Owner (only writer) | Readers |
|---|---|---|---|
| Preferences | `prefs.json` | `core/prefs.py` | everything |
| Browser/activity history | `activity_history.json` | `services/history_service.py` | History page, Home, AI index, backup, cleanup |
| Download records | `downloads.json` | `services/download_mgr.py` | sidebar, Navigation dialog, AI index, backup |
| Permissions | `permissions.json` | `core/prefs.py` (via `browser_page`) | permission prompts |
| Session state | `session.json` | `core/prefs.session_state_save` | restore/autosave |
| Workspaces | `workspaces.json` | `services/workspace_manager.py` | tab desk filter |
| Tab sets / research collections | `tab_sets.json` (v4 store) | `services/tab_sets.py` | Sessions & Spaces |
| Notes / tasks / calendar / boards | `personal_service`, `life_service` files | respective services | hubs, AI, backup |
| Flashcards, study plan, sessions | per-service JSON | respective services | study surfaces |
| Vault | `SafeVault/passwords.enc` | `services/password_manager.py` | vault UI, autofill |
| Secrets | `secrets.dat` | `core/secret_store.py` | AI key, sync token, bridge token, proxy password |
| Filters cache | `adblock_cache/*.txt` | `browser/adblock.py` | interceptor |
| Watch list | `monitors.json` | `services/page_monitor.py` | page monitor |
| Extension imports | `extension_imports.json` | `services/extension_bridge.py` | tab import UI |
| Local MV3 extension runtime state | `Extensions/mv3/<id>/storage.json`, `dynamic_rules.json`, `rulesets.json`, root `extensions.json` | `services/extension_runtime.py` (token-gated `handle_storage_message`) | injected shim, `TrackingBlocker`, Extensions dialog |
| Favicons | `favicons/*.png` | engine (`iconChanged` → file) | tab rows, new tab |
| Logs | `logs/` | `core/log.py` | diagnostics |
| Web highlights / annotations | `highlights.json` (v1) | `services/highlight_service.py` | Highlights dialog, page-load repaint, Library search |
| Browser-agent policy / action log | `agent_policy.json`, `agent_log.json` | `services/browser_agent_service.py` | Browser agent dialog/controller (fill values redacted) |
| Offline snapshots | `snapshots/<id>.html` + `.txt`, `snapshots.json` | `services/offline_snapshot_service.py` | Library search, saved-page offline open |
| Review history | `review_history.json` | `services/review_advanced.py` | Review Insights (forecast/heatmap/memory rate/leeches) |
| Starter pack markers | `prefs.json` (`starter_packs_applied`) | `services/starter_packs.py` via `core/prefs.py` | onboarding (idempotency) |
| Reading memory | `reading_memory.json` (v1, enabled flag + metadata) + `reading_memory/<id>.txt` | `services/reading_memory_service.py` | Memory dialog, Library search, Copilot memory status, page-load capture hook |

New in 1.1: reading progress for saved pages is written back to the existing
`saved_pages` store via `life_service.set_reading_progress`; Study Builder writes
only through the existing note/flashcard/planner services; Study Packs are export
files only, not a second live store. Private profiles skip highlights, captures,
snapshots and reading progress.

New in 1.2: Reading Memory stores bounded visible page text per profile after a
regular page finishes loading (2.2 s settle timer, URL rechecked); disabling keeps
existing entries, and forget page/site/clear remove files atomically. Key points
and tab digests write only through `personal_service.create_note` (Clippings /
Research). Private tabs never schedule capture, preview key points without saving,
are refused by Study Builder, and are excluded from tab digests. Password pages and
sensitive URLs are skipped before any write.

Secrets are **excluded** from backups, sync, and AI indexing (see `storage_catalog.py`).

Backup/restore follows `storage_catalog.STORES` **and** `SIDECAR_STORES`:
`reading_memory.json` + `reading_memory/*.txt`, `snapshots.json` +
`snapshots/*.html|*.txt`, `highlights.json`, and `review_history.json` are copied
with SHA-256 manifest entries and restored under their respective restore groups.
`review_history.json` is explicitly id-less (append-only analytics rows) so the
integrity scanner does not flag normal rows. Private profiles still write none
of these stores.

Integration hardening (ADR-0026): canonical page keys come from
`core/page_url.canonical_page_url` / `page_url_key` (lowercase scheme/host,
default ports removed, fragment dropped, tracking query keys stripped; credential
URLs untouched). Writes from the HTTP bridge append content-free events to
`pending_ui_events.json` (`services/bridge_events.py`), drained by the window's
existing open-request timer to call `refresh_shell()`. `entity_links.json` is the
single edge store for note/highlight/snapshot/saved-page/task/planner/flashcard/
board-node relations and is included in Study Packs and folder/self-hosted sync
where documented.

## Flow: navigation → history

```text
user types/loads URL
  → BrowserPage.acceptNavigationRequest (local-file + scheme policy)
  → engine navigates
  → SearchWindow.on_url_changed / loadFinished
  → history_service.log_event(base_dir, "browser-visit", title, url, {...})
  → activity_history.json (bounded, atomic, locked)
  → Home speed dial / History page / AI index read the same file
```

Private tabs: `BrowserPage` refuses to persist permissions for an OTR profile, and
session/tab-set payloads skip tabs whose privacy state cannot be verified. Downloads
were the exception; see F-20 in `../security/SECURITY_FINDINGS.md` (fixed).

## Flow: download

```text
engine downloadRequested
  → profile-bound handler (SearchWindow.handle_download_request, private flag bound per profile)
  → user confirms → setPath/accept
  → _record_download: skip for OTR, else download_mgr.add_download(...)
      → downloads.json row (id, url, path, filename, status, mime_type,
        total_bytes, received_bytes, started_at, finished_at=0)
      → history_service.log_event("download", ...)
  → stateChanged/finished → _finalize_download (once per download)
      → update_status(status, bytes) → finished_at stamped once
      → counter decrement (hibernation resumes)
      → toast + system notification on completion
```

## Flow: cookie policy

```text
Privacy toggle / startup (_load_block_third_party_cookies_pref)
  → _apply_cookie_policy
      → one filter callable (allow sign-in hosts, else !thirdParty)
      → installed on the main profile AND every incognito profile
      → new incognito profile gets it at creation (TabManager._build_browser)
```

## Flow: request policy

```text
every request → TrackingBlocker.interceptRequest
  1. sign-in host?  (engine_identity.is_sign_in_host) → compat headers only if opt-in
  2. challenge host? → skip DNT/GPC/upgrade/blocklist
  3. else → DNT/Sec-GPC, strip low-entropy Client Hints (unless sign-in host)
  4. https-only upgrade (not for challenge/localhost)
  5. distraction shield → block
  6. blocklist ∪ subscription rules, minus @@ exceptions → block
```

## Flow: app-level outbound fetch (monitor, filters)

`safe_http.fetch` normalizes the URL, resolves every address and refuses any non-public
answer, connects to the pinned IP with the hostname kept for `Host`/SNI, re-validates
each redirect, caps bytes/time/redirects, and refuses to run when a proxy is configured
unless the caller explicitly chose direct.

## Flow: command palette and Focus mode (1.3.0.0)

```text
Ctrl+Shift+P / omnibar text
  → shell_palette.search_entries(feature_entries, profile_dir, query)
      → filter_feature_entries(feature_entries)  (workspaces/pages/sites/commands)
      → filter_feature_entries(quick_action_entries())  (kind="action")
      → content_entries(profile_dir, query)  (notes/tasks/cards/plans, min 2 chars)
  → CommandPaletteDialog rows (or inline omnibar popup)
  → AppShell._execute_shell_palette(entry)
      → workspace/personal_page/site/hub/content/command (existing routes)
      → action → AppShell._run_palette_action(action) (Focus mode, rail,
        insights, quick capture, memory/highlights dialogs, study/digest,
        settings, hotkeys/help)

F10 / Esc (AppShell._focus_mode)
  → capture visible state of top bar, rail, insights, status strip + browser Zen
  → hide shell chrome; hide browser sidebar/topbar/AI dock via
    SearchWindow.set_zen_mode(True, announce=False)
  → show small exit pill (motion.rise + pulse_property, Reduced-motion safe)
  → exit: restore captured visibility + browser Zen, reset splitter layout key
```

The palette and Focus mode add no persisted store and no network path; they are
purely UI routing/visibility over existing stores and services.

## Lifecycle notes

- Failures in atomic-write cleanup, backup verification/artifact preservation, restore journal
  updates and encrypted plaintext-temp cleanup are logged through `core/log.py`. A rollback or
  quarantine write failure must never vanish into `except ...: pass`; recovery state and error
  returns remain the source of truth, with the log providing the operational trail.
- Timers are parented to the window; autosave reuses the close-event payload.
- Incognito profiles are deleted with their tab; their interceptor is removed from the
  window list.
- Closing a window persists session state, stops workers, and releases profiles.
- A crash still leaves the last 5-minute autosave and the atomic store write.
