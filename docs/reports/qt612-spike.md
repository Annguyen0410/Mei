# Qt 6.12 / QtWebEngine 6.140.1 engine move — 2026-12-29

## What changed

| | Before | After |
|---|---|---|
| PyQt6 | 6.11.0 | **6.12.2** |
| Qt | 6.11.0 (packages 6.11.1) | **6.12.0** (PyQt6-Qt6 6.12.1) |
| PyQt6-WebEngine | 6.11.0 | **6.140.1** (new Qt 6.12 WebEngine scheme) |
| PyQt6-WebEngine-Qt6 | 6.11.1 | **6.140.1** |
| QtWebEngine runtime | 6.11.0 | **6.140.1** |
| Chromium | 140.0.7339.225 | **140.0.7339.264** |
| Qt security stream | 146 (floor 146) | **158 (floor 158)** |
| PyQt6-sip | 13.11.1 | 13.13.2 |

Qt's [ChromiumVersions table](https://wiki.qt.io/QtWebEngine/ChromiumVersions)
lists 6.140.1 on Chromium 140.0.7339.264 with security version 158. The
Chromium 152 WebEngine (6.152.0) is listed as unreleased, and PyPI's latest
`PyQt6-WebEngine` is 6.140.1, so **Chromium major cannot move past 140 from a
stable installable Qt wheel today**. This move is therefore a real
security-patch upgrade (146 → 158) on the same Chromium base, not a Chromium
major jump.

## Verification performed

- `python tools/engine_report.py` → `PyQt6 6.12.2 / Qt 6.12.0 / Chromium
  140.0.7339.264`.
- `python tools/check_engine_security.py` → `QtWebEngine 6.140.1 / Chromium 140
  / security version 158 (floor 158) — ok`.
- `python -m pytest -q` → **4,267 passed, 57 skipped, 1,886 subtests passed**
  (3 min 20 s).
- `python tools/engine_smoke.py` → **24/24 PASS** after correcting two stale
  smoke assertions (details below).
- `python tools/compat_suite.py` → JSON refreshed in
  `docs/reports/compat-baseline.json`: UA `QtWebEngine/6.140.1 Chrome/140.0.0.0`,
  UA brands `Not=A?Brand 24, Chromium 140`; H.264/AAC/HEVC still absent;
  VP9/VP8/Opus `probably`; EME API present but Widevine/PlayReady
  `NotSupportedError`; WebAuthn API + platform authenticator reported available
  (real passkey ceremony still untested); WebGL `False` under offscreen
  `--disable-gpu`, WebGPU `True` (environment-dependent); storage APIs present.
- Ruff F-rules: clean.
- `tools/engine_exe_smoke.ps1 -ExePaths dist\Mei.exe`: passed (real window
  title `Mei - Workspace 2`, 2 QtWebEngineProcess children, bootloader alive).
- Frozen `dist/Mei.exe --smoke-test` via `build_release.py`: `ok 1.3.2.0`.

## Two engine-smoke findings (not runtime regressions)

1. **Client-hint expectation was stale.** `tools/engine_smoke.py` still
   asserted `Google Chrome` + `Chromium` in `sec-ch-ua`, while ADR-0002 and
   `engine_identity.client_hint_headers` intentionally send `Chromium` + `Mei`
   and never impersonate Google Chrome. The check now asserts
   `Chromium` + `Mei` present and `Google Chrome` absent.
2. **Duplicate-script check conflated removal with duplication.** The smoke
   installed a forced-dark script directly, then constructed a second
   `BrowserPage`, which under a light theme removed the forced-dark script
   because the pref resolved off; the old check compared total script count
   (2 → 1). It now checks that no script name is duplicated and the smoke probe
   is still present once. The `BrowserPage` behaviour itself is unchanged and
   intentional (profile policy scripts follow prefs).

## Compatibility surface

No new APIs were required in Mei for this move. The compatibility probe shows
the same practical limits as before: no Widevine/PlayReady, no H.264/AAC in
this build, no WPT or real-site matrix run here, and no real-account Google
sign-in/passkey ceremony. Remote debugging and test procedures remain in
`docs/COMPATIBILITY_TESTING.md`.

## Release artifacts (rebuilt with the new engine)

- `dist/Mei.exe`: 212,761,028 bytes, sha256
  `50364f061904bb806a7b3a514da365fdba88121c8f2e1be148df6b2a44d65c30`
  (2,906 archive entries; PyInstaller 6.20.0).
- `dist/MeiSetup.exe`: 211,487,870 bytes, sha256
  `d4165f22808051ac6147842da7a7e71d84eaaae677c5dd2d9629b6fe79701204`
  (Inno Setup 6.7.3).
