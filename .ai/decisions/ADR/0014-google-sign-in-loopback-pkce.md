# ADR-0014 — Google sign-in through the system browser (loopback PKCE)

- Status: Accepted
- Date: 2026-12-29

## Context

Google refuses account sign-in inside embedded engines such as QtWebEngine
("This browser or app may not be secure"), and the project deliberately removed
global Chrome fingerprint spoofing (ADR-0002, P0-2/P0-3). Bumping the Chromium
base does not change the embedded-browser policy. The previous Mei Google
account flow used only the OAuth device-code flow, which works but requires the
user to copy a code and is not the standard native-app flow.

## Decision

1. **Primary flow: Authorization Code + PKCE through the system browser**
   (RFC 8252). `services/google_auth.py` builds the consent URL, binds a
   loopback HTTP listener on `127.0.0.1` only (`REDIRECT_URI` default
   `http://127.0.0.1:47923/oauth2/callback`), validates `state` with
   `secrets.compare_digest`, receives the one-time code, and exchanges it with
   the PKCE `code_verifier`. No client secret is stored.
2. **Device-code remains the fallback** when the loopback listener cannot bind
   or the Desktop-app client cannot use the loopback redirect. A user denial or
   timeout is surfaced, not silently retried.
3. **No embedded WebEngine spoofing is added.** The in-browser block dialog
   offers the user two explicit actions: enable the existing opt-in,
   origin-scoped real Chromium Client Hints (`chrome_compat_shim`) and reload,
   or open the page in the system Chrome/Edge. Ordinary hosts are unchanged.
4. **Origin/redirect validation:** the loopback redirect must resolve to
   `127.0.0.1` or `localhost`; any other redirect is refused before binding.

## Consequences

- Google account integration no longer depends on Google accepting Mei's
  WebEngine identity; the browser performs the sign-in.
- The UI copy and capability ledger point at the loopback flow with the
  device-code fallback.
- Real site sign-in inside Mei (`accounts.google.com` in a tab) is still subject
  to Google's embedded-browser policy and is handled by the scoped compatibility
  option or external-browser handoff until the Phase 0 matrix proves otherwise.

## Verification

- `tests/test_google_auth_loopback.py` — PKCE S256 bounds/derivation, auth URL
  parameters, token exchange field/error handling, loopback callback success,
  state mismatch, access denied, timeout, non-loopback redirect refusal, missing
  client ID.
- `tests/test_promoted_api.py` — Settings sign-in uses loopback first and falls
  back to device code when loopback is unavailable; denial wording is shown.
- `tests/test_engine_identity.py` — truthful UA and no global spoofing scripts
  remain locked down.
