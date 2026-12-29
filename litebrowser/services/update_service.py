"""Self-update: check a product-owned channel, verify the package, install it safely.

The channel can be remote *or* a build dropped next to the exe: put
``update\\update.json`` + ``Mei.exe`` in the folder beside the running build and the
app offers it on the next launch, replaces itself, keeps one ``.bak`` for rollback
and deletes the old build to free the space back.

Three guarantees this module now enforces (each one was violated before):

1. **Channel ownership** — the metadata must declare ``"product": "mei"``.  The
   desktop app previously polled the LinkLumina web app's channel, read version
   ``6.2.4``, considered it newer than Mei ``0.6.9.0`` and offered to install a
   completely different product over ``Mei.exe``.
2. **Package identity** — the download URL must point at ``Mei.exe``, the
   downloaded file must be a plausible Windows executable (size + MZ header), and
   when the channel declares a ``sha256`` the bytes must match it, so neither an
   HTML error page nor a corrupted/tampered download can be written over the
   running app.
3. **Reversibility** — installing keeps a ``.bak`` next to the executable and a
   watchdog script restores it when the new build fails to come up.
"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass

from litebrowser.core import app_paths, app_version, product
from litebrowser.core.log import get_logger

_log = get_logger("update")

# Metadata key that ties a release channel to a product.
PRODUCT_FIELD = "product"

# A hand-dropped build lives here, next to the exe.  Publishing an update for a
# machine without a release server is then just "copy two files into update\\".
LOCAL_CHANNEL_DIRNAME = "update"
LOCAL_CHANNEL_FILENAME = "update.json"

# Leftovers a previous build/update leaves beside the exe.  ``.bak`` is what the
# rollback keeps; the rest are from interrupted swaps and hand-made copies.
STALE_SUFFIXES = (".bak", ".old", ".new")
STALE_PREFIXES = ("~",)

# Never delete something younger than this: an update that is happening right
# now would otherwise lose its own package mid-flight.
CLEANUP_MIN_AGE_SECONDS = 600

#: A release version is exactly four numeric parts. Tags may carry a pre-release
#: suffix, but a suffix is never allowed into ``update.json``: the stable channel
#: compares build versions, and turning ``-alpha`` into a zero is how a preview
#: would quietly replace a stable install.
RELEASE_VERSION_RE = re.compile(r"^(\d{1,9})\.(\d{1,9})\.(\d{1,9})\.(\d{1,9})$")
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")

#: A 512 MB ceiling is generous for a PyInstaller build and still stops a
#: malicious/broken channel from filling the disk before verification.
MAX_PACKAGE_BYTES = 512 * 1024 * 1024

_SENSITIVE_QUERY_PARTS = ("token", "secret", "signature", "sig", "key", "password", "auth")


@dataclass
class UpdateInfo:
    current_version: str
    latest_version: str
    download_url: str
    notes: str
    published_at: str
    has_update: bool
    product: str = ""
    # Integrity facts from the channel manifest. ``sha256`` is empty for an older
    # manifest that predates hashing; ``size`` is what the publisher measured.
    sha256: str = ""
    size: int = 0
    # A human-facing release page, when the channel carries one.
    release_url: str = ""
    # A local ``update\\update.json`` may omit the hash for a hand-built package;
    # that exception is narrow, visible, and never applies to a remote channel.
    manual_channel: bool = False
    # Publisher authentication. A remote release must carry an Ed25519 signature
    # from a pinned key; ``signature_verified`` is only True after that check.
    key_id: str = ""
    signature_verified: bool = False
    # "local-manual" or "remote" — shown to the user instead of hiding where an
    # update came from.
    channel_kind: str = "remote"
    # The bundled-sites bundle (``web_support``), when the manifest carries one.
    # Optional and additive: an older manifest without the section stays valid
    # and leaves these empty (R2).
    web_support_url: str = ""
    web_support_sha256: str = ""
    web_support_size: int = 0


def file_sha256(path: str, chunk_size: int = 1024 * 1024) -> str:
    """Hash a (possibly 170 MB) file without holding it in memory.

    Publishers stamp this into ``update.json``; the updater recomputes it after
    the download, and the two must agree before the executable is replaced.
    """
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _manifest_sha256(metadata: dict) -> str:
    """The declared hash, lowercased; accepts ``sha256`` or the shorter ``hash``."""
    declared = str(metadata.get("sha256") or metadata.get("hash") or "").strip()
    if declared.lower().startswith("sha256:"):
        declared = declared.split(":", 1)[1].strip()
    return declared.lower()


def parse_version(version: str) -> tuple[int, int, int, int]:
    """Parse the one release-version shape Mei publishes and accepts.

    Four numeric parts, nothing else. Prereleases are GitHub pre-releases and
    are deliberately absent from the stable channel's ``update.json``; a suffix
    here is an error, not a zero. This removes the old behaviour where
    ``1.0.0.1-alpha`` compared as ``1.0.0.1`` and could replace a stable user.
    """
    text = str(version or "").strip()
    match = RELEASE_VERSION_RE.match(text)
    if not match:
        raise ValueError(
            f"Version '{text or '(missing)'}' is not a four-part numeric release "
            "version such as 1.2.3.4. Pre-release suffixes belong on a GitHub "
            "pre-release tag, never in the stable update manifest."
        )
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def _normalize_version(version: str):
    """Backwards-compatible name for :func:`parse_version`."""
    return parse_version(version)


def _version_is_newer(latest: str, current: str) -> bool:
    """Compare two valid four-part versions; malformed values are refused."""
    return parse_version(latest) > parse_version(current)


def redact_url(url: str) -> str:
    """Hide credentials and token-shaped query values before showing a URL."""
    text = str(url or "").strip()
    if not text:
        return ""
    try:
        parts = urllib.parse.urlsplit(text)
    except ValueError:
        return "<redacted url>"
    hostname = parts.hostname or ""
    netloc = hostname
    if ":" in hostname and not hostname.startswith("["):
        netloc = f"[{hostname}]"
    try:
        if parts.port:
            netloc = f"{netloc}:{parts.port}"
    except ValueError as exc:
        # The hostname/path remain useful even when a malformed port must be omitted.
        _log.debug("ignored malformed URL port: %s", exc)
    query = urllib.parse.urlencode(
        [
            (
                key,
                "REDACTED"
                if any(part in key.lower() for part in _SENSITIVE_QUERY_PARTS)
                else value,
            )
            for key, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        ]
    )
    return urllib.parse.urlunsplit((parts.scheme, netloc, parts.path, query, parts.fragment))


def asset_name(url: str) -> str:
    return os.path.basename(urllib.parse.urlparse(str(url or "")).path)


def app_directory(app_dir: str = "") -> str:
    """Folder the running build lives in (``dist\\`` for a built .exe).

    Empty for a from-source run, so a stray ``update\\`` folder next to
    ``python.exe`` can never hijack a developer's update check.
    """
    if app_dir:
        return os.path.abspath(app_dir)
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return ""


def local_channel_path(app_dir: str = "") -> str:
    """``update\\update.json`` beside the exe, when someone dropped one there."""
    directory = app_directory(app_dir)
    if not directory:
        return ""
    path = os.path.join(directory, LOCAL_CHANNEL_DIRNAME, LOCAL_CHANNEL_FILENAME)
    return path if os.path.isfile(path) else ""


def local_channel_packages(app_dir: str = "") -> list[str]:
    """Builds sitting in ``update\\`` — deleted after they are installed."""
    directory = app_directory(app_dir)
    if not directory:
        return []
    folder = os.path.join(directory, LOCAL_CHANNEL_DIRNAME)
    if not os.path.isdir(folder):
        return []
    return [
        os.path.join(folder, name)
        for name in sorted(os.listdir(folder))
        if name.lower().endswith(".exe") and os.path.isfile(os.path.join(folder, name))
    ]


def local_channel_url(app_dir: str = "") -> str:
    path = local_channel_path(app_dir)
    return f"file:{urllib.request.pathname2url(path)}" if path else ""


def local_source(url: str) -> str:
    """Filesystem path when ``url`` points at a local file, else ``""``.

    Accepts ``file:///D:/...`` *and* a bare Windows path, because a hand-made
    channel JSON is easier to write with ``"D:\\\\builds\\\\Mei.exe"`` in it.
    """
    text = str(url or "").strip()
    if not text:
        return ""
    parsed = urllib.parse.urlparse(text)
    if parsed.scheme == "file":
        return urllib.request.url2pathname(parsed.path)
    if parsed.scheme in ("http", "https", "ftp"):
        return ""
    # ``D:\x\Mei.exe`` parses as scheme "d"; anything with no scheme at all (or a
    # single letter) is still a path on this machine.
    return text if len(parsed.scheme) <= 1 else ""


def asset_is_ours(download_url: str) -> bool:
    """True when the download URL points at this product's release asset."""
    name = asset_name(download_url)
    return bool(name) and name.lower() == product.ASSET_NAME.lower()


def _read_remote_json(url: str, timeout: int = 8):
    local = local_source(url)
    if local:
        with open(local, "rb") as handle:
            return json.loads(handle.read().decode("utf-8-sig", errors="replace"))
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"{app_version.APP_NAME}/{app_version.APP_VERSION}",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        payload = response.read().decode(charset, errors="replace")
    return json.loads(payload)


def _wrong_channel_error(declared: str) -> ValueError:
    served = declared or "an unidentified product"
    return ValueError(
        f"This update channel serves {served}, not {product.PRODUCT_NAME}. "
        f"Point {product.PRODUCT_ID} at its own release channel "
        f"(see core/product.py → DEFAULT_UPDATE_CHANNEL_URL) and try again."
    )


def _parse_manifest_size(metadata: dict, what: str) -> int:
    try:
        size = int(metadata.get("size") or 0)
    except (TypeError, ValueError):
        size = 0
    if size < 0:
        size = 0
    if size > MAX_PACKAGE_BYTES:
        raise ValueError(f"The update manifest advertises an implausibly large {what}. Refusing it.")
    return size


def _web_support_fields(metadata: dict) -> tuple[str, str, int]:
    """Parse the optional ``web_support`` bundle section (R2).

    Additive: a manifest without the section stays valid and yields empty
    fields. A declared section is validated exactly as strictly as the main
    package: a malformed hash or implausible size refuses the whole manifest.
    """
    section = metadata.get("web_support")
    if not section:
        return "", "", 0
    if not isinstance(section, dict):
        raise ValueError("The update manifest declares a malformed web_support section. Refusing it.")
    url = str(section.get("download_url") or "").strip()
    sha256 = str(section.get("sha256") or "").strip()
    if sha256 and not SHA256_RE.match(sha256):
        raise ValueError(
            "The update manifest declares a malformed web_support SHA-256 hash. Refusing it."
        )
    try:
        size = int(section.get("size") or 0)
    except (TypeError, ValueError):
        size = 0
    if size < 0:
        size = 0
    if size > MAX_PACKAGE_BYTES:
        raise ValueError(
            "The update manifest advertises an implausibly large web_support bundle. Refusing it."
        )
    return url, sha256, size


def check_for_updates(metadata_url: str | None = None, app_dir: str = "") -> UpdateInfo:
    """Check for updates. Raises a clear error if no update server is configured.

    ``metadata_url`` lets tests point at a fixture server without touching the
    global default; when empty we fall back to the product's configured channel.
    ``app_dir`` overrides ``update\\`` discovery (tests, tooling).
    """
    # A build dropped into ``update\`` beside the exe is a deliberate, local
    # instruction — honour it before the configured remote channel.
    url = metadata_url or local_channel_url(app_dir) or app_version.UPDATE_METADATA_URL
    if not url:
        raise ValueError(
            "Update server is not configured in this build. "
            "Set LITEBROWSER_UPDATE_METADATA_URL when publishing."
        )
    metadata = _read_remote_json(url)
    if not isinstance(metadata, dict):
        raise ValueError("Update metadata is not a JSON object")

    # Ownership gate: a release channel that does not name this product is not
    # ours, no matter how its version number compares.
    declared = str(metadata.get(PRODUCT_FIELD) or "").strip()
    if declared != product.PRODUCT_ID:
        raise _wrong_channel_error(declared)

    latest_version = str(metadata.get("version") or "").strip()
    if not latest_version:
        raise ValueError("Missing version in update metadata")
    # Parse here, before comparing: a malformed or pre-release version in the
    # channel is refused with a message naming the rule, not coerced to zero.
    parse_version(latest_version)

    # Only asset-shaped keys become a download URL. ``release_url`` is a page, so
    # it is kept aside — inventing a download from it would offer the releases
    # page as if it were Mei.exe (and the asset check would then refuse it).
    download_url = str(metadata.get("download_url") or metadata.get("installer_url") or "").strip()
    release_url = str(metadata.get("release_url") or "").strip()
    notes = str(metadata.get("notes") or metadata.get("changelog") or "").strip()
    published_at = str(metadata.get("published_at") or metadata.get("date") or "").strip()
    sha256 = _manifest_sha256(metadata)
    if sha256 and not SHA256_RE.match(sha256):
        raise ValueError("The update manifest declares a malformed SHA-256 hash. Refusing it.")
    size = _parse_manifest_size(metadata, "the package")
    web_support_url, web_support_sha256, web_support_size = _web_support_fields(metadata)
    current_version = app_version.APP_VERSION
    has_update = _version_is_newer(latest_version, current_version)
    manual = bool(local_source(download_url) or local_channel_path(app_dir))
    channel_is_local = bool(local_source(url) or local_channel_path(app_dir))

    # Publisher authentication, before anything can be offered for install.
    # A SHA-256 in the manifest only proves the download matches the manifest;
    # whoever can replace one can replace both. A local hand-dropped channel is
    # a deliberate action on this machine and is labelled as such; a *remote*
    # channel is only installable when a pinned key signed it. Fail closed.
    key_id = ""
    signature_verified = False
    if not channel_is_local and (has_update or download_url):
        from litebrowser.core import update_keys
        from litebrowser.services import update_signature

        try:
            key_id = update_signature.verify_manifest(
                metadata,
                update_keys.trusted_keys(),
                update_keys.REVOKED_UPDATE_KEY_IDS,
            )
            signature_verified = True
        except update_signature.UpdateSignatureError as exc:
            raise ValueError(str(exc)) from exc

    if has_update and download_url and not asset_is_ours(download_url):
        raise ValueError(
            f"The channel offers '{asset_name(download_url)}' for {latest_version}, "
            f"but {product.PRODUCT_NAME} updates ship as {product.ASSET_NAME}. "
            "Refusing an update that is not this product's build."
        )
    if has_update and download_url and not sha256 and not manual:
        raise ValueError(
            "The update manifest does not declare a SHA-256 for the package. "
            "A remote update must be identity-checked before it can replace "
            "Mei, so this release is refused. Publish it with tools/publish_release.py."
        )

    return UpdateInfo(
        current_version=current_version,
        latest_version=latest_version,
        download_url=download_url,
        notes=notes,
        published_at=published_at,
        has_update=has_update,
        product=declared,
        sha256=sha256,
        size=size,
        release_url=release_url,
        manual_channel=manual,
        key_id=key_id,
        signature_verified=signature_verified,
        channel_kind="local-manual" if channel_is_local or manual else "remote",
        web_support_url=web_support_url,
        web_support_sha256=web_support_sha256,
        web_support_size=web_support_size,
    )


def download_update_package(
    download_url: str,
    version: str,
    expected_sha256: str = "",
    expected_size: int = 0,
    timeout: int = 30,
    progress_callback=None,
) -> str:
    """Download and verify a package, reporting bounded progress.

    ``progress_callback(received, total)`` runs on the caller's worker thread, so
    a GUI passes a signal emitter rather than touching widgets. It is called at
    most ~20 times for a full package, not once per network chunk.
    """
    def report(received: int, total: int) -> None:
        if progress_callback is None:
            return
        try:
            progress_callback(int(received), int(total))
        except Exception as exc:  # noqa: BLE001  progress must never fail a download
            # Callback text can contain arbitrary UI/provider data; log only its type.
            _log.info("update progress callback failed (%s)", type(exc).__name__)

    if not download_url:
        raise ValueError("Missing download URL")
    if not asset_is_ours(download_url):
        raise ValueError(
            f"Refusing to download '{asset_name(download_url)}' — "
            f"{product.PRODUCT_NAME} updates ship as {product.ASSET_NAME}."
        )
    # The version is part of a file name; only the strict release shape may be
    # used so a manifest cannot steer the write outside the update folder.
    parse_version(version)
    target_dir = os.path.join(tempfile.gettempdir(), app_version.APP_NAME, "updates")
    os.makedirs(target_dir, exist_ok=True)
    file_name = f"{app_version.APP_NAME}-{version}.exe"
    target_path = os.path.join(target_dir, file_name)
    # A verified package from an earlier attempt is still valid only while the
    # manifest's hash and size match it. Reusing it avoids re-downloading the
    # whole ~200 MB build when an install was interrupted or rolled back.
    if expected_sha256 and os.path.isfile(target_path):
        try:
            verify_package(target_path, expected_sha256, expected_size)
        except Exception:
            try:
                os.remove(target_path)
            except OSError as cleanup_exc:
                _log.warning("could not remove stale update %s: %s", target_path, cleanup_exc)
        else:
            total = os.path.getsize(target_path)
            report(0, total)
            report(total, total)
            return target_path
    local = local_source(download_url)
    try:
        if local:
            # Already on this machine: copy, never move — the user's build stays
            # put, and the swap script is the only thing allowed to delete it.
            total = os.path.getsize(local)
            report(0, total)
            shutil.copyfile(local, target_path)
            report(total, total)
            return _accept_download(target_path, expected_sha256, expected_size)
        request = urllib.request.Request(
            download_url,
            headers={"User-Agent": f"{app_version.APP_NAME}/{app_version.APP_VERSION}"},
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            try:
                declared = int(response.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                declared = 0
            if declared > MAX_PACKAGE_BYTES:
                raise ValueError("The update download is larger than Mei will accept.")
            if expected_size and declared and declared != expected_size:
                raise ValueError(
                    "The update server advertises a different size than the release manifest. "
                    "Refusing this download."
                )
            total = expected_size or declared or 0
            step = max(1024 * 1024, (total or MAX_PACKAGE_BYTES) // 20)
            next_report = step
            report(0, total)
            received = 0
            with open(target_path, "wb") as output:
                while True:
                    chunk = response.read(1024 * 256)
                    if not chunk:
                        break
                    received += len(chunk)
                    if received > MAX_PACKAGE_BYTES:
                        raise ValueError("The update download is larger than Mei will accept.")
                    output.write(chunk)
                    if received >= next_report:
                        report(received, total or received)
                        next_report = received + step
            report(received, total or received)
        return _accept_download(target_path, expected_sha256, expected_size)
    except Exception:
        # A partial file must never linger as if it were a usable update.
        try:
            os.remove(target_path)
        except OSError as cleanup_exc:
            _log.warning("could not remove partial update %s: %s", target_path, cleanup_exc)
        raise


def _accept_download(path: str, expected_sha256: str = "", expected_size: int = 0) -> str:
    """Verify a finished download and drop it when it cannot be a build.

    Failing here (instead of at install time) keeps a corrupt download from
    sitting in ``%TEMP%`` as if it were a usable update, and reports the reason
    while the user still has the download in front of them.
    """
    try:
        verify_package(path, expected_sha256, expected_size)
    except Exception:
        try:
            os.remove(path)
        except OSError as cleanup_exc:
            _log.warning("could not remove rejected update %s: %s", path, cleanup_exc)
        raise
    return path


def verify_package(package_path: str, expected_sha256: str = "", expected_size: int = 0) -> None:
    """Reject anything that cannot be a real build before it touches the exe.

    A truncated download, an HTML error page saved as ``.exe`` or a random file
    would otherwise be copied over the running application.  When the channel
    declared a hash, the bytes must match it too — that is what turns "probably
    the right file" into the exact file the publisher measured. The advertised
    size and the absolute ceiling are checked before hashing.
    """
    if not os.path.isfile(package_path):
        raise FileNotFoundError(package_path)
    size = os.path.getsize(package_path)
    if size < product.MIN_PACKAGE_BYTES:
        raise ValueError(
            f"Downloaded update is only {size} bytes — far too small to be "
            f"{product.PRODUCT_NAME}. The download likely failed."
        )
    if size > MAX_PACKAGE_BYTES:
        raise ValueError("Downloaded update is larger than Mei will accept.")
    try:
        declared_size = int(expected_size or 0)
    except (TypeError, ValueError):
        declared_size = 0
    if declared_size and size != declared_size:
        raise ValueError(
            f"Downloaded update is {size} bytes but its release manifest advertised "
            f"{declared_size}. The download is incomplete or was tampered with."
        )
    with open(package_path, "rb") as handle:
        if handle.read(2) != b"MZ":
            raise ValueError(
                "Downloaded update is not a Windows executable (missing MZ header). "
                "Refusing to install it."
            )
    digest = (expected_sha256 or "").strip().lower()
    if digest:
        if not SHA256_RE.match(digest):
            raise ValueError("The expected SHA-256 is malformed; refusing to verify against it.")
        actual = file_sha256(package_path)
        if actual != digest:
            raise ValueError(
                "The downloaded update does not match its release manifest "
                f"(sha256 {actual[:12]}... but the channel declared {digest[:12]}...). "
                "The download is corrupted or was tampered with — refusing to install it."
            )


def _stale_beside_exe(directory: str) -> list[str]:
    """Leftover swaps next to the exe (and inside ``update\\``), never the live one."""
    live = os.path.abspath(sys.executable) if getattr(sys, "frozen", False) else ""
    found: list[str] = []
    for folder in (directory, os.path.join(directory, LOCAL_CHANNEL_DIRNAME)):
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if not os.path.isfile(path) or os.path.abspath(path) == live:
                continue
            lower = name.lower()
            if lower.endswith(STALE_SUFFIXES) or (lower.endswith(".exe") and lower.startswith(STALE_PREFIXES)):
                found.append(path)
    return found


def _downloaded_packages() -> list[str]:
    """Update packages this app downloaded into ``%TEMP%\\Mei\\updates``."""
    folder = os.path.join(tempfile.gettempdir(), app_version.APP_NAME, "updates")
    if not os.path.isdir(folder):
        return []
    return [
        os.path.join(folder, name)
        for name in sorted(os.listdir(folder))
        if os.path.isfile(os.path.join(folder, name))
    ]


def _updater_support_dirs() -> list[str]:
    """Health-marker folders left by ``install_downloaded_update`` attempts."""
    root = tempfile.gettempdir()
    if not os.path.isdir(root):
        return []
    return [
        os.path.join(root, name)
        for name in sorted(os.listdir(root))
        if name.startswith("mei-updater-")
        and os.path.isdir(os.path.join(root, name))
        and not os.path.islink(os.path.join(root, name))
    ]


# --------------------------------------------------------------------------- #
# Bundled sites (web_support) updates — R2
# --------------------------------------------------------------------------- #
WEB_SUPPORT_BACKUP_SUFFIX = ".__mei_bak"
WEB_SUPPORT_STAGING_SUFFIX = ".__mei_new"
MIN_WEB_SUPPORT_BYTES = 1024
MAX_WEB_SUPPORT_MEMBER_BYTES = 200 * 1024 * 1024
MAX_WEB_SUPPORT_TOTAL_BYTES = 800 * 1024 * 1024


def _verify_web_support_package(package_path: str, expected_sha256: str = "", expected_size: int = 0) -> None:
    """Streaming verification for the web_support bundle, before any swap.

    Same rule as the exe path — a declared hash must match the bytes — but the
    size floor fits a sites bundle instead of the 200 MB installer.
    """
    if not os.path.isfile(package_path):
        raise FileNotFoundError(package_path)
    size = os.path.getsize(package_path)
    if size < MIN_WEB_SUPPORT_BYTES:
        raise ValueError(
            f"Downloaded web_support bundle is only {size} bytes — the download likely failed."
        )
    if size > MAX_PACKAGE_BYTES:
        raise ValueError("Downloaded web_support bundle is larger than Mei will accept.")
    if expected_size and size != expected_size:
        raise ValueError(
            f"Downloaded web_support bundle is {size} bytes but the release manifest declared "
            f"{expected_size}. Refusing to install it."
        )
    if expected_sha256:
        digest = file_sha256(package_path)
        if digest.lower() != expected_sha256.lower():
            raise ValueError(
                "The downloaded web_support bundle does not match the SHA-256 in the release "
                "manifest. Refusing to install it."
            )


def _web_support_member_name_ok(name: str) -> bool:
    """Same traversal/absolute-path rules as the bounded extension import."""
    normalized = (name or "").replace("\\", "/")
    if not normalized or normalized.startswith("/"):
        return False
    if re.match(r"^[A-Za-z]:", normalized):
        return False
    return ".." not in normalized.split("/")


def extract_web_support_bounded(package_path: str, staging_dir: str) -> None:
    """Extract a web_support ZIP into ``staging_dir`` with bounded-import defences.

    Traversal and absolute member names are refused; per-member and total
    budgets are enforced while STREAMING, so a header that lies about its
    uncompressed size cannot fill the disk either.
    """
    import zipfile

    with zipfile.ZipFile(package_path) as archive:
        infos = [i for i in archive.infolist() if not i.is_dir()]
        total_declared = 0
        for info in infos:
            if not _web_support_member_name_ok(info.filename):
                raise ValueError(
                    f"web_support bundle member {info.filename!r} escapes the target directory. Refusing it."
                )
            if info.file_size > MAX_WEB_SUPPORT_MEMBER_BYTES:
                raise ValueError(
                    f"web_support bundle member {os.path.basename(info.filename)} expands beyond the per-file limit."
                )
            total_declared += info.file_size
            if total_declared > MAX_WEB_SUPPORT_TOTAL_BYTES:
                raise ValueError("web_support bundle expands beyond the total size limit. Refusing it.")
        for info in infos:
            dest = os.path.join(staging_dir, *info.filename.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            written = 0
            with archive.open(info) as src, open(dest, "wb") as out:
                while True:
                    chunk = src.read(1024 * 256)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > MAX_WEB_SUPPORT_MEMBER_BYTES:
                        raise ValueError(
                            f"web_support bundle member {os.path.basename(info.filename)} lied about its size."
                        )
                    out.write(chunk)


def download_web_support_package(
    update: UpdateInfo,
    timeout: int = 30,
    progress_callback=None,
) -> str:
    """Stream the ``web_support`` bundle to the update download folder (R2).

    The file is verified again immediately before the swap — never trusted on
    download alone.
    """

    def _accept() -> str:
        try:
            _verify_web_support_package(target_path, update.web_support_sha256, update.web_support_size)
        except Exception:
            try:
                os.remove(target_path)
            except OSError as cleanup_exc:
                _log.warning("could not remove rejected web_support download %s: %s", target_path, cleanup_exc)
            raise
        return target_path

    if not update.web_support_url:
        raise ValueError("This update does not carry a web_support bundle.")
    target_dir = os.path.join(tempfile.gettempdir(), app_version.APP_NAME, "updates")
    os.makedirs(target_dir, exist_ok=True)
    target_path = os.path.join(target_dir, f"{app_version.APP_NAME}-{update.latest_version}-web_support.zip")
    if update.web_support_sha256 and os.path.isfile(target_path):
        try:
            _verify_web_support_package(
                target_path, update.web_support_sha256, update.web_support_size
            )
        except Exception:
            try:
                os.remove(target_path)
            except OSError as cleanup_exc:
                _log.warning(
                    "could not remove stale web_support download %s: %s",
                    target_path,
                    cleanup_exc,
                )
        else:
            total = os.path.getsize(target_path)
            if progress_callback:
                progress_callback(0, total)
                progress_callback(total, total)
            return target_path
    local = local_source(update.web_support_url)
    try:
        if local:
            total = os.path.getsize(local)
            shutil.copyfile(local, target_path)
            if progress_callback:
                progress_callback(total, total)
            return _accept()
        request = urllib.request.Request(
            update.web_support_url,
            headers={"User-Agent": f"{app_version.APP_NAME}/{app_version.APP_VERSION}"},
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            try:
                declared = int(response.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                declared = 0
            if declared > MAX_PACKAGE_BYTES:
                raise ValueError("The web_support download is larger than Mei will accept.")
            received = 0
            with open(target_path, "wb") as output:
                while True:
                    chunk = response.read(1024 * 256)
                    if not chunk:
                        break
                    received += len(chunk)
                    if received > MAX_PACKAGE_BYTES:
                        raise ValueError("The web_support download is larger than Mei will accept.")
                    output.write(chunk)
            if progress_callback:
                progress_callback(received, received)
        return _accept()
    except Exception:
        try:
            os.remove(target_path)
        except OSError as cleanup_exc:
            _log.warning("could not remove partial web_support download %s: %s", target_path, cleanup_exc)
        raise


def download_and_stage_update(update: UpdateInfo, *, progress_callback=None) -> str:
    """Download + verify everything an update ships (R2 coordination seam).

    Returns the verified exe package path for ``install_downloaded_update``.
    When the manifest carries a ``web_support`` bundle it is downloaded,
    verified and swapped in here — with its ``.bak`` rollback copy — so the
    exe swap that follows only ever pairs with verified bundle content. If the
    bundle step fails, the bundle is rolled back and the error surfaces; the
    already-downloaded exe package is kept for a retry.
    """
    package_path = download_update_package(
        update.download_url,
        update.latest_version,
        update.sha256,
        update.size,
        progress_callback=progress_callback,
    )
    if update.web_support_url:
        try:
            bundle_path = download_web_support_package(update, progress_callback=progress_callback)
            install_web_support_package(
                bundle_path, update.web_support_sha256, update.web_support_size
            )
        except Exception:
            rollback_web_support()
            raise
    return package_path


def install_web_support_package(
    package_path: str,
    expected_sha256: str = "",
    expected_size: int = 0,
    *,
    web_support_dir: str = "",
    app_dir: str = "",
) -> dict:
    """Verify-then-swap the bundled sites directory atomically (R2).

    Order is enforced: the package is SHA-256 verified FIRST (streaming), then
    extracted into a staging directory beside the live one, then swapped in
    with ``os.rename``. The previous directory is kept as ``….__mei_bak`` for
    the rollback window (``cleanup_old_artifacts`` sweeps it later). Any
    failure restores the previous directory and leaves the live one untouched.
    """
    target = web_support_dir or app_paths.web_support_root(app_dir)
    _verify_web_support_package(package_path, expected_sha256, expected_size)  # verify BEFORE any swap

    staging = target + WEB_SUPPORT_STAGING_SUFFIX
    backup = target + WEB_SUPPORT_BACKUP_SUFFIX
    for leftover in (staging,):
        if os.path.isdir(leftover):
            shutil.rmtree(leftover)
    os.makedirs(staging, exist_ok=True)
    try:
        extract_web_support_bounded(package_path, staging)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    if os.path.isdir(backup):
        shutil.rmtree(backup)
    swapped_old = False
    try:
        if os.path.isdir(target):
            os.rename(target, backup)
            swapped_old = True
        os.rename(staging, target)
    except OSError as exc:
        # Rollback: the live directory must end up exactly as it was.
        shutil.rmtree(staging, ignore_errors=True)
        if swapped_old and os.path.isdir(backup) and not os.path.isdir(target):
            try:
                os.rename(backup, target)
            except OSError as restore_exc:
                _log.error("web_support rollback failed: %s", restore_exc)
        raise OSError(f"web_support swap failed, previous content restored: {exc}") from exc

    _log.info("web_support bundle swapped into place (previous copy kept at %s)", backup)
    return {"target": target, "backup": backup}


def rollback_web_support(*, web_support_dir: str = "", app_dir: str = "") -> bool:
    """Restore the ``….__mei_bak`` copy if a later update step failed."""
    target = web_support_dir or app_paths.web_support_root(app_dir)
    backup = target + WEB_SUPPORT_BACKUP_SUFFIX
    if not os.path.isdir(backup):
        return False
    if os.path.isdir(target):
        shutil.rmtree(target)
    os.rename(backup, target)
    _log.info("web_support rolled back from %s", backup)
    return True


def cleanup_old_artifacts(
    app_dir: str = "",
    *,
    min_age_seconds: int = CLEANUP_MIN_AGE_SECONDS,
    downloaded: bool = True,
) -> dict:
    """Delete what previous builds and updates left behind; report the space freed.

    A self-update is supposed to be space-neutral: the swap keeps one ``.bak`` for
    the rollback window and downloads a ~170 MB copy of the installer.  The swap
    script deletes both on success, but a rollback or a crash leaves them behind,
    so this sweeps them on the next launch.  Anything younger than
    ``min_age_seconds`` is skipped — that is this machine's *current* update.
    """
    directory = app_directory(app_dir)
    candidates = _stale_beside_exe(directory) if directory else []
    if downloaded:
        candidates.extend(_downloaded_packages())

    removed: list[str] = []
    errors: list[str] = []
    freed = 0
    now = time.time()
    for path in candidates:
        try:
            if min_age_seconds and now - os.path.getmtime(path) < min_age_seconds:
                continue
            size = os.path.getsize(path)
            os.remove(path)
        except OSError as exc:
            errors.append(f"{path}: {exc}")
            continue
        removed.append(path)
        freed += size

    if downloaded:
        for stale_dir in _updater_support_dirs():
            try:
                if min_age_seconds and now - os.path.getmtime(stale_dir) < min_age_seconds:
                    continue
                dir_size = 0
                for root, _dirs, files in os.walk(stale_dir):
                    for name in files:
                        try:
                            dir_size += os.path.getsize(os.path.join(root, name))
                        except OSError:
                            pass
                shutil.rmtree(stale_dir)
            except OSError as exc:
                errors.append(f"{stale_dir}: {exc}")
                continue
            removed.append(stale_dir)
            freed += dir_size

    # web_support swap leftovers (R2): stale staging/backup directories next to
    # the live bundle in the data root. Same min-age rule: the current update's
    # rollback window is never swept out from under the user.
    ws_root = app_paths.web_support_root(app_dir)
    for suffix in (WEB_SUPPORT_STAGING_SUFFIX, WEB_SUPPORT_BACKUP_SUFFIX):
        stale_dir = ws_root + suffix
        if not os.path.isdir(stale_dir):
            continue
        try:
            if min_age_seconds and now - os.path.getmtime(stale_dir) < min_age_seconds:
                continue
            dir_size = 0
            for root, _dirs, files in os.walk(stale_dir):
                for name in files:
                    try:
                        dir_size += os.path.getsize(os.path.join(root, name))
                    except OSError:
                        pass
            shutil.rmtree(stale_dir)
        except OSError as exc:
            errors.append(f"{stale_dir}: {exc}")
            continue
        removed.append(stale_dir)
        freed += dir_size

    if removed:
        _log.info(
            "cleaned %s stale build file(s), freeing %.0f MB",
            len(removed),
            freed / (1024 * 1024),
        )
    for problem in errors:
        _log.debug("could not clean %s", problem)
    return {"removed": removed, "freed_bytes": freed, "errors": errors}


def _ps_quote(value: str) -> str:
    """One PowerShell single-quoted literal; ``%``, ``&`` and ``!`` stay inert."""
    return "'" + str(value or "").replace("'", "''") + "'"


def _update_script_text(
    current_exe: str,
    package_path: str,
    pid: int,
    stale_paths=(),
    health_file: str = "",
    health_token: str = "",
    web_support_target: str = "",
    web_support_backup: str = "",
) -> str:
    """A PowerShell swap script with no shell interpolation of paths at all.

    The old ``.cmd`` builder pasted paths into a batch file, where ``%``, ``&``
    and ``!`` are syntax. Here every path is a single-quoted PowerShell literal
    and the whole script is run as ``-EncodedCommand``, so cmd.exe never parses
    the path at all. Success is a *startup health marker* written by the new
    build, not merely “a process with this name exists” (a second instance made
    the old check pass for the wrong build).

    A PyInstaller onefile build has a bootloader parent process that keeps the
    executable image open briefly after the Python child (the recorded pid)
    exits. The script waits until no process runs from the target path and the
    file can be opened for writing before copying; otherwise the swap catches a
    sharing violation and rolls back forever, prompting for the same update on
    every launch.
    """
    cleanup = "".join(
        f"Remove-Item -LiteralPath {_ps_quote(path)} -Force -ErrorAction SilentlyContinue\n"
        for path in stale_paths
    )
    health_dir = os.path.dirname(health_file) if health_file else ""
    if not web_support_backup and web_support_target:
        web_support_backup = web_support_target + WEB_SUPPORT_BACKUP_SUFFIX
    return f"""$ErrorActionPreference = 'Stop'
$target = {_ps_quote(current_exe)}
$source = {_ps_quote(package_path)}
$backup = $target + '.bak'
$processId = {int(pid)}
$healthFile = {_ps_quote(health_file)}
$healthToken = {_ps_quote(health_token)}
$wsTarget = {_ps_quote(web_support_target)}
$wsBackup = {_ps_quote(web_support_backup)}
$workingDirectory = Split-Path -Parent $target
$healthDir = Split-Path -Parent $healthFile

function Write-SwapLog([string]$Message) {{
    if (-not $healthDir) {{ return }}
    try {{
        Add-Content -LiteralPath (Join-Path $healthDir 'swap.log') -Value ((Get-Date).ToString('o') + ' ' + $Message) -Encoding UTF8
    }} catch {{ }}
}}

function Restore-WebSupport {{
    if (-not $wsTarget -or -not $wsBackup) {{ return }}
    if (-not (Test-Path -LiteralPath $wsBackup)) {{ return }}
    try {{
        if (Test-Path -LiteralPath $wsTarget) {{ Remove-Item -LiteralPath $wsTarget -Recurse -Force }}
        Move-Item -LiteralPath $wsBackup -Destination $wsTarget -Force
        Write-SwapLog 'web_support restored from backup'
    }} catch {{
        Write-SwapLog ('web_support restore failed: ' + $_.Exception.Message)
    }}
}}

function Test-TargetBusy {{
    param([string]$Path)
    $full = [System.IO.Path]::GetFullPath($Path)
    if (-not (Test-Path -LiteralPath $full)) {{ return $false }}
    $procName = [System.IO.Path]::GetFileNameWithoutExtension($full)
    try {{
        foreach ($p in @(Get-Process -Name $procName -ErrorAction SilentlyContinue)) {{
            try {{
                if ($p.Path -and ([System.IO.Path]::GetFullPath($p.Path) -ieq $full)) {{ return $true }}
            }} catch {{ }}
        }}
    }} catch {{ }}
    try {{
        $stream = [System.IO.File]::Open($full, [System.IO.FileMode]::Open, [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
        $stream.Close()
    }} catch {{
        return $true
    }}
    return $false
}}

Write-SwapLog ('updater started for pid ' + $processId)
$waitDeadline = (Get-Date).AddSeconds(300)
while ((Get-Process -Id $processId -ErrorAction SilentlyContinue) -and ((Get-Date) -lt $waitDeadline)) {{
    Start-Sleep -Milliseconds 500
}}
if (Get-Process -Id $processId -ErrorAction SilentlyContinue) {{
    Write-SwapLog 'original process did not exit in time; cancelling'
    exit 3
}}

# Wait for every process mapped from the target (including the PyInstaller
# onefile parent) and for the image lock itself to clear before replacing it.
$lockDeadline = (Get-Date).AddSeconds(120)
while ((Test-TargetBusy $target) -and ((Get-Date) -lt $lockDeadline)) {{
    Start-Sleep -Milliseconds 250
}}
if (Test-TargetBusy $target) {{
    Write-SwapLog 'target executable is still locked; cancelling'
    Restore-WebSupport
    Start-Process -FilePath $target -WorkingDirectory $workingDirectory
    exit 4
}}

Copy-Item -LiteralPath $target -Destination $backup -Force
try {{
    (Get-Item -LiteralPath $backup).LastWriteTime = Get-Date
}} catch {{ }}
try {{
    Copy-Item -LiteralPath $source -Destination $target -Force
    if ((Get-Item -LiteralPath $target).Length -ne (Get-Item -LiteralPath $source).Length) {{
        throw 'copied executable size mismatch'
    }}
}} catch {{
    Write-SwapLog ('exe swap failed: ' + $_.Exception.Message)
    Copy-Item -LiteralPath $backup -Destination $target -Force
    Restore-WebSupport
    Start-Process -FilePath $target -WorkingDirectory $workingDirectory
    exit 1
}}

Remove-Item -LiteralPath $healthFile -Force -ErrorAction SilentlyContinue
$env:MEI_UPDATE_HEALTH_FILE = $healthFile
$env:MEI_UPDATE_HEALTH_TOKEN = $healthToken
$started = Start-Process -FilePath $target -WorkingDirectory $workingDirectory -PassThru
$healthy = $false
if ($healthToken) {{
    for ($i = 0; $i -lt 60; $i++) {{
        Start-Sleep -Seconds 1
        if (Test-Path -LiteralPath $healthFile) {{
            try {{
                $value = (Get-Content -LiteralPath $healthFile -Raw).Trim()
                if ($value -eq $healthToken) {{ $healthy = $true; break }}
            }} catch {{ }}
        }}
        if ($started.HasExited) {{ break }}
    }}
}} else {{
    Start-Sleep -Seconds 15
    $healthy = -not $started.HasExited
}}

if (-not $healthy) {{
    Write-SwapLog 'new build failed its startup health check; rolling back'
    # Keep the backup: a failed health check is exactly when a user may need it.
    Copy-Item -LiteralPath $backup -Destination $target -Force
    Restore-WebSupport
    Start-Process -FilePath $target -WorkingDirectory $workingDirectory
    exit 2
}}

Write-SwapLog 'new build healthy; cleanup started'
Remove-Item -LiteralPath $backup -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $source -Force -ErrorAction SilentlyContinue
if ($wsBackup) {{ Remove-Item -LiteralPath $wsBackup -Recurse -Force -ErrorAction SilentlyContinue }}
{cleanup}if ({_ps_quote(health_dir)}) {{ Remove-Item -LiteralPath {_ps_quote(health_dir)} -Recurse -Force -ErrorAction SilentlyContinue }}
exit 0
"""


def install_downloaded_update(
    package_path: str,
    stale_paths=(),
    expected_sha256: str = "",
    expected_size: int = 0,
) -> None:
    verify_package(package_path, expected_sha256, expected_size)
    if not getattr(sys, "frozen", False):
        raise RuntimeError("Auto-replace only supports a built .exe.")

    current_exe = os.path.abspath(sys.executable)
    support_dir = tempfile.mkdtemp(prefix="mei-updater-")
    health_file = os.path.join(support_dir, "startup.ok")
    health_token = uuid.uuid4().hex
    ws_target = app_paths.web_support_root()
    script = _update_script_text(
        current_exe,
        package_path,
        os.getpid(),
        stale_paths,
        health_file=health_file,
        health_token=health_token,
        web_support_target=ws_target,
        web_support_backup=(ws_target + WEB_SUPPORT_BACKUP_SUFFIX) if ws_target else "",
    )
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    command = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-EncodedCommand",
        encoded,
    ]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    subprocess.Popen(command, close_fds=True, creationflags=creationflags)


def format_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"Server returned HTTP error {exc.code}."
    if isinstance(exc, urllib.error.URLError):
        return "Could not connect to the update server."
    if isinstance(exc, TimeoutError):
        return "Update check timed out."
    if isinstance(exc, ValueError):
        return str(exc)
    return f"Update error: {exc}"
