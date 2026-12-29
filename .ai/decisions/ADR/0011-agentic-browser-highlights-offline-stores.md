# ADR-0011 — Agentic browser control and the 1.1 local study stores

- Status: Accepted (2026-12-29)

## Context

Mei 1.1 adds features that cross the browser/UI/service boundary: an AI-planned
agent that operates the live browser, persistent page highlights painted by an
in-page script, offline HTML snapshots, Study Builder, Study Packs, optional FSRS
review history, Starter Packs, and optional local screen OCR. These touch data
ownership, security boundaries and feature integration, so the decisions are
recorded here.

## Decision

1. **Agentic browser control is opt-in, approval-first and mediated.**
   - Policy/planning live in `services/browser_agent_service.py` (no Qt); the only
     code touching the live engine is `ui/browser_agent_controller.py`.
   - `agent_policy.json` stores `{enabled, allowed_domains, blocked_domains}` per
     profile; `enabled` defaults to false. `allowed_domains` defaults to `["*"]`
     only so enabling the feature is usable; operators can narrow it.
   - Only `http`/`https` URLs without embedded credentials are allowed. Allowlist
     and blocklist both apply. Password/token/card selectors and secret-looking
     fill values are refused; fill values are max 1000 chars.
   - Plans are capped at 12 steps, validated again immediately before execution,
     and require explicit confirmation in the dialog. No step runs without
     approval.
   - Private tabs are refused before any script runs. Action logs record every
     attempted step in `agent_log.json` with fill values replaced by `***`.
   - Stop is checked before the next step and during settle delays; Undo reverses
     navigation, new/closed tabs, fills and scrolls.
   - Page text is treated as untrusted input in prompts; deterministic rules plan
     common goals when AI is unavailable.

2. **Highlights use a custom navigation channel, not privileged injection.**
   - The selection bubble in `browser/browser_page.py` sends actions by navigating
     a hidden anchor to `mei-capture://<action>?...`; `acceptNavigationRequest`
     intercepts `mei-capture` in the main frame and emits
     `captureActionRequested(str)`, so the browser layer never imports services.
   - `services/highlight_service.py` owns `highlights.json` (`version` 1, additive
     fields including `note_id` and `card_id` back-references). Conversion to
     notes/cards goes through `personal_service` / `flashcard_service`.
   - Web highlights are painted by a DOM text-node walk (`<mark>` elements, never
     `innerHTML`); the script clears prior marks so reloads are idempotent.
   - Private profiles are checked before saving a highlight, capture or snapshot.

3. **Offline snapshots are atomic per-profile HTML + text pairs.**
   - `services/offline_snapshot_service.py` owns `snapshots/` and `snapshots.json`;
     files are written atomically, inject `<base href>` for relative links, and
     attach `snapshot_id` / `offline_available` to the existing saved page record.
   - Snapshot search reads the stored text file and returns bounded snippets.
   - Reading progress writes to the existing saved page via
     `life_service.set_reading_progress` from a 4-second timer, only when the active
     regular browser URL matches a saved page and movement exceeds the threshold.

4. **Study Builder, Study Packs, FSRS and Starter Packs stay additive.**
   - `study_builder` returns a preview object and writes only ticked items through
     existing services; source URL/title/kind are recorded on cards and notes.
   - `.meipack` files carry a version, category map and hash; optional encryption
     uses AES-256-GCM with scrypt. Import never silently overwrites: merge choices
     are skip, rename or overwrite.
   - Review history is a new `review_history.json`; FSRS fields on cards are
     additive and SM-2 remains the default scheduler.
   - `starter_packs.py` writes only through existing services and records applied
     pack IDs in `prefs.json` (`starter_packs_applied`), making repeats idempotent.

5. **Local OCR uses only OS facilities.**
   - `services/ocr_service.py` runs Windows' built-in `Windows.Media.Ocr` via
     PowerShell with a timeout, passing the screenshot path through an environment
     variable and reading only stdout. No network call, no new Python dependency.
   - `ui/screen_ocr.py` owns the temporary PNG, hides the dialog for capture, and
     deletes the file in `finally`.

## Consequences

- New per-profile data lives in dedicated files owned by one service each;
  `prefs.json` gains only `agent_policy`-adjacent policy records in their own files
  plus `starter_packs_applied` and `review_scheduler`.
- Backups/sync that enumerate known stores should include the new JSON files in a
  future migration pass; current formats are additive and absence is treated as
  empty, so older profiles load unchanged.
- Agent control cannot run against private tabs and cannot type secrets through the
  fill guard: the validator rejects selectors/values matching password, token or
  card patterns, and the in-page scripts refuse `input[type=password]` for both
  click and fill.
- Offline snapshots preserve page links but are not a security boundary; opening a
  snapshot trusts the captured HTML inside the tab as with any saved page.

## Verification

`tests/test_highlights.py`, `tests/test_browser_agent.py`,
`tests/test_study_builder.py`, `tests/test_study_pack.py`,
`tests/test_review_advanced.py`, `tests/test_offline_snapshots.py`,
`tests/test_starter_packs.py`, `tests/test_ocr.py`, plus
`tests/test_capability_ledger.py`, `tests/test_architecture_boundaries.py` and
`tests/test_qt_facade.py`.
