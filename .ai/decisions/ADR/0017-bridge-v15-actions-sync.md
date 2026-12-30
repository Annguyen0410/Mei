# ADR-0017 — Bridge v1.5: extension actions, device pairing and sync/study endpoints

- Status: Accepted
- Date: 2026-12-30

## Context

Phase 1 of the roadmap asks for a stronger Android/extension bridge: more
capture actions from the extension, independent revocable pairing for the
browser extension, two-way sync for phone/desktop data and study-session
control, without weakening the loopback/token trust boundary.

## Decision

1. `SUPPORTED_ACTIONS` gains `save_reading_list`, `save_highlight`,
   `create_bookmark`, `study_session_start`, `study_session_stop`.
   Capture actions validate http(s) URLs and reuse existing services
   (`life_service`, `highlight_service`, `study_session`, `history_service`).
2. `pairing_code_for_device(profile_dir, device_name, lan_ip)` registers or
   rotates a named device in `device_registry.py` so the extension can be
   revoked without breaking the legacy shared MeRemote token.
3. `GET /api/mobile/sync` returns the `sync_service._bundle` snapshot (with
   `highlights` added to `SYNC_ENTITIES`) and `POST /api/mobile/sync` merges a
   bundle through `sync_service._apply_bundle_result` after type and
   `sync_service` size/type validation. Conflict archiving and no-silent-delete
   semantics are preserved.
4. `GET /api/mobile/study` exposes `study_session.active_session`; start/stop
   actions route through `study_session.start_for_item`/`start_for_block` and
   `finish`, validating minutes and boolean `complete`.
5. CORS preflight advertises the replay headers (`X-Mei-Timestamp`,
   `X-Mei-Nonce`) so extension requests that send replay headers are not blocked
   by preflight; auth/replay enforcement is unchanged.
6. Extension companion v1.5 adds quick-send actions, a highlight selection
   mode, context menus and commands (MV3 service worker `background.js`);
   capabilities checks keep it compatible with older desktops.

## Verification

- `tests/test_bridge_v15.py` — new actions, per-device pairing/rotation/
  revocation, study start/stop validation, sync apply and limits.
- `tests/test_extension_bridge_http.py` — real HTTP/CORS including replay
  headers, sync GET/POST and token requirement.
- `tests/test_extension_bridge_js.py`, `tests/js/bridge.test.js` — manifest
  permissions, background worker presence and payload shapes.
- `docs/BRIDGE_PROTOCOL.md` documents the endpoints and actions.
