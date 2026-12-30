# ADR-0021 — Daily-driver features v2: cosmetic adblock, reader/MHTML, WebRTC/spellcheck, adaptive hibernation

- Status: Accepted; extended by ADR-0022 (bounded regex/`$removeparam`/
  `$badfilter`, inline translation, media mini-player, optional bridge TLS)
- Date: 2026-12-31

## Context

After the Phase 1 sweep (userscripts, browser import, DRM handoff, bridge
v1.5, network adblock subset), Mei still lacked common browser affordances and
security/privacy defaults users expect from a daily driver: element hiding,
reader mode, single-file page saving, WebRTC LAN-IP limiting, spellcheck
controls, and memory/crash resilience under many tabs. QtWebEngine provides
the primitives but not Chrome's full extension/filter ecosystem.

## Decision

1. **Cosmetic adblock subset** (`browser/adblock.py`): support element hiding
   rules `##selector`, `domain##selector` (incl. `~exclude`), and `#@#`
   exceptions. The selector alphabet is restricted, selectors and total CSS
   are capped (20k rules, 300 chars/selector, 400 KB CSS), duplicates are
   removed, and `TrackingBlocker.cosmetic_css_for_url(url)` returns CSS injected
   as one `<style id="mei-adblock-cosmetic">` on page load via
   `window_nav_mixins.on_load_finished`. Regex rules, scriptlets, procedural
   filters and unsupported `$` options remain unsupported and the Privacy
   dialog says so.
2. **Reader mode toggle** (`browser_page.build_reader_mode_js`,
   `window_webtools_mixins.toggle_reader_mode`): toggles a bounded injected
   style that hides common chrome elements and constrains body width/colors;
   no content extraction, no network. Pressing again restores the page.
3. **MHTML save** (`window_webtools_mixins.save_page_mhtml`, Capture menu,
   Ctrl+Alt+S): `QWebEnginePage.save(path, MimeHtmlSaveFormat)` with a save
   dialog; degrades with a message if the engine/page lacks `save`.
4. **Privacy prefs** (`core/prefs.py`): `webrtc_public_only` (default **on**)
   maps to `QWebEngineSettings.WebRTCPublicInterfacesOnly`; new privacy dialog
   controls for WebRTC and `web_spellcheck_enabled` (default on) mapped to
   `profile.setSpellCheckEnabled` / `setSpellCheckLanguages(["en-US","vi"])`.
   These are engine settings, not DOM spoofing; they take effect on
   reload/new tabs.
5. **Adaptive hibernation + crash budget**
   (`browser/hibernation_policy.py`, `browser/tab_manager.py`): optional
   `adaptive_hibernation` pref scales the live-tab limit with current process
   RSS (lower when RAM is high, higher when low; never below 2; untouched when
   the base limit means unlimited). Renderer termination records a 60 s crash
   window and automatically reloads at most once per crash event; repeated
   crashes within the window stop automatic reloads and show a crash-loop
   status string. Performance dashboard exposes the adaptive toggle.
6. **Verification tooling** (`tools/compat_suite.py`,
   `tools/benchmark_suite.py`): offline, off-the-record local probes/benchmarks
   produce JSON baselines; they never fetch external sites and their limits are
   documented in `docs/COMPATIBILITY_TESTING.md`.
7. **Honest limitations**: no Widevine/PlayReady CDM is bundled or spoofed; the
   compat probe records the engine's real EME/codec/WebAuthn answers; no
   fingerprint/navigator spoofing is added; bridge LAN TLS/SPKI pinning remains
   future work (self-signed certs are not usable from a browser extension
   fetch without OS trust).

## Verification

- `tests/test_adblock_cosmetic.py` — cosmetic parser accept/reject/domain
  matching/exclusions/dedupe/caps/CSS injection.
- `tests/test_browser_features_v2.py` — reader JS, MHTML wiring/hotkey,
  WebRTC/spellcheck prefs, adaptive hibernation policy/dashboard, crash
  budget/crash-loop message, extension storage capture.
- `tests/test_adblock_ui_honesty.py`, `tests/test_adblock_grammar.py`,
  existing hibernation/tab-manager tests.
- Manual/tool runs: `tools/compat_suite.py`, `tools/benchmark_suite.py`.
  Long-run 8–72 h stability remains unmeasured and is not claimed.
