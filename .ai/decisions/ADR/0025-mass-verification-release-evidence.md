# ADR-0025 — Mass verification matrix and reproducible release evidence

- Status: Accepted
- Date: 2026-12-30

## Context

Before 1.3.4.0 the suite held 4,343 tests. Release-readiness review wanted three
things that could be closed locally without inventing trust material: broader
coverage of every feature/button/combination, regression evidence for defects
found by that coverage, and reproducible evidence reports for the release
security checklist (secret scan, update-signing fail-closed checks, synthetic
data-safety/rollback checks). Authenticode signing, CI signing secrets and real
desktop/soak testing are external or hardware-dependent and must stay honestly
marked as blockers/NOT TESTED rather than simulated as passed.

## Decision

1. **Add mass test matrices without new production public API.**
   - `tests/test_mass_combinations.py` — 12,455 deterministic combination cases
     for themes/accents/QSS, command registry, URL/HTML helpers, adblock/DNR/
     cosmetic matching, extension/userscript parsing, password-origin rules,
     translation, FSRS/focus/routine/highlight/task/note/tab-set/device services.
   - `tests/test_mass_prefs_services.py` (2,545) and
     `tests/test_mass_core_matrix.py` (1,157) — preference/helper/core matrices.
   - `tests/test_mass_service_flows.py` (218) — fresh-profile service workflows
     across life/personal/plan/flashcards/focus/links/highlights/snapshots/
     monitors/imports/automation/backup/security/bridge helpers.
   - `tests/test_mass_ui_matrix.py` (528) — headless offscreen matrix clicking
     every button (142 dialog + 106 page) individually, after hostile input,
     twice, and through safe verbs/toggles/combos for 34 dialogs and 4 pages
     with modal/file/network/process calls stubbed and Qt slot exceptions
     surfaced as test failures.
   - No production `litebrowser` public def/class is added, so the capability
     ledger remains unchanged.
2. **Fix defects exposed by the matrix** (bug fixes, no behavior weakening):
   - `SettingsPage._open_device_manager` used nonexistent `self.base_dir`; it
     now passes `self.shell.profile_dir` (the “Manage paired devices…” button
     was broken).
   - `adblock._matches_domain` lowercases the host; DNR empty-filter and
     malformed raw-filter inputs are rejected instead of raising/miscompiling.
   - `local_content_policy.is_file_url` returns False for non-string inputs.
3. **Add reproducible release evidence tools** (scripts under `tools/`, reports
   under `docs/reports/`):
   - `tools/scan_secrets.py` scans git-tracked + untracked non-ignored public
     files for key/token shapes and dangerous filenames; placeholder fixtures
     are filtered; exits non-zero on real findings.
   - `tools/update_signing_evidence.py` validates the pinned raw 32-byte Ed25519
     public key, proves unsigned/half-configured/`require_signature` refusals,
     and exercises ephemeral-key sign/verify/tamper/wrong-key/unknown-key/
     revoked/missing-id paths with the trust map patched only in-process. It
     never creates or commits a key and explicitly records that the real pinned
     private half was not available locally.
   - `tools/data_safety_evidence.py` exercises synthetic-profile backup
     verification and secret exclusion, preview/confirmation/pre-restore
     backup, interrupted-restore rollback, record restore (confirmation and
     `as_new` non-overwrite), corrupt-store warning/quarantine/write refusal,
     3/25 migration coverage, scheduler idempotence/failure/block, and
     deduplicated conflict archive + resolution history; it lists real GUI,
     disk-full, power-loss, live two-device sync and real-profile migration as
     NOT TESTED.
4. **English locale defaults**: translation target defaults to `en` (prefs and
   `translation_service`), Google/Bing translate tabs use `tl=en`/`to=en`, and
   web spellcheck configures `en-US` only; `Accept-Language` was already
   `en-US,en;q=0.9`. Shipped UI/help/web labels were already English and remain
   gated by `tests/test_english_interfaces.py`; personal bundled-site content
   and user data are not rewritten.
5. **Release verdict policy**: local evidence can clear automated gates and
   closed-beta readiness only. Stable publishing remains blocked until the
   maintainer provisions the pinned key's private half in CI secrets and
   Authenticode in the external signing provider; binary stays visibly marked
   unsigned and SmartScreen caveat stays in release notes. Real desktop,
   disk-full, power-loss, live sync and 8–72 h soak checks stay NOT TESTED until
   actually performed.

## Consequences

- Test collection grows to ~21.3k cases; the mass combination/service/core
  suites are fast (seconds), while the full suite remains a few minutes.
- The UI matrix runs offscreen with `QDialog/QMenu/QMessageBox/QInputDialog/
  QFileDialog` and process/network calls stubbed; it proves button handlers do
  not raise and survive re-entry, not that native window painting is correct.
- Evidence scripts are release tooling only, not runtime features; they hold no
  secrets and their JSON reports are committed as release evidence.
- No security control was removed or relaxed; no fake private key, certificate
  or signing secret was created.

## Verification

- `python -m pytest -q -p no:randomly` (full suite; exact totals recorded in
  `.ai/memory/CURRENT_STATE.md`).
- `python -m ruff check --select F401,F811,F841,F821 litebrowser tests tools`.
- `python tools/scan_secrets.py` → `docs/reports/secret-scan.json`.
- `python tools/update_signing_evidence.py` →
  `docs/reports/update-signing-evidence.json` (13/13 checks).
- `python tools/data_safety_evidence.py` →
  `docs/reports/data-safety-evidence.json` (11/11 checks).
- Packaged `engine_exe_smoke.ps1` for `dist/Mei.exe` after rebuild.
