# ADR-0024 — MV3 dynamic DNR + runtime ruleset toggles and startup caches

- Status: Accepted
- Date: 2026-12-29

## Context

ADR-0022 bounded the local MV3 extension runtime to static
`declarativeNetRequest` rulesets: extensions could declare rules in the
manifest, but `chrome.declarativeNetRequest.getDynamicRules`,
`updateDynamicRules` and `updateEnabledRulesets` were unavailable, so ordinary
filter/rule extensions could not adjust rules at runtime or toggle bundled
rulesets. At the same time, startup profiling of the QtWebEngine shell found
three avoidable costs: bundled-site search roots were rebuilt with filesystem
and env lookups for every built-in site, every `urlChanged`/`loadStarted` sync
called synchronous `QWebEngineHistory.canGoBack/canGoForward` IPC (about 70 ms
on a cold renderer), and the application-wide event filter was installed
before construction finished (~18k Python filter calls per shell).

## Decision

1. **Dynamic DNR + runtime rulesets** (`services/extension_runtime.py`):
   - `chrome.declarativeNetRequest.getDynamicRules(cb)` /
     `updateDynamicRules({removeRuleIds, addRules}, cb)` and
     `updateEnabledRulesets({enableRulesetIds, disableRulesetIds}, cb)` resolve
     Promises and invoke callbacks consistently with the existing shim.
   - Dynamic rules use Chrome's positive-integer id requirement, the same
     validated condition/action set as static rules (block/allow only; bounded
     urlFilter/regexFilter/domains/resource types/methods), and a 1000-rule
     per-extension / 5000 total cap. Updates are sent through the existing
     per-page-token-gated `mei-capture://ext-storage` bridge with
     `op=dnr`/`op=rulesets`, require the declared `declarativeNetRequest`
     permission, reject malformed input/duplicates/unknown ids/oversized
     payloads, and refuse private/off-the-record pages in the UI layer.
   - Persisted state is one file per extension under `Extensions/mv3/<id>/`:
     `dynamic_rules.json` (atomic write, max 2 MB, normalized Chrome-shaped
     rules) and `rulesets.json` (effective enable/disable state, max 64 KB).
     These runtime files are skipped when copying an unpacked extension source
     and preserved across an in-place reinstall like `storage.json`.
   - `enabled_dnr_rules()` feeds static + dynamic rules into the existing
     `TrackingBlocker` matcher; `_sync_extension_dnr_rules` refreshes on the
     originating window immediately after a successful DNR/ruleset bridge
     update, and the file signature cache also notices state changes.
   - Extensions dialog reports total network rules with a static + dynamic
     breakdown. `modifyHeaders`, `redirect`, `allowAllRequests`, service
     workers, Chrome Web Store installs and `chrome-extension://` remain out of
     scope; this is still a bounded local subset.
2. **Startup caches and deferred chrome work** (`core/app_paths.py`,
   `ui/main_window/window_topbar.py`, `ui/main_window/window_nav_mixins.py`,
   `ui/app_shell.py`):
   - `_bundled_site_search_roots()` caches its tuple by every external input
     (app dir, env override, frozen/executable state, `_MEIPASS`, runtime/data
     roots, dev sibling roots, support root) and returns a fresh list copy.
   - `TopBarMixin.sync_navigation(..., update_history=True)` keeps the default
     API; `on_load_started` and `update_urlbar` while `mei_loading` is true skip
     the synchronous history query, and `on_load_finished` refreshes it once.
     Back/forward buttons remain enabled until the commit completes.
   - The AppShell application-wide event filter is installed in
     `_deferred_init` after first paint (guarded by `_app_filter_installed`);
     shutdown removes it only when installed. Direct `eventFilter` behavior is
     unchanged.

## Consequences

- Extensions that only need local block/allow rule changes or bundled ruleset
  toggles can run without a service worker; evaluator ordering remains
  priority-based (allow wins ties) as in ADR-0022.
- New per-extension files are covered by the same profile storage/bounds rules
  as `storage.json`; corrupted or over-limit files are ignored rather than
  loaded, and DNR writes remain token- and permission-gated. No new public
  Python API symbol was added, so the capability ledger row was updated in place.
- Offscreen startup profiling (first shell, cProfile, dev machine) improved from
  about 2.39 s to 1.03 s in cumulative AppShell construction. The changes do not
  alter security controls; the event filter still handles Quit/key/mouse events
  once the window is shown.

## Verification

- `tests/test_extension_runtime_v17.py` — dynamic rule persistence/validation,
  permission gate, ruleset toggle/compiled-rule effects, and a Node shim test
  for Promise/callback dynamic DNR + ruleset APIs.
- `tests/test_chain_manifest.py` — bundled-root cache returns copies and
  invalidates on env override.
- `tests/test_browser_topbar.py` — `sync_navigation` can skip history IPC during
  load and still updates reload state.
- `tests/test_appshell_characterization.py`, `tests/test_textselect_palette_sites.py`
  — shell event filter/popup behavior still pass with deferred installation.
