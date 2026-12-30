# Known constraints

## Engine / Qt

- **Chromium version is a Qt decision.** Qt 6.12 / QtWebEngine 6.140.1 ships Chromium
  140.0.7339.264 (security stream 158); Qt's Chromium 152 WebEngine (6.152.0) is
  unreleased and no stable PyPI wheel carries Chromium >140. `core/engine_security.py`
  encodes the minimum security version (158) and CI fails below it.
- **Proxy flags are read at startup.** `main.py` composes `QTWEBENGINE_CHROMIUM_FLAGS`
  (`--proxy-server=…`); changing the proxy requires a restart and the UI says so.
- **No `unsetCookieFilter`.** Turning third-party blocking off installs a pass-through
  filter instead of removing one.
- **`setCookieFilter` applies per store.** Every profile (including OTR) must be configured
  individually — this was the F-22 defect.
- **Qt has no per-request Referrer API.** The engine enforces
  strict-origin-when-cross-origin; a "send full URL" toggle cannot be implemented through
  the interceptor without breaking CORS. The control was removed (F-25).
- **Header control is limited.** `setHttpHeader` sets request headers; setting
  `Referrer-Policy` there triggers CORS preflights, which is why it is absent.
- **Userscripts default to the isolated world.** `window_nav_mixins._inject_user_script`
  uses `UserWorld` for scripts with a userscript header; `@grant none`, `@mei-world main`
  and legacy headerless scripts opt into `MainWorld` because they need page globals
  (ADR-0015, F-24). App scripts that mutate the DOM (dark mode, highlights, WebGL toggle)
  stay in `MainWorld` by design and hold no credentials (F-38).
- **Downloads use different accessors on Qt5/Qt6.** `totalBytes`/`receivedBytes`/`mimeType`
  are optional; `_download_attr` tolerates missing ones.

## Python

- **No memory zeroization.** Immutable `str` and Qt objects cannot be reliably wiped; the
  vault limits exposure rather than claiming secure erasure.
- **DPAPI is Windows-only.** Other platforms fall back to owner-only files and say so.
- **Threading.** Services are synchronous and lock-protected; long work runs on a shell
  executor, never on the UI thread. Signals may fire more than once — terminal handlers
  must be idempotent.

## Product

- **One profile per window.** `get_profile_for_url` returns the window's profile; private
  browsing is a separate OTR profile per tab, flagged explicitly.
- **Workspaces are UI groupings**, not profiles; their IDs are strings, not typed handles.
- **EasyList subset + cosmetic element hiding.** Domain rules, `@@` exceptions,
  common `$` options and bounded path/wildcard URL patterns are parsed; a
  bounded CSS subset of cosmetic rules (`##selector`, `domain##selector`,
  `~exclude`, `#@#` exceptions; capped selectors/CSS) is injected on page load
  (ADR-0021). Regex rules, scriptlets, procedural filters, `#?#`/`#$#`/`#%#`
  and unsupported options are still skipped (P1-12 partial). A bounded safe regex
  subset (200 chars/6 quantifiers), `$removeparam` cleanup and `$badfilter` are
  supported (ADR-0022); `$redirect`/`$csp`/scriptlets remain unsupported.
- **Bounded MV3 runtime only.** `services/extension_runtime.py` supports local
  folder and local `.crx` install (container unpacked, signature NOT verified),
  `content_scripts` (http/https, isolated `UserWorld`), `chrome.storage.local`
  plus local-only `storage.sync` alias through a token-gated
  `mei-capture://ext-storage` channel (refused in private tabs), in-page runtime
  messaging, action popup and options page, read-only current-tab
  `chrome.tabs.query`/`getCurrent`, `chrome.runtime.getPlatformInfo`,
  `chrome.i18n.getMessage`, static `declarativeNetRequest` rulesets and
  runtime/dynamic DNR (`getDynamicRules`/`updateDynamicRules`,
  `updateEnabledRulesets`, 1000 rules/extension, 5000 total) compiled into the
  adblock matcher. No Chrome Web Store, `chrome-extension://` origin, service
  worker, full `chrome.tabs`, `webRequest`, `alarms`, `cookies` or
  `host_permissions` execution (ADR-0020, ADR-0022, ADR-0024).
- **No Widevine / proprietary codecs guaranteed.** QtWebEngine does not ship
  Widevine; the offline probe on the tested build reports EME API present but
  Widevine/PlayReady `NotSupportedError` and H.264/AAC absent. Mei detects DRM
  failure and offers external-browser handoff; it never spoofs EME/codecs
  (ADR-0018, ADR-0021).
- **WebAuthn API ≠ finished passkey product.** The engine exposes
  `PublicKeyCredential` and reports a platform authenticator, but Mei has no
  passkey manager UI and no end-to-end Google passkey sign-in run; do not claim
  passkey support until tested on a real desktop/account.
- **Bridge LAN TLS/SPKI is optional.** Settings pref `mobile_bridge_tls` serves
  TLS 1.2+ with a profile-local self-signed P-256 cert and emits
  `MEI2|host|port|token|pin`; Android must verify the SPKI pin, and browser
  extension `fetch` cannot custom-pin so MEI2 needs OS/browser certificate trust
  (ADR-0022). Default LAN bridge remains plaintext HTTP (F-35 residual risk);
  extension v1.7 still has a bounded offline queue (at-least-once, 50 items).
- **Reader mode / MHTML / inline translation are bounded primitives.** Reader
  mode only toggles an injected style (no content extraction); MHTML uses
  `QWebEnginePage.save` and degrades honestly if unsupported. Inline translation
  sends visible text batches to Google's public endpoint after explicit consent
  (private tabs never persist consent), with restore; no offline/local model.
- **Media/display limits.** Native HTML5 Picture-in-Picture reports unavailable
  (`document.pictureInPictureEnabled=false`); `MediaMiniPlayer` is an
  always-on-top fallback controlling the audible tab. No bundled QtPdf: PDFs use
  the engine viewer plus Page → Open current PDF in system viewer.
- **Adaptive hibernation/crash budget are policies, not measured gains.**
  `adaptive_hibernation` is off by default; crash-loop automatic reload stops
  after repeated crashes in 60 s. Long-run 8–72 h soak has not been run; short
  smoke runs and tooling (`site_matrix`, `soak_probe`, `memory_compare`,
  `auth_diagnostics`) are documented in `docs/COMPATIBILITY_TESTING.md`, while a
  real-account Google sign-in/passkey ceremony remains manual/unverified.
- **App-level fetches are direct-only.** They refuse when a proxy is configured rather than
  bypassing the user's policy.

## Repository

- **One engine in CI.** PyQt6 6.12.2 / QtWebEngine 6.140.1 / Chromium 140 only. The PyQt5 job was removed: it
  installed real Qt 5.15 (Chromium 87) — an engine nobody runs — and it died on a native
  access violation in the request interceptor, which no `try/except` can catch. The
  `from PyQt5 ...` imports in the source are rewritten onto PyQt6 by `qt_compat`.
- **Test isolation.** `conftest.py` blanks the update channel and forces offscreen Qt; tests
  must not require network, a display, or a specific wall-clock hour.
- **`uv.lock` is not regenerated** by the dependency-floor change; run `uv lock` when the
  next release is prepared.

## Test environment (Windows)

- **A fresh process must build its widgets before importing `litebrowser.browser.tab_manager`.**
  Creating a `QListWidget` *after* that import provokes a native crash (exit 127) in the
  offscreen Qt platform — verified minimal repro:
  `QApplication` → `import litebrowser.browser.tab_manager` → `QListWidget()` → crash;
  the reverse order is fine. Unit tests for tab-manager logic therefore use plain fakes
  (`tests/test_tab_groups_runtime.py`); widget-level behaviour is covered by the theme
  tests and the subprocess probes, which import tab_manager only after their widgets.
