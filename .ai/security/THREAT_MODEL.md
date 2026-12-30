# Threat model

## Assets

1. Saved passwords and vault master password.
2. API keys, sync token, Android bridge token, proxy password (`secrets.dat`).
3. Browsing history, downloads, notes/tasks and AI conversations.
4. Profile isolation: one profile's data must not appear in another, and private sessions
   must leave no persistent trace.
5. Integrity of the binary and updates (signed releases, pinned keys).
6. User trust in privacy claims (cookies, referrer, IP, adblock).

## Adversaries

| Adversary | Capability |
|---|---|
| Hostile website | Arbitrary JS/HTML, redirects, malformed URLs, downloads, permission prompts |
| Malicious filter list / subscription | Large or crafted text, redirects, attempt to exfiltrate |
| Malicious extension payload | Crafted JSON/zip with oversized or deceptive tab data |
| Network attacker | DNS rebinding, TLS interception, redirect manipulation |
| Local attacker (same machine, other user) | Reads profile files, copies them to another machine |
| Accidental self-harm | User pastes malformed data; app overwrites a vault on a typo |

Out of scope: a compromised OS/kernel, a malicious Qt/Chromium build, physical access to
an unlocked session, and anonymity against a global network observer.

## Threat → control map

| Threat | Control | Where |
|---|---|---|
| DNS rebinding to localhost/private IP | Resolve once, reject any non-public answer, pin the socket to that IP | `services/safe_http.py` |
| Redirect to a private host or HTTPS→HTTP downgrade | Re-validate each hop; refuse downgrade | `safe_http.redirect_target` |
| Proxy silently bypassed | Refuse to fetch when a proxy is configured unless caller chose direct | `safe_http.fetch` |
| Origin confusion (`evil-example.com` vs `example.com`) | Parsed origin equality, exact host/subdomain checks | `safe_http`, `password_manager`, `engine_identity` |
| Private session persisted | OTR profile policy + explicit private flags on writers | `tab_manager`, `browser_page`, `window_tools` |
| Malicious filter list exhausts memory / traverses paths | Size/line/rule caps, hash cache names, atomic write, last-known-good | `browser/adblock.py` |
| Zip bomb / deceptive extension payload | Member size cap, in-memory read, schema validation, no extraction | `services/extension_bridge.py` |
| Credentials in logs/reports | Redaction registry, diagnostics excludes secrets | `core/log.py`, `core/secret_store.py`, `services/diagnostics.py` |
| Vault wiped by wrong master password | `locked` status refuses writes; legacy migration is additive | `services/password_manager.py` |
| Update tampering | Signature against pinned keys | `services/update_signature.py`, `update_keys.py` |
| Local file exfiltration via `file://` | Trusted-folder policy + explicit prompt | `browser/local_content_policy.py` |
| Fingerprinting | Low-entropy Client Hints stripped outside sign-in origins; no JS spoofing | `browser/adblock.py`, `engine_identity.py` |
| Malicious extension package (zip/crx) | Size/member/expansion caps, path validation/refusal of encrypted entries, token-gated storage, private refusal; CRX signature is NOT verified (documented) | `services/extension_runtime.py` |
| Malicious static DNR rules / ReDoS regex | Rule count/file/pattern caps, safe regex subset (no groups/alternation/lookarounds/backrefs, max 6 quantifiers), condition key allowlist | `extension_runtime.py`, `adblock.py` |
| Page text leaked by translation | Explicit once-per-profile consent (never persisted in private), bounded batches only visible text, no HTML/cookies/credentials | `translation_service.py`, `window_webtools_mixins.py` |
| LAN bridge eavesdrop / MITM | Optional TLS 1.2+ with profile-local self-signed P-256 cert and `MEI2` SPKI pin; default remains plaintext HTTP (documented risk); Android must verify pin, extension needs OS trust | `services/bridge_tls.py`, `android_bridge_service.py` |

## Entry points (attack surface)

- **URL bar / omnibar** → navigation, search, local-file detection.
- **Every page request** → interceptor.
- **Permission prompts** → `BrowserPage._on_permission_requested`.
- **Download requests** → profile signal → `handle_download_request`.
- **Extension import** → file/zip/encoded query.
- **Android bridge HTTP server** → loopback endpoints with token.
- **Clipboard / drag-drop** → URL and file drops.
- **Profile files on disk** → parsed on startup and by backup/restore.
- **AI provider responses** → treated as untrusted text, rendered not executed.
- **Update metadata** → parsed, signature-checked.

## Accepted risks / limitations (documented, not hidden)

1. **Proxy covers page traffic only after restart.** Chromium reads `--proxy-server` at
   startup; the VPN hub says so. The leak test compares the browser's visible IP with the
   direct path — it does not test DNS resolution or WebRTC candidates (F-18).
2. **App-level `safe_http` features do not use the proxy**; they refuse rather than bypass.
3. **Userscripts and local MV3 extension content scripts default to the isolated
   `UserWorld`** (ADR-0015/ADR-0020); page-global opt-ins (`@grant none`,
   `@mei-world main`) and DOM-mutating app scripts stay main-world by design
   (F-38). Extension code and userscripts remain untrusted user code: never
   hand them vault values or native handles. CRX signatures are not verified.
4. **Python/Qt cannot guarantee memory zeroization.** The vault limits exposure (Fernet
   objects, no logging, no clipboard auto-copy) but does not claim secure erasure.
5. **Qt patch stream** is pinned to a floor (currently 158 for WebEngine 6.140.1) and gated in CI;
   the bundled Chromium is whatever Qt ships.
6. **Non-Windows secret storage is owner-only files**, stated in the UI/status.
7. **LAN bridge defaults to plaintext HTTP** (F-35 residual risk); optional TLS/SPKI
   mode (`MEI2`) is available but extension `fetch` cannot custom-pin a self-signed cert,
   so MEI2 from the extension needs OS/browser trust.
8. **Inline translation is online-only** and sends visible page text to Google after
   consent; native HTML5 PiP is unavailable so the media mini-player is a fallback.
9. **Evidence tools are smoke evidence**: site matrix / auth diagnostics / short soak /
   memory compare do not equal WPT, a real-account login/passkey ceremony, or 8–72 h
   stability.
