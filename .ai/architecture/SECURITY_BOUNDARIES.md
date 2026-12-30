# Security boundaries

> **1.2 local memory and Copilot boundary (ADR-0012):** Reading Memory is per-profile
> and local-only; the page-load hook and `remember_page` both refuse private tabs,
> the capture script never reads form values and returns nothing when a password
> field exists, and `reading_memory_service` rejects non-http(s) URLs, embedded
> credentials, sensitive path segments (login/auth/checkout/verify) and token-like
> query parameters before any write. Storage is bounded (500 pages, 60,000 chars
> each) and can be paused, forgotten per page/site, or cleared. Key points and tab
> digests run deterministically off-device with no network or AI call: private tabs
> preview key points in memory only and are excluded from digests; Study Builder is
> refused on private tabs; password pages are skipped by the shared capture script.

> **1.1 agent control boundary (ADR-0011):** `browser_agent_service` validates
> http(s)-only URLs (no embedded credentials), per-profile opt-in policy and
> allow/blocklists, blocks password/token/card selectors and secret-looking fill
> values, caps plans at 12 steps; `ui/browser_agent_controller` refuses private
> tabs, logs redacted params to `agent_log.json`, and stops before the next step
> on request. Highlights/captures/offline snapshots/reading progress all skip
> private profiles; `mei-capture://` is intercepted before navigation in the main
> frame only. Local OCR calls Windows PowerShell + OS OCR with a bounded timeout
> and deletes the temporary screenshot; no network request is made.

## Trust table

| Component / input | Trust | Rule |
|---|---|---|
| Page JavaScript, page HTML, page titles | **Untrusted** | Never `eval`; never interpolate into `runJavaScript` without `json.dumps`; AI treats page text as data |
| Extension payloads (`extension_imports.json`, zip) | **Untrusted** | Schema-validated, size-bounded, no path extraction |
| Android/extension bridge requests | **Semi-trusted** | Loopback/LAN-private only + bearer token (per-device hashed or legacy), replay headers for ≥2.0 clients; sync bundles type- and size-validated before `sync_service` merge |
| User scripts | **Untrusted user code** | Isolated `UserWorld` by default; explicit `@grant none`/`@mei-world main` opt-in; no secrets |
| `file://` documents | **Untrusted** | Only trusted folders load (`local_content_policy`) |
| Profile JSON files | **Untrusted on read** | Bounded reads, malformed rows skipped, never crash the app |
| Update artifacts | **Untrusted** | Signature checked against pinned keys (`update_keys`, `update_signature`) |
| `safe_http` responses | **Untrusted** | Byte/time caps, redirect revalidation, no proxy bypass |
| App code, `core/` | Trusted | Holds the privilege; must validate everything above |

## Origin boundary

Origin identity is computed from parsed URLs, never string prefixes:

- `services/safe_http.normalize_http_url` — scheme allowlist, IDNA host, default-port
  removal, credentials rejected, control characters rejected, IPv4/IPv6 handling.
- `services/page_monitor.normalize_url` — same shape plus local-host refusal.
- `services/password_manager._normalize_origin` — exact `scheme://host[:port]` matching;
  host-only legacy entries are interpreted as HTTPS, never released on a downgrade.
- `browser/engine_identity.is_sign_in_host` — exact host or subdomain of an exact host.

A suffix/substring comparison over raw URL text is a defect. `tests/test_safe_http.py`
and `tests/test_password_manager.py` hold the adversarial cases.

## Profile boundary

- A profile directory is the isolation unit for cookies, cache, localStorage, IndexedDB,
  service workers, permissions, history, downloads and the vault.
- Each window creates `MeiProfile-<slot>` with its own persistent storage and cache paths.
- **Off-the-record profiles** (`TabManager._build_browser`) force
  `NoPersistentCookies` + `MemoryHttpCache`, skip the password-capture script, refuse to
  persist permission decisions, are never hibernated, and are excluded from session,
  tab-set and AI context payloads.
- Anything that writes to `base_dir` on behalf of a page must know whether the page's
  profile is off-the-record. Downloads now do (`_record_download(private=...)`).

## Private browsing: what it does and does not promise

Promised and enforced: no persistent cookies/cache for the private profile, no saved
permissions, no session/tab-set entries, no AI page context, no download record.

Not promised: anonymity from the network, protection from extension-level activity,
or resistance to OS-level tracing (files still land on disk when the user saves them).
The Privacy dialog and User Guide must not claim more than this.

## File-system boundary

- Downloads: user-chosen path, engine writes, app records metadata only.
- Backups/restores: explicit allowlist (`core/storage_catalog.py`); `secrets.dat`,
  credentials, logs, caches and profile-internal temp files are excluded.
- Filter cache: sanitized label + URL hash (`_cache_filename`) and atomic replace.
- Extension zip import: reads members in memory, refuses members over 32 MB; no
  extraction, so archive paths cannot traverse.
- Local MV3 extensions live under `Extensions/mv3/<id>/` per profile with
  bounded copies (200 files, 5 MB total, 1 MB per file, allowed suffixes only,
  hidden files skipped, staging + backup swap). Storage is `storage.json`
  (512 KB per extension, 128 KB per value); dynamic DNR rules live in
  `dynamic_rules.json` (1000 rules/extension, 2 MB) and runtime ruleset
  overrides in `rulesets.json` (max 16 ids per update, 64 KB). All three are
  written atomically only after the per-page token check; DNR ops additionally
  require the declared `declarativeNetRequest` permission; private
  profiles/off-the-record tabs are refused.
- Local documents: `LocalContentCanAccessRemoteUrls` on, `LocalContentCanAccessFileUrls`
  **off**; arbitrary `file://` navigation is blocked with an explicit user prompt.

## Network boundary

| Path | Control |
|---|---|
| Page traffic | Chromium through the configured proxy flag; interceptor applies blocklist/HTTPS-only. Filter rules are bounded (file size, lines, pattern chars/wildcards) and support only a safe regex subset (200 chars, 6 quantifiers, no groups/alternation/lookarounds/backrefs), `$removeparam` redirect cleanup and `$badfilter`; scriptlets/`$redirect`/`$csp`/unsupported options are skipped. Path/wildcard rules are translated to bounded escaped regexes. Bounded cosmetic CSS (`##selector`/`domain##selector`/`#@#`, restricted selector alphabet, 20k rules, 400 KB CSS cap) is injected as one `<style>` on page load; static + dynamic MV3 DNR rules are validated/bounded (1000/extension, 5000 total) before the same matcher |
| App `safe_http` fetches | Public IP pinning, TLS verification with SNI, redirects revalidated, proxy refused unless explicit |
| Inline translation | Explicit once-per-profile consent (never persisted in private tabs); only bounded visible text batches are sent to `translate.googleapis.com` over HTTPS; original text retained for restore; no page HTML/cookies/credentials sent |
| Android bridge | Loopback bind, token auth, no remote addresses; optional TLS 1.2+ with profile-local self-signed P-256 cert and `MEI2` SPKI pin (Android must pin; extension fetch needs OS trust) |
| AI providers | Opt-in; loopback for local models; no page/private context by default |
| Update check | Product-tagged channel, signature verification before install |
| WebRTC/DNS | `WebRTCPublicInterfacesOnly` defaults **on** (`webrtc_public_only` pref, can be disabled in Privacy dialog) so WebRTC cannot enumerate private LAN IPs; **no DNS-over-HTTPS control** in QtWebEngine and **no automated leak test**; only the VPN hub compares visible IP vs direct IP |

## Extension boundary

- Extensions are not a full WebExtension runtime: the shipped `Extensions/` folder and
  the companion bridge move window/tab metadata and explicit capture actions through the
  loopback bridge (`docs/BRIDGE_PROTOCOL.md`), not arbitrary WebExtension code.
- Local MV3 extension runtime v1.8 (`services/extension_runtime.py`, ADR-0020, ADR-0022,
  ADR-0024) is a **bounded subset**: explicit user install from a folder or local `.crx`
  (CRX2/CRX3 container unpack, signature **not** verified; 20 MB package/1 MB header/5 MB
  expansion/200 files bounds, encrypted entries and unsafe paths refused); manifest paths
  validated with `safe_child_path`; unsupported permissions/service worker only warned, not
  granted; content scripts run on http/https in isolated `UserWorld` with a per-page random
  token; `chrome.storage.local` (and local-only `storage.sync` alias) writes require a
  matching token on `mei-capture://ext-storage` and are refused for off-the-record/private
  profiles; popup and options pages are local documents with inlined extension CSS/JS only;
  `chrome.tabs.query`/`getCurrent` expose only the current tab's id/url/title; static and
  dynamic `declarativeNetRequest` rules (block/allow only, positive integer dynamic ids,
  bounded condition keys/patterns/domains) and runtime `updateEnabledRulesets` require the
  declared permission and are compiled into `TrackingBlocker`; dynamic DNR
  updates/removals are bounded and persisted atomically, and `modifyHeaders`/`redirect`/
  `allowAllRequests` remain unsupported. No Chrome Web Store, `chrome-extension://` origin,
  service worker, full `chrome.tabs`, `webRequest`, `host_permissions` execution, native
  messaging or background service worker. Extension code is untrusted user code and must
  never receive vault values or native handles.
- Companion extension v1.7 queues failed menu/shortcut sends in `chrome.storage.local`
  (max 50, oldest dropped; at-least-once retry when the bridge is reachable). The queue
  carries only the same action/payload already sent to the bridge and never stores
  credentials; pairing settings remain in `meiBridgeSettings`. It parses and stores the
  `MEI2` SPKI pin and switches to HTTPS, but browser `fetch` cannot custom-pin a self-signed
  certificate: using MEI2 from the extension requires OS/browser trust for that cert.
- Userscripts default to the isolated **UserWorld** (`services/userscript_service.py`,
  `window_nav_mixins._inject_user_script`); scripts that need page globals must opt in
  with `@grant none` or `@mei-world main` (ADR-0015). Headerless legacy scripts also run
  in the main world for compatibility. Userscripts are user-supplied code and must never
  receive vault values or native handles.
- Credential capture runs in the isolated `ApplicationWorld` (ADR-0008).
- Page-level app scripts (forced dark, highlights, WebGL toggle, reader style) stay in
  the main world by design and hold no credentials (F-38). The default bridge is still
  loopback/LAN HTTP with bearer tokens, replay headers and per-device revocation; optional
  Settings TLS serves TLS 1.2+ with a profile-local self-signed cert and MEI2 SPKI-pinned
  code. Private bridge keys inherit profile file permissions; they are not additionally
  encrypted at rest (same boundary as other profile data, secrets stay in `secret_store`).
- Extension bridge pairing can issue a named per-device token
  (`pairing_code_for_device`); the extension bridge CORS allowlist answers only extension
  origins and now advertises the replay headers.
- The browser-import dialog reads Chromium profile files (Bookmarks JSON, copied History
  SQLite, password CSV) only on explicit user action; password values go straight to the
  encrypted vault and are never logged, shown or written to history.

## Authentication / secrets boundary

- `secret_store`: DPAPI (current user) on Windows; 0600 JSON elsewhere with an explicit
  "not encrypted at rest" warning; no silent plaintext migration path.
- Password vault: PBKDF2-SHA256 (390,000 iterations, 16-byte salt) + Fernet; a vault that
  cannot be decrypted is **locked**, never overwritten.
- Secrets never enter logs, diagnostics, backups, sync bundles, AI prompts or history.
- Command-palette quick actions and Focus mode (1.3.0.0) only route through existing
  shell dispatch/dialogs or toggle widget visibility; they add no new persistence,
  network path, secret access, or private-browsing bypass. Passcode-gated workspaces
  still prompt through `switch_workspace`.
