<div align="center">

# Mei

**A browser, a research desk and a study workspace in one window.**

Read a page, keep what matters, turn it into notes, a plan and flashcards — without
exporting your work into four other applications.

[![CI](https://github.com/Annguyen0410/Mei/actions/workflows/ci.yml/badge.svg)](https://github.com/Annguyen0410/Mei/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Annguyen0410/Mei?include_prereleases&sort=semver&label=release)](https://github.com/Annguyen0410/Mei/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-5F6E55)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-302D27)
![Engine](https://img.shields.io/badge/engine-QtWebEngine%206.140%20%C2%B7%20Chromium%20140-2F6F6B)

**[Website](https://annguyen0410.github.io/Mei/)** ·
**[Download](https://github.com/Annguyen0410/Mei/releases)** ·
**[Changelog](docs/CHANGELOG.md)** ·
**[User guide](docs/USER_GUIDE.md)**

<img src="website/public/shots/overview.png" alt="Mei home window: current work, due items and the next suggested step" width="880">

</div>

---

## What Mei is

Mei is a Windows desktop application built on Qt 6 and QtWebEngine. It is one
window with a browser on the left and the work that follows it on the right: save
the page to a research desk, leave a note on it, plan the week it belongs to, then
review it as flashcards.

Everything lives in a local profile. There is no account, no hosted storage and no
required network service — AI is opt-in, and the workspace is usable with every
network feature switched off.

<table>
<tr><td width="50%" valign="top">

**Browse with context**

Tabs, tab groups, split view, reader tools, downloads and incognito profiles, plus
optional web panels. A saved tab is a record you can link to, not a bookmark you
forget.

</td><td width="50%" valign="top">

**Keep the thread**

Research desks group the tabs, notes, tasks, saved pages and flashcards for one
question, and link the existing records instead of copying them.

</td></tr>
<tr><td valign="top">

**Plan and see what is next**

Home shows current work, due items and one suggested next step. The Weekly Plan
holds courses, deadlines and focus blocks; Calendar, Boards and Tasks are one
click away.

</td><td valign="top">

**Study what you kept**

Notes with wiki links, quick tasks and SM-2 spaced repetition. Quick Capture turns
the current page into a note, task, saved page or card in a single form.

</td></tr>
<tr><td valign="top">

**Ask about your own material**

Local retrieval, Ollama, llama.cpp or OpenRouter. Browser and research context are
separate opt-in switches, page content is treated as untrusted input, and
private-window content is excluded.

</td><td valign="top">

**Keep it yours**

Profile data stays on disk. The AI key, Google token cache, sync token, bridge
token and proxy password are protected with Windows DPAPI and are deliberately
left out of backups, sync and diagnostics.

</td></tr>
<tr><td valign="top">

**Annotate while you read**

Select text to copy, highlight, note, make a card or task, or save to the active
research desk. Highlights keep colors, tags and PDF page numbers in the profile,
and private windows save nothing.

</td><td valign="top">

**Agent with consent**

Ask the AI workspace to plan a browser task; review the bounded plan, then approve
it. Domain policy, opt-in control, action logs, Stop and Undo keep the agentic
browser layer reversible and transparent.

</td></tr>
</table>

## Download

| | |
|---|---|
| **Installer** | `MeiSetup.exe` — Start Menu entry and uninstaller (no desktop icon) |
| **Portable** | `Mei.exe` — one self-contained file; the local web workspaces are embedded inside it, so there is no folder to extract beside it |
| **Updates** | Installed copies read `releases/latest/download/update.json`; updates replace `Mei.exe` and refresh the mirrored site bundle in `%LOCALAPPDATA%\Mei\runtime_data\web_support`, keeping the profile intact |

Download from **[GitHub Releases](https://github.com/Annguyen0410/Mei/releases)**.
Every release is a clean build: no developer profile, notes, history, browser data or
local settings are packaged. A new user starts with an empty profile under
`%LOCALAPPDATA%\Mei\runtime_data` (outside the installation folder), so installing,
updating or uninstalling the app never deletes notes, tasks, cards or the vault.
Back the profile up before moving to another machine — see
[Data Management](docs/audit/MEI_DATA_MANAGEMENT_GUIDE.md).

### What is new in 1.3.3.0

- **Local extension runtime v1.8:** open the simplified Extensions manager from
  the topbar custom puzzle-piece icon (or Mei Hub → Extensions & userscripts, or
  Control → Data, sync & extensions → Extensions): one **Install
  extension…** button (Load unpacked folder / Install .crx), simple on/off
  toggles that apply immediately, visible Open popup / Options / Remove
  buttons, and a separate Userscripts section. Extensions can install an
  unpacked MV3 folder or a local `.crx` (the container is unpacked; its
  signature is not verified), with an options page, action popup, isolated
  content scripts, token-gated `chrome.storage.local` (plus a local-only
  `storage.sync` alias), read-only current-tab `chrome.tabs.query`/`getCurrent`,
  `chrome.i18n`, static `declarativeNetRequest` rulesets, runtime
  `updateEnabledRulesets`, and `getDynamicRules`/`updateDynamicRules` wired
  into the adblocker. Chrome Web Store installation, service workers,
  `webRequest` and full MV3 still do not run — Mei says so in the Extensions
  dialog and docs.
- **Faster startup:** cached bundled-site roots, no synchronous history IPC
  during in-flight loads, and the application event filter installs after
  first paint (offscreen AppShell construction 2.39 s → 1.03 s in the dev
  profile probe).
- **Mei Hub (one organized place):** the shell **☰ Hub** button, **F1** and the
  Control menu open a single window with six numbered sections (**Browse & tabs**,
  **Read & capture**, **Privacy & network**, **Data, account & sync**,
  **Extensions & tools**, **Workspaces, settings & help**) plus the searchable
  feature/shortcut/command reference. Every **Open** row resolves to a real
  method or dialog; Settings categories now keep related cards together and
  accept direct jumps from the Hub. Section pages are built lazily; the toolbar
  shows an icon-only green/red lock (plus an HTTP warning strip) instead of a
  Secure text box, and search providers moved to Settings → Appearance.
- **Inline translate (default target: English):** Page → Translate translates the page's visible text in
  place (restore available), and selection translation works from the selection
  bubble. Text is sent to Google's public endpoint after a once-per-profile
  consent; private tabs never save consent. No offline model.
- **Media mini-player & PDF:** native HTML5 PiP is unavailable in this engine,
  so an always-on-top mini-player controls the audible tab (play/pause, seek,
  ±10 s, mute). Fullscreen restores the previous window state; Page → **Open
  current PDF in system viewer** hands PDFs to the OS viewer (no bundled QtPdf).
- **Vertical tabs/accessibility:** Ctrl+Alt+T focuses the vertical tab desk;
  toolbar/tab accessible names expanded.
- **Optional LAN bridge TLS (`MEI2`):** Settings → Mobile Bridge can serve the
  LAN bridge over TLS 1.2+ with a self-signed P-256 certificate and
  `MEI2|host|port|token|pin` pairing codes. Android must verify the SPKI pin;
  the extension v1.7 stores the pin and uses HTTPS but browser `fetch` cannot
  custom-pin, so it needs the certificate trusted by the OS/browser.
- **Adblock:** bounded safe regex, `$removeparam` and `$badfilter` added;
  scriptlets/`$redirect`/`$csp` remain unsupported.
- **Folder auto-sync:** optional 1–240 min background interval for the existing
  local-folder three-way sync (not realtime cloud sync).
- **Evidence tools:** `tools/site_matrix.py`, `tools/soak_probe.py`,
  `tools/memory_compare.py`, `tools/auth_diagnostics.py`; see
  `docs/COMPATIBILITY_TESTING.md` for runs and honest limits.
- **Still open honestly:** no Chrome Web Store/full MV3, no Widevine/PlayReady
  or H.264/AAC bundling (external-browser handoff), native PiP unavailable, no
  real-account Google sign-in/passkey ceremony proven, no realtime cloud sync
  or official mobile browser, WPT and 8–72 h soak not run.

### What is new in 1.3.2.0

- **Compact top bar by default:** the shell now opens at its single-row 68 px
  height instead of starting oversized (93 px) and shrinking only after a
  collapse/expand round trip. Collapsing shows a slim 36 px strip with the
  expand chip compactly at the right edge; expanding restores the exact same
  frame, and the navigation-rail toggle frame is unchanged by collapse/expand.
- **Sanzo Wada café shelf:** 12 new papers inspired by Sanzo Wada's *A
  Dictionary of Color Combinations* (Nadeshiko Milk, Asagi Cream, Kuchiba Table,
  Shu Tea Room, Fuji Mist, Hinoki Cup, Uguisu Pour, Sumi Night, Kon Indigo,
  Murasaki Lounge, Touhi Ember, Rikyu Night) join the café and art shelves — 47
  themes across three shelves, each with day/night siblings where paired.
- **Redesigned Theme & atmosphere studio:** a dedicated paper-toned studio card
  with an atmosphere eyebrow, paper-count badge, clickable accent-wash dots,
  a larger live preview showing the theme's title, mood chips, Wada-style
  colour-combination swatches and text-contrast readout, shelf notes with
  tooltips, a **Surprise me** shuffle, and combination strips on every theme
  card.
- **Regression tests:** compact default top bar and stable collapse/expand
  frame (`tests/test_cafe_layout_icon.py`), Wada palette contracts, painted
  combination strips, shelf filtering and studio wiring
  (`tests/test_theme_wada_studio.py`), plus updated contrast/matrix/atmosphere
  gates for all 47 themes.

The 1.3.1.3 features remain:

### What was new in 1.3.1.3

- **Illustrated cup logo:** the icon is the quiet-table coffee cup — sage
  porcelain, terracotta coffee, pale steam and two coral steam strokes — on a
  cream tile for light theme (`icon.png` / `icon.ico`) and an espresso tile for
  dark theme (`icon-dark.png` / `icon-dark.ico`).
- **Theme-aware mark:** the top-bar mark, new-tab header, window, tray and
  taskbar icon switch between the light and dark cup artwork when the resolved
  theme flips between day and night. The shell tagline is now **The Quiet
  Place**.
- **Packaging:** both icon variants and the shared transparent brand cut-outs
  are bundled in `Mei.exe`; the website icon, preview sheet, user guide and
  capability map use the new logo.

The 1.3.1.2 features remain:

### What was new in 1.3.1.2

- **Minimal logo at the time:** the icon became a deep espresso rounded tile
  with a bold cream **M** monogram and a small gold coffee bean; it has been
  replaced in 1.3.1.3 by the illustrated cup logo.
- **Self-contained portable build:** the public `web_support` sites are embedded
  inside `Mei.exe` and mirrored once to
  `%LOCALAPPDATA%\Mei\runtime_data\web_support` on first launch. A download is
  just `Mei.exe`; no `web_support` folder is created or needed beside it, and
  installed site updates live in the profile data root.
- **Cleaner installer:** `MeiSetup.exe` copies only `Mei.exe`, removes any old
  `{app}\web_support` folder on upgrade, and no longer creates a desktop icon.
- **Regression tests:** frozen data-root resolution and version-marked mirror,
  update-script target paths, bundled-spec/archive verification, build-script
  staging order and installer checks.

The 1.3.1.1 features remain:

### What was new in 1.3.1.1

- **Taskbar icon fixed for real:** Explorer could ask for the window icon while
  the first deferred stylesheet polish was blocking the UI thread and cache Qt's
  generic placeholder. Mei now re-publishes fresh `HICON` handles via
  `WM_SETICON` after the initial shell refresh settles (with a Qt fallback), and
  bundles `icon.ico` in the one-file build. The Windows taskbar button now shows
  the caramel/espresso coffee cup.
- **Wording sweep:** the passcode dialog for the gated AI workspace says
  **Open Ask AI** (not "Open Ai"), the status strip uses friendly workspace
  names such as "Workspace: Ask AI", and the passcode setup copy reads
  "Personal / Ask AI". The Settings pairing QR is also cached instead of being
  regenerated on every shell refresh.
- **Regression tests:** native icon republish + fallback, deferred-init order,
  passcode prompt titles and friendly workspace status labels in
  `tests/test_cafe_layout_icon.py`.

The 1.3.1.0 features remain:

### What was new in 1.3.1.0

- **Quiet Café layout:** the shell is simpler and airier without removing any
  workspace or control. The navigation rail is a slim 158 px menu with no repeated
  brand and no uppercase section headings, marked by one slim gold indicator. The
  top bar and omnibar have more room, the browser tab desk is flat paper instead
  of a second tan rail, and Home, Settings, History, Library and AI use generous
  café-table margins.
- **Taskbar icon fixed:** the pale old tile vanished at 16–32 px on a light
  Windows taskbar. The new icon is a high-contrast caramel/espresso rounded tile
  with a cream cup, shipped in nine ICO sizes and pre-scaled `QIcon` pixmaps for
  16–256 px. The Windows AppUserModelID (`Mei.Desktop`) is registered before
  `QApplication`, so Explorer shows and groups Mei under its own icon from the
  first frame. Regression test added in `tests/test_cafe_layout_icon.py`.

The 1.3.0.1 and 1.3.0.0 features remain:

### What was new in 1.3.0.1

- **Command palette / feature finder row clipping fixed:** the shell stylesheet
  cascaded into the palette and its item padding squeezed every custom row widget
  to ~3 px, cutting labels into strips. `#FeaturePopupList::item` now has zero
  padding/margin in both shell and dialog stylesheets while the shared row widget
  owns its padding and minimum height (29 px rows). Regression test added in
  `tests/test_lean_workspace_motion.py`.

The 1.3.0.0 features remain:

### What was new in 1.3.0.0

- **Lean Workspace + Motion System:** one calm shell with fewer competing boxes.
  The browser Copilot keeps Key points, Study set and Agent visible and tucks
  Digest tabs, Offline and Memory behind a **More** menu — every action remains a
  real button with the same handler.
- **Global command palette (`Ctrl+Shift+P`):** search workspaces, Personal pages,
  sites, slash commands, shell quick actions, notes, tasks, cards and saved pages
  from anywhere; arrow keys navigate, Enter runs, Esc closes. `Ctrl+K` still jumps
  to the omnibar. Quick actions include Focus mode, rail/insights toggles, Quick
  capture, Reading Memory, Highlights, Study Builder, tab digest, hotkeys and Help.
- **Focus mode (`F10` / `Esc`):** hides the top bar, rail, companion rail, status
  strip and browser chrome (including the AI dock) for one clean workspace, then
  restores exactly what was visible before. A small exit pill keeps Focus mode
  mouse-accessible.
- **Motion upgrades:** new `fast`/`slow` duration tokens and `motion.fade_window`;
  the command palette fades in, the AI dock slides in/out, Personal Hub pages rise
  6 px, and the Focus exit pill rises and pulses. Reduced Motion settles every new
  animation synchronously and leaves no timers or stuck offsets behind.
- **Regression coverage:** `tests/test_lean_workspace_motion.py` verifies the palette
  registry/dispatch, Focus mode restore, Zen idempotence, AI dock sizing and the new
  motion primitives. See [`docs/CHANGELOG.md`](docs/CHANGELOG.md) for full 1.3.0.0
  notes.

The 1.2.0.1 crash fix and 1.2.0.0 features remain:

- **Startup crash fixed:** a duplicate `_track_reading_progress` method across two
  main-window mixins made the 4-second reading-progress timer call the
  `on_load_finished` variant without its required `browser` argument. The resulting
  `TypeError` aborted PyQt6 a few seconds after the first page loaded. The duplicate
  method is removed and both timer and page-load tracking now use the unified,
  private-tab-safe implementation with an optional browser argument.

- **Mei Copilot in the browser:** the docked page-aware sidebar is now a full action
  panel — **Key points**, **Study set**, **Agent**, **Digest tabs**, **Offline** and
  **Memory** — plus a live local-memory status line for the current page. Key points
  and Digest tabs run entirely on-device with deterministic rules and need no AI
  provider, API key or network call.
- **Local Reading Memory:** Mei can keep a bounded, private full-text memory of
  regular pages you read (`reading_memory.json` + `reading_memory/`) and search the
  content of your browsing offline from Library or **Library → Memory**. Private
  tabs never write; password pages and sensitive URLs (login/auth/checkout, token
  query parameters, URLs with credentials) are skipped; form values are never read;
  you can pause memory, forget one page, forget a site, or clear everything. Storage
  is capped at 500 pages and 60,000 characters per page.
- **Multi-tab research digests:** combine several open tabs into one offline
  Markdown digest with extractive key points and source links, then copy it, save it
  to **Notes → Research**, or send it to **Study Builder**. Private tabs are excluded
  and hibernated tabs are skipped.
- **Page key points to notes:** one click distills the current page into a
  `Clippings` note; password pages are skipped, and private tabs preview points in
  the sidebar without saving anything.
- **Regression tests:** `tests/test_reading_memory.py` and
  `tests/test_browser_digest.py` cover the new services, privacy rules, storage
  bounds, dialogs, and Copilot actions. See
  [`docs/CHANGELOG.md`](docs/CHANGELOG.md) for full 1.2.0.1 notes.

### What was new in 1.1.0.0

- **Agentic browser control:** AI workspace → **Control browser** plans navigate,
  tab, click, fill, scroll, extract, save and wait actions, requires approval,
  honors per-profile domain policy, blocks credential fields and private tabs,
  logs actions with redacted values, and supports Stop and Undo.
- **Highlights, Study Builder and Study Packs:** persistent selection-bubble
  highlights/notes/desk saves, an approval-queue Study Builder for cards, quiz,
  outline and plan, and selective versioned `.meipack` export/import with optional
  AES-256-GCM encryption and merge choices.
- **Offline reading and review insights:** atomic offline page snapshots, reading
  progress, snapshot full-text search, optional FSRS with forecast/heatmap/leech
  insights, Student/Research/Language Starter Packs in onboarding, and local
  Windows OCR from the global `Ctrl+Alt+M` Quick Capture dialog.
- See [`docs/CHANGELOG.md`](docs/CHANGELOG.md) for the full 1.1.0.0 notes and the
  earlier releases.

### What was new in 1.0.5.1

- **Automatic, loop-free updates:** startup checks download, verify and install
  new builds automatically instead of prompting every launch. The swap script
  waits for PyInstaller's onefile parent process and executable lock before
  replacing `Mei.exe`, so updates no longer roll back forever.
- **Persistent `web_support` updates and cleanup:** site bundles update beside
  the executable (never inside throwaway `_MEIPASS`), backups are restored on a
  failed swap and removed after a healthy start, and cached verified packages
  are reused on retries. Stale updater temp folders are cleaned automatically.
- See [`docs/CHANGELOG.md`](docs/CHANGELOG.md) for the full 1.0.5.1 notes and the
  1.0.5.0 release below.

### What was new in 1.0.5.0

- **Faster startup:** cached palettes/QSS, one-read theme preferences and
  stylesheet deduplication cut fresh-profile startup to about 1.9 s in offscreen
  measurements (previously about 2.5–3.5 s).
- **Clean commercial builds:** [`tools/build_release.py`](tools/build_release.py)
  builds through `Mei.spec`, validates all UI assets and public `web_support`
  files, rejects packaged profile/local data, and runs the frozen smoke test in
  an isolated data root. The GitHub release workflow uses this same builder.
- **Stability and safety repairs:** Weekly Plan selection survives clicks and
  completion refreshes, Calendar month navigation keeps one selected date,
  Reduced Motion settles without lingering timers, per-profile theme context is
  preserved, RSS XML parsing is hardened and retains its last good cache, theme
  contrast/Forced Dark/Theme Gallery/Review tooltip fixes are covered by new
  regression tests. Full suite: 3,666 passed, 56 skipped, 1,665 subtests passed.
- See [`docs/CHANGELOG.md`](docs/CHANGELOG.md) for the complete release notes.

**Requirements:** Windows 10 or 11, 64-bit. The browser engine is bundled
(QtWebEngine 6.140 / Chromium 140, security stream 158); no separate runtime is installed.

## Run from source

Developed and tested with Python 3.11 on Windows.

```powershell
git clone https://github.com/Annguyen0410/Mei.git
cd Mei
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe browser.py
```

Packaging, the PyInstaller invocation and platform troubleshooting are documented in
[`RUN_AND_BUILD.md`](RUN_AND_BUILD.md). Architecture and module boundaries live in
[`ARCHITECTURE.md`](ARCHITECTURE.md).

## Privacy

- No required account and no hosted data service; the profile is local.
- AI providers receive only the context you submit, and the two context switches are
  independent. Remote providers (such as OpenRouter) see the request you send them.
- `secrets.dat` is DPAPI-protected on Windows and excluded from backups, folder sync
  and diagnostics bundles. Logs are credential-redacted before they are written.
- The Mei passcode gates workspaces; it does not encrypt every file at rest.
  Encrypted backups are opt-in AES-256-GCM containers.
- The Android bridge listens on loopback by default. LAN mode is plain HTTP, warns
  before enabling, and a pairing code should be treated as a credential.

## Documentation

| Document | What it covers |
|---|---|
| [User guide](docs/USER_GUIDE.md) | Every workspace, screen by screen |
| [Command reference](docs/COMMAND_REFERENCE.md) | Slash commands, shortcuts, gestures |
| [Run and build](RUN_AND_BUILD.md) | Environment, packaging, common errors |
| [Architecture](ARCHITECTURE.md) | Layers, stores, threading model |
| [Changelog](docs/CHANGELOG.md) | Release notes for every version |
| [Why Mei](docs/WHY_MEI.md) | The design argument behind the app |
| [Data integrity audit](docs/audit/MEI_DATA_INTEGRITY_AUDIT.md) | Backups, restore, guarantees and risks |
| [Product website](website/README.md) | The marketing site in `website/` (not in the app bundle) |

## Development

```powershell
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q
.\.venv\Scripts\ruff.exe check --select F401,F811,F841,F821 litebrowser tests tools
```

GitHub Actions runs the suite on Windows and gates on the engine's security patch
version. The release workflow reruns the suite, builds the frozen executable with
`tools/build_release.py` (which validates `Mei.spec`, all UI assets and public
`web_support` files), compiles the installer, launches the packaged app against a
throwaway data root with `--smoke-test`, and only then publishes.

```text
browser.py                  Desktop entry point
litebrowser/core/           Product identity, preferences, storage, shared logic
litebrowser/services/       Research, AI, planning, sync, integrations
litebrowser/ui/             Browser shell and desktop workspaces
web_support/                Local web workspaces (bundled inside Mei.exe, mirrored to the profile data root)
Extensions/                 Mei browser extension
tests/                      Python regression suite (3,600+ tests)
website/                    Product website, published from gh-pages
```

## Release process

The version lives in [`litebrowser/core/product.py`](litebrowser/core/product.py) and
release notes in [`docs/CHANGELOG.md`](docs/CHANGELOG.md); each must name the same
version. Build a clean release locally with
[`tools/build_release.py`](tools/build_release.py). Pushing a `v<version>` tag starts
the Windows release workflow, and [`tools/publish_release.py`](tools/publish_release.py)
refuses a tag that disagrees with the build, a manifest whose hash is wrong, or a
pre-release that would take over `releases/latest`.

A tag with a suffix (`v1.0.3.0-alpha.1`) is published as a GitHub pre-release, which
installed copies never see. A stable release always requires a trusted, Ed25519-signed
update manifest (`MEI_UPDATE_KEY_ID`, `MEI_UPDATE_SIGNING_KEY`). Authenticode remains
optional (ADR-0007): when no code-signing provider is configured, the pipeline explicitly
warns that Windows SmartScreen may challenge the unsigned executable. Every release has
exactly one version-matched `web_support` ZIP; manual release-UI uploads are unsupported.

## License

MIT — see [LICENSE](LICENSE).

Author and sole contributor: [Annguyen0410](https://github.com/Annguyen0410).
