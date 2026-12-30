"""Reproducible update-manifest signing evidence without touching real keys.

The repository pins a real Ed25519 public key in ``litebrowser/core/update_keys.py``.
Its private half lives only in external CI secrets and is never available to this
script. Evidence here therefore covers two things:

* the shipped pinned trust anchor is structurally valid and fails closed; and
* a complete end-to-end sign/verify/refusal flow using an ephemeral key generated
  in memory (never written to disk or committed), with the trust map patched only
  for the duration of the check.

Run:
    python tools/update_signing_evidence.py --out docs/reports/update-signing-evidence.json
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from litebrowser.core import product, update_keys  # noqa: E402
from litebrowser.services import update_service, update_signature  # noqa: E402
from tools import publish_release  # noqa: E402

SIGNING_ENV = ("MEI_UPDATE_KEY_ID", "MEI_UPDATE_SIGNING_KEY")


def _clean_env(**overrides: str) -> dict[str, str]:
    env = dict(os.environ)
    for name in SIGNING_ENV:
        env.pop(name, None)
    env.update(overrides)
    return env


def _expect_refusal(callable_, exc_type=Exception) -> dict:
    try:
        callable_()
    except exc_type as exc:
        return {"refused": True, "error_type": type(exc).__name__, "message": str(exc)[:240]}
    return {"refused": False, "error_type": "", "message": "call unexpectedly succeeded"}


def _dist_authenticode() -> dict:
    exe = os.path.join(ROOT, "dist", product.ASSET_NAME)
    if not os.path.isfile(exe):
        return {"path": exe, "checked": False, "status": "missing"}
    try:
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"(Get-AuthenticodeSignature -LiteralPath '{exe}').Status",
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        status = proc.stdout.strip() or proc.stderr.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        status = f"check-failed: {type(exc).__name__}"
    return {"path": exe, "checked": True, "status": status}


def build_report() -> dict:
    checks: list[dict] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    # 1. Shipped pinned key metadata (public key only).
    pinned = update_keys.trusted_keys()
    current_id = str(update_keys.CURRENT_UPDATE_KEY_ID or "")
    configured = bool(update_keys.signing_configured())
    pinned_b64 = pinned.get(current_id, "")
    raw_public = b""
    key_parse_error = ""
    try:
        raw_public = base64.b64decode(pinned_b64, validate=True) if pinned_b64 else b""
        if len(raw_public) == 32:
            # Force parse validation through verification of a dummy manifest.
            try:
                update_signature.verify_manifest(
                    {"key_id": current_id, "signature": base64.b64encode(b"x" * 64).decode()},
                    pinned,
                )
            except update_signature.UpdateSignatureError:
                pass
    except Exception as exc:  # noqa: BLE001 - evidence reports parse failure
        key_parse_error = f"{type(exc).__name__}: {exc}"
    record(
        "pinned_public_key_valid_32_bytes",
        configured and bool(pinned_b64) and len(raw_public) == 32 and not key_parse_error,
        f"key_id={current_id} raw_bytes={len(raw_public)} revoked={len(update_keys.REVOKED_UPDATE_KEY_IDS)}",
    )
    record(
        "revoked_key_set_empty",
        len(update_keys.REVOKED_UPDATE_KEY_IDS) == 0,
        "no revoked ids pinned in this build",
    )

    with tempfile.TemporaryDirectory(prefix="mei-signing-") as tmp:
        exe = os.path.join(tmp, "Mei.exe")
        with open(exe, "wb") as handle:
            handle.write(b"MZ" + b"\x00" * 4096)
        common = dict(
            version=product.APP_VERSION,
            exe_path=exe,
            download_url="https://example.test/Mei.exe",
            notes="signing evidence dry run",
        )

        # 2. Unsigned dry-run manifest is produced but refused by verification.
        with mock.patch.dict(os.environ, _clean_env(), clear=True):
            unsigned = publish_release.build_manifest(**common)
        unsigned_error = ""
        try:
            update_signature.verify_manifest(unsigned, pinned, update_keys.REVOKED_UPDATE_KEY_IDS)
        except update_signature.UpdateSignatureError as exc:
            unsigned_error = str(exc)
        record(
            "unsigned_dry_run_marked_development_only",
            unsigned.get("signature_status") == "unsigned-dry-run"
            and unsigned.get("development_only") is True,
            f"signature_status={unsigned.get('signature_status')} development_only={unsigned.get('development_only')}",
        )
        record(
            "unsigned_manifest_refused_by_pinned_trust",
            "not signed" in unsigned_error.lower() or "key_id" in unsigned_error.lower(),
            unsigned_error[:160],
        )

        # 3. Stable publication without signing env is refused.
        with mock.patch.dict(os.environ, _clean_env(), clear=True):
            refusal = _expect_refusal(
                lambda: publish_release.build_manifest(**common, require_signature=True),
                ValueError,
            )
        record(
            "require_signature_without_env_refused",
            refusal["refused"] and "requires mei_update_key_id" in refusal["message"].lower(),
            refusal["message"],
        )

        # 4. Half-configured environment is refused in both directions.
        with mock.patch.dict(os.environ, _clean_env(MEI_UPDATE_KEY_ID="k"), clear=True):
            half_a = _expect_refusal(lambda: publish_release.build_manifest(**common), ValueError)
        with mock.patch.dict(os.environ, _clean_env(MEI_UPDATE_SIGNING_KEY="A" * 32), clear=True):
            half_b = _expect_refusal(lambda: publish_release.build_manifest(**common), ValueError)
        record(
            "half_configured_signing_env_refused",
            half_a["refused"] and half_b["refused"] and "both" in half_a["message"].lower(),
            f"key_only={half_a['message'][:100]} secret_only={half_b['message'][:100]}",
        )

        # 5. Ephemeral key end-to-end sign + verify + refusals.
        private = Ed25519PrivateKey.generate()
        public_b64 = base64.b64encode(
            private.public_key().public_bytes(
                encoding=serialization.Encoding.Raw,
                format=serialization.PublicFormat.Raw,
            )
        ).decode("ascii")
        private_b64 = base64.b64encode(
            private.private_bytes(
                encoding=serialization.Encoding.Raw,
                format=serialization.PrivateFormat.Raw,
                encryption_algorithm=serialization.NoEncryption(),
            )
        ).decode("ascii")
        ephemeral_id = "ephemeral-evidence-key"
        ephemeral_map = {ephemeral_id: public_b64}
        with (
            mock.patch.dict(
                os.environ,
                _clean_env(
                    MEI_UPDATE_KEY_ID=ephemeral_id,
                    MEI_UPDATE_SIGNING_KEY=private_b64,
                ),
                clear=True,
            ),
            mock.patch.object(update_keys, "TRUSTED_UPDATE_KEYS", ephemeral_map),
            mock.patch.object(update_keys, "CURRENT_UPDATE_KEY_ID", ephemeral_id),
        ):
            signed = publish_release.build_manifest(**common, require_signature=True)
        verified_id = update_signature.verify_manifest(signed, ephemeral_map)
        expected_sha = update_service.file_sha256(exe)
        record(
            "ephemeral_sign_verify_round_trip",
            verified_id == ephemeral_id
            and bool(signed.get("signature"))
            and signed.get("sha256") == expected_sha
            and signed.get("size") == os.path.getsize(exe)
            and signed.get("product") == "mei",
            f"key_id={verified_id} sha256={signed.get('sha256', '')[:16]}…",
        )

        tampered = dict(signed)
        tampered["version"] = "9.9.9.9"
        record(
            "tampered_manifest_refused",
            _expect_refusal(
                lambda: update_signature.verify_manifest(tampered, ephemeral_map),
                update_signature.UpdateSignatureError,
            )["refused"],
        )
        other = Ed25519PrivateKey.generate()
        wrong_key_manifest = update_signature.sign_manifest(
            {k: v for k, v in signed.items() if k != "signature"},
            other,
            ephemeral_id,
        )
        record(
            "wrong_signing_key_refused",
            _expect_refusal(
                lambda: update_signature.verify_manifest(wrong_key_manifest, ephemeral_map),
                update_signature.UpdateSignatureError,
            )["refused"],
        )
        record(
            "revoked_ephemeral_key_refused",
            _expect_refusal(
                lambda: update_signature.verify_manifest(
                    signed, ephemeral_map, frozenset({ephemeral_id})
                ),
                update_signature.UpdateSignatureError,
            )["refused"],
        )
        record(
            "ephemeral_manifest_untrusted_by_shipped_pin",
            _expect_refusal(
                lambda: update_signature.verify_manifest(
                    signed, pinned, update_keys.REVOKED_UPDATE_KEY_IDS
                ),
                update_signature.UpdateSignatureError,
            )["refused"],
        )
        record(
            "unknown_key_id_refused",
            _expect_refusal(
                lambda: update_signature.verify_manifest(
                    dict(signed, key_id="not-pinned"), ephemeral_map
                ),
                update_signature.UpdateSignatureError,
            )["refused"],
        )
        missing_id = {k: v for k, v in signed.items() if k != "key_id"}
        record(
            "missing_key_id_refused",
            _expect_refusal(
                lambda: update_signature.verify_manifest(missing_id, ephemeral_map),
                update_signature.UpdateSignatureError,
            )["refused"],
        )

    pinned_private_available = bool(
        os.environ.get("MEI_UPDATE_KEY_ID") and os.environ.get("MEI_UPDATE_SIGNING_KEY")
    )
    report = {
        "tool": "tools/update_signing_evidence.py",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "product_version": product.APP_VERSION,
        "pinned_key_id": current_id,
        "pinned_public_key_fingerprint_b64": pinned_b64,
        "signing_configured": configured,
        "pinned_key_private_half_available_locally": pinned_private_available,
        "real_pinned_key_signature_tested": False,
        "real_pinned_key_signature_note": (
            "Private half lives only in external CI secrets; local evidence uses an "
            "ephemeral Ed25519 key and patches the trust map in-process for the test."
        ),
        "authenticode": _dist_authenticode(),
        "checks": checks,
        "ok": all(check["ok"] for check in checks),
    }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        default=os.path.join(ROOT, "docs", "reports", "update-signing-evidence.json"),
    )
    args = parser.parse_args(argv)
    report = build_report()
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    passed = sum(1 for check in report["checks"] if check["ok"])
    print(f"update signing evidence: {passed}/{len(report['checks'])} checks passed; out={out_path}")
    for check in report["checks"]:
        if not check["ok"]:
            print(f"  FAIL {check['name']}: {check['detail']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
