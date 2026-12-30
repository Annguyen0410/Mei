# Mei Browser Parity Roadmap (2-person team)

Status: active — Phase 0/1 in progress; Phase 1 follow-up (extension v1.7,
inline translation, media mini-player, optional bridge TLS/SPKI, adblock
regex/removeparam/badfilter, folder auto-sync, evidence tools) shipped in the
uncommitted working tree — see ADR-0022.
Owner split: **A** browser core/compatibility, **B** platform/bridges/release.

## Goal

Make Mei usable as an ordinary daily-driver browser (full browser features,
sign-in inside Mei, Chrome-like extensions) while keeping its study workspace,
local-first privacy, and Android/extension bridges.

## Hard constraints

- QtWebEngine has **no Chrome extension runtime** (`docs/audit/MEI_BROWSER_COMPATIBILITY_MATRIX.md`).
- Google blocks sign-in inside embedded browsers; newer Chromium alone does not
  remove the embedded/UA detection. Never reintroduce global fingerprint spoofing
  (P0-2/P0-3, ADR-0002).
- Engine Chromium base is pinned by Qt: PyQt6 6.12.2 / QtWebEngine 6.140.1 =
  Chromium 140.0.7339.264, security stream 158 (`litebrowser/core/engine_security.py`).
  Qt's Chromium 152 WebEngine (6.152.0) is unreleased; no stable wheel carries Chromium >140.
- Two developers. No Chromium fork, no native mobile browser in the next 6 months.

## Phase 0 — Prove the ground truth (weeks 1–2)

| ID | Task | Owner | Status |
|---|---|---|---|
| S1 | Google sign-in matrix: current identity vs opt-in Chrome-shaped UA/Client Hints scoped to `SIGN_IN_COMPAT_HOSTS`; record pass/fail on real accounts | A | in progress |
| S2 | Extension feasibility: classify top 20 extensions vs built-in parity vs Mei extension runtime subset | A | not started |
| S3 | Engine decision memo (QtWebEngine vs system Chrome host vs CEF/Electron) with effort estimate | A+B | not started |

## Phase 1 — Daily-driver browser (weeks 3–8)

### Auth / sign-in
- [x] OAuth 2.0 Authorization Code + PKCE loopback flow via system browser in
  `litebrowser/services/google_auth.py` (`sign_in_via_loopback`,
  `build_authorization_url`, `exchange_authorization_code`), device-code fallback.
- [x] Settings → Google account and SearchWindow Google menu use the loopback flow
  and offer the device-code fallback if loopback cannot start.
- [x] Google block dialog offers: enable scoped sign-in compatibility headers and
  reload, or open the page in Chrome/Edge, or cancel
  (`window_nav_mixins._offer_google_sign_in_recovery`).
- [ ] S1 opt-in Chrome-compatible sign-in identity (if the current truthful hints
  still fail on real accounts) — narrow allowlist only, documented, tested.
  Automated `tools/auth_diagnostics.py --live` reached Google's sign-in page
  (not blocked) and WebAuthn API probe is positive; a real-account sign-in
  ceremony is still manual/unverified.
- [x] Real-site smoke matrix recorded (`tools/site_matrix.py`: 7/8 loaded in
  offscreen run, Microsoft timeout at 10 s; Spotify shell empty body) in
  `docs/reports/site-matrix.*`; full interactive desktop matrix still open.

### Extensions / userscripts
- [x] Userscript manager UI (install from file/URL, enable/disable, errors) —
  Extensions dialog over `services/userscript_service.py` + `core/userscript_header.py`.
- [x] Move userscripts from main world to isolated world where possible (F-24) —
  `UserWorld` by default; `@grant none`, `@mei-world main` and legacy headerless
  scripts opt into the main world (ADR-0015).
- [x] Extension runtime v1 (bounded MV3 subset: content_scripts in isolated
  `UserWorld`, `storage.local` with token-gated persistence, in-page runtime
  messaging, action popup; local folder install only, permissions/warnings
  shown, size caps; no service worker/tabs/webRequest/DNR/host permissions) —
  ADR-0020.
- [x] Built-in parity (partial, honest): adblock network grammar + safe regex
  subset + `$removeparam`/`$badfilter` + bounded cosmetic element hiding (`##`,
  `domain##`, `#@#`; scriptlets/`$redirect`/`$csp` still skipped), reader mode
  toggle, MHTML single-file save, WebRTC public-only and spellcheck controls
  (ADR-0021, ADR-0022). Inline page/selection translation with consent, media
  mini-player fallback, PDF system-viewer handoff, vertical-tab shortcut and
  accessibility labels added; dark mode, password autofill UX, screenshot already
  ship.
- [x] Chrome/Edge bookmark, history and password import —
  `services/browser_import.py` + Import from Chrome / Edge dialog (ADR-0016).
- [x] DRM detection + handoff: EME/MSE failure watcher offers "Open in
  Chrome/Edge" once per URL (ADR-0018); Widevine licensing not bundled and
  never spoofed (compat probe confirms Widevine/PlayReady unsupported; H.264/AAC
  absent in the tested Qt build).

### Android + extension bridge v1.5 (B)
- [x] Extension bridge actions: task, reading list, highlight, bookmark, context
  menu, shortcuts; pair extension as a per-device token in `device_registry.py`
  (ADR-0017).
- [x] Android bridge: optional LAN TLS + SPKI pin in `MEI2` pairing code
  (ADR-0022); Settings pref `mobile_bridge_tls`, TLS 1.2+, profile-local
  self-signed P-256 cert. Android must verify the pin; extension v1.7 switches
  to HTTPS but needs OS/browser certificate trust for MEI2 (documented).
  Mandatory replay headers for >= 2.0 clients remain in place; default LAN
  bridge is still plaintext HTTP unless TLS is enabled.
- [x] Two-way sync endpoints (notes/tasks/planner/cards/highlights/saved pages):
  `GET/POST /api/mobile/sync` over `sync_service` bundles (highlights added to
  `SYNC_ENTITIES`).
- [x] Study session start/stop actions (`study_session_start`,
  `study_session_stop`) plus `GET /api/mobile/study`.
- [x] Tests for bridge v1.5 and updated protocol docs —
  `tests/test_bridge_v15.py`, `tests/test_extension_bridge_http.py`,
  `docs/BRIDGE_PROTOCOL.md`.

## Phase 2 — Extension depth + bridge v2 (weeks 9–16)

- Extension runtime v1.7 (done in ADR-0022): read-only current-tab tabs API
  subset, static declarativeNetRequest subset via interceptor, options page,
  local `.crx` unpack (signature not verified). v1.8 (ADR-0024) adds dynamic
  `declarativeNetRequest` rules and runtime `updateEnabledRulesets` with
  permission/token-gated persistence and immediate interceptor refresh.
  Still open: service workers, signed local package updates, Chrome Web Store.
- Bridge v2: Android sync conflict handling/share intent; extension offline
  queue shipped in v1.6 (at-least-once, 50 items); native-messaging option and
  unlisted Chrome Web Store / Edge Add-ons packaging remain open.
- [x] Offline benchmark baseline (`tools/benchmark_suite.py`) and compat probe
  (`tools/compat_suite.py`) with JSON reports; [x] adaptive hibernation
  (P1-13); [x] crash budget (P1-15); [x] evidence tools `site_matrix.py`,
  `soak_probe.py`, `memory_compare.py`, `auth_diagnostics.py`; short 45 s
  steady soak (RSS avg 621.6 MB) and single-page `example.com` memory compare
  (Mei 614 MB vs Chrome 506 MB vs Edge 575 MB) recorded in `docs/reports/`;
  [ ] long-run 8–72 h stability (P1-16), GPU benchmark, real desktop matrix /
  WPT — not run yet.
- Authenticode signing (P0-6) and pinned Ed25519 update key (P0-5).

## Phase 3 — Strategic engine gate (weeks 17–24+)

Decide using S3 data:
1. Stay on QtWebEngine: best-effort compatibility + extension subset + built-ins.
2. Host real Chrome/Edge as the browsing engine for true Chrome login/extensions/DRM.
3. CEF/Electron rewrite (high cost; still partial extension support).

Only option 1 can ship quickly; options 2–3 are gated on explicit user acceptance
and a full parity checklist (tabs, profiles, downloads, permissions, private tabs,
printing, devtools, update, security).

## Definition of done for “normal browser”

- User can sign in to Google inside Mei with an opt-in compatibility path that
  actually passes on real accounts (or the UI clearly routes to the system-browser
  OAuth flow when Google refuses).
- Sign-in compatibility is scoped to allowlisted origins, opt-in, documented, and
  never modifies `navigator.*`/WebGL globally.
- Extension runtime + built-ins cover the common extension categories; honest UI
  states what cannot run instead of pretending Chrome Web Store support.
- Android + extension bridges have v2 auth, revocation, replay enforcement and
  two-way data flows with tests.
- Full test suite, engine security gate, architecture/Qt/capability gates pass.
