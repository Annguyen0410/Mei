# Compatibility, diagnostics and benchmarking

This page explains what Mei can verify locally, how to run the probes, and
what **is not** verified. A tool run is evidence for the machine and date it
ran on; it is not a claim that every website works.

## 1. Engine facts (required before release)

```powershell
python tools/engine_report.py
python tools/check_engine_security.py
```

`engine_report.py` prints the binding/Qt/Chromium actually installed;
`check_engine_security.py` fails if the engine security stream is below
`core/engine_security.py`'s floor. Neither needs network access.

## 2. Offline web-platform probe

`tools/compat_suite.py` boots one off-the-record `QWebEnginePage` against a
loopback-only probe document (an interceptor blocks every external HTTP/HTTPS
request) and records what the engine reports. It writes optional JSON:

```powershell
python tools/compat_suite.py --output docs/reports/compat-baseline.json
```

Baseline captured in this repository (`docs/reports/compat-baseline.json`) on
PyQt6 6.12.2 / Qt 6.12.0 / QtWebEngine 6.140.1, Chromium 140.0.7339.264
(security stream 158), Windows, offscreen software rendering:

| Probe | Observed | Interpretation |
|---|---|---|
| UA brands | `Not=A?Brand 24, Chromium 140` | real Chromium identity; no `Google Chrome` fabrication |
| H.264 / AAC | `no` in this build | proprietary codecs are not guaranteed by QtWebEngine builds |
| VP9 / VP8 / Opus | `probably` | open codecs present |
| EME API | `True` | API exists, but `requestMediaKeySystemAccess` returns `NotSupportedError` for Widevine and PlayReady |
| WebAuthn | `PublicKeyCredential=True`, platform authenticator available `True`, conditional mediation `True` | WebAuthn API is exposed; **no end-to-end passkey ceremony or Google passkey sign-in was tested** and Mei has no passkey manager UI |
| Storage | localStorage / IndexedDB / Service Worker / Cache API all `True` | secure loopback origin |
| WebGL / WebGPU | WebGL `False`, WebGPU `True` in this offscreen `--disable-gpu` run | GPU features are environment-dependent; re-run on a real desktop session before trusting the WebGL row |
| Picture-in-Picture | `False` in this build/probe | not claimed as a Mei feature |
| File System Access / Clipboard | `True` / `True` | secure context present; user permission prompts still apply |

Notes:

- The probe uses `QT_QPA_PLATFORM=offscreen` and
  `QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu --no-sandbox` by default (set your
  own environment values to override them). Offscreen rendering has no real
  GPU context, so GPU/WebGL rows must be rechecked on a normal window.
- Widevine/PlayReady cannot be bundled honestly: licensing and redistribution
  are proprietary. Mei's supported path for DRM services is the existing
  detection + external-browser handoff (`browser_page.build_drm_watch_js`,
  ADR-0018). Nothing in Mei spoofs EME or codecs.
- `not tested` is the answer for real-account Google sign-in and passkey
  sign-in; the loopback OAuth PKCE flow and scoped sign-in headers are tested
  in unit/integration suites, while a real interactive account run requires a
  desktop session.

## 3. Compatibility matrix run (manual, real sites)

`docs/audit/MEI_BROWSER_COMPATIBILITY_MATRIX.md` records engine capability
knowledge; a real-site pass must be run by a person on a desktop with a
throwaway profile:

1. `set LITEBROWSER_DATA_DIR=%TEMP%\mei-compat` (never use the real profile).
2. Launch `python browser.py` or `dist\Mei.exe`.
3. For each site in the matrix (Google account, Microsoft, GitHub, a bank,
   WebRTC test page, WebGL page, PDF, video page): record URL, date, build,
   result and any handoff shown.
4. Update the matrix's verification table with the actual results; do not
   change a row to "supported" from a probe alone.

### Automated offscreen smoke matrix

`tools/site_matrix.py` loads a URL list in one off-the-record `QWebEnginePage`
(offscreen, no real profile touched), waits for `loadFinished` or the per-site
timeout, then evaluates a small probe JS (title, readyState, body chars, media
elements, H.264/EME/WebAuthn/PiP API presence). It is a smoke matrix, not
WebPlatformTests; each row is evidence from this machine and network, and
failures stay failures:

```powershell
python tools/site_matrix.py --timeout 10 `
  --urls "https://example.com,https://www.wikipedia.org,https://github.com,https://accounts.google.com/ServiceLogin?hl=en,https://www.microsoft.com,https://chatgpt.com,https://www.netflix.com,https://open.spotify.com" `
  --output docs/reports/site-matrix.json --markdown docs/reports/site-matrix.md
```

Run on 2026-12-29 (offscreen, 10 s/site): **7/8 loaded** (example.com,
Wikipedia, GitHub, Google sign-in page, ChatGPT, Netflix, Spotify shell);
`www.microsoft.com` timed out at 10 s and `open.spotify.com` loaded with an
empty body in the offscreen run. All loaded rows reported `H.264=no`,
`EME API=yes`, `WebAuthn API=yes`, `PiP=no`. This does not prove interactive
playback, login or DRM behaviour.

### Sign-in / passkey diagnostics

`tools/auth_diagnostics.py` prints OAuth loopback PKCE configuration without
secrets, runs a loopback WebAuthn API probe (`PublicKeyCredential`,
`isUserVerifyingPlatformAuthenticatorAvailable`,
`isConditionalMediationAvailable`) and, with `--live`, opens
`accounts.google.com/ServiceLogin?hl=en` in an offscreen page and classifies
the result (`sign_in_page` / `blocked` / `unknown`) via a small text+title
classifier:

```powershell
python tools/auth_diagnostics.py --output docs/reports/auth-diagnostics.json
python tools/auth_diagnostics.py --live --timeout 25 --output docs/reports/auth-diagnostics-live.json
```

Observed 2026-12-29 on this Windows machine: offline probe
`platformAuthenticator=true`, `conditionalMediation=true`; live probe reached
`accounts.google.com/v3/signin/identifier` with `title="Sign in - Google
Accounts"`, `has_email_input=true`, classification `sign_in_page` (not
`blocked`) using the engine's default UA. A real-account sign-in and a real
passkey ceremony remain **manual checks** listed in the report output; do not
read the probe as proof they succeed.

Remote debugging (Chrome DevTools Protocol) is available through Qt:

```powershell
$env:QTWEBENGINE_REMOTE_DEBUGGING = "9222"
python browser.py
# then open http://127.0.0.1:9222 in a local browser
```

`QTWEBENGINE_REMOTE_DEBUGGING` exposes full page content and script evaluation
for every open tab. Use it only on localhost with a disposable profile, close
it when done, and never leave the port reachable on a shared network.

WebPlatformTests (WPT) is **not** integrated into this repository. The probe
and matrix above are the supported local checks; a WPT run would need a
separate QtWebEngine driver harness and is tracked as future work.

## 4. Offline performance baseline

`tools/benchmark_suite.py` measures Mei's own hot pure-Python paths and
outputs JSON:

```powershell
python tools/benchmark_suite.py --output docs/reports/benchmark-baseline.json
```

Quick baseline captured here (Windows 10, Python 3.11.9, AMD64; numbers vary
by run, compare same-machine runs):

| Measurement | Value (2026-12-29 run; varies by machine/load) |
|---|---|
| cold import `litebrowser` | ~109 ms |
| prefs save | ~7.5 ms/call |
| prefs read | ~0.05 ms/call |
| adblock compile (7,000 synthetic rules) | ~82.8 ms |
| cosmetic rules load (2,000 rules) | ~12.0 ms |
| cosmetic lookup | ~1.19 ms/call |
| manifest parse | ~0.012 ms/call |
| hibernation policy decision | ~0.0004 ms/call |

These numbers cover parsing/lookup code only. They do **not** measure Chromium
renderer memory, startup-to-first-paint, tab switch, GPU decode, or 8–72 h
stability. `docs/audit/MEI_PERFORMANCE_BASELINE.md` records the full desktop
method and performance budgets; those remain unmeasured until run twice on the
same real machine. Hibernation policy and crash-loop budget are unit tested
(`tests/test_browser_features_v2.py`, `tests/test_hibernation_policy.py`) but
long-duration stability is **not** claimed.

## 5. Long-run, soak and memory comparison

- Crashing renderer recovery: automatic reload is allowed once per crash event
  and stops after repeated crashes in a 60 s window (`MAX_CRASHES_PER_WINDOW=4`);
  the tab label/status tells the user when automatic reload stopped.
- `tools/soak_probe.py` samples a process tree (`--pid` or `--exe`) at an
  interval and writes JSON with RSS/CPU/process/GPU-child min/avg/max and a
  least-squares MB/hour RSS slope estimate:

  ```powershell
  python tools/soak_probe.py --exe dist\Mei.exe --arg=--url --arg=https://example.com `
    --seconds 60 --interval 5 --output docs/reports/soak-probe.json
  ```

  A short smoke run is not a stability claim; 8/24/48/72 h soak testing remains
  a manual desktop task (method in `MEI_PERFORMANCE_BASELINE.md` §5). Sample
  RSS, CPU, handle/thread/renderer counts every 60 s for the full window.
- `tools/memory_compare.py` discovers installed Mei (`dist\Mei.exe`), Chrome
  and Edge, launches each with an isolated throwaway profile on the same URL,
  waits a warmup, then samples whole-tree RSS with the same sampler:

  ```powershell
  python tools/memory_compare.py --list
  python tools/memory_compare.py --url https://example.com --browsers mei,chrome,edge `
    --warmup 40 --seconds 12 --interval 2 --output docs/reports/memory-compare.json
  ```

  Use a long warmup (40 s was needed here): the PyInstaller `--onefile` Mei
  build spends the first ~20–30 s extracting itself, so a shorter warmup shows
  a ramp rather than steady state. Observed 2026-12-29 on `example.com`
  (7 samples each, isolated profiles): Mei 614.2 MB avg (5 processes), Chrome
  505.8 MB avg (8 processes), Edge 574.9 MB avg (9 processes); blocks are
  **same-machine, single-page working-set RSS**, not a scientific browser or
  GPU benchmark. Mei runs its larger app shell (personal/AI surfaces) inside
  the same process tree. Missing browsers are reported as `not installed`,
  never faked.
- Short soak run 2026-12-29 on the rebuilt `dist\Mei.exe` (`--url
  https://example.com`, after a 25 s startup settle, 10 samples × 5 s = 45 s):
  RSS 617.2–633.9 MB, avg 621.6 MB, 5 processes; the 45 s slope is not a leak
  conclusion. `docs/reports/soak-probe.json` holds the series.
- 8/24/48/72 h soak testing has **not** been run in this environment; a short
  smoke run is not a stability claim.

## 6. Release smoke

```powershell
python tools/build_release.py
& "C:\Users\nguye\AppData\Local\Programs\Inno Setup 6\ISCC.exe" installer.iss
.\dist\Mei.exe --smoke-test
```

The frozen smoke test expects `ok <APP_VERSION>` and uses a throwaway data
directory; the release checklist (`docs/audit/MEI_RELEASE_SECURITY_CHECKLIST.md`)
applies before publication.
