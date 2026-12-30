# ADR-0022 — Phase 1 follow-up: extension v1.7, inline translation/media, bridge TLS, evidence tools

- Status: Accepted
- Date: 2026-12-29

## Context

ADR-0020 and ADR-0021 closed the first daily-driver pass, but several gaps
remained compared with mainstream browsers: local extensions had no options
page, no read-only `chrome.tabs` view and no declarative network rules; pages
could not be translated inline; native HTML5 Picture-in-Picture is unavailable
in this QtWebEngine build; the LAN bridge was plaintext only; adblock had no
regex/`$removeparam`/`$badfilter` support; folder sync ran only by hand; and
"tested at scale" had no reproducible tooling. This ADR records the bounded
follow-up implemented in the same two-person phase.

## Decision

1. **Extension runtime v1.7** (`services/extension_runtime.py`, Extensions
   dialog, `window_nav_mixins._sync_extension_dnr_rules`):
   - install a local `.crx` (CRX2/CRX3 container around a ZIP; bounded 20 MB
     package, 1 MB header, 5 MB expansion and 200 files; encrypted entries and
     unsafe paths refused). **The CRX signature is not verified** — it is an
     unpack helper, not a trust mechanism; users must treat `.crx` like
     unpacked source.
   - `options_ui.page` / `options_page` renders in the same local popup viewer
     as `action.default_popup`.
   - shim adds read-only `chrome.tabs.query`/`getCurrent` (the current tab's
     id/url/title only), `chrome.storage.sync` as an alias of the same local
     storage area (not cloud sync), `chrome.runtime.getPlatformInfo` and
     `chrome.i18n.getMessage`.
   - static `declarative_net_request` rulesets (`rule_resources` entries that
     are enabled in the extension config) are validated (max 1000 rules per
     extension / 5000 total, 2 MB per file, bounded urlFilter/regexFilter,
     allowed condition keys/resource types/request methods) and compiled into
     the existing `TrackingBlocker` matcher (`install_dnr_rules`). No dynamic
     rules, modifyHeaders, redirect, allowAllRequests or service workers.
   - still no Chrome Web Store install, `chrome-extension://` origin, service
     worker, full `chrome.tabs`, `webRequest`, `host_permissions` execution.
2. **Inline translation** (`services/translation_service.py`,
   `window_webtools_mixins.toggle_inline_translate` /
   `translate_selection_inline`, Page → Translate):
   - collects visible text nodes in bounded batches (20 nodes / 1200 chars per
     request, 5000 chars per segment, 2 MB response cap), calls Google's
     public `translate.googleapis.com` endpoint with `urllib` through the
     existing app fetch path, and replaces node text in place with restore.
   - sends page text to Google, so a once-per-profile confirmation is required;
     private tabs never persist the acknowledgement; selection translation is
     also explicit. No language auto-detection UI beyond `sl=auto`/`tl=vi`.
   - failures surface a status message; no offline/local translation model.
3. **Media mini-player + display/PDF controls** (`window_tools.py`,
   `window_webtools_mixins.py`, `window_topbar.py`, `window.py`):
   - native `document.pictureInPictureEnabled` is false in this engine build;
     the always-on-top `MediaMiniPlayer` is a separate fallback window that
     controls the audible tab through bounded `video`/`audio` JS (play/pause,
     seek, ±10 s, mute, close), not true HTML5 PiP.
   - HTML fullscreen restores the previous fullscreen/maximized/window state.
   - Page menu adds **Open current PDF in system viewer** (system default
     handler via `QDesktopServices`); Mei still uses the engine PDF viewer and
     does not bundle QtPdf.
   - Ctrl+Alt+T focuses the vertical tab desk; tab-list/toolbar accessible
     names and descriptions were expanded.
4. **Bridge LAN TLS + SPKI pin (`MEI2`)** (`services/bridge_tls.py`,
   `android_bridge_service.py`, extension companion v1.7):
   - opt-in Settings pref `mobile_bridge_tls`; on first use a self-signed
     P-256 certificate (SAN localhost/127.0.0.1/::1, 5 years) is generated in
     `<profile>/bridge_tls/` and the bridge serves TLS 1.2+ only. Key file is
     profile-local like the rest of the profile; it is not encrypted at rest
     beyond the user profile's file permissions.
   - pairing code becomes `MEI1|host|port|token` or
     `MEI2|host|port|token|<43-char SPKI pin>`; parser validates the 32-byte
     base64url pin. Android is expected to pin; browser extension `fetch`
     cannot custom-pin, so using MEI2 from the extension requires the OS/browser
     to trust the certificate (documented in Settings and extension README).
   - replay headers and per-device tokens are unchanged.
5. **Adblock grammar extensions** (`browser/adblock.py`):
   - bounded safe regex subset (`/pattern/`, max 200 chars, max 6 quantifiers,
     rejects groups/alternation/backrefs/lookarounds/inline flags and unbounded
     `{n,}`);
   - `$removeparam` (URL query cleanup via redirect), `$badfilter` (disables a
     matching parsed rule); `$redirect`/`$csp`/scriptlets remain unsupported.
6. **Folder auto-sync** (`window_app_shell` timers + `sync_folder`):
   - Settings **Folder sync** adds an optional interval (1–240 min, pref
     `folder_sync_auto_minutes`, 0 = off); AppShell runs the same locked
     three-way `sync_folder.sync(apply=True)` in a background thread and shows
     the summary; this is periodic local-folder sync, not realtime cloud sync.
7. **Evidence tools** (`tools/site_matrix.py`, `tools/soak_probe.py`,
   `tools/memory_compare.py`, `tools/auth_diagnostics.py`):
   - real-site matrix loads public URLs offscreen with an OTR profile and
     records status/title/body/API facts plus a Markdown table;
   - soak probe samples a process tree (RSS/CPU/process/GPU counts) and reports
     max/min/avg and a least-squares MB/hour slope;
   - memory compare launches installed Mei/Chrome/Edge with isolated throwaway
     profiles on the same URL and compares whole-process-tree RSS; numbers are
     same-machine smoke evidence, not a scientific benchmark;
   - auth diagnostics reports OAuth PKCE config, a loopback WebAuthn/
     platform-authenticator API probe (positive on this machine: platform
     authenticator and conditional mediation true), a `--live` sign-in page
     classifier, and explicit manual checks for a real Google account/passkey
     ceremony (not automated, not claimed).
8. **Honest limits unchanged**: no Chrome Web Store, no full MV3/service
   workers, no Widevine/PlayReady/DRM or H.264/AAC bundling, no native HTML5
   PiP, no QtPdf custom viewer, no realtime cloud sync, no official mobile
   browser; WPT is still not integrated.

## Verification

- `tests/test_extension_runtime_v17.py` — CRX3/CRX2 parsing and bounded
  install, unsafe zip/bad CRX refusal, options/DNR/tabs shim exposure, enabled
  DNR rule filtering.
- `tests/test_translation_and_media.py` — translation batching/chunking/
  timeout validation, prefs, JS builders, inline apply, consent/private
  behavior, media control/state helpers, mini-player widget, fullscreen helper.
- `tests/test_bridge_tls.py` + `tests/test_extension_bridge_js.py` +
  `tests/js/bridge.test.js` — cert/pin generation, MEI2 parsing parity, HTTPS
  listener ping/handshake pin match, companion v1.7 packed zip.
- `tests/test_adblock_grammar.py`, `tests/test_adblock_subscriptions.py` —
  safe regex accept/reject, `$removeparam`, `$badfilter`.
- `tests/test_evidence_tools.py` — site-matrix helpers, soak/memory helper
  arithmetic and launch plans, auth classifier/config/offline report, folder
  auto-sync pref/lock.
- Tool runs recorded in `docs/COMPATIBILITY_TESTING.md` and
  `docs/reports/` (`site-matrix.json`, `auth-diagnostics*.json`; soak/memory
  reports after the frozen exe rebuild).
