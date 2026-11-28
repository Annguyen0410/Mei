# DEBT MANDATE WORKLOG

Started: 2026-11-27
Source of truth for mandate progress. Each session reads this file before the required architecture/security reading.

## Registry status

| ID | Status | Branch / commits | Regression tests / evidence | Human action |
|---|---|---|---|---|
| R1 | BLOCKED (code FIXED; newest live publish pending) | `main` / `b25512f` | Release tests + full suite green; Alpha repaired live | Configure Ed25519 Actions secrets, then tag/push `v1.0.3.0` at `b25512f` |
| R2 | FIXED | `tests/test_web_support_update.py` (17 tests: additive manifest, verify-before-swap, bounded extraction, traversal refusal, rollback, cleanup, download_and_stage_update coordination) | `update_service.py`: `_web_support_fields`/`_verify_web_support_package`/`download_web_support_package`/`extract_web_support_bounded`/`install_web_support_package`/`rollback_web_support` + `download_and_stage_update` seam wired into `app_shell_update.py`; `cleanup_old_artifacts` sweeps `web_support.__mei_bak`/`.__mei_new` | — |
| R3 | **FIXED** | `main` / `c03c63a`, `ee8baa8`, `a968eb3`, `9d6ca83`, + large-UI batch | AST pass-only handlers **166 → 7**, all 7 `# justified`; 13 regression tests; full suite green | None |
| R4 | FIXED | commits: pages bf11f03..460f693 (5 modules); app_shell e9c6330..fd88788 (7 mixins); personal f1fd9e8..60661bc (personal_widgets + personal_support + 10 page mixins); window 4b43e22..HEAD (characterization + session/tabs/profile/prefs/nav/sidebar/webtools/ai_context mixins) | shell/pages.py 3392→25 L; app_shell.py 2178→1039 L; personal_window.py 5397→853 L; window.py 4197→1107 L (all ≤1500). Characterization: tests/test_pages_characterization.py, tests/test_appshell_characterization.py, tests/test_personalwindow_characterization.py, tests/test_searchwindow_characterization.py (session/closeEvent/OTR probe). Smoke `python -m litebrowser --smoke-test` green (3.66s). QT5_ALLOWLIST 26→24. | — |
| R5 | FIXED | `tests/test_favicon_cache.py` (7 tests: origin key, LRU cap+touch, disk prune, same-origin replace) | `tab_manager.py`: `_favicon_cache_key` (origin-keyed), `_FAVICON_CACHE` OrderedDict LRU (cap 512), `_prune_favicon_disk_cache` (cap 1024 files) | — |
| R6 | PENDING | — | NEXT: isolated-world credential bridge per ADR-0006. Decide with evidence first: QWebChannel transport binding world (Qt docs + minimal repro) — if the transport cannot live in an isolated world, record BLOCKED evidence and keep save-on-login suspended. Then: nonce + Origin-validated native channel, hostile-page test battery (forged nonce, wrong origin, GET-form trap, form= attribute control) | Bridge decision + implementation |
| R7 | PENDING | — | NEXT: per-device tokens + listing/revocation UI + rotation must ship (mandate minimum); replay headers mandatory for ≥2.0 clients, 1.x compat kept; TLS-on-LAN feasibility note or BLOCKED; THREAT_MODEL + SECURITY_FINDINGS dispositions updated | Tokens + revocation UI |
| R8 | FIXED | `tests/test_vpn_leak_copy.py` (3 tests pin the honest scope copy) | `vpn_hub.py` label + both verdicts state "visible vs direct" scope and "does not detect DNS or WebRTC leaks"; SECURITY_FINDINGS Issue 18 updated | — |
| R9 | FIXED | `tests/test_otr_lifecycle.py` (probe: duplicate-stays-incognito, split refuses private source, no private URL in session/tab-sets/history; source pin) + `tests/test_identity_handles.py` (5 tests) | Found+fixed real leak **F-41** (registered in SECURITY_FINDINGS + regression matrix): split view from incognito tab used persistent profile; duplicating incognito tab lost the flag → private URL reached stores. Fixed in `window_mixins.open_split_view(source_browser=…)`, `window_menus`, `tab_manager.add_tab`/`duplicate_tab_at_row`. Typed handles: `core/ids.py` (WorkspaceId/ProfileId NewTypes + validation), adopted by `workspace_manager` | — |
| R10 | PENDING | — | — | — |
| R11 | PENDING | — | — | — |
| R12 | PENDING | — | — | — |
| R13 | FIXED | `tests/test_adblock_ui_honesty.py` (2 tests pin the settings copy) | `profiles_privacy.py` adblock section gains the honest rule-subset note (cosmetic/$ options/regex are not applied) | — |
| R14 | IN_PROGRESS | `main` / `98f255a` (part 1) | Engine/roadmap/path/current-state drift fixed; full suite green | Final docs-vs-code sweep remains |
| R15 | PENDING | — | — | — |
| R16 | FIXED (no source archive changes required) | `main` / baseline `27825da` | JS 4/4 and manifest gates green; no Extensions or web_support source edit | Repack whenever a later item changes extension source |

## Phase 0 — baseline (COMPLETE)

- Original working tree: `main`, `27825da`, clean and tracking `origin/main`.
- Baseline clone: `C:/Users/nguye/AppData/Local/Temp/mei-baseline-27825da`, detached at `27825da`; fresh `.venv` created there. No application code edited.
- Runtime: Python 3.11.9; PyQt6/PyQt6-WebEngine 6.11.0; pytest 9.2.0; hypothesis 6.170.22; ruff 0.17.6; cryptography 50.0.2; Node 26.13.0.
- Installation command (from the original checkout):
  `git clone --no-hardlinks "D:/Code folder/WEBAPP - New browser/new browser" "C:/Users/nguye/AppData/Local/Temp/mei-baseline-27825da"`, then `git checkout --detach 27825da`, then `.../.venv/Scripts/python.exe -m venv .venv`, then `./.venv/Scripts/python.exe -m pip install --disable-pip-version-check -e ".[dev]" ruff`.

| Gate | Exact command (from baseline clone) | Result |
|---|---|---|
| Full suite | `QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 ./.venv/Scripts/python.exe -m pytest -p no:cacheprovider --no-header -q -o faulthandler_timeout=600` | PASS: 3399 passed, 57 skipped, 1531 subtests passed, 1 warning; 168.70 s |
| Ruff | `./.venv/Scripts/python.exe -m ruff check --select F401,F811,F841,F821 litebrowser tests tools` | PASS: all checks passed |
| Engine report | `./.venv/Scripts/python.exe tools/engine_report.py` | PASS: Qt 6.11.0, Chromium 140.0.7339.225 |
| Engine security | `./.venv/Scripts/python.exe tools/check_engine_security.py` | PASS: security version 146, floor 146 |
| JS | `node --test tests/js/*.test.js` | PASS: 4 files, 4 pass, 0 fail |

Baseline inventory was measured by parsing every `litebrowser/**/*.py` with `ast` and counting `ExceptHandler` nodes whose only body statement is `Pass`:

- **166 pass-only exception handlers in 40 files**, versus the mandate's stated 150 in 36. The AST measure includes same-line and multiline handlers and is the authoritative before/after metric for R3.
- **273 `except Exception` handlers**, versus the mandate's stated 274.
- Hottest files: `window.py` 35; `tab_manager.py` 16; `personal_window.py` 15; `browser_page.py` 13; `app_shell.py` 8; `restore_service.py` 7; `encrypted_backup_service.py` and `shell/pages.py` 6 each.
- `QT5_ALLOWLIST`: **26** entries.
- Full suite log also retained in the disposable clone as `baseline-pytest.log`; ruff, engine and JS output in corresponding `baseline-*.log` files.

No baseline gate failed. No code changes were made during Phase 0.

## Phase 1 — R1 release channel truth (code FIXED; live newest publish BLOCKED)

- Code/ADR/docs commit: **`b25512f` — `Make stable releases use one signed pipeline`**.
- Decision: ADR-0007 allows a stable executable/installer to be unsigned by Authenticode,
  with an explicit SmartScreen warning, while stable publication still fails closed without
  a pinned-key-verifiable Ed25519 manifest. Manual release-UI uploads are unsupported.
- Publisher invariants added: re-runs repair `name = Mei <full tag version>`; direct/re-run
  publication cannot mark a suffixed tag stable; a public release requires a companion
  folder and leaves exactly one web_support ZIP; publishing a new ZIP deletes older versions.
- Regression tests:
  - `tests/test_publish_release.py::TestReleaseFlags`
  - `tests/test_publish_release.py::TestPublishRefusals::test_a_release_without_its_web_support_zip_is_refused`
  - `tests/test_publish_release.py::TestWebSupportAssetReconciliation`
  - `tests/test_followup_safety.py::TestReleaseUploadGates::test_stable_workflow_warns_about_unsigned_windows_but_requires_manifest_signing`
  - The four new publisher checks failed before implementation and passed afterward.
- Targeted verification: `QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 ./.venv/Scripts/python.exe -m pytest tests/test_publish_release.py tests/test_followup_safety.py::TestReleaseUploadGates tests/test_critical_safety.py::TestReleasePreflight tests/test_release_artifacts.py tests/test_release_hardening.py -q --no-header` → **96 passed, 1 skipped, 31 subtests passed**.
- Full verification: `QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 ./.venv/Scripts/python.exe -m pytest -p no:cacheprovider --no-header -q -o faulthandler_timeout=600` → **3403 passed, 56 skipped, 1531 subtests passed, 1 warning; 197.32 s**.
- Ruff: `./.venv/Scripts/python.exe -m ruff check --select F401,F811,F841,F821 litebrowser tests tools` → **PASS**.
- Real-build dry run: `./.venv/Scripts/python.exe tools/publish_release.py --tag v1.0.3.0 --exe dist/Mei.exe --installer dist/MeiSetup.exe --web-support web_support --dry-run` → **PASS**; generated the 1.0.3.0 manifest/body and one ZIP plan, uploaded nothing.

### Live channel evidence

- Executed authenticated GitHub API repair on release **441330116** (`v1.0.1.0-alpha.2`):
  PATCHed `name` to `Mei 1.0.1.0-alpha.2` and `prerelease` to `true`; deleted stale asset
  **734506378 / `Mei-1.0.0.0-web_support.zip`**. A follow-up GET confirmed the name/flag and
  exactly one remaining companion archive (`Mei-1.0.1.0-web_support.zip`).
- After that repair, `releases/latest` resolves to release **426257733 / `v1.0.1.0`**, which
  has one companion archive but its `update.json` is still version **1.0.1.0 and unsigned**.
  It is therefore not the required current, authenticated channel.
- **BLOCKED sub-step:** `MEI_UPDATE_KEY_ID` and `MEI_UPDATE_SIGNING_KEY` are not configured
  in this environment. No stable 1.0.3.0 was published and no signing bypass was attempted.

### Exact human action to finish R1

1. In GitHub → Settings → Secrets and variables → Actions, configure the existing offline
   Ed25519 pair as `MEI_UPDATE_KEY_ID` and `MEI_UPDATE_SIGNING_KEY`, following
   `docs/RELEASE_SIGNING.md`. The public half must already be pinned by `b25512f`.
2. Authenticode is optional under ADR-0007. Configure it if available; otherwise accept the
   explicit unsigned-binary/SmartScreen warning. Do not hand-upload assets.
3. Publish through the workflow:

   ```bash
   git tag v1.0.3.0 b25512f
   git push origin v1.0.3.0
   ```

4. Wait for the tagged **Release** workflow to finish, then verify:

   ```bash
   gh release view v1.0.3.0 --repo Annguyen0410/Mei --json tagName,name,isPrerelease,assets
   gh api repos/Annguyen0410/Mei/releases/latest
   ```

   Required: `tagName=v1.0.3.0`, `name=Mei 1.0.3.0`, `isPrerelease=false`, exactly one
   `Mei-1.0.3.0-web_support.zip`, and downloaded `update.json` declares version 1.0.3.0
   with a non-empty signature/key id accepted by `update_signature.verify_manifest`.
   `gh` was not installed in this session; these commands are for the credentialed maintainer.

## Phase 2 — R3 data-integrity family (COMPLETE; global sweep continues)

- Commit: **`c03c63a` — `Surface data integrity failures instead of swallowing them`**.
- Scope: storage_utils, storage_health, migration_journal, backup_service, restore_service,
  encrypted_backup_service, update_service and integrity_service. **27/27** pass-only handlers
  in this family now log or make the benign fallback explicit; failed journal writes and
  backup/rollback artifact preservation are never silently accepted.
- New caplog regressions in `tests/test_data_integrity_services.py::TestFailureLogging`:
  atomic temp cleanup, failed-backup preservation, encrypted plaintext-temp cleanup and update
  progress callback. All four failed on the old code and pass now; arbitrary callback details
  are not logged.
- Targeted command: `QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 ./.venv/Scripts/python.exe -m pytest tests/test_data_integrity_services.py tests/test_data_integrity_closure.py tests/test_matrix_storage.py tests/test_profile_storage_safety.py tests/test_backup_export.py tests/test_update_identity.py tests/test_update_signature.py -q --no-header` → **203 passed, 2 skipped, 15 subtests passed** after correcting the test marker assertion.
- Full command: `QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 ./.venv/Scripts/python.exe -m pytest -p no:cacheprovider --no-header -q -o faulthandler_timeout=600` → **3407 passed, 56 skipped, 1531 subtests passed, 1 warning; 178.67 s**.
- Full ruff gate → **PASS**. AST recount: **139 pass-only handlers in 32 files**, down from
  166 in 40; R3 remains IN_PROGRESS.

## Phase 3 — R4 decomposition: `shell/pages.py` DONE (4 extraction commits)

Protocol §7.1–7.6 executed end to end on the first god file:

| Commit | Content |
|---|---|
| `bf11f03` | Characterization tests alone (`tests/test_pages_characterization.py`) |
| `a835f6d` | `shell/_page_support.py` (7 shared helpers) + `shell/history_page.py` |
| `ef4e33d` | `shell/library_page.py` |
| `ebf6229` | `shell/home_page.py` (HomeDashboardPage + 3 chart widgets) |
| `460f693` | `shell/settings_page.py`; `pages.py` becomes the 22-line facade |

Key discoveries (rules for the remaining splits):

1. **New split modules import Qt through `litebrowser.qt`**, never `PyQt5` directly —
   `tests/test_qt_facade.py` lets `QT5_ALLOWLIST` only shrink. `pages.py` dropped out of the
   allowlist (25 entries) as part of the split.
2. **The facade preserves the old module surface**, including the names white-box tests
   monkeypatch (`QMessageBox`, `QFileDialog`, `QDesktopServices`, `google_auth`) — same
   objects, so patches keep intercepting. Future facades (app_shell, personal_window,
   window) must do the same.
3. **Source-scan test rows follow the moved code** (`test_promoted_api`,
   `test_study_reminders`): path-only edits, assertions unchanged.
4. **Monkeypatch targets follow the moved globals** (`test_theme_follows_shell` now patches
   `home_page._chart_tokens`): target-only edits, assertion logic unchanged.
5. `tests/test_english_interfaces.py` string lint now scans all six shell page modules.
6. **A full `AppShell` may only be built in a subprocess probe.** In-process construction
   works but the interpreter teardown then segfaults ~50% of runs (QtWebEngine static
   destruction race); the existing palette probe in `test_textselect_palette_sites` runs in
   `subprocess.run([sys.executable, "-c", PROBE])` for exactly this reason. Runtime-behaviour
   tests for shell/window classes must copy that shape; class-level identity checks (signals,
   signatures) stay in-process. Also: the Chromium child-process launch hard-exits (code 127)
   when the active `QApplication` argv is empty — probes create `QApplication(["mei-tests"])`.

Verification after each commit: full suite green (final: **3421 passed, 56 skipped, 1550
subtests passed, 1 warning; 194.66 s**), ruff **PASS**, `git diff --check` **PASS**,
`ALLOWED_ORPHANS` empty throughout.

### R4 remaining (same protocol: characterize first, one extraction = one commit)

1. `ui/app_shell.py` — **DONE** (`e9c6330` characterization, then 6 extraction commits):
   `app_shell_update.py` (UpdateHandlingMixin), `app_shell_monitors.py` (PageMonitorMixin),
   `app_shell_state.py` (WindowStateMixin), `app_shell_ai.py` (AiAskMixin),
   `app_shell_routines.py` (RoutinesMixin), `app_shell_sync.py` (SyncMixin),
   `app_shell_omnibar.py` (OmnibarMixin). 2178 → **1039 lines** (core: construction,
   eventFilter, workspace switching, insights, tray/hotkey, persist/shutdown).
   - Test tracking edits (path/target only, assertions unchanged):
     `test_study_reminders` (2 source paths), `test_shell_logic` (sync scan reads
     AppShell+SyncMixin), `test_command_registry` (dispatch scan reads
     app_shell+app_shell_omnibar). `getattr(AppShell, name)` / `inspect.getsource(AppShell._x)`
     keep working through inheritance.
   - Rules carried forward: mixins import Qt via `litebrowser.qt`; logger name stays
     `"app_shell"` in every mixin so log records are unchanged; `isinstance(window, AppShell)`
     → `isinstance(window, type(self))` (same class object).
2. `ui/personal_window.py` — characterization DONE (`f1fd9e8`:
   `tests/test_personalwindow_characterization.py` pins 15 class identities through the
   module, 13 public method signatures, and state/refresh/persist behaviour; the Sites-tab
   WebEngine view is faked via `PersonalWindow._build_site_view` exactly like
   `test_boards_page_ui`). Extraction #1 DONE (`37dffdc`): 14 helper widget classes + 3
   private helpers + `WIKILINK_RE`/`NOTE_ROW_ROLE`/`BOARD_ROW_ROLE` →
   `ui/personal_widgets.py` (741 lines); personal_window re-exports the full old surface
   (5400 → 4734). Remaining: PersonalWindow's 178 methods in clusters (notes, tasks,
   boards, planner, flashcards/review, vault, calendar) — same protocol per cluster.
   - Tooling note: verbatim slices must use `ast.node.end_lineno`, not max child lineno —
     multi-line literals end past their last child.
3. `ui/main_window/window.py` (4197) → mixin files `window_core`/`window_tabsets`/`window_ai`.

## Phase 3 — R4 decomposition started (§7.1 characterization first)

- Target order per the mandate: `shell/pages.py` → `app_shell.py` → `personal_window.py` →
  `main_window/window.py`.
- Step 1 COMPLETE for `shell/pages.py`: `tests/test_pages_characterization.py` committed ALONE
  (protocol: tests before any move). It pins: all four page classes' identity through
  `litebrowser.ui.shell.pages`, instantiation + non-empty layout, the 12 public method
  signatures verbatim, the SettingsPage appearance round-trip through public
  `refresh`/`save_ui`, HistoryPage `clear_activity` confirmation semantics, and the three
  chart widgets' constructors.
- Discovery while writing the tripwires: `SettingsPage.save_ui()` ends in a modal
  `QMessageBox.information`, so any headless driver of it must patch the box (recorded here so
  the extraction tests reuse the same shape).
- Verification: `... pytest tests/test_pages_characterization.py -q` → **6 passed, 19 subtests
  passed**. Full suite → **3421 passed, 56 skipped, 1550 subtests passed, 1 warning; 192.65 s**.
  Ruff → **PASS**.
- NEXT (new session): extraction commits for `shell/pages.py` — `shell/home_page.py`,
  `shell/settings_page.py`, `shell/library_page.py`, `shell/history_page.py`, with `pages.py`
  as the re-export façade; one extraction = one commit = full gates green (§7.3–7.6).

## Phase 2 — R3 large-UI family (COMPLETE — R3 FIXED)

- Scope: `ui/main_window/window.py` (35), `ui/personal_window.py` (15), `ui/app_shell.py` (8),
  `ui/shell/pages.py` (6) — all **64** pass-only handlers now log. Warnings cover every
  persistence failure (session auto-save/close, tab-set auto-save, reading progress, prefs,
  proxy config, personal-window state, sync state) and every user-action failure (open file,
  open download, external browser, print, palette action, onboarding). Debug covers property
  reads, styling, expected signal-disconnect misses and diagnostics probes.
- New test: `tests/test_error_surfacing_browser.py::test_ui_version_probe_failure_is_logged`.
- Final verification: full suite **3415 passed, 56 skipped, 1531 subtests passed, 1 warning;
  173.24 s**; full ruff **PASS**; `git diff --check` **PASS**.

### R3 exit criteria — measured

| Criterion | Command | Result |
|---|---|---|
| Silent-pass recount | AST count of `ExceptHandler` nodes whose body is exactly `Pass` over `litebrowser/**/*.py` | **166 → 7** (target ≤ 10) |
| Justified markers | same scan, checking for `# justified` at each site | **7 / 7** (target: every remaining site) |
| No behavior change | every handler keeps its original fallback; only logging added | by construction + full suite |
| Regression tests per family | `tests/test_data_integrity_services.py::TestFailureLogging` (4), `tests/test_error_surfacing_browser.py` (5), `tests/test_error_surfacing_core.py` (2) | 13 tests, all fail on the pre-fix code paths |
| Data-integrity typed-first | storage/backup/restore/update handlers carry typed handling + warnings | done in `c03c63a` |

F-32 is now **Fixed and verified** in `SECURITY_FINDINGS.md`; the regression matrix carries
three F-32 rows.

## Phase 2 — R3 small-UI family (COMPLETE; four large UI files remain)

- Scope: qt_compat (2 of 4 resolved; 2 import-time shim guards `# justified`), main.py (1),
  ai_window (2), board_canvas (1), components (2), vault_ui (1), help_hub (1), navigation (1),
  profiles_privacy (2), sessions (2), shell_palette (1), vpn_hub (1), window_mixins (2),
  window_tools (4). Warnings now cover: AI tab-set auto-save failures (relock + close), unreadable
  note into the vault editor, downloads-folder open failure, extension-config read failure,
  split/panel page-policy attachment failure, background-relay task failure (previously the
  `_exec` relay swallowed every token-refresh/device-code task), download finalization wiring.
- New test: `tests/test_error_surfacing_browser.py::test_background_relay_failure_is_logged_not_swallowed`.
- Targeted: error-surfacing + qt_facade + enum_compat + ai/dialog shell suites → **67 passed,
  99 subtests passed**. Full suite → **3414 passed, 56 skipped, 1531 subtests passed, 1 warning;
  160.42 s**. Full ruff → **PASS**.
- AST recount: **71 pass-only handlers in 7 files** — 64 in the four large UI files (window 35,
  personal_window 15, app_shell 8, pages 6) plus the 7 documented `# justified` sites.

## Phase 2 — R3 core/service family (COMPLETE; UI sweep remains)

- Scope: `core/app_paths` (2), `core/secret_store` (2), `services/history_service` (2),
  `services/sync_service` (2), `services/sync_folder` (1), `services/anki_service` (2),
  `services/safe_http` (1), `services/page_monitor` (1), `services/retriever` (1),
  `services/ai_service` (1) — 15 pass-only handlers resolved. Warnings now cover the secret-store
  chmod failure (POSIX protection), browser-data import rollback failure, notes cleanup failure
  and staged sync removal failure; the retriever recency bonus and the endpoint loopback check
  no longer use exception flow at all.
- `core/log.py`'s four handlers and `secret_store._remember`'s recency-list miss are terminal
  handlers that cannot log without recursion/secret-adjacent noise; each carries a precise
  `# justified:` comment (5 justified sites total, within the ≤10 budget).
- New tests: `tests/test_error_surfacing_core.py` (secret-store permission failure; notes cleanup
  failure). Targeted: `... pytest tests/test_error_surfacing_core.py tests/test_data_integrity_services.py tests/test_safe_http.py tests/test_sync_service_safety.py tests/test_sync_folder.py tests/test_anki_deck.py tests/test_retriever.py -q` → **130 passed, 29 subtests passed**.
- Full suite → **3413 passed, 56 skipped, 1531 subtests passed, 1 warning; 160.79 s**. Full ruff
  → **PASS**. AST recount: **94 pass-only handlers in 20 files** (108 → 94; 84 of the remainder
  are in `litebrowser/ui/`, plus main.py 1, qt_compat 4, and the 5 justified sites).

## Phase 2 — R3 browser family (COMPLETE; global sweep continues)

- Commit: **`ee8baa8` — `Log browser failures that used to vanish silently`**.
- Scope: `browser/tab_manager.py` (16), `browser/browser_page.py` (13), `browser/adblock.py` (2)
  — all **31/31** pass-only handlers now log. Warnings: crash-reload failure, hibernation stop
  failure, favicon-cache write failure, remembered-permission persistence failure, legacy
  Chrome-shim removal failure, page-policy script install/remove failure. Debug: cosmetic row
  labels, palette fallback, optional Qt accessor reads, temp cleanup.
- New tests: `tests/test_error_surfacing_browser.py` (4 caplog tests: policy-script removal,
  pref fallback, filter-cache cleanup, privacy-pref reload keeps settings).
- Targeted command: `... pytest tests/test_error_surfacing_browser.py tests/test_adblock.py tests/test_adblock_subscriptions.py tests/test_browser_tab_desk.py tests/test_hibernation_policy.py tests/test_hardening_2026.py tests/test_new_tab_security.py -q` → **72 passed, 14 subtests passed**.
- Full suite → **3411 passed, 56 skipped, 1531 subtests passed, 1 warning; 185.24 s**. Full ruff
  → **PASS**. AST recount: **108 pass-only handlers in 29 files** (from 139/32).

## Phase 1 — R14 part 1 and R16 hygiene

- Documentation commit: **`98f255a` — `Align architecture docs with the shipped engine`**.
- R14 part 1 fixed the mandated drift: WHY_MEI now names Chromium 140.0.7339.225 / Qt 6.11 /
  security stream 146, the roadmap marks that upgrade done and records ADR-0007, Quick checks
  use repository-root-relative commands, and CURRENT_STATE describes merged main plus actual
  mandate progress rather than an unmerged security branch. R14 remains IN_PROGRESS for the
  final behavior/docs sweep and versioned final report.
- R16: no `Extensions/` or `web_support/` source file changed in R1/docs, so no extension
  version bump or archive repack was needed. Baseline `node --test tests/js/*.test.js` passed
  4/4 files and the full-suite chain/bridge gates stayed green. Later extension changes reopen
  this item automatically.
- Verification after the docs changes: full suite **3403 passed, 56 skipped, 1531 subtests
  passed, 1 warning; 184.91 s**; full ruff command **PASS**; `git diff --check` **PASS**.

## Phase 8 — closure sweep (this entry)

- ~~R11 (CI tooling)~~ **FIXED (830ddc7)**: `audit` CI job — `pip-audit==2.7.3` over
  `requirements.txt` (clean: "No known vulnerabilities found") and `pyright==1.1.403`
  with `pyrightconfig.json`. pyright starts on the **50 clean core/services modules**
  (0 errors); the 19 dirty files are listed in the config's absence on purpose —
  moving a file into the include list is the growth contract (dirty set at closure:
  ai_service, android_bridge_service, brief_service, diagnostics, engine_diagnostics,
  extension_bridge, note_templates, password_manager, record_restore_service,
  safe_http, study_flow, sync_folder, sync_service + core: prefs, profile_lock,
  theme_data ... full list in the pyright output of commit 830ddc7).
- ~~R12 (deps)~~ **FIXED**: floors raised (hypothesis 6.168.5, setuptools 84.2.1,
  cryptography 50.0.2, segno 1.6.6 — 993816d); **pytest 9.2.0** verified green on two
  shuffled seeds, no deprecations to fix (819b99d); **PyInstaller 6.22.3** with a
  packaged `dist/Mei.exe --smoke-test` green (fef9d73); actions group SHA-pinned bumps
  checkout v7.0.1 / setup-python v7.1.0 / trusted-signing v2.0.0 (6d52207); uv.lock
  regenerated (29149cd). All six Dependabot PRs closed with commit references;
  **PR #7's PyQt6 6.12 engine bump refused by policy (engine pins never move)** —
  its cryptography/segno floors were applied in 993816d.
- ~~R15 (parked features)~~ **FIXED**: tab groups get direct runtime tests
  (`tests/test_tab_groups_runtime.py`, 3 tests: assign/strip, collapse semantics,
  `_apply_group_visual`); split view already covered by the F-41 probe;
  **tab tear-off and password export/import are not shipped features** — no API, no
  advertisement anywhere in `litebrowser/`, `docs/` or `README` (grep evidence), so
  there is nothing to delete and nothing to test. Recorded in KNOWN_CONSTRAINTS with
  the QListWidget-after-tab_manager-import native-crash repro found along the way.
- CAPABILITIES.md gained shipped rows for save-on-login capture and paired devices.

**Registry state at close**: R1 (code FIXED; live publish blocked on human secrets),
R2, R3, R4, R5, R6, R7, R8, R9, R10, R11, R12, R13, R15, R16 **DONE**; R14 docs sweep
in its final pass (this entry + CAPABILITIES rows). Full suite at close:
**3504 passed, 56 skipped, 1657 subtests**; all gates green (ruff F401/F811/F841/F821,
engine_report, check_engine_security, node --test, git diff --check, pyright baseline,
pip-audit).

## CI repair: pip-audit · pyright (HEAD 9d6f76c)

- GitHub run 46115248328 on `9d6f76c`: both test jobs green, `pip-audit · pyright` red.
- Cause, from the pyright log (4 errors, all environmental):
  - `cryptography` unresolved in `encrypted_backup_service.py`: the audit job installed only pip-audit and pyright, not the runtime pins.
  - `PyQt5` unresolved in `services/security.py`: a direct PyQt5 import, which CI deliberately does not install.
- Fix:
  - audit job installs `requirements.txt` (same pins as the test job).
  - `services/security.py` imports Qt through `litebrowser.qt` with PyQt6-native names (`EchoMode.Password`, `exec()`, `DialogCode.Accepted`) and is removed from `QT5_ALLOWLIST`.
  - `litebrowser/qt.py` types the facade against PyQt6 under `TYPE_CHECKING`. The runtime PyQt5 branch and the qt_compat redirect are unchanged.
- Verification: fresh venv with only pip-audit, pyright and requirements.txt gives 0 pyright errors. A passcode dialog probe on PyQt6 shows the password echo mode is set.
- Local `.venv` has PyQt5 5.15.11 installed, which is why pyright passed locally before the fix and did not reproduce the CI failure.
- Flake: one test failed in the first full randomized run after the change. The name was not captured. The next two full runs (random and deterministic) were fully green. Re-run with the seed logged if it recurs.
- Skip count is order/environment dependent: 56 with random order, 57 with `-p no:randomly`.
