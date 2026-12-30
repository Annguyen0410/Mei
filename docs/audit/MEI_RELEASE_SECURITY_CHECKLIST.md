# Mei — Release Security Checklist

Current status for build **1.3.4.0** (verified 2026-12-30 on branch `main`).
A box is checked only with evidence attached; "it usually works" is not evidence.
Historical sections from earlier passes were superseded by the current status
below and by the evidence files under `docs/reports/`.

## 1. Engine

- [x] One production engine: PyQt6 6.12.2 / Qt 6.12.0 / QtWebEngine 6.140.1
      (Chromium 140.0.7339.264, security stream 158), pinned.
      Evidence: `tools/engine_report.py`, `tools/check_engine_security.py`.
- [x] `requirements.txt` and `pyproject.toml` agree; no default PyQt5 install.
- [x] Release workflow installs PyQt6 only (`--exclude-module PyQt5`).
- [x] No silent PyQt5 fallback in documentation.
- [x] Chromium major is readable at runtime (`qWebEngineChromiumVersion`).
- [ ] Manual upstream advisory audit beyond the enforced security floor
      (stream 158 >= floor 158 is tool-verified; release-note-by-release-note
      upstream audit is **NOT DONE**).
- [x] UA names Mei and the real Chromium major; no `Google Chrome` claim.
- [x] Global fingerprint-spoofing script removed; regression test present.
- [x] Compatibility limited to opt-in, sign-in-origin Client Hints.
- [x] Offscreen site matrix executed: 11/13 loaded; `w3.org` WebRTC page and
      PDF test file returned errors, YouTube body empty in offscreen probe.
      Evidence: `docs/reports/site-matrix-extended.json` / `.md`. Real desktop
      interactive browsing remains subject to manual verification.
- [ ] Hibernation behaviour checked on a real desktop with audio/download/forms
      (**NOT TESTED** on real desktop; policy is unit-tested).
- [x] Hibernation safety policy unit-tested.

## 2. Data

- [x] Atomic JSON writes for profile stores (`storage_utils.write_json`).
- [x] Multi-window writes serialised (`profile_locked`).
- [x] Per-store schema version support + migration journal for catalogued stores;
      coverage is explicitly **3/25 journaled, 22 legacy byte-guarded**
      (`docs/reports/data-safety-evidence.json`). Remaining 22 are not described
      as migration-managed.
- [x] Corrupt-store quarantine/recovery: malformed store preserved as
      `.corrupt-*.bak`, write refused, Storage Health warning reported.
- [x] Scheduled, versioned, independent backups (`backup_service`,
      `backup_scheduler`; idempotence and failure-retention checks pass).
- [x] Restore preview / selective restore / pre-restore backup / rollback
      (`restore_service`, `data-safety-evidence.json`).
- [x] Conflict Center with local/remote/both and resolution history
      (`conflict_service`; deduplication verified).
- [x] Incognito does not persist permission decisions.
- [x] Incognito tabs are never auto-hibernated into persistent state.
- [ ] Full audit that incognito metadata never enters session/sync. **Partial**
      (covered paths tested; no exhaustive audit claimed).
- [x] Diagnostics exclude note text, history, passwords, vault, secret store.
- [x] Encrypted backups implemented and opt-in (`.mei-backup.enc`, AES-256-GCM,
      scrypt, authenticated header, verified inner ZIP); legacy ZIPs readable.
- [x] Backup excludes `secrets.dat`, `proxy_config.json` and `BrowserData`
      (verified on a synthetic profile with decoys in `data-safety-evidence.json`).

## 3. Security

- [x] No private signing key, token or certificate in the repository.
      Evidence: `tools/scan_secrets.py` → `docs/reports/secret-scan.json`
      (`ok: true`, 0 findings).
- [x] No silent plaintext credential fallback introduced.
- [x] No global TLS/certificate bypass.
- [x] No sandbox disable shipped (`QTWEBENGINE_DISABLE_SANDBOX` must be unset).
- [x] Update manifest signature verification implemented (Ed25519, pinned key,
      revocation, fail closed).
- [x] Tests: unsigned / tampered / wrong key / unknown key / revoked / rotation.
- [x] Pinned publisher public key provisioned (`mei-release-2026b` in
      `litebrowser/core/update_keys.py`, raw 32-byte public key, no private half
      in git). Evidence: `docs/reports/update-signing-evidence.json`.
- [ ] **Stable update signing secrets configured in CI** (`MEI_UPDATE_KEY_ID` +
      `MEI_UPDATE_SIGNING_KEY` matching the pinned key). The private half is not
      available in this environment, so a manifest signed by the real pinned key
      could not be generated locally. Ephemeral end-to-end signing/verification
      and refusal paths passed (13/13 checks); stable publication remains
      externally blocked until CI secrets are set. Release blocker for stable
      update channel.
- [x] Package SHA-256 + size + MZ re-verified after download and before swap.
- [x] Local channel distinguished from remote and labelled (`unsigned-dry-run`
      / `development_only` for unsigned local dry runs).
- [ ] Authenticode signing executed and verified. **NOT SIGNED** — no
      certificate or Azure Trusted Signing credentials available here;
      `Get-AuthenticodeSignature` reports `NotSigned`; workflow records
      `UNSIGNED` when signing is not configured. Release notes disclose this.
- [x] Unknown web permissions denied by default.
- [x] Page Monitor SSRF fix: resolve once, validate every answer, connect to
      the validated IP, re-validate each redirect (`services/safe_http.py`).
- [x] Adblock subscription fetch: HTTPS-only, pinned IP, size/line/rule caps,
      atomic cache, last-known-good preservation, path-safe cache names.
- [x] Proxy-mediated fetch path is unsupported by design and documented;
      fetches fail rather than bypass destination validation.
- [x] Dependency vulnerability scan recorded: `docs/reports/pip-audit.json`
      (9 declared dependencies audited, 0 known vulnerabilities in current
      environment; `pip-audit` re-run not guaranteed offline for future dates).
- [x] No-hardcoded-secret scan recorded: `docs/reports/secret-scan.json`.
- [ ] Authenticode code signing (tracked above) remains the only active
      security-artifact blocker.

## 4. Reliability

- [x] Full test suite green on the declared local environment:
      **21,246 passed, 61 skipped, 2,028 subtests passed in 331.67 s**
      (21,307 collected including the new mass matrix). Re-run with
      `python -m pytest -q -p no:randomly -p no:cacheprovider`.
- [ ] Source startup on a real desktop after this exact build: covered by
      packaged smoke on this machine; full manual desktop click-through is
      **NOT TESTED** in this headless environment.
- [x] Packaged `.exe` startup smoke (release workflow / `engine_exe_smoke.ps1`
      with two workspace windows) — recorded in `.ai/memory/CURRENT_STATE.md`
      and `docs/reports/exe-rebuild.md`.
- [x] Renderer crash recovery logic tested (single retry, then `[Crashed]`,
      crash-loop budget); a real GPU-process crash on a desktop is
      **NOT TESTED**.
- [ ] Session restore exercised with 5/10/20/40 tabs (**NOT TESTED** as a
      manual run; existing automated restore tests pass).
- [ ] Disk-full behaviour exercised (**NOT TESTED** on real disk-full).
- [ ] Interrupted update recovery exercised on a real frozen build
      (**NOT TESTED**; updater rollback logic has automated/offline coverage).
- [x] Interrupted sync/restore recovery exercised on synthetic profiles
      (`data-safety-evidence.json`: rollback returns `rolled_back`, original
      bytes preserved; sync conflict archive tests pass).
- [x] No known critical data-loss bug; remaining gaps are documented above and
      in `.ai/memory/KNOWN_CONSTRAINTS.md`.

## 5. Performance

- [x] Hot-path baseline recorded on this machine (`docs/reports/benchmark-baseline.json`:
      import/prefs/adblock/cosmetic timings; Windows 10/11 Python 3.11;
      engine version recorded by `tools/engine_report.py` and
      `docs/reports/qt612-spike.md`).
- [x] Memory comparison recorded at `https://example.com` for Mei/Chrome/Edge
      (`docs/reports/memory-compare.json`; limited 7-sample probe, Mei ~614 MB
      avg RSS vs Chrome ~506 MB / Edge ~575 MB; not a general benchmark claim).
- [x] 45-second packaged soak probe recorded (`docs/reports/soak-probe.json`;
      alive throughout, RSS stable ~622–634 MB, idle CPU 0%).
- [ ] Memory benchmark for 5/10/20/30/40/50 tabs (**NOT TESTED**).
- [ ] Peak CPU benchmark under load (**NOT TESTED**; idle probe only).
- [ ] Tab wake latency measured (**NOT TESTED**).
- [ ] Session restore measured on real profile (**NOT TESTED**).
- [ ] Large-profile (10k history/bookmarks) measured (**NOT TESTED**).
- [ ] Long-duration 8/24/48/72 h result (**NOT TESTED**; only 45 s probe above).

## 6. Release artefact

- [x] Version matches in `core/product.py`, `pyproject.toml`,
      `docs/CHANGELOG.md`, `installer.iss` (`tests/test_version_consistency.py`).
- [ ] `update.json` generated with `key_id` + `signature` by the real pinned key
      for stable publication — local-only/unsigned dry-run only because signing
      secrets are absent. **BLOCKED externally** (see section 3).
- [x] Signature verification path tested by the app/publisher
      (`update-signature-evidence.json`; ephemeral key flow and refusal matrix
      pass).
- [ ] EXE hash and size recorded in the CI job summary (local build hashes are
      recorded in `.ai/memory/CURRENT_STATE.md` and `docs/reports/exe-rebuild.md`;
      CI job summary not run here).
- [x] `web_support` companion archive present and verified (`hub/index.html`
      enforced by build/verification tools).
- [x] No source maps, secrets or private files in uploaded assets
      (`secret-scan.json`, release cleanliness tests).
- [x] Release notes state engine version, known limitations, and unsigned status
      (`docs/CHANGELOG.md` 1.3.4.0 section).

## 7. Data integrity and recovery

- [x] Backups are created only with a verified manifest/checksums; incomplete
      archives are not listed as successful.
- [x] `secrets.dat`, `proxy_config.json` and `BrowserData` are absent from a
      produced backup (`data-safety-evidence.json`).
- [x] Restore preview, pre-restore backup and rollback were exercised on a
      synthetic profile (`data-safety-evidence.json`).
- [x] A corrupt versioned store raises `StoreReadError`; a legacy store's bytes
      are preserved and overwrite-blocked (tests + synthetic evidence).
- [x] Migration journal shows `COMMITTED` or an explicit `RECOVERY_REQUIRED`;
      no `APPLYING` entry survives a normal launch (tests; journal states
      checked).
- [x] Unfinished restore states are reviewed, never replayed automatically
      (tests; `RECOVERY_REQUIRED` blocks scheduler).
- [x] Retention kept the newest verified backup in the test profile
      (`tests/test_data_integrity_services.py`).
- [x] Conflict archive deduplicated a repeated sync and history recorded the
      resolution (`data-safety-evidence.json`).
- [x] Real disk-full, power-loss and GUI interaction tests are explicitly
      marked **NOT TESTED** (`data-safety-evidence.json.not_tested`).

## 8. Batch data-safety closure checks

- [x] Malformed store produces a visible Storage Health warning, preserves a
      `.corrupt-*.bak` and refuses a direct write.
- [x] Banner names the store and opens Data Management; healthy profiles hide it
      (offscreen UI tests; real desktop click-through **NOT TESTED**).
- [x] Migration coverage reports 3/25 journaled and 22 legacy; no store is
      described as migration-managed without a journal.
- [x] Scheduled backup runs while the shell is open, does not run twice, and
      does not advance last success on failure.
- [x] `RECOVERY_REQUIRED` restore/migration state blocks scheduling.
- [x] Backup conflict archive is deduplicated and restoration/merge paths are
      covered by the suite; repeated restore is unchanged (automated tests).
- [x] Record restore requires confirmation, creates a full pre-restore backup,
      and `as_new` does not overwrite an existing record (synthetic evidence).
- [x] HTTP sync archives both versions before applying a winner (automated
      suite; no live two-device sync performed).
- [x] Page Monitor refuses app/environment proxy unless explicit direct mode is
      selected; diagnostics contain no credentials.
- [x] Encrypted backup is implemented as opt-in `.mei-backup.enc` (not silently
      enabled or downgraded).
- [x] Real GUI, disk-full, power-loss, live two-device sync and packaged build
      are either performed or marked NOT TESTED (packaged smoke performed;
      others marked NOT TESTED).

## 9. Sign-off (current build)

Release is **not a public stable release** while any of these external/blocked
items remains open:

1. Stable update publish requires CI secrets `MEI_UPDATE_KEY_ID` and
   `MEI_UPDATE_SIGNING_KEY` matching the pinned public key `mei-release-2026b`
   (not configured in this environment; no private key committed).
2. Authenticode code signing is not configured (`NotSigned`); notes must keep
   disclosing the unsigned binary and SmartScreen caveat.
3. Manual real-desktop QA, disk-full, power-loss, live two-device sync, WPT,
   multi-tab memory/tab-wake benchmarks and 8–72 h soak are **NOT TESTED**.
4. QtWebEngine platform limits remain documented: no Chrome Web Store/full MV3
   service workers, no Widevine/H.264/AAC playback in-app, Google embedded
   sign-in blocked (loopback OAuth PKCE via system browser only), no realtime
   cloud sync/mobile browser, `.crx` signatures unverified, bounded adblock
   option coverage.

Closed-beta status: **green on automated gates and release evidence tools**;
public stable release remains blocked by items 1–3 above.

Signed-off-by: ____________________  Date: __________
Build SHA: local 1.3.4.0 EXE `de144447f0a2067ebbc668aefb362c7c924534da87421006f37239ceae9059ef` (unsigned, 212,995,047 bytes; installer sha256 `b5accd351d3faa654c107118bc5aa76b872cba134ee2c93c9f89a17f672df212`) — Engine: Chromium 140.0.7339.264 (stream 158)
Packaged smoke: `passed=True`, two workspace windows, `engine-procs=2` (45 s settle); Desktop copy hash matched and launched (`Mei - Workspace 2`, 2 engine processes).

## Historical notes (superseded)

Older 2026-11 notes in this file described the trust anchor as intentionally
empty, backups as absent, and migration/restore closure as pending. Those
statements were true for earlier revisions and are superseded by the current
status above; `docs/reports/` contains the current reproducible evidence.
