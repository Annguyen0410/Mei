# Feature integration map

> **1.3.5 additions (ADR-0026):** reading stores (`highlights.json`,
> `reading_memory.json` + `reading_memory/`, `snapshots.json` + `snapshots/`,
> `review_history.json`) are fully catalogued for backup/restore/integrity;
> `shell_palette` and `ai_service.collect_docs` index them with round-robin
> content; `entity_links.json` gains highlight/snapshot/task/board-node edges and
> provenance links from highlights, snapshots, Study Builder, digests, Quick
> Capture, translation and media notes; `bridge_events.py` wakes the window timer
> after Android/extension HTTP writes; folder sync covers highlights + research
> workspaces; Study Pack adds `entity_links`; self-hosted sync adds `tab_sets`.

> **1.3 additions (ADR-0013):** global command palette
> (`ui/dialogs/command_palette.py` → `shell_palette.search_entries` +
> `quick_action_entries`) dispatches through `AppShell._execute_shell_palette` /
> `_run_palette_action`; Focus mode (`AppShell.toggle_focus_mode`, `F10`/Esc)
> hides shell chrome and drives `SearchWindow.set_zen_mode` idempotently;
> `ui/motion.py` adds `fast`/`slow` tokens and `fade_window` for the palette,
> while the AI dock slides through `DockingMixin._animate_ai_dock` and Personal
> pages rise through `motion.rise`. All existing Copilot buttons remain wired
> behind the compact **More** menu.

> **1.2 additions (ADR-0012):** browser page-load hook
> (`NavLifecycleMixin.on_load_finished` → `_schedule_memory_capture`) →
> `reading_memory_service`; Copilot sidebar actions (`window_ai_context` +
> `window.py` button grid) → `browser_digest_service`, `TabDigestDialog`,
> `StudyBuilderDialog`, `BrowserAgentDialog`, offline snapshot path, `MemoryDialog`;
> Library → **Memory** button and `memory` search rows routed through
> `AppShell.open_library_item` → `_open_url_in_browser`.

> **1.1 additions (ADR-0011):** selection bubble (`browser/browser_page.py`
> `mei-capture://` → `AppShell` web-tools mixin) → `highlight_service` /
> Quick Capture; Library → Highlights dialog, Study Pack `.meipack` dialog and
> offline snapshot save/search; AI workspace → `browser_agent_controller` +
> browser agent dialog (opt-in policy, approval, log, Stop/Undo) and
> `study_builder` dialog (preview queue); Review → Insights dialog + optional FSRS
> (`review_advanced`); onboarding → Starter Packs; Quick Capture → optional local
> Windows OCR (`ocr_service` + `ui/screen_ocr.py`).

Each entry lists what a change to that feature can affect. Use it to decide which tests
and documents a change needs.

```text
Tab management
 ├── QWebEngineProfile (normal or off-the-record)
 ├── BrowserPage (permissions, navigation policy, scripts)
 ├── History (browser-visit events)
 ├── Downloads (profile-bound signal)
 ├── Session state + tab sets + recently closed
 ├── Hibernation policy (count, audio, private, pinned)
 └── Workspace filter (tab metadata)
```

| Feature | Owns | Depends on | Breaks if changed carelessly |
|---|---|---|---|
| Tab create/close/duplicate | `TabManager` | profile, interceptor, page, workspace ID | history, session restore, hibernation counts |
| Incognito | per-tab OTR profile | OTR storage policy, permission policy, download privacy flag | session/tab-set leakage, cookie isolation, AI context |
| Split view | tab manager + docking | tab metadata, workspace filter | session restore, tab counts |
| Workspace switching | `workspace_manager` + tab metadata | `prefs.workspaces` | session restore, saved collections |
| Navigation policy | `BrowserPage.acceptNavigationRequest` | `local_content_policy`, scheme rules | local file access, chain apps |
| Request policy | `TrackingBlocker` | prefs, filter cache, subscriptions, engine identity | every site's behaviour, privacy headers |
| Downloads | `WindowToolsMixin` + `download_mgr` | profile, history, notifications, hibernation count | sidebar, AI index, backup |
| History | `history_service` | every domain service that logs events | History page, Home, AI index, privacy cleanup |
| Reading/progress + monitor | `page_monitor`, history | `safe_http`, activity log | toasts, duplicates |
| Favicons | engine `iconChanged` → `tab_manager` | `prefs.favicon_cache_dir` | tab rows, new tab page |
| Password vault | `services/password_manager.py` | `cryptography`, profile lock, `credential_capture.py` + `credential_bridge.py` (ADR-0008) | autofill, login, backup exclusion, OTR refusal |
| Personal Hub | `ui/personal_window.py` + page mixins (`personal_planner`, `personal_calendar`, `personal_review`, …) | profile stores via services, `prefs`, `theme`/`motion` profile context | tabs, profile isolation, calendar/planner/review workflows |
| Theme & motion | `ui/theme.py`, `core/theme_data.py`, `ui/theme_art.py`, `ui/motion.py` | per-profile `prefs`, `TOOL_ACTIVE_*` contrast tokens, QSS assets in `ui/assets/`, cached palette/QSS builders | readability, profile themes/accents, Reduced motion, EXE packaging |
| Clean release & updates | `tools/build_release.py`, `Mei.spec`, `.github/workflows/release.yml`, `services/update_service.py` | public `web_support` whitelist, archive asset/private-path checks, `%LOCALAPPDATA%\Mei\runtime_data` profile root | fresh-user install, signed self-update, `web_support` bundle swap, profile preservation |
| RSS/Atom reader | `services/rss_service.py` | safe HTTP fetch, strict expat XML parser, `feeds.json` | feed refresh, cache preservation, security rejects |
| Permissions | `BrowserPage` | prefs, OTR state | site functionality, privacy |
| Proxy/VPN hub | `main._apply` flags + `vpn_hub` | Chromium startup flags | every request; requires restart |
| Android bridge | `android_bridge_service` + `open_request` | token, loopback, profile | mobile link, file ingest |
| Extension import | `extension_bridge` | tab manager, zip bounds | workspace creation |
| AI context | `ai_service`, `retriever` | history, downloads, notes, private exclusion | privacy, provider calls |
| Backup/restore | `backup_service`, `storage_catalog` | every owned store | data loss, secret leakage |
| Session restore | `window` + `prefs.session_state_*` | tabs, workspaces, privacy flags | startup crashes, private leakage |

## Cross-cutting rules

1. Every feature that persists something **must** define its behaviour for an OTR profile.
2. Every feature that logs activity goes through `history_service` with a typed `kind`.
3. Every feature that reads a user-editable file validates shape and bounds.
4. Every feature that talks to the network either uses Chromium (page traffic) or
   `safe_http` (app traffic). There is no third transport.
5. Every new persisted shape is additive or versioned; backups must still restore.
