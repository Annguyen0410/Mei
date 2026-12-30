# Mei bridge protocol (API v1, extension companion v1.7)

The Android bridge in `litebrowser/services/android_bridge_service.py` serves
MeiRemote/Android and the unpacked Mei browser extension
(`Extensions/tab-window-bridge/`). It binds loopback by default (LAN mode is
opt-in and private/link-local only). Every request needs the pairing bearer
token; CORS preflight is answered only for extension origins.

## Authentication

- Pairing code: `MEI1|<host>|<port>|<token>` (legacy shared device token) or
  `MEI1|<host>|<port>|<device_token>` from **New extension pairing code**,
  which registers a separate revocable device in `device_registry.py`.
- Optional TLS mode (`mobile_bridge_tls` pref, Settings → Mobile Bridge → **Use
  HTTPS with SPKI pin**): the bridge listens with TLS 1.2+ using a profile-local
  self-signed P-256 certificate (`<profile>/bridge_tls/`) and emits
  `MEI2|<host>|<port>|<token>|<spki_pin>` (pin = 32-byte base64url SHA-256 of
  the certificate's SubjectPublicKeyInfo, 43 chars). Clients must send `https://`
  requests and verify the pin. The browser extension v1.7 stores the pin and
  switches scheme, but browser `fetch` cannot custom-pin, so MEI2 from the
  extension requires the certificate to be trusted by the OS/browser; the
  Android app is expected to pin the SPKI hash. Without TLS the bridge remains
  plaintext HTTP on loopback/LAN as before.
- Header: `Authorization: Bearer <token>`.
- Replay headers: `X-Mei-Timestamp`, `X-Mei-Nonce`. Replay enforcement is
  mandatory for clients advertising `Mei-Android >= 2.0`; 1.x clients are
  still accepted. Responses report `X-Mei-Replay`.
- Failed auth is limited to 8 attempts/minute/IP.

## Read endpoints (GET)

| Endpoint | Purpose |
|---|---|
| `/api/mobile/ping` | Liveness + capabilities |
| `/api/mobile/capabilities` | Protocol version, supported actions, read/sync/upload descriptors |
| `/api/mobile/today` (`?day=YYYY-MM-DD`) | Today's desk from `desk_service.build_desk` |
| `/api/mobile/study` | Active study session (`study_session.active_session`) |
| `/api/mobile/sync` | Full sync snapshot computed by `sync_service._bundle` |

## Write endpoints (POST)

### `POST /api/mobile/ingest`

Envelope:
`{ "action": "...", "source": "...", "timestamp": "ISO-8601", "payload": { ... } }`

Supported actions (`SUPPORTED_ACTIONS`):

- `create_note`, `append_to_library`, `create_task`, `import_tabs_batch`,
  `upload_file_reference`, `save_page`, `save_selection`, `create_drawing`,
  `open_app`
- `save_reading_list` — http(s) URL + summary, optional tags
- `save_highlight` — text + http(s) URL, optional `color` (yellow/green/blue/
  pink/purple) and tags; `save_selection` with `"as": "highlight"` is the
  equivalent
- `create_bookmark` — http(s) URL; deduped by URL, returns `created: true/false`
- `study_session_start` — requires `item_id` or `block_id`, optional `minutes`
  within the service's bounds
- `study_session_stop` — optional boolean `complete` (default `true`), returns
  the credited summary

### `POST /api/mobile/sync`

Body is a sync bundle (`sync_service._bundle` shape). The bridge validates
types and `sync_service` limits (`MAX_BUNDLE_ROWS`, `MAX_BUNDLE_STRING`,
depth/keys), then merges via `sync_service._apply_bundle_result` with conflict
archiving and no silent deletion. Known store keys must be lists, except
`personal_plan` which must be an object. Returns
`{ "ok", "status", "applied", "received_at", "error" }`; HTTP 400 for
malformed/oversized bundles, 500 for merge failures.

### `POST /api/mobile/upload`

Multipart upload with bounded size; see `/api/mobile/capabilities`
(`upload`).

## Sync stores

`tasks`, `events`, `boards`, `saved_pages`, `highlights`, `notes`, `bookmarks`,
`history`, `personal_plan`, `flashcards`, `entity_links`.

## Extension companion v1.5

- Quick-send buttons: save page, reading list, bookmark, task, selection as
  note/card/saved page/highlight.
- Context menus and commands: `Alt+Shift+S` save page, `Alt+Shift+H` save
  selection, `Alt+Shift+T` create task, `Alt+Shift+M` open popup; the action
  badge shows ✓/!.
- The extension checks `/api/mobile/capabilities` and falls back to older
  actions when a newer desktop build lacks one.
