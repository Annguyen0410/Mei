# Mei — Browser Compatibility Matrix

Engine of record: **PyQt6 6.12.2 / Qt 6.12.0 / QtWebEngine 6.140.1**,
Chromium 140.0.7339.264 (security stream 158). The PyQt5/Qt 5.15 path
(Chromium 87) is legacy-only, is not installed in the current environment, and
must not be shipped.

## 1. What Mei used to change, and what it changes now

The former DocumentCreation script ran on every profile, in the main world, in
every subframe. It was removed in this batch. This table records what it did so
the change is auditable.

| API | Native engine value | Old Mei value | Old reason | Risk | Now |
|---|---|---|---|---|---|
| `navigator.webdriver` | `false` (Qt) / `undefined` (Chrome) | forced `undefined` + native-looking getter | pass Gaia check | active deception of automation detection | **native value, untouched** |
| `window.chrome` | partial object | filled `app`, `csi()`, `loadTimes()`, `runtime` enums, `webstore` | appear like desktop Chrome | fabricated API surface | **native value, untouched** |
| `navigator.plugins` | empty | 5 fake PDF plugins | avoid "headless" reads | fabricated fingerprint | **native** |
| `navigator.languages` | engine locale | forced `["en-US","en"]` | avoid empty array | contradicts user locale | **native** |
| `navigator.userAgentData` | Chromium brands | injected `"Google Chrome"` brand + fake `platformVersion`, `bitness`, `uaFullVersion` | pass Client Hints checks | false build/OS claims | **native**; real hints sent as HTTP headers on sign-in hosts only |
| `navigator.permissions.query` | native | notifications result forced to `Notification.permission` | avoid "embedded" read | breaks permission semantics | **native** |
| `navigator.deviceMemory` | present | `8` when missing | avoid bot tell | fabricated hardware | **native** |
| `navigator.hardwareConcurrency` | real cores | `8` when falsy | avoid bot tell | fabricated hardware | **native** |
| `navigator.vendor` | `"Google Inc."` | forced when empty | appear Chrome | claim of vendor | **native** |
| `navigator.maxTouchPoints`, `onLine` | native | `0`, `true` when missing | avoid bot tell | fabricated state | **native** |
| WebGL `UNMASKED_VENDOR_WEBGL` | real GPU string | `"Google Inc."` | hide SwiftShader/Qt | **fabricated GPU identity** | **native** |
| WebGL `UNMASKED_RENDERER_WEBGL` | real GPU string | `"ANGLE (Intel, Intel(R) UHD Graphics …)"` | hide software renderer | fabricated GPU identity | **native** |

The only compatibility mechanism left is `engine_identity.client_hint_headers`:
real `sec-ch-ua*` values derived from the running build, brand list
`Chromium` + `Mei`, sent **only** when all of these hold:

1. the user enabled sign-in compatibility (off by default),
2. the request host is in `SIGN_IN_COMPAT_HOSTS`
   (`accounts.google.com`, `accounts.youtube.com`, `gemini.google.com`,
   `chatgpt.com`, `auth.openai.com`, `claude.ai`, `login.microsoftonline.com`,
   `copilot.microsoft.com`, `perplexity.ai`),
3. the existing host classifier also accepts it.

No subframe injection, no page-script modification, no effect on ordinary
browsing.

## 2. Engine feature support (Qt 6.12 / WebEngine 6.140 line)

| Capability | Status | Notes |
|---|---|---|
| HTML/CSS/ES2023 | supported | Chromium 140 |
| Service workers | enabled | `ServiceWorkersEnabled` set when available |
| WebGL / WebGL2 | supported unless user disables | GPU identity is real; do not expect spoofed values |
| WebGPU | API present in offline probe | `navigator.gpu` existed in the loopback probe; no Mei UI/feature relies on it and GPU availability is environment-dependent |
| WebAuthn / passkeys | API present, end-to-end untested | offline probe reports `PublicKeyCredential`, platform-authenticator availability and conditional mediation true on this Windows machine; `auth_diagnostics.py --live` reached Google's sign-in page (`sign_in_page`, not blocked) with the engine's default UA; no Mei passkey manager UI and no real-account passkey ceremony has been verified |
| WebRTC | supported | media devices require explicit permission; `WebRTCPublicInterfacesOnly` defaults **on** (LAN IP hiding, pref `webrtc_public_only`) |
| PDF viewing | engine-provided | engine PDF viewer (no bundled QtPdf); print-to-PDF and MHTML save (Ctrl+Alt+S) from Capture; Page → **Open current PDF in system viewer** hands a PDF URL/local file to the OS default viewer |
| DRM / Widevine | **not supported** | QtWebEngine build does not ship Widevine; offline probe: EME API true but Widevine/PlayReady `NotSupportedError`; DRM watcher also detects codec/media errors and offers external-browser handoff once per URL, never imitated |
| Media codecs | engine-dependent | offline probe on this build: H.264/AAC `no`, HEVC `no`, VP9/VP8/Opus `probably`; do not assume proprietary codecs |
| File upload/download | supported | download prompt has risky-extension warning |
| Clipboard read/write | page permission | not granted globally |
| Notifications | permission-gated | denied by default until asked |
| Geolocation | permission-gated | denied by default until asked |
| Camera / microphone | permission-gated | denied by default until asked |
| Screen capture | permission-gated | mapped to `desktop_capture` |
| OAuth popups | supported | `createWindow` routes to a new tab |
| Chrome Web Store extensions | **not supported** | QtWebEngine has no Chrome extension runtime; the separate bridge is not an extension host |
| Local MV3 extension subset v1.8 | **bounded** | `services/extension_runtime.py` supports local folder and local `.crx` (CRX2/CRX3 container; **signature not verified**) install, `content_scripts` (isolated `UserWorld`), `chrome.storage.local` + local-only `storage.sync` alias (token-gated), in-page runtime messaging, action popup, options page, read-only current-tab `chrome.tabs.query`/`getCurrent`, `chrome.runtime.getPlatformInfo`, `chrome.i18n.getMessage`, and `declarativeNetRequest` static rulesets + runtime `updateEnabledRulesets` + `getDynamicRules`/`updateDynamicRules` compiled into `TrackingBlocker` (bounded 1000 rules/extension, 5000 total; `dynamic_rules.json`/`rulesets.json` persisted). Still no Chrome Web Store, `chrome-extension://`, service workers, full `chrome.tabs`, `webRequest`, `alarms` or `host_permissions` execution (ADR-0020, ADR-0022, ADR-0024) |
| Adblock network + cosmetic | **bounded** | domain/path/wildcard network rules, safe regex subset (200 chars, 6 quantifiers, no groups/alternation/lookarounds/backrefs), `$removeparam` redirect cleanup, `$badfilter`, `##selector` / `domain##selector` / `#@#` CSS element hiding; scriptlets, procedural filters, `$redirect`/`$csp` and unsupported `$` options skipped and reported |
| Inline translation | **online, opt-in** | Page → Translate replaces visible text nodes in place via Google's public translate endpoint after once-per-profile consent (private tabs never persist consent); bounded batches, restore, selection translation; no offline model and no full-page language detection UI |
| Bridge LAN TLS / SPKI | **optional** | Off by default (plaintext HTTP like before, F-35 residual risk); Settings → Mobile Bridge enables TLS 1.2+ with profile-local self-signed P-256 cert and `MEI2\|host\|port\|token\|pin` pairing codes. Android must pin the SPKI; browser extension `fetch` cannot custom-pin and needs OS/browser trust for the cert |
| Reader mode / MHTML save | supported | `toggle_reader_mode` injects a bounded reader style; Capture → Save Page as MHTML (Ctrl+Alt+S) uses `QWebEnginePage.save` |
| Spellcheck | supported | `profile.setSpellCheckEnabled` + `en-US` default language, controlled by Privacy pref `web_spellcheck_enabled` (default on) |
| Adaptive hibernation / crash budget | supported policy | RSS-scaled live-tab limit pref `adaptive_hibernation` (off by default) and crash-loop stop after repeated renderer crashes in 60 s; long-run stability unmeasured |
| Picture-in-Picture | **native unavailable; fallback only** | probe reports `document.pictureInPictureEnabled=false` in this environment; Mei offers an always-on-top `MediaMiniPlayer` that controls the audible tab's video/audio through JS (play/pause/seek/±10 s/mute), not native OS PiP |

## 3. Compatibility policy

* A site that refuses an embedded engine is **not** a reason to fabricate an
  identity. Mei shows the refusal and offers "open in external browser".
* A per-site workaround must be: narrow (specific host), explainable, testable,
  reversible, and must not alter unrelated sites or private sessions.
* Adding a host to `SIGN_IN_COMPAT_HOSTS` requires a reproducible sign-in
  failure without it and a test that the change does not affect other hosts.

## 4. Verification status

| Check | Result |
|---|---|
| No spoofing primitives in `browser_page.py` | asserted by `tests/test_engine_identity.py` |
| UA names Mei, real Chromium major, no `Google Chrome`/`QtWebEngine` | asserted |
| Allowlist suffix matching (no `evilaccounts.google.com`) | asserted |
| Hints report Chromium/Mei and the real full version | asserted |
| Real-world site matrix (Google sign-in, Microsoft, ChatGPT, GitHub, Wikipedia, Netflix, Spotify, example.com) | RAN 2026-12-29 offscreen (`tools/site_matrix.py`, 10 s/site): **7/8 loaded**, Microsoft timed out at 10 s, Spotify shell loaded with empty body; JSON/Markdown in `docs/reports/site-matrix.json` / `.md`. Still a smoke matrix, not full app testing |
| Screenshot of Browser Diagnostics | **NOT TAKEN** — requires a running GUI |
| Offline engine probe (`tools/compat_suite.py`) | RAN on 2026-12-31 (Chromium 140, Windows, offscreen); JSON in `docs/reports/compat-baseline.json`; results in §2 |
| Google sign-in page / WebAuthn API probe (`tools/auth_diagnostics.py`) | RAN 2026-12-29: `--live` reached `accounts.google.com/v3/signin/identifier` classified `sign_in_page` with email input (not blocked); WebAuthn probe `platformAuthenticator=true`, `conditionalMediation=true`; JSON in `docs/reports/auth-diagnostics*.json` |
| Real-account Google sign-in / passkey ceremony | **NOT RUN** — requires interactive desktop/user; probe does not prove a completed sign-in or passkey ceremony |
| Long-run 8–72 h soak + real-desktop performance budgets | **SHORT RUN ONLY** — rebuilt `dist\Mei.exe` 45 s steady sample RSS avg 621.6 MB (5 procs, `docs/reports/soak-probe.json`); `example.com` isolated-profile avg Mei 614.2 MB vs Chrome 505.8 MB vs Edge 574.9 MB (`docs/reports/memory-compare.json`); 8–72 h soak and GPU benchmarks still NOT RUN |
| Offline hot-path benchmark (`tools/benchmark_suite.py`) | RAN (quick mode); JSON in `docs/reports/benchmark-baseline.json` |

No result in this document should be read as "all sites work". The matrix above
is capability knowledge, not a test log. See `docs/COMPATIBILITY_TESTING.md` for
how to run the probe, remote debugging, and the honest limits.

## 5. Known limitations to disclose in-product

1. Hibernation reloads a page; unsaved form/SPA state is lost. Only URL, title,
   icon, group, workspace and zoom are restored.
2. Widevine/DRM content is unavailable.
3. Chrome Web Store extensions cannot be installed.
4. Sign-in providers may still refuse an embedded browser; external-browser
   handoff is the supported path.
5. GPU backend, hardware-acceleration and sandbox state are reported as
   `Unknown` unless an environment opt-out proves otherwise.
6. Inline translation sends visible page text to Google's public endpoint; it
   is opt-in per profile and does not work offline.
7. Bridge TLS uses a self-signed cert; Android must verify the `MEI2` SPKI pin
   and browser-extension `fetch` needs the cert trusted by the OS/browser.
8. `.crx` install unpacks the container without verifying its signature; treat
   it like installing unpacked source, and Mei still cannot use the Chrome Web
   Store or run full MV3/service-worker extensions.
9. The media mini-player is a fallback for native PiP, not browser PiP.
