"""Optional TLS identity + SPKI pin for the LAN mobile bridge.

The bridge defaults to loopback HTTP.  When the user opts into LAN TLS, Mei
generates a local self-signed P-256 certificate, serves HTTPS with it, and puts
the SPKI SHA-256 pin into a ``MEI2|host|port|token|pin`` pairing code.  Pinning
clients (the Android app) verify that exact public key instead of relying on a
public CA.  Browser-extension ``fetch`` cannot inspect a server certificate on
its own, so an extension using MEI2 needs the certificate trusted by the OS or
browser first; MEI1 remains available for loopback/trusted LANs.
"""
from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import os
import ssl
import tempfile

from litebrowser.core.log import get_logger

_log = get_logger("bridge_tls")

_CERT_NAME = "bridge-cert.pem"
_KEY_NAME = "bridge-key.pem"
PIN_BYTES = 32


def _tls_dir(profile_dir: str) -> str:
    return os.path.join(profile_dir, "bridge_tls")


def _spki_pin_from_public_key(public_key) -> str:
    from cryptography.hazmat.primitives import serialization

    spki = public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    digest = hashlib.sha256(spki).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _generate_certificate(cert_path: str, key_path: str) -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    now = _dt.datetime.now(_dt.timezone.utc)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "Mei Bridge"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Mei"),
    ])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - _dt.timedelta(days=1))
        .not_valid_after(now + _dt.timedelta(days=1825))
        .add_extension(
            x509.SubjectAlternativeName([
                x509.DNSName("localhost"),
                x509.IPAddress(__import__("ipaddress").ip_address("127.0.0.1")),
                x509.IPAddress(__import__("ipaddress").ip_address("::1")),
            ]),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    os.makedirs(os.path.dirname(cert_path), exist_ok=True)
    for path, payload in ((cert_path, cert_pem), (key_path, key_pem)):
        folder = os.path.dirname(path)
        fd, temporary = tempfile.mkstemp(prefix=".mei-tls-", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                try:
                    os.remove(temporary)
                except OSError:
                    pass


def ensure_certificate(profile_dir: str) -> dict:
    """Return paths and SPKI pin, generating the self-signed cert on first use."""
    from cryptography.hazmat.primitives import serialization

    folder = _tls_dir(profile_dir)
    cert_path = os.path.join(folder, _CERT_NAME)
    key_path = os.path.join(folder, _KEY_NAME)
    try:
        if os.path.isfile(cert_path) and os.path.isfile(key_path):
            with open(key_path, "rb") as handle:
                key = serialization.load_pem_private_key(handle.read(), password=None)
            with open(cert_path, "rb") as handle:
                cert = __import__("cryptography.x509", fromlist=["load_pem_x509_certificate"]).load_pem_x509_certificate(handle.read())
            pin = _spki_pin_from_public_key(cert.public_key())
            return {"cert_path": cert_path, "key_path": key_path, "pin": pin}
    except Exception as exc:  # noqa: BLE001  corrupt/incompatible cert gets regenerated
        _log.warning("existing bridge TLS certificate is unusable, regenerating: %s", exc)
    _generate_certificate(cert_path, key_path)
    with open(key_path, "rb") as handle:
        key = serialization.load_pem_private_key(handle.read(), password=None)
    pin = _spki_pin_from_public_key(key.public_key())
    return {"cert_path": cert_path, "key_path": key_path, "pin": pin}


def build_server_ssl_context(profile_dir: str) -> ssl.SSLContext:
    """Server-side TLS context (TLS 1.2+) using the profile's bridge cert."""
    info = ensure_certificate(profile_dir)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certfile=info["cert_path"], keyfile=info["key_path"])
    try:
        context.options |= ssl.OP_NO_COMPRESSION
    except AttributeError:
        pass
    return context


def spki_pin_for_certificate(cert_path: str) -> str:
    """Compute the base64url SPKI pin for a PEM certificate (tests/diagnostics)."""
    from cryptography import x509

    with open(cert_path, "rb") as handle:
        cert = x509.load_pem_x509_certificate(handle.read())
    return _spki_pin_from_public_key(cert.public_key())


__all__ = [
    "PIN_BYTES",
    "build_server_ssl_context",
    "ensure_certificate",
    "spki_pin_for_certificate",
]
