# ADR-0009 — Per-device bridge identity and the replay-header deprecation path

- Status: Accepted (2026-11-15)
- Findings: F-35 (bridge transport & device identity)

## Context

The mobile bridge authenticated every client with ONE shared bearer token and
optional replay headers: any client that captured a request could replay it,
and a leaked token gave blanket access with no way to cut one device off.

## Decision

1. **Per-device tokens ship now.** `services/device_registry.py` gives each
   paired device its own token; only a SHA-256 is stored (a leaked registry
   file leaks no live credential). The UI (`Manage paired devices…` in
   Settings → Mobile / Android bridge) lists devices with last-seen, and
   supports immediate **revocation** and **rotation** (the old token dies at
   once). The plaintext token is shown exactly once, at pairing/rotation.
2. **Replay-header deprecation path.** A client advertises its version via
   `X-Mei-Client` (e.g. `Mei-Android/2.0`).
   - Clients that do NOT advertise >= 2.0 (the 1.x app) keep working without
     replay headers and answer in `optional` mode (compat is a directive).
   - Clients that advertise >= 2.0 MUST send `X-Mei-Timestamp` +
     `X-Mei-Nonce`; `missing` is refused with `replay_headers_required`.
   So the headers become mandatory exactly when a client says it understands
   them — old clients never break, new clients never downgrade silently.
3. **TLS-on-LAN: feasible, deferred with a concrete plan.** A self-signed
   certificate with SPKI pinning in the Android client is implementable
   (the pairing code can carry the SPKI pin alongside host/port/token, making
   trust-on-first-use explicit). This needs coordinated Android-client work and
   pinned-certificate rotation handling; it is therefore NOT part of this
   change. Until it lands, LAN mode keeps its explicit warning and loopback
   mode stays the safe default.

## Consequences

- A stolen phone can be revoked without rotating every other client.
- 1.x clients keep working; the response's `replay` mode makes the gap
  visible instead of assumed away.
- The legacy shared token remains as the "legacy" path until 1.x retires.

## Verification

`tests/test_device_registry.py` — registry CRUD, hashed storage, revocation,
rotation, 1.x compat, and the 2.0 replay mandate.
