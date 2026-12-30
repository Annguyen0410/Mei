"""Local userscript manager backed by the profile's ``Extensions`` folder.

One folder, one config file: ``<profile>/Extensions/*.js`` plus
``extensions.json`` (mapping file name -> enabled bool).  The service owns
installing from a file or URL, enable/disable, removal, and validation; the
browser loader reads the same files through the same header parser.

No Qt imports (services layer).  Remote installs go through
:mod:`litebrowser.services.safe_http` so a script URL cannot make the desktop
fetch private addresses or follow unsafe redirects.  Only code is stored; no
page data or credentials are read or written here.
"""
from __future__ import annotations

import os
import re
from urllib.parse import unquote, urlparse

from litebrowser.core import storage_utils
from litebrowser.core.log import get_logger
from litebrowser.core.userscript_header import (
    MAX_SCRIPT_BYTES,
    parse_user_script_details,
    validate_match_pattern,
)
from litebrowser.services import safe_http

_log = get_logger("userscript_service")

CONFIG_NAME = "extensions.json"
MAX_FILENAME_CHARS = 120
_SAFE_CHARS = re.compile(r"[^A-Za-z0-9._() +-]+")
_CONTENT_DISPOSITION_NAME = re.compile(
    r"""filename\*?=(?:UTF-8''|")?([^";\r\n]+)""", re.IGNORECASE
)


def _config_path(ext_dir: str) -> str:
    return os.path.join(ext_dir, CONFIG_NAME)


def read_config(ext_dir: str) -> dict:
    path = _config_path(ext_dir)
    if not os.path.isfile(path):
        return {}
    data = storage_utils.read_json(path, {})
    if not isinstance(data, dict):
        return {}
    return data


def write_config(ext_dir: str, config: dict) -> None:
    clean = {}
    for key, value in (config or {}).items():
        if isinstance(key, str) and key.endswith(".js"):
            clean[key] = bool(value)
    storage_utils.write_json(_config_path(ext_dir), clean)


def _is_enabled(config: dict, file_name: str) -> bool:
    return bool(config.get(file_name, False))


def sanitize_filename(name: str, *, fallback: str = "userscript.js") -> str:
    """Turn a user/URL-provided name into a single safe ``.js`` filename."""
    raw = str(name or "").strip().replace("\\", "/")
    raw = raw.rsplit("/", 1)[-1]
    raw = "".join(ch for ch in raw if ch.isprintable() and ch not in '\x00"<>:|?*')
    raw = _SAFE_CHARS.sub("-", raw).strip(" .-")
    if not raw:
        raw = fallback
    if not raw.lower().endswith(".js"):
        raw = raw + ".js"
    if len(raw) > MAX_FILENAME_CHARS:
        stem = raw[:-3][: MAX_FILENAME_CHARS - 3].rstrip(" .-") or "userscript"
        raw = stem + ".js"
    return raw


def _available_filename(ext_dir: str, name: str) -> str:
    candidate = sanitize_filename(name)
    if not os.path.exists(os.path.join(ext_dir, candidate)):
        return candidate
    stem = candidate[:-3]
    index = 2
    while True:
        alt = f"{stem}-{index}.js"
        if len(alt) > MAX_FILENAME_CHARS:
            alt = f"{stem[: MAX_FILENAME_CHARS - 8]}-{index}.js"
        if not os.path.exists(os.path.join(ext_dir, alt)):
            return alt
        index += 1


def _read_script_source(path: str) -> tuple[str, str]:
    """Read up to MAX_SCRIPT_BYTES; returns ``(source, size_error)``."""
    try:
        size = os.path.getsize(path)
    except OSError as exc:
        return "", f"Could not read the file: {exc}"
    if size > MAX_SCRIPT_BYTES:
        return "", f"Script is larger than {MAX_SCRIPT_BYTES // (1024 * 1024)} MB and was not loaded."
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
            return handle.read(MAX_SCRIPT_BYTES + 1), ""
    except OSError as exc:
        return "", f"Could not read the file: {exc}"


def _script_info(ext_dir: str, file_name: str, config: dict) -> dict:
    path = os.path.join(ext_dir, file_name)
    source, size_error = _read_script_source(path)
    details = parse_user_script_details(source) if not size_error else {
        "name": file_name,
        "namespace": "",
        "version": "",
        "description": "",
        "matches": [],
        "excludes": [],
        "run_at": "document-idle",
        "grants": [],
        "requires": [],
        "world": "isolated",
        "errors": [size_error],
        "warnings": [],
    }
    if size_error:
        details["name"] = file_name
    errors = list(details.get("errors") or [])
    warnings = list(details.get("warnings") or [])
    try:
        modified = os.path.getmtime(path)
    except OSError:
        modified = 0.0
    return {
        "file_name": file_name,
        "path": path,
        "name": details.get("name") or file_name,
        "namespace": details.get("namespace") or "",
        "version": details.get("version") or "",
        "description": details.get("description") or "",
        "matches": list(details.get("matches") or []),
        "excludes": list(details.get("excludes") or []),
        "run_at": details.get("run_at") or "document-idle",
        "grants": list(details.get("grants") or []),
        "requires": list(details.get("requires") or []),
        "world": details.get("world") or "isolated",
        "enabled": _is_enabled(config, file_name),
        "errors": errors,
        "warnings": warnings,
        "size": os.path.getsize(path) if os.path.isfile(path) else 0,
        "modified": modified,
        "source": source,
    }


def list_scripts(ext_dir: str) -> list[dict]:
    """All ``.js`` files in ``ext_dir`` with metadata, config state and errors."""
    if not ext_dir or not os.path.isdir(ext_dir):
        return []
    config = read_config(ext_dir)
    scripts = []
    try:
        names = sorted(os.listdir(ext_dir))
    except OSError as exc:
        _log.warning("could not list userscripts in %s: %s", ext_dir, exc)
        return []
    for file_name in names:
        if not file_name.lower().endswith(".js"):
            continue
        if not os.path.isfile(os.path.join(ext_dir, file_name)):
            continue
        scripts.append(_script_info(ext_dir, file_name, config))
    return scripts


def get_script(ext_dir: str, file_name: str) -> dict | None:
    if not isinstance(file_name, str) or os.path.basename(file_name) != file_name:
        return None
    if not file_name.lower().endswith(".js"):
        return None
    path = os.path.join(ext_dir, file_name)
    if not os.path.isfile(path):
        return None
    return _script_info(ext_dir, file_name, read_config(ext_dir))


def enabled_scripts(ext_dir: str) -> list[dict]:
    """Valid, enabled scripts in a shape ready for injection.

    Each item has ``name``, ``file_name``, ``source``, ``matches``, ``excludes``,
    ``world`` (``isolated``/``main``) and ``run_at``.  Scripts with fatal
    metadata errors are skipped and never injected.
    """
    out = []
    for script in list_scripts(ext_dir):
        if not script["enabled"] or script["errors"]:
            continue
        out.append(
            {
                "name": script["name"],
                "file_name": script["file_name"],
                "source": script["source"],
                "matches": script["matches"],
                "excludes": script["excludes"],
                "world": script["world"],
                "run_at": script["run_at"],
            }
        )
    return out


def validate_source(source: str) -> dict:
    """Parse metadata and raise ``ValueError`` when the script is not installable."""
    if not isinstance(source, str):
        raise ValueError("Script content must be text.")
    details = parse_user_script_details(source)
    if details.get("errors"):
        raise ValueError(" ".join(details["errors"]))
    return details


def set_enabled(ext_dir: str, file_name: str, enabled: bool) -> bool:
    """Persist one script's enabled flag in ``extensions.json``."""
    if not isinstance(file_name, str) or os.path.basename(file_name) != file_name:
        raise ValueError("Invalid script file name.")
    if not os.path.isfile(os.path.join(ext_dir, file_name)):
        raise ValueError(f"Script not found: {file_name}")
    config = read_config(ext_dir)
    config[file_name] = bool(enabled)
    write_config(ext_dir, config)
    return True


def remove_script(ext_dir: str, file_name: str) -> bool:
    """Delete one script file and its config entry."""
    if not isinstance(file_name, str) or os.path.basename(file_name) != file_name:
        raise ValueError("Invalid script file name.")
    path = os.path.join(ext_dir, file_name)
    if not os.path.isfile(path):
        return False
    os.remove(path)
    config = read_config(ext_dir)
    if file_name in config:
        config.pop(file_name, None)
        write_config(ext_dir, config)
    return True


def install_from_text(
    ext_dir: str,
    file_name: str,
    source: str,
    *,
    enable: bool = True,
    overwrite: bool = False,
) -> dict:
    """Validate and store a userscript; returns its script info dict."""
    if not isinstance(source, str):
        raise ValueError("Script content must be text.")
    validate_source(source)
    os.makedirs(ext_dir, exist_ok=True)
    safe_name = sanitize_filename(file_name)
    target_name = safe_name if overwrite else _available_filename(ext_dir, safe_name)
    if overwrite and not target_name:
        raise ValueError("Invalid script file name.")
    target_path = os.path.join(ext_dir, target_name)
    if os.path.commonpath([os.path.realpath(ext_dir), os.path.realpath(target_path)]) != os.path.realpath(ext_dir):
        raise ValueError("Refusing to write outside the extensions folder.")
    config = read_config(ext_dir)
    storage_utils.write_text_atomic(target_path, source)
    if overwrite:
        config[target_name] = bool(enable)
    else:
        config[target_name] = bool(enable)
    write_config(ext_dir, config)
    _log.info("installed userscript %s (enable=%s)", target_name, bool(enable))
    info = get_script(ext_dir, target_name)
    if info is None:
        raise ValueError("Installed script could not be read back.")
    return info


def install_from_file(
    ext_dir: str,
    path: str,
    *,
    enable: bool = True,
    overwrite: bool = False,
) -> dict:
    """Install a local ``.js`` file into the extensions folder."""
    if not isinstance(path, str) or not path.strip():
        raise ValueError("Choose a script file first.")
    source, size_error = _read_script_source(path)
    if size_error:
        raise ValueError(size_error)
    return install_from_text(
        ext_dir,
        os.path.basename(path),
        source,
        enable=enable,
        overwrite=overwrite,
    )


def _filename_from_headers(headers, final_url: str) -> str:
    disposition = ""
    if headers is not None:
        try:
            disposition = str(headers.get("Content-Disposition") or "")
        except Exception:
            disposition = ""
    if disposition:
        match = _CONTENT_DISPOSITION_NAME.search(disposition)
        if match:
            candidate = unquote(match.group(1).strip().strip('"').strip("'"))
            if candidate:
                return sanitize_filename(candidate)
    path_name = os.path.basename(unquote(urlparse(final_url or "").path or ""))
    if path_name:
        return sanitize_filename(path_name)
    return "userscript.js"


def _default_fetch(url: str, max_bytes: int):
    return safe_http.fetch(
        url,
        timeout=15.0,
        max_bytes=max_bytes,
        headers={"User-Agent": "Mei userscript manager"},
    )


def install_from_url(
    ext_dir: str,
    url: str,
    *,
    enable: bool = True,
    overwrite: bool = False,
    fetch_impl=None,
) -> dict:
    """Download a public userscript URL and install it.

    Uses :func:`safe_http.fetch` (public addresses only, pinned IPs, bounded
    redirects and bytes).  ``fetch_impl`` exists for tests.
    """
    raw_url = str(url or "").strip()
    if not raw_url:
        raise ValueError("Enter a userscript URL first.")
    if "://" not in raw_url:
        raw_url = "https://" + raw_url
    parsed = urlparse(raw_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Userscript URL must be http:// or https://.")
    fetch = fetch_impl or _default_fetch
    try:
        response = fetch(raw_url, max_bytes=MAX_SCRIPT_BYTES)
    except safe_http.SafeHttpError as exc:
        raise ValueError(str(exc)) from exc
    body = getattr(response, "body", response)
    if isinstance(body, str):
        body_bytes = body.encode("utf-8", errors="replace")
    elif isinstance(body, (bytes, bytearray)):
        body_bytes = bytes(body)
    else:
        raise ValueError("The server returned an unsupported response.")
    status = int(getattr(response, "status", 200) or 0)
    if status and not (200 <= status < 300):
        raise ValueError(f"The server returned HTTP {status}.")
    if len(body_bytes) > MAX_SCRIPT_BYTES:
        raise ValueError(f"Script is larger than {MAX_SCRIPT_BYTES // (1024 * 1024)} MB.")
    text = body_bytes.decode("utf-8-sig", errors="strict") if _is_utf8(body_bytes) else body_bytes.decode("latin-1")
    head = text.lstrip()[:512].lower()
    if head.startswith("<!doctype html") or head.startswith("<html"):
        raise ValueError("That URL returned an HTML page, not a userscript file.")
    final_url = str(getattr(response, "url", "") or raw_url)
    file_name = _filename_from_headers(getattr(response, "headers", None), final_url)
    return install_from_text(ext_dir, file_name, text, enable=enable, overwrite=overwrite)


def _is_utf8(blob: bytes) -> bool:
    try:
        blob.decode("utf-8-sig", errors="strict")
        return True
    except UnicodeDecodeError:
        return False


__all__ = [
    "CONFIG_NAME",
    "MAX_SCRIPT_BYTES",
    "enabled_scripts",
    "get_script",
    "install_from_file",
    "install_from_text",
    "install_from_url",
    "list_scripts",
    "read_config",
    "remove_script",
    "sanitize_filename",
    "set_enabled",
    "validate_match_pattern",
    "validate_source",
    "write_config",
]
