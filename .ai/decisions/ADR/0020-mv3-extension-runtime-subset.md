# ADR-0020 — Bounded Manifest V3 extension runtime subset + offline bridge queue

- Status: Accepted; extended by ADR-0022 (v1.7 adds local `.crx` unpack,
  options page, read-only current-tab `chrome.tabs.query`/`getCurrent`,
  `chrome.storage.sync` local alias and static `declarativeNetRequest` subset)
- Date: 2026-12-31

## Context

QtWebEngine has no Chrome WebExtension runtime or `chrome-extension://`
origin, and full MV3 service workers, `chrome.tabs`/`webRequest`,
`declarativeNetRequest`, host permissions and the Chrome Web Store are not
available. Users still want Chrome-like extensions, and the companion
`Extensions/tab-window-bridge` extension loses actions when Mei is closed.

A small, inspectable local runtime can cover content scripts, local storage,
in-page runtime messaging and an action popup without pretending to be Chrome.

## Decision

1. `litebrowser/services/extension_runtime.py` implements a **bounded local
   MV3 subset** per profile under `Extensions/mv3/`:
   - install from a user-chosen folder by bounded copy (max 200 files, 5 MB
     total, 1 MB per file, allowed suffixes only, hidden/storage files
     skipped, staging + backup swap, existing storage preserved);
   - `manifest.json` must be `manifest_version: 3` with a name; paths are
     validated with `safe_child_path`; unsupported permissions,
     `host_permissions` and `background.service_worker` are reported as
     warnings, never silently claimed as working;
   - supported API shim: `chrome.runtime.{id,getManifest,getURL,sendMessage,
     onMessage}` and `chrome.storage.local.{get,set,remove,clear}` (Promise and
     callback forms, `"storage"` permission required), plus `content_scripts`
     (`matches`/`exclude_matches`/`js`/`css`/`run_at`) and `action.default_popup`.
   - storage is JSON bounded to 512 KB per extension / 128 KB per value.
2. Content scripts are injected on http/https documents only, into the
   isolated `UserWorld` (`window_nav_mixins._inject_user_script`), with a
   per-page random token. Storage writes from the shim arrive through
   `mei-capture://ext-storage?...` (intercepted in `BrowserPage`), are compared
   with `secrets.compare_digest`, require a non-private profile with an
   `Extensions/mv3` root, and are validated before the atomic storage write.
   Private tabs never persist extension storage.
3. Extension list/install/popup/remove live in the Extensions dialog
   (`ui/dialogs/sessions.py`); the popup is a local `QWebEngineView` document
   built from the extension's own inline CSS/JS, not a remote page.
4. Companion extension `Extensions/tab-window-bridge` v1.6 adds a bounded
   offline queue (`meiBridgeQueue`, max 50, oldest dropped) for menu/shortcut
   sends when the desktop bridge is unreachable. The queue retries on startup
   and before later sends; any desktop response drops the item, network failure
   keeps it at the front. Delivery is explicitly **at-least-once** (a reply lost
   after a write can be retried), and the packed `MeiBridge-extension.zip` is
   rebuilt from the folder.

## Explicit non-goals (documented in UI/docs)

- No Chrome Web Store installation, no `chrome-extension://` pages, no
  `background.service_worker`, `chrome.tabs`, `webRequest`,
  `declarativeNetRequest`, `alarms`, `cookies` or `host_permissions`.
- No packed/protected extension updates, no native messaging host.
- No claim that arbitrary Chrome extensions run in Mei.

## Verification

- `tests/test_extension_runtime.py` — manifest validation/warnings, path
  escape refusal, install/storage bounds, generated content script shim,
  popup document inlining, storage message auth/ops/size caps.
- `tests/test_browser_features_v2.py` — extension storage capture channel with
  fake page/host, token requirement, private-profile refusal.
- `tests/test_extension_bridge_js.py` + `tests/js/bridge.test.js` — v1.6 JS
  helpers including offline queue and packed-zip parity.
