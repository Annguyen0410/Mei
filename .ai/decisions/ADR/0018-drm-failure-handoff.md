# ADR-0018 — DRM/EME failure detection with external-browser handoff

- Status: Accepted
- Date: 2026-12-30

## Context

Mei cannot bundle Widevine (proprietary CDM licensing/signing), so DRM video
services may fail to play in QtWebEngine. The roadmap asks for an optional
detection + "Open in Chrome/Edge" handoff rather than pretending Widevine is
available or spoofing DRM support.

## Decision

1. `browser/browser_page.py::build_drm_watch_js` injects an idempotent top-frame
   observer that listens for standard `encrypted` events and media `error`
   events on elements whose `mediaKeys`/`webkitKeys` are set or whose source is
   `blob:`, and reports through the existing `mei-capture://drm` channel.
2. The script never touches `navigator`, `requestMediaKeySystemAccess` or any
   Widevine API; `highlight_service.parse_capture_action` accepts `drm` only.
3. `window_webtools_mixins._offer_drm_handoff` offers once per URL to open the
   page in the external default browser via `open_url_in_external_browser`; it
   only acts on http(s) URLs and flashes a status hint otherwise.
4. Widevine remains unbundled; the capability is documented as a handoff.

## Verification

- `tests/test_drm_handoff.py` — script content invariants (no spoofing, top
  frame guard, idempotence), parser allowlist, once-per-URL prompt, Yes/No
  behaviour and non-http refusal.
