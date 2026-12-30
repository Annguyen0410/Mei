# Run & Build Mei (Desktop App)

This guide is specifically about **running** and **packaging** Mei
as a desktop app (.exe on Windows). For code / architecture content, see `README.md` and `ARCHITECTURE.md`.

---

## 1. Requirements

- **Python 3.11+** (Windows Store or python.org both work).
- The repo normally uses a virtual environment: **`.venv`** (PyQt6 6.12, QtWebEngine 6.140.1,
  cryptography…). If you don't have `.venv` yet, recreate it:
  ```powershell
  python -m venv .venv
  .\.venv\Scripts\python.exe -m pip install -r requirements.txt
  ```
  > Note: prefer `python -m pip` over `pip.exe` — the venv's `pip.exe` sometimes has a broken
  > path (the `Fatal error in launcher` error). `python -m pip` always works.

- **Production engine: PyQt6 6.12.2 / QtWebEngine 6.140.1 (Chromium 140.0.7339.264,
  security stream 158), pinned in `requirements.txt` and `pyproject.toml`.** There is no
  silent PyQt5 fallback: Qt 5.15 is
  Chromium 87 and modern sites refuse it. PyQt5 remains available only as the `qt5` extra for
  running the legacy test matrix — never for a release build.

---

## 2. How to run the app

> **Important**: the project lives in the folder that contains `browser.py`, `run.bat`, `.venv`.
> If you are standing in the *parent* folder (e.g. `D:\Code folder\new browser\` while the project
> is at `D:\Code folder\new browser\new browser\`), `cd` into the actual project folder first.

### Way 1 — batch file (simplest)
```powershell
cd ".\new browser"        # enter the project folder
.\run.bat
```
`run.bat` prefers `.venv\Scripts\python.exe browser.py`; without a venv it falls back to `python`.

### Way 2 — run Python directly (PowerShell)
```powershell
cd ".\new browser"
.\.venv\Scripts\python.exe browser.py
```

### Way 3 — absolute paths (no cd needed)
```powershell
& "D:\Code folder\new browser\new browser\.venv\Scripts\python.exe" "D:\Code folder\new browser\new browser\browser.py"
```

### Way 4 — run as a module
```powershell
.\.venv\Scripts\python.exe -m litebrowser
```

---

## 3. Common run errors

| Symptom | Cause / fix |
|---|---|
| `Fatal error in launcher: Unable to create process using '...\pip.exe'` | The venv's `pip.exe` has a broken path. Use `python -m pip` instead. |
| `python.exe: can't open file '...browser.py': No such file or directory` | You are in the wrong folder. The project is in the folder containing `browser.py`. |
| `Set-Location: A positional parameter cannot be found...` | You are using **cmd** syntax (`cd /d`) in **PowerShell**. Use `cd "..."` (no `/d`). |
| `.venv\Scripts\python.exe : The term ... is not recognized` | Missing `.\` prefix in PowerShell. Type `.\ .venv\Scripts\python.exe` (no space). |
| App opens but the screen is white / renderer crashes | GPU driver issue. Run with `set LITEBROWSER_SOFTWARE_RENDERING=1` then rerun (software rendering). |
| Want to see JS logs from the web | `set LITEBROWSER_DEBUG_JS=1` before running. |

---

## 4. Post-launch testing checklist

The app opens **two windows** (primary + secondary), each with its own browser workspace. Quick checks:

1. **New-tab page** — Ctrl+T: café awning, CSS coffee cup + steam, menu cards, hint chips.
2. **Theme** — Settings → Interface → change Theme (Latte/Minimal/Café…) + Accent, press Apply.
3. **Tabs** — open several tabs, hover to see the MB bubble, `is:sleeping`/`site:`/`group:` filters work, `Ctrl+Tab` cycles.
4. **Morning Brief** — Home shows the digest card; `/brief` opens the popup.
5. **AI** — `/agent summary` (tabs → note), `/agent tasks a | b`, `/agent review`.
6. **Sync** — run the sample `sync_server.py` (see README → Self-hosted sync), Settings → Self-hosted sync → Sync now.
7. **Google sign-in** — visit `accounts.google.com`; the chrome-compat layer should avoid the block screen.

---

## 5. Build the desktop app (.exe) with PyInstaller

PyInstaller is already in `.venv` (check: `.\ .venv\Scripts\python.exe -m PyInstaller --version`).

### 5.1 One-file build (single .exe)
```powershell
.\.venv\Scripts\python.exe -m PyInstaller --onefile --windowed --icon=icon.ico --name="Mei" `
  --collect-all PyQt6.QtWebEngineCore `
  --collect-all PyQt6.QtWebEngineWidgets `
  --collect-all PyQt6.QtWebChannel `
  browser.py
```
- `--onefile`: bundle into a single exe file.
- `--windowed`: no console window.
- `--collect-all PyQt6.*`: pull in all QtWebEngine resources (bin, translations, icu…) —
  **mandatory**; without it the exe fails to initialize WebEngine.
- Result: `dist/Mei.exe`.

> If your machine only has PyQt5 (no PyQt6), replace the `--collect-all PyQt6.*` lines with
> `PyQt5.QtWebEngineCore`, `PyQt5.QtWebEngineWidgets`, `PyQt5.QtWebChannel`.

### 5.2 Folder build (faster, easier to debug)
```powershell
.\.venv\Scripts\python.exe -m PyInstaller --windowed --icon=icon.ico --name="Mei" `
  --collect-all PyQt6.QtWebEngineCore `
  --collect-all PyQt6.QtWebEngineWidgets `
  --collect-all PyQt6.QtWebChannel `
  browser.py
```
- Result: `dist/Mei/` (exe + DLLs + resources). Run `dist\Mei\Mei.exe`.
- You can zip this folder for distribution.

### 5.3 Put the app on the desktop (optional shortcut)

Electron's approach = 1 exe file + a **desktop shortcut with an icon**. PyInstaller handles the exe;
the shortcut script is included for developers who want an icon on screen:

```powershell
powershell -ExecutionPolicy Bypass -File .\create_desktop_shortcut.ps1
```

The script creates `Mei.lnk` on the Desktop, pointing at `dist\Mei.exe`, with the
icon from `icon.ico`. To also pin it to the Taskbar: right-click the shortcut → **Pin to taskbar**.

### 5.4 A “real installer” (like an Electron app installer)

If you want a proper installation (Start Menu + uninstaller, no desktop icon), use
**Inno Setup** (free: https://jrsoftware.org/isinfo.php). A script is already included:

```powershell
# after installing Inno Setup, open a Command Prompt in the project folder:
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
```

Result: **`dist\MeiSetup.exe`** — running it installs the single self-contained
`Mei.exe` into `Program Files\Mei` (the public web workspaces are embedded and
mirrored to `%LOCALAPPDATA%\Mei\runtime_data\web_support` on first launch), creates
a Start Menu entry, and provides an uninstaller in Control Panel. It creates no
desktop icon and removes any legacy `{app}\web_support` folder on upgrade.

### 5.5 Let an installed Mei upgrade itself (no server, no Netlify)

An installed `Mei.exe` looks for a local update channel **before** its remote default:

```text
<folder of the running exe>\update\update.json     ← wins if it exists
<folder of the running exe>\update\Mei.exe
```

The manifest now records the `sha256` and `size` of the build it offers, and the updater
recomputes the hash after the download — a truncated or swapped file is refused and
deleted instead of replacing the exe. The same manifest shape is what
`tools\publish_release.py` uploads to GitHub (§5.6), so the folder channel and the
release channel verify identical facts.

So the whole release loop is three commands:

```powershell
# 1. bump APP_VERSION in litebrowser\core\product.py (only a HIGHER version is offered)
# 2. build the new exe
.\build_exe.bat
# 3. publish it as a local channel next to the exe
.\.venv\Scripts\python.exe tools\write_local_update.py dist
```

Then copy `dist\update` beside the `Mei.exe` you already run and launch it. The app:

1. reads `update\update.json` and refuses anything not tagged `"product": "mei"`;
2. copies the package to `%TEMP%\Mei\updates` (the file you dropped is never moved);
3. verifies it (size ≥ 1 MB, `MZ` header) **before** it touches the executable;
4. replaces its own `Mei.exe` from a helper script that runs after it exits, keeping
   `Mei.exe.bak` for a 15-second rollback window — if the new build does not come up, the
   backup is restored and started instead;
5. deletes the old build, the `.bak` and the downloaded copy once the new one is running,
   and sweeps leftovers from crashed attempts on every startup
   (`services\update_service.py` → `cleanup_old_artifacts`).

`build_exe.bat` also prunes the space old builds were holding: stale
`dist\PolarAppWin.exe` / `dist\browser.exe` / `dist\LiteBrowser.exe`, `*.old`, `*.bak` and
the intermediate `build\Mei`, `build\LiteBrowser`, `build\browser` folders. `dist\Mei.exe`
itself is never deleted before a build succeeds, so a failed build cannot cost you the app.

`dist\web_support` is staged by `tools\sync_web_support.py` *before* PyInstaller, not by
an `xcopy` line in the batch file: cmd.exe decodes a UTF-8 `.bat` in the OEM code page,
so the Vietnamese name of the dead `Cục Quản Lý - Bản Đầy Đủ 1` duplicate never matched
there and ~600 MB were copied into `dist` on every build. The tool skips that folder while
copying (so it is never copied at all), prunes whatever an older build already left in
`dist`, and drops stray `*.log` files. The staged public sites are then embedded inside
`Mei.exe` (`--add-data "dist\web_support;web_support"` / `Mei.spec`), so the executable is
self-contained and mirrors its sites to `%LOCALAPPDATA%\Mei\runtime_data\web_support` on
first launch; no `web_support` folder is needed beside it. `dist\web_support` remains only
as the verified source for the release companion ZIP. `tests/test_sync_web_support.py`
pins both the skip list and the ASCII-only rule for `build_exe.bat`.

> A `download_url` in `update.json` may be a local path (`"D:\\builds\\Mei.exe"`), a
> `file:///…` URL, or an https link — all three work.

### 5.6 Publish it as a GitHub Release (the channel every install polls)

`core/product.py` points the app at
`https://github.com/Annguyen0410/Mei/releases/latest/download/update.json`, so a release
is what makes an installed Mei offer an upgrade. `tools\publish_release.py` creates the
release and attaches the executable, exactly one companion archive and the channel
manifest (plus `MeiSetup.exe` when the installer was built):

```powershell
# 1. bump APP_VERSION in litebrowser\core\product.py, then build
.\build_exe.bat

# 2. a fine-grained token with "Contents: read and write" on the repo
$env:GITHUB_TOKEN = "github_pat_…"

# 3. dry run first: prints the plan, writes dist\update.json, uploads nothing
.\.venv\Scripts\python.exe tools\publish_release.py --tag v0.7.0.0 --dry-run

# 4. for real (adds to the release if the tag already has one; --replace overwrites assets)
.\.venv\Scripts\python.exe tools\publish_release.py --tag v0.7.0.0
```

| Flag | Effect |
|---|---|
| `--tag v0.7.0.0` | required; must equal `APP_VERSION`, or the script refuses (a tag nobody is offered is worse than no release) |
| `--web-support dist\web_support` | required; zips the folder (logs excluded) as the release's only `Mei-<version>-web_support.zip` and removes older duplicates |
| `--notes "text"` | overrides the manifest note; the release **body** is always taken from `docs\CHANGELOG.md` |
| `--draft` / `--replace` | publish as draft / overwrite assets that already exist |
| `--dry-run` | verify the build, write `dist\update.json`, upload nothing |
| `--local-only` | skip GitHub entirely: write `dist\update\update.json` (see §5.5) |

Without a token the script stops before publication. Set `GITHUB_TOKEN` and rerun the
pipeline; manual release-UI uploads bypass the signing and artifact gates and are not a
supported fallback. Stable publication also requires `MEI_UPDATE_KEY_ID` and
`MEI_UPDATE_SIGNING_KEY`. Authenticode is optional (ADR-0007): if no signing provider is
configured, the workflow records that Windows SmartScreen may warn about the unsigned
executable. The published manifest looks like this:

```json
{
  "product": "mei",
  "version": "0.7.0.0",
  "download_url": "https://github.com/Annguyen0410/Mei/releases/download/v0.7.0.0/Mei.exe",
  "sha256": "…",
  "size": 167209965,
  "notes": "0.7.0.0 — Mei desktop build.",
  "published_at": "2026-09-26",
  "release_url": "https://github.com/Annguyen0410/Mei/releases/latest",
  "web_support": { "download_url": "…", "size": …, "sha256": "…" }
}
```

> The updater replaces `Mei.exe` and, when the manifest carries the optional
> `web_support` section, downloads, verifies and swaps the companion sites bundle into the
> persistent data root (`%LOCALAPPDATA%\Mei\runtime_data\web_support`) with a rollback
> copy. Profiles and all user data live outside the app folder and are never touched: a
> release that changes the sites should still say so in its notes.

### 5.7 Clean commercial release (fresh user profile, then updates)

Use the single clean builder for anything a new user downloads:

```powershell
.\.venv\Scripts\python.exe tools\build_release.py
# faster re-check without launching the GUI:
.\.venv\Scripts\python.exe tools\build_release.py --skip-smoke
# verify existing dist/Mei.exe + dist/web_support only:
.\.venv\Scripts\python.exe tools\build_release.py --verify-only
```

What it does:

1. checks `Mei.spec` contains only public entries, includes
   `litebrowser/ui/assets` (`check_dark.png`, `check_light.png`,
   `chevron_down.png`, `chevron_down_light.png`, `chevron_up.png`,
   `chevron_up_light.png`) and bundles a `web_support` destination;
2. builds through the same `Mei.spec` used by the GitHub release workflow, so
   local and CI packaging cannot drift;
3. mirrors only public `web_support` assets into `dist/web_support` *before*
   PyInstaller runs, so `Mei.spec` embeds them inside `Mei.exe` (tests,
   server folders, logs, `.env`, session/credential JSON and browser profiles
   are refused); `dist/web_support` remains as the verified source for the
   release companion ZIP;
4. verifies the PyInstaller archive has the six UI assets, `litebrowser/data/chain.json`,
   the bundled `web_support/hub/index.html` + `web_support/boitoan/index.html`, and no
   `runtime_data`, `profiles`, `SafeVault`, `BrowserData`, `Downloads` or local
   files;
5. runs `dist/Mei.exe --smoke-test` against a throwaway `LITEBROWSER_DATA_DIR`
   and requires the `ok <version>` health marker.

Current developer data is **never packaged**: `runtime_data/`, `profiles/`,
`SafeVault/`, `BrowserData/`, `Downloads/`, `favicons/`, logs and `.venv*` are
ignored by Git and excluded from the spec/web_support policy. On a customer
machine the frozen app stores profiles under
`%LOCALAPPDATA%\Mei\runtime_data` (outside `Program Files`) and mirrors the
embedded public sites to `%LOCALAPPDATA%\Mei\runtime_data\web_support` on first
launch, so a fresh install starts with a brand-new empty profile and no sidecar
folder beside `Mei.exe`, and later updates replace only `Mei.exe` and the
profile-data site bundle while preserving that profile.

Ship the single self-contained `dist/Mei.exe` (optionally as `MeiSetup.exe` made
from `installer.iss` on the release runner); the companion `web_support` ZIP is
for updates and manual site refreshes, not something to unpack beside the exe.
To test a clean fresh-user run on your own machine without touching your real
profile, set `LITEBROWSER_DATA_DIR` to a temporary folder before launching.

### 5.8 After building
- App data (profile, notes, BrowserData…) is created **outside the exe**:
  - running from source: `runtime_data/profiles/...`
  - running the exe: `%LOCALAPPDATA%\Mei\runtime_data/profiles/...`
- If the exe won't open the web: run it from a console (`dist\Mei\Mei.exe`) to see
  the error, and re-check the WebEngine `--collect-all` flags.
- To silence PyInstaller prompts during the build, add `--noconfirm`, and set `--version-file`
  (optional) to attach a version to the exe.

---

## 6. Related structure summary

```text
browser.py                  ← entry: calls litebrowser.main.main()
run.bat                     ← quick launcher (prefers .venv)
litebrowser/main.py         ← QApplication + 2 AppShell + proxy flag
litebrowser/qt_compat.py    ← PyQt5 → PyQt6 shim
litebrowser/core/app_paths.py ← runtime_data / profile locations
litebrowser/core/product.py  ← APP_VERSION + update channel + release asset name
litebrowser/core/app_version.py ← re-exports product.py (older import sites)
build_exe.bat                ← one-click PyInstaller exe build (prunes old builds)
tools/write_local_update.py  ← write dist\update (serverless self-update channel)
tools/publish_release.py     ← publish Mei.exe + web_support + update.json as a GitHub Release
.github/workflows/ci.yml     ← ruff + the whole suite on Windows, both Qt bindings
tools/build_release.py       ← clean commercial build + archive/web_support verification + frozen smoke
tools/sync_web_support.py    ← stage public web_support\ → dist\web_support (embedded in Mei.exe; skips the dead legacy hub copy)
create_desktop_shortcut.ps1 ← optional developer desktop shortcut
installer.iss               ← Inno Setup: single-exe installer (MeiSetup.exe; Start Menu + uninstaller, no desktop icon)
```

---

## 7. Quick “make a desktop app” summary

```text
1. .\build_exe.bat                        → dist\Mei.exe (self-contained; sites embedded)
2. (optional) powershell -ExecutionPolicy Bypass -File .\create_desktop_shortcut.ps1
                                          → Mei icon on the Desktop
3. (optional, for a “real install”) ISCC.exe installer.iss → dist\MeiSetup.exe
```
