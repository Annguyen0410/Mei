# Capabilities & the reserved API

This file is the **ledger** for one rule: public API in `litebrowser/` either has a
caller somewhere in the repo, or it is listed here as *reserved* and covered by
`tests/test_reserved_api.py` — otherwise it gets deleted.

Two gates enforce it:

| Gate | Test | What it fails on |
|---|---|---|
| No dead public API | `tests/test_capability_ledger.py` | a public `def`/`class` in `litebrowser/` with no reference anywhere in the package or the tests |
| Reserved API stays honest | `tests/test_reserved_api.py` | a promoted/renamed/removed reserved function, or a behaviour regression in one |

The point of the pairing is that "we kept it for later" is a decision with a test
attached, not a comment nobody re-reads. Adding an entry below is the *only*
accepted alternative to deleting the code.

---

## 1. Live wiring (has a desktop caller)

| Capability | Single source of truth |
|---|---|
| Product identity, version, update channel, asset name | `core/product.py` (re-exported by `core/app_version.py`) |
| Update check / download / verify / install | `services/update_service.py` → `ui/app_shell.py` |
| Slash commands (completion, hints, help dialog) | `core/commands.py` → `app_shell.py`, `ui/dialogs/navigation.py`, `ui/dialogs/shell_palette.py` |
| Bridge action advertising | `services/android_bridge_service.py` (`API_VERSION`) |
| Workspace/chain apps (7 apps: LinkLumina, Management Hub, MAS, World Leaderboard, PersonalFrequency, Fortune & Reflection, Hub) | `litebrowser/data/chain.json` → `core/app_paths.py` |
| Search engines | `core/prefs.py` → `SEARCH_ENGINES` |
| Themes / accents | `core/theme_data.py` / `ui/theme.py` → 47 `PALETTES` across `Café & weather`, `Wada colour studies` (12 Sanzo Wada-inspired café papers) and `Art editions`, 15 `ACCENTS`; painted previews, combination strips, shelf filters and the Settings studio live in `ui/theme_art.py` / `ui/shell/settings_page.py`; the *resolved* (auto day/night) mode comes from `core/prefs.py` (`resolved_auto_theme`, `theme_data.is_night_theme`) |
| Web pages following the shell's light/dark mode | `core/prefs.py` (`effective_force_dark_web`) → `browser/browser_page.py` (`ensure_forced_dark_script`), re-applied on a theme flip by `ui/main_window/window_topbar.py` (`refresh_chrome_theme`) |
| Morning-brief greetings | `core/greetings.py` (shared by `browser/new_tab_page.py` and `services/brief_service.py`) |
| Versioned profile stores | `core/store.py` + `core/migrations.py` → `personal_plan` (v2), `tab_sets`, `entity_links` |
| Sync entities | `services/sync_service.py` → `SYNC_ENTITIES` (incl. planner, flashcards, entity links) |
| Study data on every surface | planner + flashcards flow through backup (`history_service`), sync, the AI index (`ai_service.collect_docs`), library search (`life_service.search_everything`) and the Morning Brief (`brief_service`) |
| Course lifecycle + block editing | `personal_plan.create_course` / `update_course` / `delete_course` / `update_time_block` → Weekly Plan UI (`ui/personal_window.py`) |
| Study sessions | `services/study_session.py` → PersonalWindow “▶ Study”; minutes are credited to the item once |
| Entity links (two-way) | `services/link_service.py` (`entity_links.json`) → note “🔗 Link…/Unlink” panel; backlinks are the same rows read in reverse |
| Unified Home agenda | `life_service.today_agenda` → Home “Today” card (planner deadlines + quick-task inbox) |
| The study loop (one next step) | `services/study_flow.py` → Home “▶ Continue”, `/flow`, the brief's `next_step` line and the planner study hint |
| Inbox → planner promotion | `study_flow.promote_task` → Home “→ Planner” (task and item stay linked) |
| Proactive study reminders | `study_flow.reminder` → `AppShell._check_study_reminder` (60 s tick) → `system_notify` toast; gap from `prefs.get_study_reminder_minutes`, Settings combo |
| Weekly reflection | `study_flow.weekly_review` / `review_line` → Home “This Week” card (spark, streak, skipped rows) and the AI index (`study_week` doc) |
| Term settings | `personal_plan.update_plan_settings` → Weekly Plan “⚙ Semester” dialog |
| Google sign-in | `google_auth.sign_in_via_loopback` (OAuth PKCE via system browser, `ensure_valid_token` refresh) with `sign_in_via_device_code` fallback + `prefs.get/set_google_token_cache` → Settings “Google account” card (background thread, `AppShell.run_in_background`) |
| Passcode re-lock | `security.lock` → Settings “Lock now” |
| Watched pages management | `page_monitor.remove_monitor` → Settings “Watched pages” card |
| Tab-set rename | `tab_sets.rename_tab_set` → Tab Sets dialog “⋯ More → Rename…” |
| Workspace rename | `workspace_manager.rename_workspace` → Manage Workspaces dialog “⋯ More → Rename the selected workspace…” (double-click also renames) |
| One action per dialog | `ui/dialogs/common.py::dialog_footer` + the Primary/Ghost/Quiet/Danger roles → every dialog footer, `theme.py` §6.7 |
| Background work relay | `AppShell.run_in_background` → `background_done` signal → page callbacks on the GUI thread |
| Loop memoization | `study_flow._memoized` (1 s TTL + store signature) → `reset_flow_cache` for callers that must see a write immediately |
| Brief markdown export | `brief_service.brief_markdown` → Home “📝 Save as note” |
| Release integrity | `update_service.file_sha256` / `verify_package(expected_sha256)` → the manifest `tools/publish_release.py` (and `tools/write_local_update.py`) writes, verified after every download; stable publication requires pinned-key Ed25519 verification; Authenticode is optional with SmartScreen disclosure (ADR-0007); exactly one `web_support` ZIP is re-checked and reconciled |
| Bundled sites updates | `update_service.download_and_stage_update` → `install_web_support_package`: the optional manifest `web_support` bundle is streamed down, SHA-256 verified before any swap, extracted with bounded-import defences (traversal/absolute refused, per-file and total budgets) and swapped in atomically with a `.bak` rollback that a failed exe swap restores. Public sites are embedded in `Mei.exe` and mirrored once by `app_paths.ensure_frozen_web_support_mirrored` into `%LOCALAPPDATA%\Mei\runtime_data\web_support` (version-marked), so no sidecar folder is needed beside the exe |
| Packaged startup check | `litebrowser/main.py` (`--smoke-test`) → the release workflow, using a throwaway `LITEBROWSER_DATA_DIR` and requiring the `MEI_SMOKE_MARKER` written after both shells are shown |
| Anki deck files | `services/anki_service.py` (`import_package`, `export_package`) → Review page **⋯** menu (Import an .apkg / Export as an Anki deck); reads `collection.anki2` and the zstd `collection.anki21`/`anki21b` through whichever decoder exists (`zstandard`/`pyzstd`/`zstd`), writes a legacy package Anki imports, with interval and ease carried both ways |
| Credentials at rest | `core/secret_store.py` (`adopt`, `get_secret`, `set_secret`, `status`) → `core/prefs.py` for the AI provider key, Google cache, sync token, mobile bridge token and proxy password; DPAPI on Windows, owner-only file elsewhere; `secrets.dat` is excluded from backup, sync and diagnostics |
| Save-on-login capture | `services/credential_bridge.py` (protocol) + `browser/credential_capture.py` (script) → save dialog in Profiles → Passwords; the form data never touches page storage, `sessionStorage` or the DOM — a per-document 256-bit nonce credential object lives only in an isolated world (ApplicationWorld) and the native side pulls it with `runJavaScript` after a nonce-matched ready ping; HTTPS-only (HTTP on loopback only), POST forms only, top frame only, replay-protected, and the login always completes even when capture refuses (ADR-0008, F-24/F-34 fixed) |
| Paired-device identity | `services/device_registry.py` → Settings → Mobile Bridge → “Manage paired devices…”; each paired device gets its own token (stored SHA-256-hashed, plaintext shown once), with listing, per-device revocation and rotation; replay headers are mandatory for clients advertising ≥2.0 and optional for 1.x compatibility until that floor ships (ADR-0009, F-35 fixed) |
| Log credential redaction | `core/log.py` (`redact`, the file-handler filter) → every logger under `litebrowser`; masks known secret values and bearer/API-key/password shapes before the bytes reach `mei.log` |
| Diagnostics bundle | `services/diagnostics.py` (`build_bundle`, `versions_payload`, `profile_inventory`) → Settings “Diagnostics” card (Export zip / Open log folder); carries the redacted log tail, component versions and store shapes, never note text, passwords, `secrets.dat` or history |
| Which engine is running | `services/diagnostics.py` (`engine_notice`) → the same Settings card, painted by `_refresh_engine_notice()`; names Chromium + Qt + binding and cautions on the old branch (Qt 5.15 = Chromium 87). The same facts are printed by `tools/engine_report.py` on every CI run, and the versions are pinned in `pyproject.toml` (`qt6 = PyQt6==6.12.2`, `PyQt6-WebEngine==6.140.1`) |
| Release channel | `product.DEFAULT_UPDATE_CHANNEL_URL` (`releases/latest/download/update.json`) → `update_service.check_for_updates` → Settings “Updates” card; `product.RELEASES_PAGE_URL` → “Open release page” |
| The desk (Home's four blocks) | `services/desk_service.py` (`build_desk`, `block_by_key`) → `ui/shell/pages.py` (`HomeDashboardPage._desk_section` / `_refresh_desk`), the desktop caller for every block |
| Search that reaches your content | `ui/dialogs/shell_palette.py` (`search_entries`, `content_entries`, `CONTENT_*`) over `life_service.search_everything` + `personal_service.list_notes` → `AppShell._show_feature_popup` (rows) and `_execute_shell_palette` (routing through `open_library_item`) |
| Global command palette (`Ctrl+Shift+P`) | `ui/dialogs/command_palette.py` (`CommandPaletteDialog`) + `shell_palette.quick_action_entries` → `AppShell.open_command_palette` / `_run_palette_action`; rows filtered by `search_entries`, keyboard driven, fades via `motion.fade_window` |
| Focus mode (`F10`, Esc) | `AppShell.toggle_focus_mode` hides top bar/rail/companion rail/status strip + `SearchWindow.set_zen_mode`; exit pill `btn_focus_exit`; exact visibility restore stored in `_focus_restore` |
| Mei Hub (all tools + help) | `ui/dialogs/help_hub.py` `HUB_SECTIONS` / `HubAction` / `show_browser_control_center` (window “Mei Hub”) → `F1`, browser topbar `btn_hub` chip, shell `btn_hub` (`AppShell.open_mei_hub`), Control menu, Home launcher and palette quick action `help`; six numbered sections of direct actions (resolved by `_resolve_hub_action` to real `SearchWindow`/`AppShell`/`TabManager` methods or `ui.dialogs` functions, or to a Settings category via `SettingsPage.select_section`) plus a searchable curated/shortcut/command reference |
| Motion system | `ui/motion.py` (`duration`, `flight`, `fade_window`, `rise`, `pop`, `pulse_property`, `scroll_to`, `fade_in_widget`, `reveal_step`) + `core/prefs.py` motion tokens (`micro`/`fast`/`standard`/`dialog`/`workspace`/`slow`) |
| Study-session ritual | `services/study_ritual.py` (`POURS`, `start_ritual`, `last_pour`, `ritual_line`) → Home ☕ *Study session* (`ui/dialogs/study_ritual.py`); onboarding step 1 saves the usual cup |
| Weather / time-of-day themes | `core/theme_data.py` (`rain-day`, `rain-night`, `sunrise-day`, `autumn-day`) + the auto pairs in `core/prefs.py` (`resolved_auto_theme`) → the Settings theme picker, `/theme`, onboarding |
| Wada colour studies | `core/theme_data.py` adds 12 café papers (`wada-nadeshiko`, `wada-asagi`, `wada-kuchiba`, `wada-shu`, `wada-fuji`, `wada-hinoki`, `wada-uguisu`, `wada-sumi`, `wada-kon`, `wada-murasaki`, `wada-touhi`, `wada-rikyu`) inspired by Sanzo Wada's *A Dictionary of Color Combinations*, grouped under the `wada` shelf with day/night siblings; `ui/theme_art.py` paints combination strips and the redesigned Theme & atmosphere preview |
| Folder sync (two-way, no cloud) | `services/sync_folder.py` (`compute`, `sync`, `status`, `summary_line`, `set_folder` / `get_folder`, `device_id`) → Settings **Folder sync** card (choose folder / Preview / Apply); three-way merge against `sync_folder_state.json`, backup on every write, and writes only the stores that actually differ; optional background auto-sync interval (1–240 min, `prefs.get/set_folder_sync_auto_minutes`, `AppShell._configure_folder_auto_sync` / `_auto_folder_sync`) serializes runs through `_SYNC_LOCK` — periodic folder sync, not realtime cloud sync |
| Declarative plugins | `services/plugins.py` (`load_plugins`, `run_plugin`, `report_line`, `Plugin`) + the shipped manifests in `litebrowser/data/plugins/*.json` → Settings **Plugins** card (list, run the selected one, open the folder); a manifest declares fields and a target store, it never runs code |
| Phone → desktop ingest (bridge v1.5) | `services/android_bridge_service.py` (`SUPPORTED_ACTIONS`, `dispatch_ingest`) → `POST /api/mobile/ingest`; `save_selection` (note/card/saved page/highlight), `save_reading_list`, `save_highlight`, `create_bookmark`, `study_session_start`/`study_session_stop` |
| Phone ↔ desktop sync + study read | `android_bridge_service.sync_apply` / `GET,POST /api/mobile/sync` over `sync_service._bundle` / `_apply_bundle_result` (incl. `highlights`); `GET /api/mobile/study` over `study_session.active_session`; documented in `docs/BRIDGE_PROTOCOL.md` |
| Userscript manager + isolated world | `core/userscript_header.py` + `services/userscript_service.py` → Extensions dialog (install text/file/URL, toggle, remove, parse errors); `window_nav_mixins._inject_user_script` defaults to `UserWorld` with explicit main-world opt-in (ADR-0015) |
| Chrome/Edge import | `services/browser_import.py` (bookmarks, copied History SQLite → `history_service.import_visits`, password CSV → encrypted vault) → Data menu / Settings **Import from Chrome / Edge…** dialog (ADR-0016) |
| DRM/EME failure handoff | `browser/browser_page.py::build_drm_watch_js` → `mei-capture://drm` → `window_webtools_mixins._offer_drm_handoff` → `open_url_in_external_browser` (once per URL; also detects codec/media errors and states the reason; no Widevine spoofing, ADR-0018) |
| Optional LAN bridge TLS + SPKI pin | `services/bridge_tls.py` (`ensure_certificate`, `build_server_ssl_context`, `spki_pin_for_certificate`) + `android_bridge_service.py` TLS wrapping / `MEI2\|host\|port\|token\|pin` pairing codes → Settings → Mobile Bridge `chk_mobile_tls`; self-signed P-256 cert in `<profile>/bridge_tls/`, TLS 1.2+; extension companion v1.7 parses/stores pin and switches to HTTPS (browser fetch cannot custom-pin; OS cert trust required for MEI2 from extension; Android must pin) |
| Adblock grammar (bounded) | `browser/adblock.py` `_compile_safe_regex`, `$removeparam`, `$badfilter`, `$redirect` absence; existing `TrackingBlocker` request interceptor; bounded safe regex (200 chars/6 quantifiers), unsupported options still reported/skipped (ADR-0019, ADR-0021, ADR-0022) |
| Translation / media / evidence tools | `tools/site_matrix.py` (real-site offscreen matrix JSON/Markdown), `tools/soak_probe.py` (process-tree RSS/CPU slope), `tools/memory_compare.py` (Mei vs installed Chrome/Edge isolated-profile RSS), `tools/auth_diagnostics.py` (OAuth/WebAuthn probe, `--live` sign-in classifier, explicit manual checks); results in `docs/reports/`, method/limits in `docs/COMPATIBILITY_TESTING.md` |
| Desktop → phone read | `android_bridge_service.desk_for_phone` (`GET /api/mobile/today`, `?day=`) over `desk_service.build_desk` → MeiRemote; read-only, advertised in `/api/mobile/capabilities` under `read` |
| Browser-extension door (v1.5/v1.6) | `android_bridge_service._extension_origin` + CORS headers in `end_headers` / `do_OPTIONS` (incl. replay headers) → `Extensions/tab-window-bridge` v1.6: quick-send page/reading list/bookmark/task/selection-highlight, MV3 `background.js` context menus + Alt+Shift shortcuts, ✓/! badge, bounded offline queue (50 items, at-least-once retry); a web page gets no readable answer even with the token |
| Bounded MV3 extension runtime v1.8 | `services/extension_runtime.py` (`install_extension`, `install_extension_from_crx`, `parse_manifest`, `build_extension_content_js`, `build_extension_page_document`, `enabled_dnr_rules`, `handle_storage_message`) → simplified Extensions manager opened by topbar custom puzzle icon, Mei Hub → Extensions & userscripts, or Control → Data, sync & extensions → Extensions: one **Install extension…** menu (Load unpacked folder / Install .crx), immediate on/off toggles, visible Open popup / Options / Remove buttons, separate Userscripts section; content scripts injected in isolated `UserWorld` by `window_nav_mixins._inject_mv3_extensions`; `chrome.storage.local` (and local-only `storage.sync` alias) writes gated through `mei-capture://ext-storage` token, refused in private tabs; read-only current-tab `chrome.tabs.query`/`getCurrent`, `chrome.runtime.getPlatformInfo`, `chrome.i18n.getMessage`; `declarativeNetRequest` static rulesets, runtime `updateEnabledRulesets`, and `getDynamicRules`/`updateDynamicRules` (positive integer ids, 1000 rules/extension, 5000 total, 2 MB file) compiled into `TrackingBlocker.install_dnr_rules` via `window_nav_mixins._sync_extension_dnr_rules`; dynamic state persists in `dynamic_rules.json` and ruleset overrides in `rulesets.json`, both token-gated and permission-gated, refreshed immediately after a successful bridge update. CRX signature is **not** verified; no Chrome Web Store, `chrome-extension://`, service worker, full `tabs`/`webRequest` or `host_permissions` execution (ADR-0020, ADR-0022, ADR-0024) |
| Inline translation | `services/translation_service.py` (`translate_batch`, `translate_text`, default target `en`) → `window_webtools_mixins.toggle_inline_translate` / `translate_selection_inline` / `_apply_inline_translation` (Page → Translate, selection bubble); bounded batches to Google's public translate endpoint after once-per-profile consent; private tabs never persist consent; restore original text; offline/local translation not claimed (ADR-0022, ADR-0025) |
| Media mini-player & display controls | `window_tools.py` (`MediaMiniPlayer`, `open_media_mini_player`) → Play/Page menu and audible-tab indicator; always-on-top fallback controls audible tab play/pause/seek/±10 s/mute because native HTML5 PiP is unavailable; `window_webtools_mixins.set_html_fullscreen` restores prior window state; `open_current_pdf_external` opens a PDF URL/local file in the system viewer (no bundled QtPdf) |
| Cosmetic adblock subset | `browser/adblock.py` (`_parse_cosmetic_rule`, `cosmetic_css_for_url`, `build_cosmetic_css_js`) → `TrackingBlocker.cosmetic_css_for_url` → `window_nav_mixins.on_load_finished`; bounded `##selector` / `domain##selector` / `#@#` hides only, regex/scriptlets skipped (ADR-0021) |
| Reader mode toggle | `browser/browser_page.py::build_reader_mode_js` → `window_webtools_mixins.toggle_reader_mode`; hides chrome and constrains width/colors, does not extract or fetch content |
| Single-file MHTML save | `window_webtools_mixins.save_page_mhtml` → Capture menu + Ctrl+Alt+S shortcut, `QWebEnginePage.save(..., MimeHtmlSaveFormat)` |
| WebRTC / spellcheck controls | `core/prefs.py` (`webrtc_public_only` default on, `web_spellcheck_enabled` default on) → `window_profile_mixins._configure_web_profile` (`WebRTCPublicInterfacesOnly`, `setSpellCheckEnabled/Languages` with `en-US`) + Privacy dialog checkboxes |
| Adaptive hibernation + crash budget | `browser/hibernation_policy.py` (`adaptive_live_tab_limit`, `crash_reload_allowed`, `current_process_rss_mb`) → `browser/tab_manager.py` (RSS-scaled live-tab limit when `adaptive_hibernation` enabled; 60 s crash window stops reload loops) + Performance dashboard toggle |
| Compatibility & benchmark tools | `tools/compat_suite.py` (offline loopback engine probe, JSON), `tools/benchmark_suite.py` (pure-Python hot-path baseline, JSON), `tools/site_matrix.py`, `tools/soak_probe.py`, `tools/memory_compare.py`, `tools/auth_diagnostics.py`; method and unverified areas in `docs/COMPATIBILITY_TESTING.md` |
| One pairing code, two parsers | `android_bridge_service.pairing_code` / `parse_pairing_code` → Settings **Quick pairing** (MeiRemote and the extension); `pairing_code_for_device` issues a separate revocable extension device token via Settings **New extension pairing code**; `Extensions/tab-window-bridge/bridge.js` mirrors the same rules and `tests/test_extension_bridge_js.py` compares the two parsers on the same strings |
| Persistent highlights and selection bubble | `services/highlight_service.py` (`highlights.json`, canonical URLs, `desk_id`) + `browser/browser_page.py` selection script (`mei-capture://` intercepted into `captureActionRequested`) → `ui/main_window/window_webtools_mixins.py` (`_on_page_capture_action`, `_apply_page_highlights`); highlight→note/card conversions create `entity_links.json` edges and removal deletes them; private tabs excluded; reviewed in `ui/dialogs/highlights_dialog.py` via Library; included in backup/restore/integrity, palette/AI index, folder sync and Study Packs |
| Agentic browser control | `services/browser_agent_service.py` (`agent_policy.json`, `agent_log.json`, `plan_browser_goal`, `validate_agent_plan`) → `ui/browser_agent_controller.py` → `ui/dialogs/browser_agent_dialog.py` from AI workspace (opt-in, domain policy, explicit approval, Stop/Undo, redacted fill log, private tabs refused) |
| AI Study Builder | `services/study_builder.py` (`generate_study_material`, `apply_selected_study_items`) → `ui/dialogs/study_builder_dialog.py` from AI workspace; ticked preview items only, source URL/title recorded, deterministic fallback with AI off |
| Study Pack export/import | `services/study_pack_service.py` (`.meipack`, versioned/hashed, optional AES-256-GCM, merge skip/rename/overwrite) → `ui/dialogs/study_pack_dialog.py` via Library |
| Review insights and optional FSRS | `services/review_advanced.py` (`review_history.json`, forecast/heatmap/memory rate/leeches) → `ui/dialogs/review_insights_dialog.py` from Review page **Insights**; SM-2 default, additive FSRS fields |
| Offline snapshots and reading progress | `services/offline_snapshot_service.py` (`snapshots/`, `snapshots.json`) + `life_service.set_reading_progress` → Library **Save page offline**, `window_webtools_mixins.open_offline_snapshot`, 4 s reading timer, snapshot search; private tabs excluded |
| Starter Packs | `services/starter_packs.py` (`prefs` `starter_packs_applied`) → onboarding step 2; additive, idempotent sample desk/notes/cards/tasks |
| Local screen OCR for Quick Capture | `services/ocr_service.py` (Windows PowerShell + `Windows.Media.Ocr`, no network) → `ui/screen_ocr.py` → Quick Capture **Grab screen text (OCR)**; temp screenshot deleted |
| Local Reading Memory | `services/reading_memory_service.py` (`reading_memory.json` v1 + `reading_memory/<id>.txt`, bounded 500 pages × 60k chars) → `window_ai_context` 2.2 s post-load capture timer, `ui/dialogs/memory_dialog.py` via Library **Memory** / Copilot **Memory**, Library/palette/AI-index full-text search + `open_library_item` routing; private tabs never write, password pages/sensitive URLs skipped, canonical URLs drop fragments/tracking params; forget page/site/clear controls; catalogued for backup/restore/integrity including sidecar text files |
| Integration hardening (ADR-0026) | `core/page_url.py` canonical URL keys; `highlight_service`/`offline_snapshot_service`/`study_builder`/`tab_digest_dialog`/`quick_capture` provenance + `entity_links.json` edges; `core/storage_catalog.py` sidecars; `services/bridge_events.py` bridge→UI refresh queue; translation bubble/page and media mini-player save linked notes; palette/AI index cover highlights/memory/snapshots/workspaces/links; Study Packs include `entity_links`; folder sync includes highlights + workspaces; self-hosted sync includes `tab_sets` |
| Mei Copilot sidebar and multi-tab digest | `services/browser_digest_service.py` (deterministic offline key points + Markdown digests, no AI/network) → `ui/main_window/window_ai_context.py` (`_copilot_key_points`, `_copilot_study`, `_copilot_agent`, `_copilot_digest_tabs`, `_copilot_save_offline`, `_copilot_open_memory`) wired to `window.py` Copilot action grid + live memory status; `ui/dialogs/tab_digest_dialog.py` (12-tab cap, 4.5 s per-tab timeout, save to Research notes / Study Builder); private tabs preview only or excluded |
| Qt binding selection | `litebrowser/qt.py` over `qt_compat.py` |
| App icon and taskbar identity | `make_icon.py` wraps the transparent quiet-table cup marks (`ui/assets/brand_light.png`, `brand_dark.png`) on cream and espresso tiles to render `icon.png`/`icon.ico` (light) and `icon-dark.png`/`icon-dark.ico` (dark, 640 px RGBA + nine sizes 16–256); `ui/icons.py` (`app_icon_path`, `app_ico_path`, `app_icon`, `themed_app_icon`, `brand_logo_path`, `brand_pixmap`, `refresh_taskbar_icon`) loads pre-scaled 16–256 pixmaps, swaps the top-bar mark/window/tray/taskbar icon for the resolved theme, and re-publishes fresh `HICON`s via `WM_SETICON` after the initial shell refresh so Explorer replaces a generic cached taskbar icon; the new-tab awning embeds the matching light/dark cup mark from `browser/new_tab_page.py`; `litebrowser/main.py` registers the `Mei.Desktop` AppUserModelID before `QApplication`; `Mei.spec` and `build_exe.bat` bundle all four icon files and the UI assets, `Mei.spec` embeds `icon.ico`, and the installer/shortcut scripts use the same icon |

## 2. Reserved API (reachable, no desktop caller yet)

These exist in the data/service layer, are reachable from the phone bridge, the sync
bundle, or a future UI, and are intentionally *not* dead:

| Capability | API | Reachable from | Why kept |
|---|---|---|---|
| Management Hub support URL | `app_paths.cuc_quan_ly_support_url` | — | Resolves the bundled copy's `index.html`; wired when the packaged copy is missing |

The Google, planner-settings, rename, monitor-removal and passcode rows that used to
live here were promoted into §1 (Settings, the Weekly Plan header, the Tab Sets dialog
and the Manage Workspaces dialog) — the ledger only shrinks.

## 3. Promoting or dropping an entry

**Promote** (wire it into a dialog): keep the implementation, add the caller, then
remove the row from §2. `tests/test_reserved_api.py` still covers it, so both gates
keep passing — the ledger only shrinks.

**Drop** (no longer wanted): delete the function *and* its `test_reserved_api.py`
coverage in the same change. `tests/test_capability_ledger.py` fails the moment an
unreferenced public `def` survives without a ledger entry, so a half-finished
removal cannot land.

> Deleting `tests/test_reserved_api.py` coverage without deleting the code is the one
> mistake this file exists to prevent: the ledger test would then report the function
> as dead API.
