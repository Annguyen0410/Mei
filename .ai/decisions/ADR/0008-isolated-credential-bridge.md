# ADR-0008 — Isolated-world credential bridge (supersedes ADR-0006's suspension)

- Status: Accepted (2026-11-15)
- Supersedes: ADR-0006 (save-on-login suspension)
- Findings: F-24 (main-world scripts), F-34 (plaintext credentials in page storage)

## Context

ADR-0006 suspended save-on-login because the capture path wrote plaintext
credentials into page `sessionStorage`, where any page script could exfiltrate
them, and because no page→native channel existed that both survived navigation
and stayed hidden from the page. Its re-enable requirements were: capture in an
isolated world, a per-document nonce-gated native channel, origin re-checks at
save time, strict input validation, and an end-to-end loopback test proving
page scripts cannot observe the credential.

## Decision

The bridge ships with three facts doing the security work:

1. **Isolated-world capture.** The capture script runs in the
   `ApplicationWorld`. It shares the DOM with the page but not its JavaScript
   globals: the page cannot read `window.__mei_cred_pending`, cannot see the
   nonce, and cannot hook the console call that announces readiness (each V8
   world has its own bindings).
2. **Native-only transport.** The credential travels exclusively through
   `runJavaScript`'s return value, which only the native side sees. The
   readiness ping carries the nonce and nothing else. Nothing is written to
   page storage, logs, or any file.
3. **Refuse-by-default protocol** (`services/credential_bridge.py`): a
   per-document 256-bit nonce generated natively, origin-at-capture equals
   origin-at-save, POST forms only, top frame only, size limits, freshness
   window, single use (replay refused). Unknown input is refused, never
   coerced. Failure mode is "no prompt".

Capture is advisory: the user confirms every save in a dialog; the values go
into the encrypted vault (`password_manager.add_password`) only. Autofill
(Ctrl+Shift+L, POST-only, gesture-restricted) is unchanged and still never
writes secrets into the page world.

## Consequences

- Save-on-login is re-enabled for non-private profiles with the password
  manager enabled; OTR profiles install nothing.
- The resubmit continues the user's login after the capture; a refused capture
  also resumes the login (the user is never punished by the bridge).
- The remaining trust boundary is the page's own DOM (a page can always read
  the inputs it rendered); the bridge protects the CAPTURED VALUE and the
  vault, which is exactly what ADR-0006's threat model required.

## Verification

- `tests/test_credential_bridge.py` — hostile protocol cases (forged nonce,
  wrong origin, GET-form trap, replay, oversized, stale, top-frame).
- `tests/test_credential_bridge_e2e.py` — loopback login page with hostile
  hooks (sessionStorage spy, console spy, main-world poll), the `form="<id>"`
  submit-control attack, a decoy form, a forged ping, and a GET-form trap;
  proves page scripts observe nothing.
