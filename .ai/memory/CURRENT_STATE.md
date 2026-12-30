# Current state

Baseline snapshot verified on 2026-11-27 against local `main`; the former
`security/overhaul-autofill-bridge-hardening` work is already merged. The audit repair pass
was re-verified on 2026-12-28. The current debt-mandate ledger is `DEBT_MANDATE_WORKLOG.md`;
do not treat this snapshot as evidence that unfinished Registry items are complete.

## Environment (verified)

| Item | Value |
|---|---|
| OS / shell | Windows / Git Bash |
| Python | 3.11.9 |
| App engine | PyQt6 6.12.2 / Qt 6.12.0 / QtWebEngine 6.140.1 / Chromium 140.0.7339.264 |
| Legacy engine | PyQt5 is shimmed onto PyQt6 by `qt_compat`; real Qt 5 is not installed, shipped or tested |
| Qt security stream | 158 (floor 158; `tools/check_engine_security.py` passes) |
| cryptography | 50.0.2 in the fresh baseline venv; declared floor 48.0.1 |
| Fresh-baseline test tooling | pytest 9.2.0, hypothesis 6.170.22, ruff 0.17.6 |

## Verification snapshot

- Fresh-clone/venv baseline at `27825da`: **3399 passed, 57 skipped, 1531 subtests passed**,
  one DeprecationWarning; ruff, engine gates and all four JavaScript test files passed.
- After R1 (`b25512f`): **3403 passed, 56 skipped, 1531 subtests passed**, one known warning;
  ruff passed. The one additional skip is the existing environment-dependent web_support test,
  not a removed or skipped regression test.
- Audit repair pass on 2026-12-28: **3644 passed, 56 skipped, 1665 subtests passed**; ruff
  F-gate, engine report/security gate, architecture checks and the frozen-exe `--smoke-test`
  (marker `ok 1.0.4.0`) passed.
- Startup optimization + clean-release pass on 2026-12-29: **3666 passed, 56 skipped,
  1665 subtests passed**; ruff F-gate, engine report/security, and frozen-clock tests
  (10:00 and 22:00: 37 passed + 5 subtests each) passed. `tools/build_release.py` built
  `dist/Mei.exe` (198.6 MB, sha256 `0b45ff88…c3ec849a`, 1926 archive entries), staged
  public `dist/web_support` (87 files, 4.10 MB), and passed frozen smoke `ok 1.0.4.0`
  with a throwaway `LITEBROWSER_DATA_DIR`. Offscreen fresh-profile startup ready time
  measured ~1.9 s (was ~2.5–3.5 s; cProfile total ~5.0 s vs ~6.5 s). Version 1.0.5.0
  packages this pass for the clean release and website update.
- Release 1.0.5.0 published from tag `v1.0.5.0` (clean `Mei.exe`, `MeiSetup.exe`,
  public `web_support` ZIP and signed `update.json`, key `mei-release-2026b`);
  README, `docs/CHANGELOG.md` and the `gh-pages` product site were updated to 1.0.5.0.
- Update automation fix 1.0.5.1 on 2026-12-29: **3681 passed, 54 skipped, 1665
  subtests passed**; Ruff F rules passed; focused update/characterization/version/
  release suite 118 passed + 40 subtests. Verified the PyInstaller onefile lock
  race end-to-end with a minimal frozen probe (old script hit a sharing
  violation; new script waited for the bootloader parent, swapped, passed
  health and cleaned backup/source/health). `tools/build_release.py` built
  `dist/Mei.exe` 1.0.5.1 (198.6 MB, sha256
  `60d18665abc1d3285e28fc1647fc93a0a88b71fc85cea1f96bc686b290688888`, smoke
  `ok 1.0.5.1`) and staged 87 public `web_support` files (4.10 MB). Desktop
  `Mei.exe` + `web_support` were updated to 1.0.5.1 and smoke-tested; the old
  temporary update packages/updater folders were swept by
  `cleanup_old_artifacts()` (11 items, 200.8 MB freed).
- Feature release 1.1.0.0 on 2026-12-29 adds persistent highlights, agentic
  browser control, AI Study Builder, `.meipack` Study Packs, optional FSRS review
  insights, offline snapshots + reading progress, Starter Packs, and local Quick
  Capture OCR (ADR-0011). New stores: `highlights.json`, `agent_policy.json`,
  `agent_log.json`, `snapshots.json` + `snapshots/`, `review_history.json`.
  Regression coverage lives in `tests/test_highlights.py`,
  `tests/test_browser_agent.py`, `tests/test_study_builder.py`,
  `tests/test_study_pack.py`, `tests/test_review_advanced.py`,
  `tests/test_offline_snapshots.py`, `tests/test_starter_packs.py` and
  `tests/test_ocr.py`. Validation: **3775 passed, 54 skipped, 1665 subtests
  passed**; Ruff F-rules passed.
- Feature release 1.2.0.0 adds Mei Copilot browser sidebar actions (local key
  points, Study set, Agent, Digest tabs, Offline, Memory), local Reading Memory
  (`reading_memory.json` + `reading_memory/`), and multi-tab research digests
  (`browser_digest_service` + `TabDigestDialog`) with no AI/network dependency
  (ADR-0012). Regression coverage lives in `tests/test_reading_memory.py` and
  `tests/test_browser_digest.py`. Validation: **3803 passed, 54 skipped, 1676
  subtests passed** (version-consistency rerun after the 1.2.0.0 bump: 101 passed,
  1 skipped); Ruff F-rules passed.
- Patch release 1.2.0.1 fixes a startup crash: the duplicate
  `_track_reading_progress` method across `NavLifecycleMixin` and `WebToolsMixin`
  shadowed the timer callback and raised `TypeError` inside the Qt slot, aborting
  PyQt6 after the first page loaded. The duplicate was removed and the unified
  `WebToolsMixin._track_reading_progress(browser=None)` handles both the timer and
  `on_load_finished` with the private-tab guard; Copilot memory-capture callbacks
  are guarded too. Regression test added in `tests/test_offline_snapshots.py`.
  Validation: **3804 passed, 54 skipped, 1676 subtests passed**; Ruff F-rules passed.
- Feature release 1.3.0.0 adds the Lean Workspace + Motion System (ADR-0013):
  global command palette (`Ctrl+Shift+P`, `ui/dialogs/command_palette.py` over the
  shared `shell_palette` registry and new `quick_action_entries`), Focus mode
  (`F10`/Esc in `AppShell.toggle_focus_mode` plus idempotent
  `SearchWindow.set_zen_mode`), a compact Copilot 2×2 row with a **More** menu
  preserving Digest tabs/Offline/Memory, animated AI dock width slide, Personal
  page rise, palette window fade, new `fast`/`slow` motion tokens, and
  `motion.fade_window`. Regression coverage lives in
  `tests/test_lean_workspace_motion.py`. Validation: **3811 passed, 54 skipped,
  1676 subtests passed**; Ruff F-rules, architecture/orphan, Qt facade,
  capability ledger, help-guide, quiet-chrome and version-consistency gates
  passed; a real-AppShell offscreen probe confirmed F10/Ctrl+Shift+P shortcuts,
  exact Focus mode visibility restore, palette rows and action dispatch.
  `tools/build_release.py` built `dist/Mei.exe` 1.3.0.0 (198.8 MB, sha256
  `3abf591ea2f912bcaa51c0b5ce8c3d36ba2f449cde2faf50f2d8b904cd186a18`, 1926
  archive entries), staged 87 public `web_support` files (4.10 MB), and passed
  the frozen smoke marker `ok 1.3.0.0`.
- Patch release 1.3.0.1 fixes clipped rows in the command palette and inline
  omnibar feature finder. The parent shell's `main_qss` cascaded into the
  palette and combined with generic `QListWidget::item` padding; the custom row
  widget content rect collapsed to ~3px. `#FeaturePopupList::item` now has zero
  padding/margin and no normal border in both `main_qss` and `dialog_qss`; the
  shared row widget owns `(10, 6, 10, 6)` padding and a 29px minimum row.
  Regression test added in `tests/test_lean_workspace_motion.py`. Validation:
  **3812 passed, 54 skipped, 1676 subtests passed**; Ruff F-rules, version,
  architecture, Qt facade, capability and help gates passed.
  `tools/build_release.py` built `dist/Mei.exe` 1.3.0.1 (198.8 MB, sha256
  `b7d0ab4a98478cecb208257a2766bdc1085f6505d24091bf81e42103f6112888`, 1926
  archive entries), staged 87 public `web_support` files, frozen smoke
  `ok 1.3.0.1`; Desktop `Mei.exe` + `web_support` updated and smoke-tested.
- Release 1.3.1.0 (Quiet Café layout + taskbar-clarity icon): the shell rail is
  a slim 158 px menu with no duplicate brand/uppercase headings and a slim gold
  indicator, the top bar/omnibar are roomier, the browser sidebar is flat paper,
  and Home/Settings/History/Library/AI use café-table margins; `make_icon.py`
  renders a high-contrast caramel/espresso tile with a cream cup into
  `icon.png` + nine-size `icon.ico`, `ui/icons.app_icon` adds 16–256 pixmaps,
  and `main.py` registers the `Mei.Desktop` AppUserModelID before `QApplication`.
  Regression coverage lives in `tests/test_cafe_layout_icon.py`. Validation:
  **3817 passed, 54 skipped, 1676 subtests passed**; Ruff F-rules, engine
  security, architecture/Qt-facade/capability/help/version gates passed.
  `tools/build_release.py` built `dist/Mei.exe` 1.3.1.0, staged 87 public
  `web_support` files and passed the frozen smoke marker `ok 1.3.1.0`; Desktop
  `Mei.exe` + `web_support` updated and smoke-tested.
- Patch release 1.3.1.1 (taskbar icon refresh + Ask AI wording): Explorer could
  cache Qt's generic taskbar icon because it queried `WM_GETICON` while the first
  deferred stylesheet polish blocked the UI thread. `AppShell._deferred_init`
  now calls `ui/icons.refresh_taskbar_icon` after `refresh_shell()` to re-publish
  fresh `HICON`s via `WM_SETICON` (Qt clear-and-reset fallback); `Mei.spec`
  bundles `icon.ico`. Passcode prompt for the gated AI workspace now says
  `Open Ask AI`, status strip uses friendly workspace names, and the passcode
  setup copy reads `Personal / Ask AI`. Settings pairing QR generation is cached
  per code. Regression coverage added in `tests/test_cafe_layout_icon.py`.
  Validation: **3822 passed, 55 skipped, 1676 subtests passed**; Ruff F-rules,
  engine security, architecture/Qt-facade/capability/help/version gates passed.
  `tools/build_release.py` built `dist/Mei.exe` 1.3.1.1 (198.9 MB, sha256
  `412c5f91b89e861951b21ef36e9eefc7120222750c9c5e031cca4d3248457d73`, 1927
  archive entries), staged 87 public `web_support` files and passed the frozen
  smoke marker `ok 1.3.1.1`; Desktop `Mei.exe` + `web_support` updated,
  smoke-tested, relaunched, and the real Windows taskbar button verified to show
  the coffee icon.
- Patch release 1.3.1.2 (minimal Mei logo + self-contained build): `make_icon.py`
  draws a deep espresso rounded tile, a cream "M" monogram and a small gold bean
  into `icon.png` + nine-size `icon.ico`; website icon and `docs/icon-preview.html`
  use the same artwork. The public `web_support` bundle is staged in
  `dist/web_support` before PyInstaller and embedded inside `Mei.exe` through
  `Mei.spec`; `tools/build_release.py` and `build_exe.bat` stage it, and
  `verify_archive_names` requires `web_support/hub/index.html` +
  `web_support/boitoan/index.html`. Frozen `app_paths.web_support_root()` is
  `%LOCALAPPDATA%\Mei\runtime_data\web_support`; `ensure_frozen_web_support_mirrored`
  seeds it from the EXE once (version marker, keeps installed site updates) and
  `local_content_policy` trusts the bundled copy as fallback. The updater swaps
  site bundles into the data root, not beside the exe. `installer.iss` copies only
  `Mei.exe`, removes legacy `{app}\web_support` on upgrade, and no longer creates
  a desktop icon. Regression coverage lives in `tests/test_update_automation.py`,
  `tests/test_release_cleanliness.py` and `tests/test_cafe_layout_icon.py`.
  Validation: **3,831 passed, 54 skipped, 1,676 subtests passed**; Ruff F-rules,
  engine security, architecture/Qt-facade/capability/help/version gates passed.
  `tools/build_release.py` built `dist/Mei.exe` 1.3.1.2 (200.7 MB, sha256
  `25d3dd9b61eb7d5048dbfc6f80e7405cf2f30d08d35c604285e78fe5f65330c6`, 2013
  archive entries, bundled 87-file `web_support`), frozen smoke `ok 1.3.1.2`;
  `installer.iss` compiled to `dist/MeiSetup.exe`. Desktop `Mei.exe` replaced
  and the old `Desktop\web_support` folder removed; launch verified no sidecar
  folder recreated, the persistent mirror at
  `%LOCALAPPDATA%\Mei\runtime_data\web_support` stamped `1.3.1.2`, and the new
  M-mark visible on the Windows taskbar.
- Patch release 1.3.1.3 (cup logo, theme-aware branding, “The Quiet Place”):
  transparent cup cut-outs `litebrowser/ui/assets/brand_light.png` and
  `brand_dark.png` feed the top-bar `BrandGlyph`, the new-tab awning (inline data
  URI, CSP `img-src data:`) and `make_icon.py`; the maker wraps them on a cream
  tile (`icon.png` / `icon.ico`) and an espresso tile (`icon-dark.png` /
  `icon-dark.ico`). `ui/icons.py` adds dark icon selection, `themed_app_icon`,
  `brand_logo_path`, `brand_pixmap`; `AppShell._apply_brand_logo` swaps the
  mark/window/tray icon and republishes the taskbar HICON when the resolved
  theme flips, companion windows pick the profile-themed icon, and the top-bar
  subtitle/new-tab awning read “The Quiet Place”. `Mei.spec` and
  `build_exe.bat` bundle all four icon files plus the UI assets. Regression
  tests updated in `tests/test_cafe_layout_icon.py`,
  `tests/test_theme_follows_shell.py`, `tests/test_quiet_chrome.py` and
  `tests/test_release_cleanliness.py`. Validation: **3,836 passed, 54 skipped,
  1,676 subtests passed**; Ruff F-rules, engine security, architecture/
  Qt-facade/capability/help/version gates and both hour gates passed.
  `tools/build_release.py` built `dist/Mei.exe` 1.3.1.3 (200.9 MB, sha256
  `8273494ff4c5a10bd786f7d61fcd4c2baa71198d348a6bfc0f39db4975ce86d1`, 2017
  archive entries), frozen smoke `ok 1.3.1.3`; `installer.iss` compiled to
  `dist/MeiSetup.exe`. Desktop `Mei.exe` replaced (old 1.3.1.2 closed), launch
  verified no `web_support` sidecar, runtime_data mirror stamped `1.3.1.3`, the
  dark-theme top-bar cup mark + “The Quiet Place” subtitle visible, and the
  espresso cup icon shown on the Windows taskbar.
- Feature release 1.3.2.0 (compact top bar, Sanzo Wada shelf, Theme Studio):
  the shell top bar now opens at its single-row 68 px height instead of 93 px
  and collapse/expand returns to the same frame; the collapsed strip is 36 px
  with a right-aligned `TopbarExpand` chip (max 56 px) and the rail toggle keeps
  its 28 px chip size through collapse/expand. `core/theme_data.py` adds 12
  Sanzo Wada-inspired café papers (`wada-nadeshiko`, `wada-asagi`,
  `wada-kuchiba`, `wada-shu`, `wada-fuji`, `wada-hinoki`, `wada-uguisu`,
  `wada-sumi`, `wada-kon`, `wada-murasaki`, `wada-touhi`, `wada-rikyu`) under
  a third `wada` shelf — **47 palettes across Café & weather (20), Wada colour
  studies (12) and Art editions (15)** — with labels, moods, day/night siblings
  and contrast-checked semantics. `ui/theme_art.py` gains combination swatch
  strips on cards, a shelf note, and a redesigned 236 px `ThemePreviewStage`
  with a wide/compact info panel (title, mood/day chips, five swatches with
  hexes, text contrast readout, shelf footer); `ui/shell/settings_page.py`
  wraps the picker in a `ThemeStudio` frame with paper-count badge, clickable
  accent-wash dots, shelf notes and a **Surprise me** shuffle, and
  `ui/theme.py` styles the studio. `website/src/data/theme-tokens.js` reports
  `themeCount: 47`, the site copy/social card read 47 themes, and the download
  lists wrap long paths on mobile. Regression tests: new
  `tests/test_theme_wada_studio.py` (Wada metadata/contrast, painted previews
  at wide/compact sizes, card strips, gallery filter, studio wiring) plus
  updated `test_cafe_layout_icon.py`, `test_theme_atmosphere.py`,
  `test_theme_contrast.py` and `test_matrix_theme.py`. Validation:
  **4,110 passed, 54 skipped, 1,856 subtests passed**; Ruff F-rules, engine
  security, architecture/Qt-facade/capability/help/version gates, both hour
  gates and 11 website Playwright tests passed. `tools/build_release.py` built
  `dist/Mei.exe` 1.3.2.0 (210,700,687 bytes, sha256
  `0271d6e50c763fa2a80ca1d9c83831a2c5aacc651eeb56a6b75e4a2c2a116272`, 2017
  archive entries, frozen smoke `ok 1.3.2.0`); `installer.iss` compiled to
  `dist/MeiSetup.exe` (209,909,782 bytes). Desktop `Mei.exe` replaced, isolated
  smoke `ok 1.3.2.0`, launch verified no `web_support` sidecar and the runtime
  mirror at `%LOCALAPPDATA%\Mei\runtime_data\web_support` stamped `1.3.2.0`.
- Phase 1 daily-driver follow-up (uncommitted working tree, 2026-12-29):
  extension runtime v1.7 adds local `.crx` unpack (CRX2/CRX3, signature NOT
  verified), options page, read-only current-tab `chrome.tabs.query`/`getCurrent`,
  local `chrome.storage.sync` alias, `chrome.runtime.getPlatformInfo`,
  `chrome.i18n.getMessage`, and static `declarativeNetRequest` rulesets compiled
  into `TrackingBlocker` (1000 rules/extension, 5000 total); companion extension
  v1.7 parses `MEI2` pin codes. The Extensions manager is a simplified
  Chrome-style window opened from a new topbar 🧩 button (or Mei Hub →
  Extensions & userscripts): one **Install extension…** button (Load unpacked / Install .crx),
  immediate on/off toggles with no Save step, visible popup/options/remove
  buttons, and a separate Userscripts section. **Mei Hub** (same
  `help_hub.py`, window title “Mei Hub”) is the single front door from `F1`,
  the browser topbar **Hub** chip, the shell **☰ Hub** button and the Control
  menu: six numbered sections of direct actions wired to real methods/dialogs
  plus a searchable reference shelf, and every Hub settings link calls
  `SettingsPage.select_section`. Settings cards are grouped accordingly
  (Study reminders → Tools & maintenance, Watched pages → Account & privacy,
  Folder sync → Sync & devices). Inline translation (`translation_service.py`,
  once-per-profile consent, private tabs never persist), `MediaMiniPlayer`
  fallback (native HTML5 PiP unavailable), fullscreen state restore, Page → Open
  current PDF in system viewer, Ctrl+Alt+T vertical tab focus and expanded
  accessible names. Optional LAN bridge TLS (`bridge_tls.py`, profile-local
  self-signed P-256 cert, `MEI2|host|port|token|pin`) and adblock safe regex /
  `$removeparam` / `$badfilter`. Folder auto-sync interval (1–240 min, locked
  three-way merge). Evidence tools `tools/site_matrix.py`,
  `tools/soak_probe.py`, `tools/memory_compare.py`, `tools/auth_diagnostics.py`
  (ADR-0022). First recorded runs: site matrix 7/8 loaded (Microsoft timed out
  at 10 s, Spotify shell empty body); auth live probe reached Google
  `sign_in_page` (not blocked), WebAuthn platform-authenticator/conditional
  mediation probe true — no real-account sign-in/passkey ceremony proven.
  Evidence runs on rebuilt exe: 45 s steady soak RSS avg 621.6 MB (5 procs);
  isolated `example.com` memory compare avg Mei 614.2 MB vs Chrome 505.8 MB
  vs Edge 574.9 MB (7 samples each, 40 s warmup). Validation: **4,331 passed,
  61 skipped, 2,025 subtests passed**; Ruff F-rules clean; engine report
  PyQt6 6.12.2 / Qt 6.12.0 / QtWebEngine 6.140.1 / Chromium 140.0.7339.264,
  security stream 158 meets floor 158; engine smoke 24/24; compat/benchmark
  reports refreshed; packaged smoke `engine_exe_smoke.ps1` passed (two
  workspace windows, engine-procs=2, 45 s settle). Rebuild: `dist/Mei.exe`
  1.3.2.0 (212,833,215 bytes, sha256
  `45141f5b1b39cdc448691a53d8c956599ad7a133794c994e66c7338e5bbbaea42`, 2,906
  archive entries, frozen smoke `ok 1.3.2.0`); `dist/MeiSetup.exe`
  (211,560,330 bytes, sha256
  `71fcf597cb3e56d827b4e32b02562a0b5b88acf8558686945d95325eb786e94f`).
  Tool cleanup fix after the first soak/compare runs: Windows termination now
  uses `taskkill /T /F` plus wait, and temp-profile cleanup is best-effort.
- Toolbar, Extensions & performance polish (uncommitted working tree):
  browser toolbar no longer carries the DuckDuckGo/search-provider dropdown —
  the picker moved to **Settings → Appearance → Search engine** and still feeds
  the address bar/new-tab page. The square Secure/HTTP text pill was replaced
  by custom 64×64 RGBA nav assets (`lock_secure.png`, `lock_insecure.png`): a
  22×22 green/red padlock icon plus a full-width `SecurityWarningBar` strip on
  plain HTTP. The topbar extensions button uses `extension.png` (custom puzzle
  piece) and the duplicate lower Hub button beside the address bar was removed
  (shell ☰ Hub, F1, Control menu, Home tile and palette entry remain).
  Extensions popup/options now pass the real browser host to
  `show_extension_popup` instead of the modal manager dialog, fixing buttons
  that reported "profile not ready"; Hub Data management is anchored on the
  shell and failed Hub actions flash a status message. Startup/Hub performance:
  Hub section pages and reference shelf are built on first visit (~75 ms open
  vs ~450 ms), `guide_entries()` is cached, shell feature registry is lazy,
  bundled-site path/URL positive hits are cached with folder candidates
  computed once per site, icon scaling is cached, and text-selection wiring is
  deferred until after first paint (~1.95 s offscreen AppShell construction,
  625 vs 1153 `os.stat` calls). Tests updated/added for topbar icon+warning,
  Settings search engine picker, Hub lazy pages, extension popup host forwarding
  and AppShell-wrapper fallback. Validation: **4,337 passed, 61 skipped, 2,028
  subtests passed**; Ruff F-rules clean. Rebuild: `dist/Mei.exe` 1.3.2.0
  (212,842,861 bytes, sha256
  `669b23dd6cf943203f0d901ca1d451a0cbc85e6a8111511b1452736141352d12`, 2,909
  archive entries, frozen smoke `ok 1.3.2.0`); `dist/MeiSetup.exe`
  (211,568,536 bytes, sha256
  `85f2898415db1ce82bc888bbe9bdc29661993e49bb53395eee63f4d6d5e6504e`).
  Packaged `engine_exe_smoke.ps1` passed (two workspace windows, engine-procs=2,
  45 s settle); updated exe copied to Desktop `Mei.exe` (hash match) and
  launched successfully.
- Release 1.3.3.0 (best-possible QtWebEngine pass, 2026-12-29): extension
  runtime v1.8 adds `chrome.declarativeNetRequest.getDynamicRules` /
  `updateDynamicRules` and runtime `updateEnabledRulesets` (token +
  `declarativeNetRequest` permission gated, positive integer ids, max 1000
  rules/extension and 5000 total, 2 MB file; atomically persisted in
  `dynamic_rules.json` / `rulesets.json` and refreshed into `TrackingBlocker`
  immediately; Extensions dialog shows static + dynamic counts; ADR-0024).
  Startup pass: bundled-site search roots cached by layout/env identity,
  synchronous `QWebEngineHistory.canGoBack/canGoForward` IPC skipped during
  in-flight loads and refreshed at `loadFinished`, application-wide event
  filter installed in `_deferred_init`; offscreen cProfile AppShell construction
  dropped **2.39 s → 1.03 s**. Version bumped in `core/product.py`,
  `pyproject.toml`, `installer.iss` and `docs/CHANGELOG.md`. Validation:
  **4,343 passed, 61 skipped, 2,028 subtests passed**; Ruff F-rules clean.
  Rebuild: `dist/Mei.exe` 1.3.3.0 (212,851,441 bytes, sha256
  `203427ffe11870ef49eaf201c92cd2a758bc2982b0d23fee301432b7f7579452`, 2,909
  archive entries, frozen smoke `ok 1.3.3.0`); `dist/MeiSetup.exe`
  (211,579,928 bytes, sha256
  `264e0f6199e59e1fa831e47923b4cac51ba5fb40c90d652e625b5f4d9e9c5b0a`).
  Packaged `engine_exe_smoke.ps1` passed (passed=True, 45 s settle); Desktop
  `Mei.exe` replaced (hash match) and launch verified (`Mei - Workspace 2`).
- Release 1.3.4.0 (mass QA + release-readiness evidence, 2026-12-30): adds five
  mass test suites (`test_mass_combinations.py` 12,455; `test_mass_prefs_services.py`
  2,545; `test_mass_core_matrix.py` 1,157; `test_mass_ui_matrix.py` 528 covering
  34 dialogs/4 pages and all 142 dialog + 106 page buttons; `test_mass_service_flows.py`
  218) for **21,307 collected / 21,246 passed, 61 skipped, 2,028 subtests**
  in 331.67 s; English locale defaults locked everywhere (translation target `en`
  in prefs/service/Google-Bing tabs, spellcheck `en-US` only, Accept-Language
  already `en-US,en;q=0.9`, shipped UI already English); fixes
  `SettingsPage._open_device_manager` (`shell.profile_dir`),
  adblock domain/DNR guards and `is_file_url` non-string guard (ADR-0025). Adds
  `tools/scan_secrets.py`, `tools/update_signing_evidence.py` (13/13 checks),
  `tools/data_safety_evidence.py` (11/11 checks) and evidence reports
  `docs/reports/secret-scan.json`, `docs/reports/update-signing-evidence.json`,
  `docs/reports/data-safety-evidence.json`. Cleared checklist: Chromium 140.0.7339.264
  security stream 158 verified, pinned update key `mei-release-2026b` valid, offline
  site matrix 11/13, hot-path benchmark, 7-sample memory compare, 45 s soak probe,
  web_support 87 files, secret scan 0 findings, pip-audit 0 known vulnerabilities.
  Remaining honest blockers: unsigned Authenticode (`NotSigned`), CI signing secrets
  `MEI_UPDATE_KEY_ID`/`MEI_UPDATE_SIGNING_KEY` not configured locally, real desktop
  GUI/disk-full/power-loss/live two-device sync/8–72 h soak/WPT NOT TESTED; stable
  public release remains externally blocked locally (closed-beta green); remote
  Actions has repository signing secrets evidenced by the signed 1.3.2.0
  `update.json` (`key_id=mei-release-2026b`, Ed25519 signature). Rebuilt with
  English defaults: `dist/Mei.exe` 1.3.4.0, 212,995,047 bytes, sha256
  `de144447f0a2067ebbc668aefb362c7c924534da87421006f37239ceae9059ef`, 2,913 archive
  entries, frozen smoke `ok 1.3.4.0`; `dist/MeiSetup.exe` 211,724,706 bytes, sha256
  `b5accd351d3faa654c107118bc5aa76b872cba134ee2c93c9f89a17f672df212`. Packaged
  `engine_exe_smoke.ps1` passed (`passed=True`, engine-procs=2, windows
  `Mei - Workspace 2`); Desktop `Mei.exe` copied with matching hash, launched and
  verified (`Mei - Workspace 2`, 2 engine processes).
- Release 1.3.5.0 (P0 integration hardening, 2026-12-30): catalogued reading
  stores + sidecars for backup/restore/integrity; unified palette/AI search
  (highlights, memory, snapshots, workspaces, entity links, fresh signatures);
  canonical URL keys + highlight/snapshot/study-builder/digest/quick-capture/
  translation/media provenance and entity links; expanded Related-panel links;
  Study Pack `entity_links`; folder sync highlights/workspaces; self-hosted sync
  `tab_sets`; bridge event queue refreshes the shell timer; clearer Extensions vs
  Companion Extension Import wording (ADR-0026). Regression suite
  `tests/test_integration_hardening.py` (13 tests). Full local verification:
  **21,270 passed, 61 skipped, 2,028 subtests passed in 262.54 s**; Ruff F-rules
  clean; version gate 58 passed + 23 subtests. Rebuilt `tools/build_release.py`:
  `dist/Mei.exe` 1.3.5.0, 213,021,893 bytes, sha256
  `4312fcda4d24af7f551fbca848d53771f3f55984bb2f3538bcc5bc6b676781ac`, 2,913
  archive entries, 87 public `web_support` files, frozen smoke `ok 1.3.5.0`.
  Desktop `Mei.exe` copied with matching hash; `engine_exe_smoke.ps1` passed
  (`passed=True`, engine-procs=2, window `Mei - Workspace 2`). Local build
  remains unsigned Authenticode (`NotSigned`), CI signing secrets unavailable
  locally; real desktop/disk-full/power-loss/live two-device sync/8–72 h soak
  still NOT TESTED.
- Pass-only exception inventory is measured with AST: **166 handlers in 40 files**. The older
  150/36 estimate missed valid same-line or otherwise differently shaped handlers.
- `QT5_ALLOWLIST`: **25 entries**. Target UI sizes remain pages 3392, app_shell 2178,
  personal_window 5397 and window 4197 lines.

## Security and feature state carried on main

- Page-context credential capture is removed; save-on-login uses the isolated-world bridge
  (`browser/credential_capture.py` + `services/credential_bridge.py`, ADR-0008) for
  non-private profiles when the password manager is enabled and cryptography is available.
  Autofill requires `Ctrl+Shift+L`, an exact allowed origin and a POST-only form.
- Private downloads do not persist; cookie policy covers every profile including OTR;
  Client Hints exemptions are limited to exact sign-in hosts; challenge exceptions are narrow.
- EasyList supports domain rules and `@@` exceptions, not cosmetic filters, `$` options or
  regular-expression rules.
- Downloads carry MIME/size/timestamp metadata and release their hibernation pause exactly once.
- Secret storage, backup/sync exclusions, bounded extension ZIP import and manifest-signature
  verification remain enforced by their regression tests.
- The Android bridge retains F-35 residual risk: plaintext LAN HTTP, one long-lived token and
  optional replay headers for 1.x clients. Device identity, revocation and the documented 2.0
  enforcement path are still mandate work, not completed controls.

## Debt-mandate progress

### R1 — code fixed; newest live publish blocked at a required signing input

Commit `b25512f` adds ADR-0007 and one publishing path: stable releases require a verifiable
Ed25519 manifest, Authenticode is optional with an explicit SmartScreen warning, re-runs repair
the full tag-version title, suffixed tags cannot be marked stable and exactly one companion
`web_support` ZIP survives reconciliation. Manual GitHub UI publication is unsupported.

The live `v1.0.1.0-alpha.2` release was repaired and verified as `Mei 1.0.1.0-alpha.2`,
`prerelease=true`, with only its 1.0.1.0 companion ZIP. `releases/latest` subsequently points
to `v1.0.1.0`, whose manifest is still unsigned and old. Publishing 1.0.3.0 through the fixed
workflow is blocked until the maintainer configures `MEI_UPDATE_KEY_ID` and
`MEI_UPDATE_SIGNING_KEY`; the exact tag/push and verification commands are in the worklog.

### Still pending

The earlier worklog snapshot marked R2–R15 except the initial R14 truth sweep pending; R6
(isolated credential capture) now ships per ADR-0008 and its protocol/e2e tests. Remaining
items in the worklog — including updater handling of `web_support`, silent handlers, god
files, favicon eviction, bridge device identity, lifecycle runtime tests, CI/dependency
updates and parked features — must still be checked against the code before being described
as finished. R16 needed no archive repack in R1 because neither `Extensions/` source nor
`web_support/` source changed.
