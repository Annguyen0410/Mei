# Knowledge-base and code changelog

## 2026-12-30 — 1.3.5.0 P0 integration hardening

- **Backup/restore/integrity coverage:** catalogued `highlights.json`,
  `reading_memory.json` + `reading_memory/*.txt`, `snapshots.json` +
  `snapshots/*.html|.txt`, and `review_history.json`; added `SIDECAR_STORES`,
  sidecar inclusion/validation/restore groups, and id-less integrity handling
  for review events.
- **Unified search/AI:** palette and AI index include highlights, reading
  memory, snapshots, research workspaces and entity links; round-robin palette
  buckets; always-fresh index signature (no stale TTL cache).
- **Links/provenance:** canonical URL keys (`core/page_url.py`), highlight/
  snapshot/Study Builder/digest/Quick Capture/translation/media provenance and
  entity links, expanded Related-panel linking/opening, workspace references
  for highlights and planner items.
- **Sync/refresh:** Study Pack `entity_links`; folder sync highlights +
  workspaces; self-hosted sync `tab_sets`; bridge event queue wakes the window
  timer to refresh UI.
- **UX:** selection-translation bubble Save to note; Page → Translate Save page
  translation to note; media mini-player Note button; clearer Extensions vs
  Companion Extension Import wording.
- **Docs/ADR:** ADR-0026, capabilities, data flow, feature integration map.
  Regression suite: `tests/test_integration_hardening.py`.

## 2026-12-29 — 1.0.5.1 automatic, loop-free updates

- **Update loop fixed:** the PyInstaller onefile parent process keeps `Mei.exe`
  locked after the Python child exits. `_update_script_text` now waits for all
  processes mapped from the target path and for the executable file to be
  writable before copying, verifies the copied size, records `swap.log` in the
  health folder, and sets a fresh timestamp on the `.bak` copy so cleanup never
  deletes the active rollback window.
- **Persistent `web_support` target:** `app_paths.web_support_root()` now always
  returns the folder beside `Mei.exe` in frozen builds instead of preferring the
  throwaway `_MEIPASS` extraction. The swap script restores the previous
  web_support bundle with the exe on failure and removes it after a healthy
  start; stale `mei-updater-*` temp folders are swept by
  `cleanup_old_artifacts`.
- **Automatic startup updates:** startup checks call
  `install_available_update(automatic=True)` without a Yes/No prompt; manual
  checks still confirm. On success the shell persists, calls `shutdown()` so
  the Quit event filter cannot swallow the event, and quits for the script to
  restart the new build. Automatic errors go to log/status instead of repeated
  modal dialogs. Verified cached exe/web_support packages are reused when their
  hash/size still match.
- **Version and docs:** 1.0.5.1 across `core/product.py`, `pyproject.toml`,
  `installer.iss`, README, `docs/CHANGELOG.md`, website metadata and memory;
  `tests/test_update_automation.py` adds 13 regression tests.

## 2026-12-29 — 1.0.5.0 lighter startup and clean commercial release

- **Startup/theme optimization:** `core/theme_data.py` caches luminance, contrast
  helpers and derived palettes (returning fresh copies so callers cannot poison the
  cache); `prefs.resolved_auto_theme` reads the cached preference snapshot once;
  `ui/theme.py` caches `main_qss`, `dialog_qss`, `collapse_btn_qss` and
  `calendar_qss` by mode/accent. `AppShell` skips identical stylesheet re-applies,
  dispatches its app event filter by event type, and constructs shell-hosted
  AI/Personal pages with `inherit_shell_qss=True` so they inherit the shell sheet
  instead of reparsing it (standalone embedded pages keep their own sheet).
  Offscreen fresh-profile startup measurements: ready ~1.9s (was ~2.5–3.5s),
  cProfile total ~5.0s (was ~6.5s); `_palette` cached calls ~6.8 µs (was ~381 µs).
- **Clean commercial release builder:** `tools/build_release.py` builds through
  `Mei.spec`, validates that datas contain only public entries and all six UI
  assets, stages public `web_support` through the whitelist (87 files, 4.10 MB),
  verifies the frozen archive has no `runtime_data`/`profiles`/`SafeVault`/
  `BrowserData`/`Downloads`/local files, and runs the frozen `--smoke-test` in a
  throwaway `LITEBROWSER_DATA_DIR`. `.github/workflows/release.yml` now uses this
  builder instead of a duplicate CLI block; `RUN_AND_BUILD.md` documents the
  fresh-user data root (`%LOCALAPPDATA%\Mei\runtime_data`) and update behavior
  (`Mei.exe` + public `web_support` replaced, profiles preserved).
- **Regression tests:** `tests/test_theme_cache.py` covers palette/QSS cache
  contracts and standalone vs shell-hosted stylesheet behavior;
  `tests/test_release_cleanliness.py` covers spec/web_support/archive hygiene and
  the release workflow using the single builder.

## 2026-12-28 — audit repair, safety and UI consistency pass

- **Packaging:** `Mei.spec`, `build_exe.bat` and `pyproject.toml` now ship
  `litebrowser/ui/assets`; QSS chevrons use palette-aware `CHEVRON_UP_ASSET` /
  `CHEVRON_DOWN_ASSET` tokens so all six PNGs are referenced and packaged.
- **Weekly Plan:** plain row clicks only change selection (no board rebuild); a
  cached/restored selection survives completion refreshes, focus blocks are
  selectable but not draggable, and Study/Delete target the selected row.
- **Calendar:** mouse/keyboard month changes keep selected date, header and
  agenda synchronized; day-of-month clamps at month ends/year transitions;
  `_sel_center` recalculates on resize; Reduced motion settles without stale
  animations.
- **Motion & profile context:** Reduced motion cancels old flights and settles
  `pop`, `pulse_property`, hover and crossfade states synchronously; theme
  cards/galleries/previews/dialogs, calendar and row delegates receive the active
  profile's `base_dir`.
- **RSS/Atom security:** expat-level DTD/entity protection rejects internal
  subsets, entity declarations and SYSTEM-only external DTDs in UTF-8/16/32 while
  accepting legacy RSS 0.91/0.92 PUBLIC declarations without loading them; failed
  refreshes preserve cached items and `fetched_at`.
- **UI fixes:** `TOOL_ACTIVE_BG` contrast repaired across all 35 themes/accent
  combinations (WCAG AA); forced-dark skip detection parses hostname/path instead
  of URL substrings; theme filter chips escape `&`; Review badge tooltip tracks
  due counts and survives compact layout; Library task detail preserves casing.
- **Docs/comments:** User guide (35 themes, wrapping Personal tabs, credential
  capture), `ARCHITECTURE.md`, feature integration map, current-state/debt notes
  and password-manager/RSS comments aligned with the implementation.

## 2026-12-20 — modern motion vocabulary across the shell

### Shared primitives (`ui/motion.py`)

- New `motion` module wraps `prefs.reduced_motion_enabled` /
  `motion_duration_ms` with small helpers every screen can reuse: `flight`
  (QVariantAnimation that also runs its end state synchronously under
  Reduced motion), `scroll_to` (eased scroll-bar glide), `pulse_property`
  (one-frame QSS `[pulse="true"]` flash cleared by a widget-parented
  receiver), `pop` (painted `_motion_scale` press), `rise` (popup drop-in),
  `reveal_step` (eased character reveal) and `fade_in_widget` (paint-only
  snapshot fade — never a `QGraphicsOpacityEffect`). Under Reduce every
  helper settles instantly and clears its state.

### Where it shows

- **Workspace changes.** `AppShell.switch_workspace` now slides the incoming
  page 14px from the direction of travel (+6px rise) via a small
  `_PageSlideReceiver` parented to the shell; the status pill pulses once and
  the open insights rail flashes when the workspace changes; the browser page
  stays untouched because its surface is composited by the engine.
- **Status strip.** `_flash_status` reveals its line with an eased character
  reveal (`reveal_step`) over the `standard` token and pulses `#StatusPill`
  (new QSS `[pulse="true"]` accents on `#StatusPill`, `#Chip`, `#SettingsTab`).
- **Feature finder.** The omnibar results list drops in with `motion.rise`.
- **Theme studio.** `ThemeCard` animates hover lift (painted `_hover_t`) and
  pops on select; `ThemePreviewStage` cross-fades token colours and the
  thumbnail between themes (outgoing light fades over the incoming palette,
  `_blend_tokens`), settling to the plain palette.
- **Settings.** Section tabs glide the scroll back to top and pulse the
  chosen tab; choosing a gallery theme pops its card.
- **Personal Calendar.** `MeiMonthCalendar` glides the selected-day disk
  between cells, redraws the number on top in light ink, and eases a 14px
  month flip when the month changes.
- **Focus ribbon.** `FocusHeatmap.refresh` runs a one-shot staggered weekly
  rise plus a breathing ring on "today" (timer runs ~0.9 s then stops; idle
  cost zero).
- **Toast & press feedback.** `_Toast` glides out and fades on expiry;
  `#PrimaryButton`, `#GhostButton`, `#QuietButton`, `#DangerButton`,
  `#TopAccentButton` gained `:pressed` states (accent wash / 1px press shift,
  no `TEXT_ON_ACCENT` backgrounds).

### Tests

- New `tests/test_motion_primitives.py` (7 tests): reduced-motion synchronous
  settle, monotone reveal, flight end value, pulse flash and clear,
  preview crossfade non-destructive, calendar selection glide landing, heatmap
  entrance settling to the plain ribbon.
- Motion-adjacent suites pass (93 passed incl. subtests); full suite: 3567
  passed, 56 skipped, 1665 subtests passed; ruff F-gate, engine security gate
  and JS gates (`tests/js` 4/4; `web_support/link` 32/32) pass.

## 2026-12-20 — section pages rebuilt in the Quiet Table editorial grammar

### One header, one grammar across every section

- **Editorial page headers everywhere.** `components.page_header` is now a quiet
  masthead: optional uppercase kicker, serif title (26px, no decorative glyph),
  a one-line deck, an optional right-hand trailing action and a hairline rule
  (`#PageRule`). Home, Library, History, Settings, AI, Overview and every
  Personal page (Notes, Plan, Tasks, Review, Calendar, Boards, Files, Sites) use
  it through `components.masthead`; the old `HeroCard` wrappers are gone.
- **Cards and boxes gave way to hairline rules.** `#DeskPanel` (Home), `#HomeNotePanel`,
  `#HomeReflection`, `#AISide`, `#AIEmptyState`, `#LedgerPanel`, `#EmptyState`
  and `#LedgerList/#TaskList/#SiteList/#AgendaList` are transparent, borderless
  and open; `section_header` supplies title + deck + hairline. One accent CTA per
  screen stays (`Review N due cards`, `Add task`, `Add site`, `Add note`, …).
- **Personal hub is one column, not two.** The second sidebar is gone: `#PersonalNav`
  is a single horizontal tab bar (`#PersonalTab` underline tabs with wrapping
  `FlowLayout`, brand + hint on the left, `Save session` / `Set root…` on the
  right) whose height tracks its own wrapped lines.
- **Ledger rows.** New `LedgerRowDelegate` (kind column, title, detail, meta,
  day headers) and `LedgerList` power Library and History; History kinds are human
  labels (`Browser visits`, `Focused study`, …) with the raw key kept as item data.
  `_activity_item` cleans markdown/heading noise from titles and details.
- **Personal widgets.** `TaskRowDelegate` (tick zone, Done · N divider, struck
  done rows), `SiteRowDelegate` (monogram + host), `FileRowDelegate` and a painted
  Monday-first `MeiMonthCalendar` (dot marks, keyboard ±1/±7/PgUp/PgDn) replace
  the stock lists and `QCalendarWidget` look.

### Page-by-page

- **Settings.** Underline category tabs (`Appearance`, `Account & privacy`,
  `Sync & devices`, `Tools & maintenance`), editorial header with trailing
  profile badge, warnings and hints without glyphs, mnemonics doubled where a
  literal `&` is needed.
- **Home.** Masthead condensed; desk blocks hug their content (`Due` no longer
  draws an empty list under the accent button, `Customize home` moved under the
  desk, margin cards pinned to their own heights so `week and recent activity`
  is no longer clipped); agenda rows show when-first time without `[Planner]`
  prefixes or ⚠ markers; brief/reflection/desk copy simplified, no emoji glyphs.
- **AI, Library, History.** Condensed header copy; panels keep their names
  (`Sessions`, `The thread`, `Sources`, `Starter prompts`) without duplicate
  kickers; empty states are one calm sentence with a small illustration.
- **Personal pages.** Tasks get a quick-add bar + bucket chips mirroring the
  hidden compat combo; Review gets an open toolbar, 3px progress, centred card
  and a hidden-until-flip grade bar; Calendar gets the month grid + agenda list
  with ICS import/export moved into the overflow menu; Notes, Planner, Boards,
  Files and Sites follow the same rhythm (kicker, trailing actions, ledger or
  canvas, quiet empty states). Planner zero-count parts are omitted, study-line
  plurals fixed, link counts say `N link(s)` without glyphs.
- **Copy pass.** Removed emoji/glyphs from user-facing strings (▶, ✓, ☕, 🗑, 🔗,
  ○, ⚠, ☰) in Home, Planner, Notes, Review, Focus heatmap, `study_flow`,
  `desk_service`, the Study session dialog and the shell status line; fixed
  singular/plural in `study_flow`, Review nav badge, Onboarding cards message and
  the session merge button version mnemonic (`Open && merge`).

### Tests

- New `tests/test_ui_polish_consistency.py` cases: editorial header contract,
  no `HeroCard`, friendly mnemonics, horizontal Personal tab bar without the old
  sidebar, task tick completes + `Done · 1` divider, `MeiMonthCalendar` paint and
  keyboard navigation, ledger columns + human History kinds, desk due block hugs
  content / margin cards keep their heights.
- Updated copies asserted by `test_desk`, `test_study_flow`,
  `test_study_flow_surfaces`, `test_study_loop_ui`, `test_weekly_review`.
- Full suite: 3560 passed, 56 skipped, 1665 subtests passed; ruff F-gate, engine
  security gate and JS tests (`tests/js` 4/4; `web_support/link` 32/32) pass.

## 2026-12-20 — art-directed themes, painted atmospheres and theme studio

### Themes are more than flat colour swaps

- **Each palette gained a shelf and a mood.** `theme_data` now maps every theme
  (outside the 24-key `PALETTES` contract) to a picker group (`cafe` / `art`) and
  an atmosphere mood (`paper`, `lamp`, `blossom`, `dawn`, `botanical`, `ocean`,
  `forest`, `ember`, `rain`, `mist`, `aurora`, `neon`, `midnight`, `terminal`,
  `sunset`, `studio`) with helper accessors (`theme_group`, `theme_mood`,
  `theme_title`, `theme_tagline`, `theme_is_flat`). `THEME_MOOD_LABELS` names the
  light in the preview caption.
- **Derived atmosphere tokens.** `_derive_semantics` adds hex tokens `ATMOS_A/B/C`
  (canvas wash), `ATMOS_TOP_A/B` (top bar), `ATMOS_RAIL_A/B` (navigation rail) and
  `ATMOS_HERO_A/B` (hero card), all blended from the palette's own accent/clay and
  surfaces (including the profile accent). `_readable_atmos` automatically fades a
  tint back toward its base until text/muted/clay/accent-hover stay at `>= 4.5:1`,
  so decoration never costs readability. Studio grades (`monochrome-pro`,
  `high-contrast`) stay completely flat; `midnight-amoled` keeps a true-black canvas.
  `CLAY` and `TEXT_MUTED` target 5.0:1 to leave headroom for the washes.
- **Painted atmosphere engine (`ui/theme_art.py`).** `paint_atmosphere` draws a quiet
  diagonal tonal wash plus a deterministic, low-contrast mood motif (paper fibres,
  lamp pool + vignette, falling petals, dawn arc, botanical stems/leaves, tide lines,
  forest shafts, ember sparks, rain streaks, mist blooms, aurora ribbons + stars,
  neon horizon grid, AMOLED stars, phosphor scanlines, dusk haze; studio is flat).
  `paint_theme_thumbnail` paints a miniature Mei window (top bar, rail, masthead,
  hero card, chart + list cards) from the real tokens; at preview sizes it renders
  actual typography and controls.
- **Atmosphere reaches the real chrome.** `AtmospherePane` backs Home and Settings
  scroll content (`HomeScrollContent`, `SettingsContent`), refreshing on `refresh()`
  and resolving the profile's auto day/night theme + accent. `main_qss` paints the
  atmosphere wash on `#ShellTopBar`, `#LeftRail/#Sidebar`, `#HeroCard` and browser
  `#TopBar` using the new tokens. The new-tab page takes `ATMOS_A/B/C`, a fixed
  diagonal gradient and a mood class with per-mood CSS (lamp glow, petals, aurora,
  neon horizon, scanlines, hidden for paper/studio/midnight).

### Rebuilt theme changing UI

- **Settings theme studio.** `cmb_theme` remains as the hidden state holder
  (existing round-trip/draft paths untouched) while the Interface card now hosts a
  live `ThemePreviewStage` (large painted preview + title/tagline/mood caption) and a
  responsive `ThemeGallery` (painted preview cards, name + tagline, selected badge,
  hover preview, keyboard activation, shelf filters All / Café & weather / Art
  editions). Accent changes repaint the gallery and stage; selecting a card updates
  the combo and preview. Gallery layouts use `SetNoConstraint` + a single-card width
  hint so the Settings scroll area still shrinks cleanly (no overflow at 900px).
- **Onboarding theme cards reuse the shared painter** (`theme_art.paint_theme_thumbnail`),
  so day-one previews show the same wash, motifs and shell layout as Settings.
- **`/theme` with no argument opens a themed `ThemePickerDialog`** (live preview +
  gallery, Apply/Cancel) instead of a plain text message box; `/theme <name>` still
  applies instantly and unknown names list themes grouped by shelf. The picker is
  also usable by other callers via `theme_art.pick_theme`.

### Tests & docs

- New `tests/test_theme_atmosphere.py` (17 tests): metadata coverage, hex/low-contrast
  tokens, unchanged 24-key palette contract, accent following, flat studio/black
  AMOLED, text contrast on every atmosphere surface, QSS gradients, deterministic
  painter output for every mood/palette, Home/Settings/onboarding/picker/new-tab
  integration and gallery reflow.
- Full suite: 3554 passed, 56 skipped, 1665 subtests passed; ruff F-gate, engine
  security gate and JS tests (`tests/js` 4/4; `web_support/link` 32/32) pass.
  `tools/ui_audit.py`: 60 screenshots, 0 overflow warnings.

## 2026-12-20 — UI polish, layout reflow and asset consistency pass

### Theme & assets

- **One forced-dark web style.** The profile DocumentReady script (`lite-forced-dark`,
  neutral colours) and the runtime `_dark_mode_js` (`lite-dark-mode`, hard-coded warm
  colours) used to apply at the same time, and `ensure_forced_dark_script` returned
  early when a script existed so it never picked up a new theme. `browser_page.build_forced_dark_js(enabled, tokens)`
  now takes palette-derived tokens from `forced_dark_tokens(base_dir)` (current theme's
  night sibling, or Midnight Mocha for light-only art themes, sanitised hex only); the
  profile script is replaced when its source changes; `_dark_mode_js` delegates to the
  same builder; the host skip list and `prefers-color-scheme` guard live in one place;
  both legacy and new style ids are cleaned up. `_sync_dark_web_with_theme` re-applies
  when forced-dark is active so a palette switch reaches open tabs. (`browser/browser_page.py`,
  `ui/main_window/window_nav_mixins.py`, `ui/main_window/window_webtools_mixins.py`)
- **Dialogs follow the theme.** Removed the hard-coded dark-blue `QCheckBox` override in
  `show_privacy_dialog` so the themed dialog QSS applies. Data Management tab pages are
  built as `QWidget` instead of embedded `QDialog`s. (`ui/dialogs/profiles_privacy.py`,
  `ui/dialogs/data_management.py`)
- **Painted glyphs follow the palette.** Tab close hover uses the `DANGER` token; the URL
  clear cross and the omnibar search glyph resolve their colour from the active palette
  and repaint on theme changes. (`browser/tab_manager.py`, `ui/main_window/window_topbar.py`,
  `ui/app_shell.py`)
- **One app-icon resolver everywhere.** `icons.app_icon()` (`app_icon_path` with
  `sys._MEIPASS` first) is used by main, shell, browser, AI, Personal windows and the
  tray, keeping a non-null existing icon as fallback. The unreferenced root screenshots
  moved to `docs/reports/ui-review/`. (`ui/icons.py`, `main.py`, `ui/app_shell.py`,
  `ui/ai_window.py`, `ui/personal_window.py`, `ui/main_window/window.py`, `ui/tray.py`)

### Layout & responsiveness

- **AI workspace compact layout hit the wrong splitter.** `findChild(QSplitter)` returned
  the two-section hero splitter, so the three-column sizing and `setCollapsible(2, ...)`
  targeted it (Qt logged `QSplitter::setCollapsible: Index 2 out of range`). It now uses
  `_ai_body_split` directly. (`ui/ai_window.py`)
- **Settings overflow fixed.** Long-item combos can shrink, long checkbox labels became
  a short title plus a wrapped muted hint, and the sync endpoint label wraps. The
  `tools/ui_audit.py` run now reports 60 screenshots, 0 overflow warnings (previously
  settings +224/+234/+478 px and plan +91/+377 px at 1600/1200/900). (`ui/shell/settings_page.py`)
- **Weekly Plan is responsive.** The seven day cards reflow through 7/4/3/2/1 balanced
  grid columns and the quick-add form switches to two rows when narrow; nothing is hidden
  or clipped at 900px. (`ui/personal_planner.py`, `ui/personal_window.py`)

### Tests

- New `tests/test_ui_polish_consistency.py` (forced-dark tokens/JS/script refresh,
  themed privacy dialog, shared icon helper, tab close token, settings shrink, planner
  reflow) plus an AI body-splitter regression in `tests/test_ai_workspace_state.py`.
- Full suite: 3537 passed, 56 skipped, 1665 subtests passed; ruff F-gate, engine
  security gate and JS tests pass. `tools/ui_audit.py`: 60 screenshots, 0 overflow.

## 2026-12-20 — optimization and bug-fix pass

### Security

- **Safe Vault dialog rejects escaping names.** `new_folder` / `new_note` validate the
  typed name with `safe_child_path` (no `..`, separators or drive letters), and
  `delete_selected` refuses any path outside the vault root. Previously a typed `..`
  reached `shutil.rmtree` on the parent directory. (`ui/vault_ui.py`)
- **RSS feeds are untrusted XML.** `_parse_entries` refuses any DTD/entity declaration
  before parsing (entity-expansion / XML-bomb defence), `_fetch` accepts only
  `http`/`https` URLs and reads at most 1 MiB. (`services/rss_service.py`)
- **Read paths lock the damaged-store map.** `storage_utils.read_json` and
  `damaged_paths()` now mutate/read `_DAMAGED_PATHS` / `_DAMAGE_FAILURES` under the
  existing `_WRITE_LOCK`, matching `write_json`. (`core/storage_utils.py`)

### Reliability

- **Recently-closed helpers no longer clobber the other window's tabs.** They used to
  load the whole session state, mutate `recently_closed` and save the whole (stale)
  state back, which duplicated/mislabeled the primary/secondary window tabs. New
  `prefs.session_recently_closed_update(base_dir, transition)` mutates only that field
  inside the profile lock. (`core/prefs.py`, `ui/main_window/window_session_mixins.py`)
- **Extension-bridge ZIP import no longer hides budget errors.** The fallback loop only
  skips on UTF-8/JSON decode failures; a member past the size/expansion budget or a
  corrupt member aborts the import. Malformed `workspace.json` now raises a clear
  `ValueError`. (`services/extension_bridge.py`)
- **Shared in-memory caches are thread-safe.** Added per-cache RLocks for the prefs
  cache, `life_service._load_cache`, `retriever._CACHE`, `ai_service._index_signature_cache`,
  `personal_service._cache`, `study_flow._flow_cache` and `app_paths._chain_manifest_cache`.
  The `_index_signature_cache` annotation was corrected to its 3-tuple shape.
- **Test tooling warning fixed**: raw docstring in `tools/benchmark_data_integrity.py`.

### Performance

- **Scalar pref getters no longer deep-copy the whole prefs tree.**
  `prefs._prefs_value` reads the cached dict and only deep-copies mutable containers;
  48 single-key getters switched to it. `get_pref` is ~27x faster on a 200-key profile
  (5000 calls: ~9.4 s -> ~0.35 s). (`core/prefs.py`)

### Tests

- Regression tests added for each fix (vault traversal, session slot preservation,
  RSS DTD/scheme refusal, ZIP budget propagation, concurrent prefs reads/writes).
- Full suite: 3527 passed, 56 skipped, 1665 subtests passed; ruff F-gate and
  `tools/check_engine_security.py` pass. JS tests (`tests/js`, `web_support/link/tests`)
  pass. pyright was not run locally (not installed); modified core/services files stay
  within the existing CI include list.

## 2026-11-14 — engineering overhaul (uncommitted)

### Security / privacy

- **Private downloads no longer persist.** `handle_download_request` takes a per-profile
  `private` flag; `_record_download` skips the download list and activity history for OTR
  profiles; `_finalize_download(persisted=False)` still releases the hibernation pause.
  (`window_tools.py`, `window.py`, `tab_manager.py`)
- **Cookie policy applies to every profile**, including incognito and profiles created
  after startup. (`window.py`, `tab_manager.py`)
- **Client Hints are sign-in-only.** Removed the registrable-domain allowlist; the check is
  now `engine_identity.is_sign_in_host`. (`adblock.py`)
- **Challenge whitelist narrowed**: `challenges.cloudflare.com`,
  `client-api.arkoselabs.com`, explicit hCaptcha asset hosts. (`adblock.py`)
- **Dead "strict Referer" control removed** and replaced with a factual statement; the
  stored preference is still read for backward compatibility. (`profiles_privacy.py`,
  `prefs.py`, `adblock.py`)
- **Dependency floor raised** to `cryptography>=48.0.1` (pip-audit advisories);
  requirements, pyproject and CI updated.
- **EasyList `@@` exceptions implemented**: `load_filter_file` returns blocked+allowed;
  exceptions win over built-in and subscription rules. (`adblock.py`)

### Reliability

- **Download records now carry MIME, declared/received bytes and start/finish timestamps**;
  terminal time is stamped once; unknown/negative counters clamp to 0.
  (`download_mgr.py`, `window_tools.py`)
- **Download hibernation counter decrements exactly once**, in a `finally`, so a persistence
  error cannot leave hibernation disabled. (`window_tools.py`, `window.py`)
- **Order-dependent test fixed**: `test_adblock_subscriptions.py` imports
  `unittest.mock` explicitly.

### Testing

- New suite `tests/test_hardening_2026.py` (27 tests incl. a Hypothesis property test).
- CI installs `hypothesis`; dev extra updated.

### Documentation

- `AGENTS.md` and the full `.ai/` knowledge base (architecture, security, testing, memory,
  ADRs) added.
- `MEI_ENGINEERING_OVERHAUL_REPORT.md` records the audit, dispositions and evidence.

### Not changed

Engine pin, storage formats, backups, vault format, proxy startup behaviour, AI pipeline.
No commit, push or release was performed.

## 2026-11-14 — second pass: F-24 and client bridges

### Removed (security)

- **Page-context credential capture removed.** `CAPTURE_INSTALL_SCRIPT`,
  `READ_CAPTURED_SCRIPT`, the profile injection and the save-password bar are gone. The
  script ran in `MainWorld` and wrote plaintext credentials into `sessionStorage`, which
  any page script could read. Autofill, vault encryption, manual entries and the
  master-password flow are unchanged; automatic save-on-login is suspended until an
  isolated-world bridge exists (ADR-0006).

### Reviewed (no code change)

- **Android bridge**: bearer token via DPAPI, constant-time compare, loopback default,
  private/link-local-only in LAN mode, rate limits, body caps, content-type enforcement,
  traversal guards, generic errors, extension-only CORS. Open: plaintext HTTP, no device
  identity/revocation, no replay protection (F-35).
- **Extension import bridge**: MV3 CSP, local-only token storage, no ambient content
  scripts, pairing parser mirrored with the desktop, member size caps. Open: broad host
  permissions (F-36), no total-uncompressed cap in ZIP import (F-37).
- **Remaining MainWorld scripts** (dark mode, highlight, WebGL, userscripts): accepted by
  design; they hold no secrets (F-38).

### Tests

- `TestPasswordCaptureRemoved` (2 tests) pins the removal and autofill scope.

## ADR index

- ADR-0001 — Private downloads inherit the privacy context.
- ADR-0002 — Client Hints restricted to sign-in origins.
- ADR-0003 — Remove the unenforceable strict-referrer control.
- ADR-0004 — EasyList exception rules with allow-over-block precedence.
- ADR-0005 — Cookie policy installed per profile.
- ADR-0006 — Suspend credential capture until an isolated bridge exists.
- ADR-0010 — RSS feeds are untrusted XML and http(s)-only network input.
