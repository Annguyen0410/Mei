# ADR-0007 — Signed update manifests, optionally unsigned Windows binaries

- Status: Accepted (2026-11-27)
- Registry: R1 (release channel truth)

## Context

The stable update channel requires two different trust decisions: Mei authenticates
`update.json` with a pinned Ed25519 public key, while Windows optionally establishes a
publisher identity from an Authenticode certificate. No Authenticode certificate was
configured, so the old stable workflow stopped before publication. Maintainers bypassed
that workflow and uploaded releases by hand. The resulting live channel exposed an Alpha
as stable, used a release title for a different version, carried two `web_support` ZIPs,
and served an old manifest.

The manual path did not merely omit a cosmetic check: it bypassed tag/build identity,
release flags, manifest signing, artifact hashing and companion-archive reconciliation.

## Options

1. Keep Authenticode mandatory and allow only pre-releases until a certificate is bought.
   This preserves the Windows publisher check but leaves the current security/update
   pipeline unavailable for an indeterminate procurement period and invites more manual
   releases.
2. Permit stable releases without Authenticode, while keeping the pinned Ed25519 manifest
   signature mandatory and disclosing the SmartScreen consequence.
3. Keep manual uploads as a fallback. Rejected: it recreates the incident by design.

## Decision

Option 2. Stable and pre-release publication both go through `tools/publish_release.py`.
Stable publication still fails closed when the Ed25519 key pair is missing, incomplete,
or not verifiable by the build's pinned public keys. Authenticode signing remains enabled
when the cloud-HSM provider is configured, but its absence no longer blocks a stable
release. The workflow records an explicit SmartScreen warning for unsigned binaries.

Every release also has these invariants:

- the title is `Mei <complete tag version>`, including any pre-release suffix;
- a suffixed tag is always a GitHub pre-release, including on a re-run;
- exactly one `Mei-<version>-web_support.zip` is attached; older duplicates are removed;
- the tag's numeric version equals `APP_VERSION`, and the manifest hash describes the
  actual uploaded executable.

## Consequences

- Stable updates can ship through one audited pipeline without waiting for a certificate.
- Windows may show SmartScreen for an unsigned download. This is a disclosed trust and
  usability limitation, not a claim that the binary has an Authenticode publisher.
- Mei's update-manifest authentication is unchanged and remains mandatory for stable
  remote updates.
- Buying/configuring Authenticode later requires no migration: the existing optional
  signing step verifies the signed binaries and records that status.

## Verification

- `tests/test_publish_release.py::TestReleaseFlags`
- `tests/test_publish_release.py::TestPublishRefusals::test_a_release_without_its_web_support_zip_is_refused`
- `tests/test_publish_release.py::TestWebSupportAssetReconciliation`
- `tests/test_followup_safety.py::TestReleaseUploadGates::test_stable_workflow_warns_about_unsigned_windows_but_requires_manifest_signing`
