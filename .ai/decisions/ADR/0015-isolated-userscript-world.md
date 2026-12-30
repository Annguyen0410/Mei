# ADR-0015 — Userscripts default to an isolated world

- Status: Accepted
- Date: 2026-12-30

## Context

F-24/F-38 documented that all injected scripts ran in the page's `MainWorld`.
Credential capture was moved to an isolated `ApplicationWorld` (ADR-0008), but
user-authored userscripts still shared the page's JavaScript globals and could
be interfered with by — or interfere with — the page.

## Decision

1. Userscripts parsed by `core/userscript_header.py` are injected through
   `window_nav_mixins._inject_user_script` into `QWebEngineScript.ScriptWorldId.UserWorld`
   by default (`services/userscript_service.py`, world = `isolated`).
2. Scripts that need page globals opt in explicitly: `@grant none` or
   `@mei-world main`, plus legacy scripts with no `@name`/`@match` metadata.
3. The userscript manager UI (`ui/dialogs/sessions.py::show_extensions_dialog`)
   installs from text/file/URL through bounded fetches, lists parse errors,
   toggles scripts and removes them; it never grants vault access.
4. Page-level app scripts (forced dark, highlights, WebGL toggle) remain in the
   main world by design — they mutate the DOM and hold no credentials (F-38).

## Verification

- `tests/test_userscript_manager.py` — header parsing, install/dedupe/limits,
  safe_http URL installs, enabled/disabled scripts and world selection.
- `tests/test_hardening_2026.py` and `tests/test_architecture_boundaries.py`
  keep the injection path and module reachability pinned.
