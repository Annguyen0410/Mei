"""Bounded Manifest V3 extension runner for Mei.

Qt WebEngine does not implement the Chrome extension runtime: there is no
``chrome-extension://`` scheme, no background service worker host and no
chrome.* API surface.  This module deliberately implements a small, honest
subset instead of pretending otherwise:

* local install (folder on disk) of a Manifest V3 extension;
* ``content_scripts`` JS/CSS injected after load into the isolated
  ``UserWorld`` (page scripts cannot see the extension globals);
* a bounded ``chrome.storage.local`` (per-extension JSON file, size capped),
  ``chrome.runtime.sendMessage`` / ``onMessage`` within the page context,
  ``chrome.runtime.id`` / ``getManifest``;
* an action popup and an options page rendered inside Mei;
* a read-only ``chrome.tabs`` subset for the current tab, ``chrome.i18n``,
  ``chrome.runtime.getPlatformInfo`` and a bounded
  ``declarativeNetRequest`` block/allow subset (static rulesets, dynamic
  rules and runtime ruleset enable/disable) applied by the request
  interceptor;
* local ``.crx`` package install (header extracted, signature not verified);
* declared permissions are shown in the Extensions dialog and recorded, but
  host permissions, service workers, full ``chrome.tabs``, ``webRequest``,
  alarms and Chrome Web Store installs are **not** supported.

Everything here is pure Python (no Qt, no network).  The UI decides when to
inject the generated JavaScript through the existing isolated-world path.
"""
from __future__ import annotations

import io
import json
import os
import re
import secrets
import shutil
import struct
import tempfile
import zipfile
from urllib.parse import parse_qs, urlparse

from litebrowser.core.log import get_logger
from litebrowser.core.storage_utils import safe_child_path

_log = get_logger("extension_runtime")

MV3_DIRNAME = "mv3"
_MV3_CONFIG_NAME = "extensions.json"
_STORAGE_NAME = "storage.json"
MAX_EXTENSION_FILES = 200
MAX_EXTENSION_BYTES = 5 * 1024 * 1024
MAX_SINGLE_FILE_BYTES = 1024 * 1024
MAX_MANIFEST_BYTES = 256 * 1024
MAX_POPUP_BYTES = 512 * 1024
MAX_STORAGE_BYTES = 512 * 1024
MAX_STORAGE_VALUE_BYTES = 128 * 1024
MAX_CRX_BYTES = 20 * 1024 * 1024
MAX_CRX_HEADER_BYTES = 1024 * 1024
MAX_DNR_RULES = 5000
MAX_DNR_RULES_PER_EXTENSION = 1000
MAX_DNR_RULE_FILE_BYTES = 2 * 1024 * 1024
MAX_DNR_PATTERN_CHARS = 512
_DYNAMIC_RULES_NAME = "dynamic_rules.json"
_RULESET_STATE_NAME = "rulesets.json"
_MAX_DNR_RULESET_STATE_BYTES = 64 * 1024
_MAX_DNR_UPDATE_IDS = 1000
_MAX_TEXT = 2000

_EXT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_DOMAIN_RE = re.compile(
    r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$",
    re.IGNORECASE,
)
_ALLOWED_SUFFIXES = (
    ".json", ".js", ".mjs", ".css", ".html", ".htm", ".png", ".svg",
    ".jpg", ".jpeg", ".webp", ".ico", ".txt", ".md",
)
_RUN_AT_VALUES = ("document_start", "document_end", "document_idle")
_SUPPORTED_PERMISSIONS = ("storage", "declarativeNetRequest")
_DNR_RESOURCE_TYPES = frozenset({
    "main_frame", "sub_frame", "stylesheet", "script", "image", "font",
    "object", "xmlhttprequest", "ping", "csp_report", "media", "websocket",
    "webtransport", "webbundle", "other",
})
_DNR_REQUEST_METHODS = frozenset({
    "get", "post", "put", "delete", "head", "options", "patch",
})
_DNR_CONDITION_KEYS = frozenset({
    "urlFilter", "regexFilter", "isUrlFilterCaseSensitive",
    "requestDomains", "excludedRequestDomains",
    "initiatorDomains", "excludedInitiatorDomains",
    "resourceTypes", "excludedResourceTypes",
    "requestMethods", "excludedRequestMethods",
})


def _clean_text(value, limit: int = _MAX_TEXT) -> str:
    if not isinstance(value, str):
        return ""
    text = "".join(ch for ch in value if ch >= " " or ch in "\n\t")
    return text.strip()[:limit]


def _mv3_root(ext_dir: str) -> str:
    return os.path.join(ext_dir, MV3_DIRNAME)


def normalize_extension_id(name: str) -> str:
    """Turn a manifest name into a safe folder id."""
    raw = str(name or "").strip().lower()
    slug = re.sub(r"[^a-z0-9._-]+", "-", raw).strip(".-")
    if not slug:
        slug = "extension"
    slug = slug[:64].strip(".-") or "extension"
    if not slug[0].isalnum():
        slug = "x-" + slug[:62]
    return slug


def _safe_relative_path(path) -> str:
    """Validate a manifest-referenced path and keep it inside the extension."""
    if not isinstance(path, str):
        return ""
    value = path.strip().replace("\\", "/")
    if not value or value.startswith("/") or "\x00" in value:
        return ""
    parts = [part for part in value.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return ""
    cleaned = "/".join(parts)
    if len(cleaned) > 160:
        return ""
    return cleaned


def _string_list(value, limit: int = 50, item_chars: int = 80) -> list[str]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value[:limit]:
        if not isinstance(item, str):
            continue
        text = _clean_text(item, item_chars)
        if text:
            out.append(text)
    return out


def parse_manifest(raw) -> dict:
    """Validate and normalise a Manifest V3 dict; raises ``ValueError``."""
    if not isinstance(raw, dict):
        raise ValueError("manifest.json must contain a JSON object")
    if raw.get("manifest_version") != 3:
        raise ValueError("Only Manifest V3 extensions are supported (manifest_version: 3)")
    name = _clean_text(raw.get("name"), 100)
    if not name:
        raise ValueError("The manifest needs a name")
    version = _clean_text(raw.get("version"), 32) or "0"
    description = _clean_text(raw.get("description"), 500)
    permissions = _string_list(raw.get("permissions"), 40, 64)
    warnings: list[str] = []
    unsupported = [p for p in permissions if p not in _SUPPORTED_PERMISSIONS]
    if unsupported:
        warnings.append("Declared but not enforced in Mei: " + ", ".join(unsupported[:8]))
    host_permissions = _string_list(raw.get("host_permissions"), 40, 200)
    if host_permissions:
        warnings.append("host_permissions is not enforced; content_scripts matches decide where scripts run")

    scripts = []
    raw_scripts = raw.get("content_scripts")
    if raw_scripts is not None and not isinstance(raw_scripts, list):
        raise ValueError("content_scripts must be a list")
    for entry in list(raw_scripts or [])[:50]:
        if not isinstance(entry, dict):
            continue
        matches = _string_list(entry.get("matches"), 50, 200)
        excludes = _string_list(entry.get("exclude_matches"), 50, 200)
        js = []
        for item in list(entry.get("js") or [])[:30]:
            path = _safe_relative_path(item)
            if path and path.lower().endswith((".js", ".mjs")):
                js.append(path)
        css = []
        for item in list(entry.get("css") or [])[:30]:
            path = _safe_relative_path(item)
            if path and path.lower().endswith(".css"):
                css.append(path)
        if not matches or not (js or css):
            continue
        run_at = str(entry.get("run_at") or "document_idle").strip().lower()
        if run_at not in _RUN_AT_VALUES:
            run_at = "document_idle"
        scripts.append({
            "matches": matches,
            "excludes": excludes,
            "js": js,
            "css": css,
            "run_at": run_at,
            "all_frames": False,
        })
    if raw.get("background") and isinstance(raw["background"], dict):
        worker = _safe_relative_path(raw["background"].get("service_worker"))
        if worker and worker.lower().endswith((".js", ".mjs")):
            warnings.append("background.service_worker is not executed; content_scripts and action popup only")
    action = {}
    if isinstance(raw.get("action"), dict):
        popup = _safe_relative_path(raw["action"].get("default_popup"))
        if popup and popup.lower().endswith((".html", ".htm")):
            action["default_popup"] = popup
        action["default_title"] = _clean_text(raw["action"].get("default_title"), 120)
    options_page = ""
    if isinstance(raw.get("options_ui"), dict):
        options_page = _safe_relative_path(raw["options_ui"].get("page"))
    if not options_page:
        options_page = _safe_relative_path(raw.get("options_page"))
    if options_page and not options_page.lower().endswith((".html", ".htm")):
        options_page = ""
    rule_resources = []
    dnr = raw.get("declarative_net_request")
    if isinstance(dnr, dict):
        resources = dnr.get("rule_resources")
        if isinstance(resources, list):
            for entry in resources[:16]:
                if not isinstance(entry, dict):
                    continue
                path = _safe_relative_path(entry.get("path"))
                if not path or not path.lower().endswith(".json"):
                    continue
                rule_resources.append({
                    "id": _clean_text(entry.get("id"), 64) or path,
                    "enabled": bool(entry.get("enabled", True)),
                    "path": path,
                })
    return {
        "manifest_version": 3,
        "name": name,
        "version": version,
        "description": description,
        "permissions": permissions,
        "host_permissions": host_permissions,
        "content_scripts": scripts,
        "action": action,
        "options_page": options_page,
        "rule_resources": rule_resources,
        "warnings": warnings,
    }


def _read_json(path: str, default=None, *, max_bytes: int = MAX_MANIFEST_BYTES):
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > max_bytes:
            return default
        with open(path, "r", encoding="utf-8-sig") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def _config_path(ext_dir: str) -> str:
    return os.path.join(_mv3_root(ext_dir), _MV3_CONFIG_NAME)


def read_config(ext_dir: str) -> dict:
    data = _read_json(_config_path(ext_dir), {})
    if not isinstance(data, dict):
        return {}
    return {str(k): bool(v) for k, v in data.items() if isinstance(k, str) and _EXT_ID_RE.fullmatch(k)}


def _atomic_write_json(path: str, data) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".mei-ext-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            try:
                os.remove(temporary)
            except OSError:
                pass


def write_config(ext_dir: str, config: dict) -> None:
    os.makedirs(_mv3_root(ext_dir), exist_ok=True)
    clean = {str(k): bool(v) for k, v in (config or {}).items() if isinstance(k, str) and _EXT_ID_RE.fullmatch(k)}
    _atomic_write_json(_config_path(ext_dir), clean)


def _ext_dir(ext_dir: str, ext_id: str) -> str | None:
    if not isinstance(ext_id, str) or not _EXT_ID_RE.fullmatch(ext_id):
        return None
    root = os.path.abspath(_mv3_root(ext_dir))
    candidate = os.path.abspath(os.path.join(root, ext_id))
    if os.path.dirname(candidate) != root:
        return None
    return candidate


def _read_text(path: str, limit: int = MAX_SINGLE_FILE_BYTES) -> tuple[str, str]:
    try:
        if not os.path.isfile(path):
            return "", "Missing file"
        if os.path.getsize(path) > limit:
            return "", "File is too large"
        with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
            return handle.read(limit + 1), ""
    except OSError as exc:
        return "", f"Could not read the file: {exc}"


def extension_storage(ext_dir: str, ext_id: str) -> dict:
    folder = _ext_dir(ext_dir, ext_id)
    if not folder:
        return {}
    raw = _read_json(os.path.join(folder, _STORAGE_NAME), {}, max_bytes=MAX_STORAGE_BYTES)
    return raw if isinstance(raw, dict) else {}


def save_extension_storage(ext_dir: str, ext_id: str, data: dict) -> bool:
    """Persist one extension's storage dict, enforcing the size budget."""
    folder = _ext_dir(ext_dir, ext_id)
    if not folder or not isinstance(data, dict):
        return False
    clean = {}
    for key, value in data.items():
        if not isinstance(key, str) or not key or len(key) > 200:
            continue
        try:
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError):
            continue
        if len(encoded) > MAX_STORAGE_VALUE_BYTES:
            raise ValueError(f"Storage value for {key!r} exceeds the size limit")
        clean[key] = value
    try:
        body = json.dumps(clean, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        return False
    if len(body.encode("utf-8")) > MAX_STORAGE_BYTES:
        raise ValueError("Extension storage exceeds the 512 KB limit")
    _atomic_write_json(os.path.join(folder, _STORAGE_NAME), clean)
    return True


def _load_extension_files(folder: str, manifest: dict) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    scripts = []
    for entry in manifest.get("content_scripts", []):
        js_sources = []
        css_sources = []
        for rel in entry.get("js", []):
            path = safe_child_path(folder, rel)
            if not path:
                errors.append(f"Invalid script path: {rel}")
                continue
            source, problem = _read_text(path)
            if problem:
                errors.append(f"{rel}: {problem}")
                continue
            js_sources.append(source)
        for rel in entry.get("css", []):
            path = safe_child_path(folder, rel)
            if not path:
                errors.append(f"Invalid stylesheet path: {rel}")
                continue
            source, problem = _read_text(path)
            if problem:
                errors.append(f"{rel}: {problem}")
                continue
            css_sources.append(source)
        if js_sources or css_sources:
            scripts.append({
                "matches": list(entry.get("matches") or []),
                "excludes": list(entry.get("excludes") or []),
                "run_at": entry.get("run_at") or "document_idle",
                "js_sources": js_sources,
                "css_sources": css_sources,
            })
    return scripts, errors


def _dnr_domain_list(value, limit: int = 50) -> list[str] | None:
    """Validate a DNR domain list; ``None`` means malformed (skip the rule)."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > limit:
        return None
    out = []
    for item in value:
        text = _clean_text(item, 253).lower().lstrip(".").rstrip(".")
        if not text or not _DOMAIN_RE.fullmatch(text):
            return None
        out.append(text)
    return out


def _dnr_type_list(value, limit: int = 30) -> list[str] | None:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > limit:
        return None
    out = []
    for item in value:
        text = _clean_text(item, 40).lower()
        if text not in _DNR_RESOURCE_TYPES:
            return None
        out.append(text)
    return out


def _dnr_method_list(value, limit: int = 10) -> list[str] | None:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > limit:
        return None
    out = []
    for item in value:
        text = _clean_text(item, 16).lower()
        if text not in _DNR_REQUEST_METHODS:
            return None
        out.append(text)
    return out


def _clean_dnr_rule(raw, ext_id: str, ordinal: int) -> dict | None:
    """Normalise one static declarativeNetRequest rule, or ``None`` to skip it."""
    if not isinstance(raw, dict):
        return None
    action = raw.get("action")
    if not isinstance(action, dict):
        return None
    action_type = str(action.get("type") or "").strip().lower()
    if action_type not in ("block", "allow"):
        return None
    condition = raw.get("condition")
    if condition is None:
        condition = {}
    if not isinstance(condition, dict):
        return None
    if any(key not in _DNR_CONDITION_KEYS for key in condition):
        return None
    url_filter = condition.get("urlFilter", "")
    regex_filter = condition.get("regexFilter", "")
    if url_filter is None:
        url_filter = ""
    if regex_filter is None:
        regex_filter = ""
    if not isinstance(url_filter, str) or not isinstance(regex_filter, str):
        return None
    url_filter = url_filter.strip()
    regex_filter = regex_filter.strip()
    if url_filter and regex_filter:
        return None
    if len(url_filter) > MAX_DNR_PATTERN_CHARS or len(regex_filter) > MAX_DNR_PATTERN_CHARS:
        return None
    if any(ord(ch) < 32 for ch in url_filter + regex_filter):
        return None
    request_domains = _dnr_domain_list(condition.get("requestDomains"))
    exclude_request = _dnr_domain_list(condition.get("excludedRequestDomains"))
    initiator_domains = _dnr_domain_list(condition.get("initiatorDomains"))
    exclude_initiator = _dnr_domain_list(condition.get("excludedInitiatorDomains"))
    resource_types = _dnr_type_list(condition.get("resourceTypes"))
    exclude_types = _dnr_type_list(condition.get("excludedResourceTypes"))
    request_methods = _dnr_method_list(condition.get("requestMethods"))
    exclude_methods = _dnr_method_list(condition.get("excludedRequestMethods"))
    if any(value is None for value in (
        request_domains, exclude_request, initiator_domains, exclude_initiator,
        resource_types, exclude_types, request_methods, exclude_methods,
    )):
        return None
    try:
        priority = int(raw.get("priority", 1))
    except (TypeError, ValueError):
        priority = 1
    priority = max(1, min(1000, priority))
    rule_id = _clean_text(str(raw.get("id", ordinal)), 64) or str(ordinal)
    return {
        "extension_id": ext_id,
        "id": rule_id,
        "priority": priority,
        "action": action_type,
        "url_filter": url_filter,
        "regex_filter": regex_filter,
        "case_sensitive": bool(condition.get("isUrlFilterCaseSensitive", False)),
        "request_domains": request_domains,
        "excluded_request_domains": exclude_request,
        "initiator_domains": initiator_domains,
        "excluded_initiator_domains": exclude_initiator,
        "resource_types": resource_types,
        "excluded_resource_types": exclude_types,
        "request_methods": request_methods,
        "excluded_request_methods": exclude_methods,
    }


def _ruleset_state_path(folder: str) -> str:
    return os.path.join(folder, _RULESET_STATE_NAME)


def _dnr_ruleset_state(folder: str) -> dict:
    raw = _read_json(
        _ruleset_state_path(folder), {}, max_bytes=_MAX_DNR_RULESET_STATE_BYTES,
    )
    if not isinstance(raw, dict):
        return {}
    out = {}
    for key, value in raw.items():
        if len(out) >= 32:
            break
        rid = _clean_text(str(key), 64)
        if rid:
            out[rid] = bool(value)
    return out


def _effective_rule_resources(manifest: dict, overrides: dict) -> list[dict]:
    """Manifest static rulesets with runtime enable/disable overrides applied."""
    resources = []
    for resource in manifest.get("rule_resources") or []:
        if not isinstance(resource, dict):
            continue
        item = dict(resource)
        rid = str(item.get("id") or "")
        if rid in overrides:
            item["enabled"] = bool(overrides[rid])
        resources.append(item)
    return resources


def _load_dnr_rules(
    folder: str, manifest: dict, overrides: dict | None = None,
) -> tuple[list[dict], list[str]]:
    """Read enabled static DNR rulesets; returns ``(rules, errors)``."""
    rules: list[dict] = []
    errors: list[str] = []
    if overrides is None:
        overrides = _dnr_ruleset_state(folder)
    for resource in _effective_rule_resources(manifest, overrides):
        if not resource.get("enabled"):
            continue
        rel = resource.get("path") or ""
        path = safe_child_path(folder, rel) if rel else None
        if not path or not os.path.isfile(path):
            errors.append(f"DNR ruleset is missing: {rel}")
            continue
        raw = _read_json(path, None, max_bytes=MAX_DNR_RULE_FILE_BYTES)
        if not isinstance(raw, list):
            errors.append(f"DNR ruleset is not a JSON list: {rel}")
            continue
        for index, item in enumerate(raw):
            if len(rules) >= MAX_DNR_RULES_PER_EXTENSION:
                errors.append(f"DNR ruleset {rel} exceeds the {MAX_DNR_RULES_PER_EXTENSION}-rule limit")
                break
            clean = _clean_dnr_rule(item, "", index)
            if clean is not None:
                rules.append(clean)
    return rules, errors


def _dnr_rule_id(value) -> int | None:
    """Positive integer rule id for dynamic DNR updates (Chrome requirement)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            number = int(text)
            return number if number > 0 else None
    return None


def _dnr_rule_to_chrome(rule: dict) -> dict:
    """Convert an internal DNR rule back to Chrome's JSON shape."""
    condition = {}
    if rule.get("url_filter"):
        condition["urlFilter"] = rule["url_filter"]
    if rule.get("regex_filter"):
        condition["regexFilter"] = rule["regex_filter"]
    if rule.get("case_sensitive"):
        condition["isUrlFilterCaseSensitive"] = True
    for chrome_key, field in (
        ("requestDomains", "request_domains"),
        ("excludedRequestDomains", "excluded_request_domains"),
        ("initiatorDomains", "initiator_domains"),
        ("excludedInitiatorDomains", "excluded_initiator_domains"),
        ("resourceTypes", "resource_types"),
        ("excludedResourceTypes", "excluded_resource_types"),
        ("requestMethods", "request_methods"),
        ("excludedRequestMethods", "excluded_request_methods"),
    ):
        values = rule.get(field) or []
        if values:
            condition[chrome_key] = list(values)
    id_value = rule.get("id", "")
    try:
        if str(id_value).isdigit():
            id_value = int(str(id_value))
    except (TypeError, ValueError):
        pass
    return {
        "id": id_value,
        "priority": int(rule.get("priority", 1)),
        "action": {"type": rule.get("action", "block")},
        "condition": condition,
    }


def _dynamic_rules_path(folder: str) -> str:
    return os.path.join(folder, _DYNAMIC_RULES_NAME)


def _read_dynamic_dnr_rules(folder: str, ext_id: str) -> list[dict]:
    """Read and re-validate persisted dynamic DNR rules (bounded)."""
    raw = _read_json(
        _dynamic_rules_path(folder), None, max_bytes=MAX_DNR_RULE_FILE_BYTES,
    )
    if not isinstance(raw, list):
        return []
    rules: list[dict] = []
    seen: set[str] = set()
    for index, item in enumerate(raw[:MAX_DNR_RULES_PER_EXTENSION]):
        if not isinstance(item, dict):
            continue
        rule_id = _dnr_rule_id(item.get("id"))
        if rule_id is None:
            continue
        key = str(rule_id)
        if key in seen:
            continue
        clean = _clean_dnr_rule(item, ext_id, index)
        if clean is None:
            continue
        clean["id"] = key
        seen.add(key)
        rules.append(clean)
    return rules


def _dynamic_rules_chrome(ext_id: str, folder: str) -> list[dict]:
    return [
        _dnr_rule_to_chrome(rule)
        for rule in _read_dynamic_dnr_rules(folder, ext_id)
    ]


def _update_dynamic_dnr_rules(
    folder: str, ext_id: str, remove_ids, add_rules,
) -> tuple[bool, str]:
    """Apply one bounded ``updateDynamicRules`` delta and persist it."""
    if not isinstance(remove_ids, (list, tuple)) or not isinstance(add_rules, (list, tuple)):
        return False, "removeRuleIds and addRules must be arrays"
    if len(remove_ids) > _MAX_DNR_UPDATE_IDS or len(add_rules) > _MAX_DNR_UPDATE_IDS:
        return False, "too many rules in one update"
    remove_set: set[str] = set()
    for raw_id in remove_ids:
        rid = _dnr_rule_id(raw_id)
        if rid is None:
            return False, "removeRuleIds must contain positive integers"
        remove_set.add(str(rid))
    existing = _read_dynamic_dnr_rules(folder, ext_id)
    remaining = [rule for rule in existing if str(rule["id"]) not in remove_set]
    seen = {str(rule["id"]) for rule in remaining}
    added: list[dict] = []
    for index, item in enumerate(add_rules):
        if not isinstance(item, dict):
            return False, "each added rule must be an object"
        rid = _dnr_rule_id(item.get("id"))
        if rid is None:
            return False, "each added rule needs a positive integer id"
        key = str(rid)
        if key in seen:
            return False, f"duplicate rule id: {rid}"
        clean = _clean_dnr_rule(item, ext_id, index)
        if clean is None:
            return False, f"rule {rid} is malformed or uses an unsupported condition/action"
        clean["id"] = key
        seen.add(key)
        added.append(clean)
    combined = remaining + added
    if len(combined) > MAX_DNR_RULES_PER_EXTENSION:
        return False, f"dynamic rules exceed the {MAX_DNR_RULES_PER_EXTENSION}-rule limit"
    chrome_rules = [_dnr_rule_to_chrome(rule) for rule in combined]
    try:
        body = json.dumps(chrome_rules, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        return False, "could not encode dynamic rules"
    if len(body.encode("utf-8")) > MAX_DNR_RULE_FILE_BYTES:
        return False, "dynamic rules exceed the size limit"
    try:
        _atomic_write_json(_dynamic_rules_path(folder), chrome_rules)
    except OSError as exc:
        _log.warning("could not persist extension dynamic rules: %s", exc)
        return False, "could not save dynamic rules"
    return True, ""


def _update_dnr_rulesets(
    folder: str, manifest: dict, enable_ids, disable_ids,
) -> tuple[bool, str]:
    """Apply one bounded ``updateEnabledRulesets`` request and persist it."""
    if not isinstance(enable_ids, (list, tuple)) or not isinstance(disable_ids, (list, tuple)):
        return False, "enableRulesetIds and disableRulesetIds must be arrays"
    if len(enable_ids) > 16 or len(disable_ids) > 16:
        return False, "too many rulesets in one update"
    resources = {
        str(resource.get("id") or ""): resource
        for resource in (manifest.get("rule_resources") or [])
        if isinstance(resource, dict) and resource.get("id")
    }
    enable: set[str] = set()
    disable: set[str] = set()
    for raw_id in enable_ids:
        rid = _clean_text(raw_id if isinstance(raw_id, str) else "", 64)
        if not rid or rid not in resources:
            return False, f"unknown ruleset: {raw_id!r}"
        enable.add(rid)
    for raw_id in disable_ids:
        rid = _clean_text(raw_id if isinstance(raw_id, str) else "", 64)
        if not rid or rid not in resources:
            return False, f"unknown ruleset: {raw_id!r}"
        disable.add(rid)
    if enable & disable:
        return False, "a ruleset cannot be both enabled and disabled"
    state = _dnr_ruleset_state(folder)
    for rid in enable:
        state[rid] = True
    for rid in disable:
        state[rid] = False
    full = {
        rid: bool(state.get(rid, bool(resource.get("enabled"))))
        for rid, resource in resources.items()
    }
    try:
        _atomic_write_json(_ruleset_state_path(folder), full)
    except OSError as exc:
        _log.warning("could not persist extension ruleset state: %s", exc)
        return False, "could not save ruleset state"
    return True, ""


def enabled_dnr_rules(ext_dir: str) -> list[dict]:
    """Static + dynamic DNR block/allow rules from enabled extensions (bounded)."""
    rules: list[dict] = []
    for ext in enabled_extensions(ext_dir):
        if len(rules) >= MAX_DNR_RULES:
            break
        folder = ext.get("folder") or ""
        raw = _read_json(os.path.join(folder, "manifest.json"), None)
        try:
            manifest = parse_manifest(raw)
        except ValueError:
            continue
        static_rules, _errors = _load_dnr_rules(folder, manifest)
        dynamic_rules = _read_dynamic_dnr_rules(folder, ext["id"])
        for rule in list(static_rules) + list(dynamic_rules):
            if len(rules) >= MAX_DNR_RULES:
                break
            item = dict(rule)
            item["extension_id"] = ext["id"]
            rules.append(item)
    return rules


def _extension_info(ext_dir: str, folder: str, ext_id: str, config: dict) -> dict:
    raw = _read_json(os.path.join(folder, "manifest.json"), None)
    errors: list[str] = []
    try:
        manifest = parse_manifest(raw)
    except ValueError as exc:
        manifest = {
            "name": ext_id, "version": "", "description": "", "permissions": [],
            "host_permissions": [], "content_scripts": [], "action": {},
            "warnings": [],
        }
        errors.append(str(exc))
    scripts, script_errors = _load_extension_files(folder, manifest)
    errors.extend(script_errors)
    popup_rel = (manifest.get("action") or {}).get("default_popup") or ""
    popup_path = safe_child_path(folder, popup_rel) if popup_rel else ""
    popup_errors: list[str] = []
    if popup_rel and (not popup_path or not os.path.isfile(popup_path)):
        popup_errors.append(f"Popup file is missing: {popup_rel}")
    options_rel = manifest.get("options_page") or ""
    options_path = safe_child_path(folder, options_rel) if options_rel else ""
    options_errors: list[str] = []
    if options_rel and (not options_path or not os.path.isfile(options_path)):
        options_errors.append(f"Options file is missing: {options_rel}")
    ruleset_state = _dnr_ruleset_state(folder)
    rule_resources = _effective_rule_resources(manifest, ruleset_state)
    dynamic_rules = _read_dynamic_dnr_rules(folder, ext_id)
    dnr_rules, dnr_errors = _load_dnr_rules(folder, manifest, ruleset_state)
    return {
        "id": ext_id,
        "folder": folder,
        "name": manifest["name"],
        "version": manifest["version"],
        "description": manifest["description"],
        "permissions": list(manifest["permissions"]),
        "host_permissions": list(manifest["host_permissions"]),
        "content_scripts": scripts,
        "action": dict(manifest["action"]),
        "options_page": options_rel,
        "rule_resources": rule_resources,
        "enabled_rulesets": [
            str(resource.get("id"))
            for resource in rule_resources
            if resource.get("enabled") and resource.get("id")
        ],
        "dynamic_rules": [_dnr_rule_to_chrome(rule) for rule in dynamic_rules],
        "dynamic_rule_count": len(dynamic_rules),
        "popup_path": popup_path if popup_path and os.path.isfile(popup_path) else "",
        "popup_errors": popup_errors,
        "options_path": options_path if options_path and os.path.isfile(options_path) else "",
        "options_errors": options_errors,
        "dnr_rule_count": len(dnr_rules) + len(dynamic_rules),
        "dnr_errors": dnr_errors,
        "warnings": list(manifest["warnings"]),
        "errors": errors,
        "enabled": bool(config.get(ext_id, False)),
        "storage": extension_storage(ext_dir, ext_id),
    }


def list_extensions(ext_dir: str) -> list[dict]:
    """Installed Manifest V3 extensions with metadata, state and errors."""
    root = _mv3_root(ext_dir)
    if not ext_dir or not os.path.isdir(root):
        return []
    config = read_config(ext_dir)
    out = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return []
    for name in names:
        folder = os.path.join(root, name)
        if not _EXT_ID_RE.fullmatch(name) or not os.path.isdir(folder):
            continue
        if not os.path.isfile(os.path.join(folder, "manifest.json")):
            continue
        out.append(_extension_info(ext_dir, folder, name, config))
    return out


def get_extension(ext_dir: str, ext_id: str) -> dict | None:
    folder = _ext_dir(ext_dir, ext_id)
    if not folder or not os.path.isfile(os.path.join(folder, "manifest.json")):
        return None
    return _extension_info(ext_dir, folder, ext_id, read_config(ext_dir))


def enabled_extensions(ext_dir: str) -> list[dict]:
    """Installed extensions that are switched on and have no fatal errors."""
    return [ext for ext in list_extensions(ext_dir) if ext.get("enabled") and not ext.get("errors")]


def _copy_bounded(source_dir: str, dest_dir: str) -> None:
    total_bytes = 0
    file_count = 0
    os.makedirs(dest_dir, exist_ok=False)
    for dirpath, dirnames, filenames in os.walk(source_dir, followlinks=False):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d != "__pycache__"]
        rel_dir = os.path.relpath(dirpath, source_dir)
        for name in filenames:
            if name.startswith(".") or name in (
                _STORAGE_NAME, _DYNAMIC_RULES_NAME, _RULESET_STATE_NAME,
            ):
                continue
            if not name.lower().endswith(_ALLOWED_SUFFIXES):
                continue
            src = os.path.join(dirpath, name)
            if os.path.islink(src) or not os.path.isfile(src):
                continue
            file_count += 1
            if file_count > MAX_EXTENSION_FILES:
                raise ValueError("The extension has too many files")
            try:
                size = os.path.getsize(src)
            except OSError as exc:
                raise ValueError(f"Could not read {name}: {exc}") from exc
            if size > MAX_SINGLE_FILE_BYTES:
                raise ValueError(f"{name} is larger than 1 MB")
            total_bytes += size
            if total_bytes > MAX_EXTENSION_BYTES:
                raise ValueError("The extension is larger than 5 MB")
            dest = os.path.join(dest_dir, rel_dir, name) if rel_dir != "." else os.path.join(dest_dir, name)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(src, dest)


def install_extension(ext_dir: str, source_dir: str, *, enable: bool = True) -> dict:
    """Install a Manifest V3 extension from a local folder.

    The folder is copied under ``Extensions/mv3/<id>/`` with size/file bounds;
    an existing install with the same id is replaced atomically while keeping
    its ``storage.json``.
    """
    if not source_dir or not os.path.isdir(source_dir):
        raise ValueError("Choose an extension folder")
    raw = _read_json(os.path.join(source_dir, "manifest.json"), None)
    manifest = parse_manifest(raw)
    ext_id = normalize_extension_id(manifest["name"])
    root = _mv3_root(ext_dir)
    os.makedirs(root, exist_ok=True)
    target = _ext_dir(ext_dir, ext_id)
    if not target:
        raise ValueError("Invalid extension id")
    staging = tempfile.mkdtemp(prefix=".install-", dir=root)
    backup = None
    try:
        _copy_bounded(source_dir, os.path.join(staging, "ext"))
        existing_storage = extension_storage(ext_dir, ext_id)
        existing_dynamic = None
        existing_rulesets = None
        if os.path.isdir(target):
            existing_dynamic = _read_json(
                os.path.join(target, _DYNAMIC_RULES_NAME), None,
                max_bytes=MAX_DNR_RULE_FILE_BYTES,
            )
            existing_rulesets = _read_json(
                os.path.join(target, _RULESET_STATE_NAME), None,
                max_bytes=_MAX_DNR_RULESET_STATE_BYTES,
            )
            backup = tempfile.mkdtemp(prefix=".old-", dir=root)
            os.rmdir(backup)
            os.replace(target, backup)
        os.replace(os.path.join(staging, "ext"), target)
        if existing_storage:
            _atomic_write_json(os.path.join(target, _STORAGE_NAME), existing_storage)
        if isinstance(existing_dynamic, list):
            _atomic_write_json(os.path.join(target, _DYNAMIC_RULES_NAME), existing_dynamic)
        if isinstance(existing_rulesets, dict):
            _atomic_write_json(os.path.join(target, _RULESET_STATE_NAME), existing_rulesets)
        if backup and os.path.isdir(backup):
            shutil.rmtree(backup, ignore_errors=True)
        config = read_config(ext_dir)
        config[ext_id] = bool(enable)
        write_config(ext_dir, config)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return get_extension(ext_dir, ext_id) or _extension_info(ext_dir, target, ext_id, read_config(ext_dir))


def _crx_zip_payload(data: bytes) -> tuple[bytes, int]:
    """Return ``(zip_bytes, crx_version)`` from a bounded CRX2/CRX3 blob."""
    if len(data) < 16 or data[:4] != b"Cr24":
        raise ValueError("Not a CRX package (missing Cr24 header)")
    version = struct.unpack_from("<I", data, 4)[0]
    if version == 2:
        pub_len, sig_len = struct.unpack_from("<II", data, 8)
        start = 16 + pub_len + sig_len
    elif version == 3:
        header_size = struct.unpack_from("<I", data, 8)[0]
        if header_size > MAX_CRX_HEADER_BYTES:
            raise ValueError("CRX3 header is too large")
        start = 12 + header_size
    else:
        raise ValueError(f"Unsupported CRX version: {version}")
    if start >= len(data):
        raise ValueError("CRX package is truncated")
    return data[start:], version


def install_extension_from_crx(ext_dir: str, crx_path: str, *, enable: bool = True) -> dict:
    """Install a local ``.crx`` package (CRX2/CRX3 container around a ZIP).

    The CRX signature is **not** verified: treat this like installing an
    unpacked folder, not like a Chrome Web Store install.  Entries are bounded
    by the same file-count/size limits as folder installs and path traversal is
    rejected before extraction.
    """
    if not crx_path or not os.path.isfile(crx_path):
        raise ValueError("Choose a .crx package")
    try:
        if os.path.getsize(crx_path) > MAX_CRX_BYTES:
            raise ValueError("CRX package is larger than 20 MB")
        with open(crx_path, "rb") as handle:
            data = handle.read(MAX_CRX_BYTES + 1)
    except OSError as exc:
        raise ValueError(f"Could not read CRX package: {exc}") from exc
    zip_bytes, _version = _crx_zip_payload(data)
    staging = tempfile.mkdtemp(prefix="mei-crx-")
    try:
        try:
            archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
        except zipfile.BadZipFile as exc:
            raise ValueError("CRX package does not contain a valid ZIP") from exc
        with archive:
            total = 0
            count = 0
            for info in archive.infolist():
                if info.is_dir():
                    continue
                if info.flag_bits & 0x1:
                    raise ValueError("Encrypted CRX entries are not supported")
                rel = _safe_relative_path(info.filename)
                if not rel:
                    raise ValueError("CRX contains an unsafe path")
                if not rel.lower().endswith(_ALLOWED_SUFFIXES) or os.path.basename(rel).startswith("."):
                    continue
                if info.file_size > MAX_SINGLE_FILE_BYTES:
                    raise ValueError(f"{rel} is larger than 1 MB")
                count += 1
                if count > MAX_EXTENSION_FILES:
                    raise ValueError("CRX contains too many files")
                total += info.file_size
                if total > MAX_EXTENSION_BYTES:
                    raise ValueError("CRX expands beyond the 5 MB extension limit")
                dest = os.path.join(staging, *rel.split("/"))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                remaining = MAX_SINGLE_FILE_BYTES + 1
                with archive.open(info) as source, open(dest, "wb") as target:
                    while True:
                        chunk = source.read(64 * 1024)
                        if not chunk:
                            break
                        remaining -= len(chunk)
                        if remaining < 0:
                            raise ValueError(f"{rel} expands beyond the 1 MB file limit")
                        target.write(chunk)
        if not os.path.isfile(os.path.join(staging, "manifest.json")):
            raise ValueError("CRX package has no root manifest.json")
        return install_extension(ext_dir, staging, enable=enable)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def set_enabled(ext_dir: str, ext_id: str, enabled: bool) -> bool:
    folder = _ext_dir(ext_dir, ext_id)
    if not folder or not os.path.isfile(os.path.join(folder, "manifest.json")):
        return False
    config = read_config(ext_dir)
    config[ext_id] = bool(enabled)
    write_config(ext_dir, config)
    return True


def remove_extension(ext_dir: str, ext_id: str) -> bool:
    folder = _ext_dir(ext_dir, ext_id)
    if not folder or not os.path.isdir(folder):
        return False
    shutil.rmtree(folder)
    config = read_config(ext_dir)
    config.pop(ext_id, None)
    write_config(ext_dir, config)
    return True


def _js_literal(value) -> str:
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def _shim_expression(ext: dict, storage: dict, token: str, active_tab: dict | None = None) -> str:
    """JavaScript expression evaluating to one extension's ``chrome`` object."""
    ext_id = ext["id"]
    manifest = {
        "name": ext.get("name") or ext_id,
        "version": ext.get("version") or "",
        "description": ext.get("description") or "",
        "manifest_version": 3,
    }
    rule_resources = ext.get("rule_resources") or []
    allowed_rulesets = [
        str(resource.get("id") or "")
        for resource in rule_resources
        if resource.get("enabled") and resource.get("id")
    ]
    all_rulesets = [
        str(resource.get("id") or "")
        for resource in rule_resources
        if resource.get("id")
    ]
    dynamic_rules = ext.get("dynamic_rules")
    if not isinstance(dynamic_rules, list):
        folder = ext.get("folder") or ""
        dynamic_rules = _dynamic_rules_chrome(ext_id, folder) if folder else []
    template = r"""
(function () {
  'use strict';
  var EXT_ID = __EXT_ID__;
  var TOKEN = __TOKEN__;
  var STORAGE_ALLOWED = __STORAGE_ALLOWED__;
  var TABS_ALLOWED = __TABS_ALLOWED__;
  var DNR_ALLOWED = __DNR_ALLOWED__;
  var ACTIVE_TAB = __ACTIVE_TAB__;
  var ENABLED_RULESETS = __ENABLED_RULESETS__;
  var ALL_RULESETS = __ALL_RULESETS__;
  var DYNAMIC_RULES = __DYNAMIC_RULES__;
  var store = __STORAGE__;
  var listeners = [];
  var registry = window.__meiExtRegistry || (window.__meiExtRegistry = {});
  if (registry[EXT_ID]) {
    if (registry[EXT_ID].store) store = registry[EXT_ID].store;
    else registry[EXT_ID].store = store;
    if (Array.isArray(registry[EXT_ID].dynamicRules)) DYNAMIC_RULES = registry[EXT_ID].dynamicRules;
    else registry[EXT_ID].dynamicRules = DYNAMIC_RULES;
    if (Array.isArray(registry[EXT_ID].rulesets)) ENABLED_RULESETS = registry[EXT_ID].rulesets;
    else registry[EXT_ID].rulesets = ENABLED_RULESETS;
  } else {
    registry[EXT_ID] = { store: store, dynamicRules: DYNAMIC_RULES, rulesets: ENABLED_RULESETS };
  }
  function clone(value) {
    if (value === undefined) return undefined;
    try { return JSON.parse(JSON.stringify(value)); } catch (e) { return value; }
  }
  function later(fn, value) {
    var f = typeof fn === 'function' ? fn : null;
    if (f) setTimeout(function () { f(value); }, 0);
  }
  function bridge(op, extra) {
    try {
      var query = 'ext=' + encodeURIComponent(EXT_ID) + '&token=' + encodeURIComponent(TOKEN) + '&op=' + encodeURIComponent(op);
      if (extra) {
        for (var key in extra) {
          if (Object.prototype.hasOwnProperty.call(extra, key)) {
            query += '&' + key + '=' + encodeURIComponent(extra[key]);
          }
        }
      }
      var link = document.createElement('a');
      link.href = 'mei-capture://ext-storage?' + query;
      link.style.display = 'none';
      (document.documentElement || document.body).appendChild(link);
      link.click();
      if (link.parentNode) link.parentNode.removeChild(link);
    } catch (e) {}
  }
  function storageGet(keys, cb) {
    if (!STORAGE_ALLOWED) { later(cb, {}); return Promise.resolve({}); }
    var out = {};
    if (keys === null || keys === undefined) {
      out = clone(store) || {};
    } else if (typeof keys === 'string') {
      if (Object.prototype.hasOwnProperty.call(store, keys)) out[keys] = clone(store[keys]);
    } else if (Array.isArray(keys)) {
      for (var i = 0; i < keys.length; i++) {
        if (Object.prototype.hasOwnProperty.call(store, keys[i])) out[keys[i]] = clone(store[keys[i]]);
      }
    } else if (typeof keys === 'object') {
      for (var k in keys) {
        if (Object.prototype.hasOwnProperty.call(keys, k)) {
          out[k] = Object.prototype.hasOwnProperty.call(store, k) ? clone(store[k]) : keys[k];
        }
      }
    }
    later(cb, out);
    return Promise.resolve(out);
  }
  function storageSet(items, cb) {
    if (!STORAGE_ALLOWED) {
      var err = new Error('The "storage" permission is not declared in manifest.json');
      later(cb, undefined);
      return Promise.reject(err);
    }
    if (!items || typeof items !== 'object' || Array.isArray(items)) {
      later(cb, undefined);
      return Promise.resolve();
    }
    var changed = {};
    for (var k in items) {
      if (Object.prototype.hasOwnProperty.call(items, k)) {
        store[k] = clone(items[k]);
        changed[k] = clone(items[k]);
      }
    }
    bridge('set', { data: JSON.stringify(changed) });
    later(cb, undefined);
    return Promise.resolve();
  }
  function storageRemove(keys, cb) {
    if (!STORAGE_ALLOWED) { later(cb, undefined); return Promise.resolve(); }
    var list = Array.isArray(keys) ? keys : [keys];
    for (var i = 0; i < list.length; i++) delete store[list[i]];
    bridge('remove', { keys: JSON.stringify(list) });
    later(cb, undefined);
    return Promise.resolve();
  }
  function storageClear(cb) {
    if (!STORAGE_ALLOWED) { later(cb, undefined); return Promise.resolve(); }
    for (var k in store) { if (Object.prototype.hasOwnProperty.call(store, k)) delete store[k]; }
    bridge('clear', {});
    later(cb, undefined);
    return Promise.resolve();
  }
  function sendMessage(message, cb) {
    return new Promise(function (resolve, reject) {
      if (!listeners.length) {
        var error = new Error('Could not establish connection. Receiving end does not exist.');
        if (typeof cb === 'function') later(cb, undefined);
        reject(error);
        return;
      }
      var settled = false;
      var sender = { id: EXT_ID, url: location.href };
      function finish(response) {
        if (settled) return;
        settled = true;
        if (typeof cb === 'function') later(cb, response);
        resolve(response);
      }
      for (var i = 0; i < listeners.length; i++) {
        try {
          listeners[i](message, sender, finish);
        } catch (e) {
          setTimeout(function () { throw e; }, 0);
        }
      }
      setTimeout(function () { if (!settled) finish(undefined); }, 0);
    });
  }
  function eventStub() {
    var fns = [];
    return {
      addListener: function (fn) { if (typeof fn === 'function' && fns.indexOf(fn) < 0) fns.push(fn); },
      removeListener: function (fn) { var i = fns.indexOf(fn); if (i >= 0) fns.splice(i, 1); },
      hasListener: function (fn) { return fns.indexOf(fn) >= 0; }
    };
  }
  var currentTab = ACTIVE_TAB || {
    id: 1,
    windowId: 1,
    active: true,
    currentWindow: true,
    url: (typeof location !== 'undefined' && location.href) ? location.href : '',
    title: (typeof document !== 'undefined' && document.title) ? document.title : ''
  };
  currentTab = clone(currentTab) || {};
  function tabMatches(tab, query) {
    if (!query || typeof query !== 'object') return true;
    if (query.active !== undefined && Boolean(query.active) !== Boolean(tab.active)) return false;
    if (query.currentWindow !== undefined && Boolean(query.currentWindow) !== Boolean(tab.currentWindow)) return false;
    if (query.windowId !== undefined && query.windowId !== tab.windowId) return false;
    if (query.id !== undefined && query.id !== tab.id) return false;
    if (query.url !== undefined && String(tab.url).indexOf(String(query.url).replace(/\*/g, '')) < 0) return false;
    return true;
  }
  function tabsQuery(query, cb) {
    var out = (TABS_ALLOWED && tabMatches(currentTab, query)) ? [clone(currentTab)] : [];
    later(cb, out);
    return Promise.resolve(out);
  }
  function tabsGet(tabId, cb) {
    var out = (TABS_ALLOWED && Number(tabId) === Number(currentTab.id)) ? clone(currentTab) : undefined;
    later(cb, out);
    return Promise.resolve(out);
  }
  function tabsGetCurrent(cb) {
    var out = TABS_ALLOWED ? clone(currentTab) : undefined;
    later(cb, out);
    return Promise.resolve(out);
  }
  function dnrGetDynamicRules(cb) {
    var out = DNR_ALLOWED ? (clone(DYNAMIC_RULES) || []) : [];
    later(cb, out);
    return Promise.resolve(out);
  }
  function dnrUpdateDynamicRules(options, cb) {
    function fail(message) {
      later(cb, undefined);
      return Promise.reject(new Error(message));
    }
    if (!DNR_ALLOWED) return fail('The "declarativeNetRequest" permission is not declared in manifest.json');
    if (!options || typeof options !== 'object' || Array.isArray(options)) return fail('Invalid dynamic rule update');
    var removeIds = options.removeRuleIds === undefined ? [] : options.removeRuleIds;
    var addRules = options.addRules === undefined ? [] : options.addRules;
    if (!Array.isArray(removeIds) || !Array.isArray(addRules)) return fail('removeRuleIds and addRules must be arrays');
    if (removeIds.length > 1000 || addRules.length > 1000) return fail('Too many dynamic rules in one update');
    for (var i = 0; i < addRules.length; i++) {
      var add = addRules[i];
      if (!add || typeof add !== 'object' || Array.isArray(add)) return fail('Each added rule must be an object');
      if (add.id === undefined || add.id === null) return fail('Each added rule needs a positive integer id');
      if (!add.action || typeof add.action !== 'object') return fail('Each added rule needs an action');
      var actionType = String(add.action.type || '').toLowerCase();
      if (actionType !== 'block' && actionType !== 'allow') return fail('Unsupported DNR action type: ' + actionType);
      if (add.condition !== undefined && (add.condition === null || typeof add.condition !== 'object' || Array.isArray(add.condition))) {
        return fail('Each added rule condition must be an object');
      }
    }
    var removeSet = {};
    for (var r = 0; r < removeIds.length; r++) removeSet[String(removeIds[r])] = true;
    var seen = {};
    var next = [];
    for (var j = 0; j < DYNAMIC_RULES.length; j++) {
      var existing = DYNAMIC_RULES[j];
      var existingId = String(existing && existing.id !== undefined ? existing.id : '');
      if (removeSet[existingId]) continue;
      if (seen[existingId]) continue;
      seen[existingId] = true;
      next.push(existing);
    }
    for (var k = 0; k < addRules.length; k++) {
      var rule = clone(addRules[k]);
      var ruleId = String(rule.id);
      if (seen[ruleId]) return fail('Duplicate DNR rule id: ' + ruleId);
      seen[ruleId] = true;
      next.push(rule);
    }
    if (next.length > 1000) return fail('Dynamic DNR rule limit exceeded');
    DYNAMIC_RULES = next;
    registry[EXT_ID].dynamicRules = DYNAMIC_RULES;
    bridge('dnr', { remove: JSON.stringify(removeIds), add: JSON.stringify(addRules) });
    later(cb, undefined);
    return Promise.resolve();
  }
  function dnrGetEnabledRulesets(cb) {
    var out = DNR_ALLOWED ? ENABLED_RULESETS.slice() : [];
    later(cb, out);
    return Promise.resolve(out);
  }
  function dnrUpdateEnabledRulesets(options, cb) {
    function fail(message) {
      later(cb, undefined);
      return Promise.reject(new Error(message));
    }
    if (!DNR_ALLOWED) return fail('The "declarativeNetRequest" permission is not declared in manifest.json');
    if (!options || typeof options !== 'object' || Array.isArray(options)) return fail('Invalid ruleset update');
    var enableIds = options.enableRulesetIds === undefined ? [] : options.enableRulesetIds;
    var disableIds = options.disableRulesetIds === undefined ? [] : options.disableRulesetIds;
    if (!Array.isArray(enableIds) || !Array.isArray(disableIds)) return fail('enableRulesetIds and disableRulesetIds must be arrays');
    var next = ENABLED_RULESETS.slice();
    for (var i = 0; i < enableIds.length; i++) {
      var enableId = String(enableIds[i]);
      if (ALL_RULESETS.indexOf(enableId) < 0) return fail('Unknown ruleset: ' + enableId);
      if (disableIds.indexOf(enableId) >= 0 || disableIds.map(String).indexOf(enableId) >= 0) {
        return fail('A ruleset cannot be both enabled and disabled: ' + enableId);
      }
      if (next.indexOf(enableId) < 0) next.push(enableId);
    }
    for (var j = 0; j < disableIds.length; j++) {
      var disableId = String(disableIds[j]);
      if (ALL_RULESETS.indexOf(disableId) < 0) return fail('Unknown ruleset: ' + disableId);
      var pos = next.indexOf(disableId);
      if (pos >= 0) next.splice(pos, 1);
    }
    ENABLED_RULESETS = next;
    registry[EXT_ID].rulesets = ENABLED_RULESETS;
    bridge('rulesets', { enable: JSON.stringify(enableIds), disable: JSON.stringify(disableIds) });
    later(cb, undefined);
    return Promise.resolve();
  }
  var localApi = {
    get: storageGet,
    set: storageSet,
    remove: storageRemove,
    clear: storageClear
  };
  var chrome = {
    runtime: {
      id: EXT_ID,
      getManifest: function () { return __MANIFEST__; },
      getURL: function (path) { return 'mei-extension://' + EXT_ID + '/' + String(path || '').replace(/^\/+/, ''); },
      sendMessage: sendMessage,
      getPlatformInfo: function (cb) {
        var ua = (typeof navigator !== 'undefined' && navigator.userAgent) || '';
        var os = /Windows/i.test(ua) ? 'win' : (/Mac/i.test(ua) ? 'mac' : (/Android/i.test(ua) ? 'android' : 'linux'));
        var info = { os: os, arch: 'x86-64', nacl_arch: 'x86-64' };
        later(cb, info);
        return Promise.resolve(info);
      },
      onMessage: {
        addListener: function (fn) { if (typeof fn === 'function' && listeners.indexOf(fn) < 0) listeners.push(fn); },
        removeListener: function (fn) {
          var i = listeners.indexOf(fn);
          if (i >= 0) listeners.splice(i, 1);
        },
        hasListener: function (fn) { return listeners.indexOf(fn) >= 0; }
      },
      onInstalled: eventStub(),
      onStartup: eventStub()
    },
    storage: {
      local: {
        get: storageGet,
        set: storageSet,
        remove: storageRemove,
        clear: storageClear
      },
      sync: localApi
    },
    tabs: {
      query: tabsQuery,
      get: tabsGet,
      getCurrent: tabsGetCurrent
    },
    i18n: {
      getMessage: function () { return ''; },
      getUILanguage: function () {
        return (typeof navigator !== 'undefined' && navigator.language) ? navigator.language : 'en-US';
      }
    },
    declarativeNetRequest: {
      getEnabledRulesets: dnrGetEnabledRulesets,
      updateEnabledRulesets: dnrUpdateEnabledRulesets,
      getDynamicRules: dnrGetDynamicRules,
      updateDynamicRules: dnrUpdateDynamicRules
    }
  };
  return chrome;
})()
"""
    active = dict(active_tab or {})
    if active:
        active.setdefault("id", 1)
        active.setdefault("windowId", 1)
        active.setdefault("active", True)
        active.setdefault("currentWindow", True)
        active.setdefault("url", "")
        active.setdefault("title", "")
    permissions = set(ext.get("permissions") or [])
    return (
        template
        .replace("__EXT_ID__", _js_literal(ext_id))
        .replace("__TOKEN__", _js_literal(token))
        .replace("__STORAGE_ALLOWED__", "true" if "storage" in permissions else "false")
        .replace("__TABS_ALLOWED__", "true" if permissions & {"tabs", "activeTab"} else "false")
        .replace("__DNR_ALLOWED__", "true" if "declarativeNetRequest" in permissions else "false")
        .replace("__ACTIVE_TAB__", _js_literal(active) if active else "null")
        .replace("__ENABLED_RULESETS__", _js_literal(allowed_rulesets))
        .replace("__ALL_RULESETS__", _js_literal(all_rulesets))
        .replace("__DYNAMIC_RULES__", _js_literal(dynamic_rules or []))
        .replace("__STORAGE__", _js_literal(storage or {}))
        .replace("__MANIFEST__", _js_literal(manifest))
    )


def build_extension_content_js(ext: dict, entry: dict, storage: dict, token: str) -> str:
    """JavaScript injected into the isolated world for one content_scripts entry."""
    parts = ["(function () {", "'use strict';"]
    css = "\n".join(entry.get("css_sources") or [])
    if css:
        parts.append(
            "try { var el = document.getElementById('mei-ext-style-' + %s); if (el && el.parentNode) el.parentNode.removeChild(el);"
            " var style = document.createElement('style'); style.id = 'mei-ext-style-' + %s; style.textContent = %s;"
            " (document.head || document.documentElement).appendChild(style); } catch (e) {}"
            % (_js_literal(ext["id"]), _js_literal(ext["id"]), _js_literal(css))
        )
    parts.append("var chrome = " + _shim_expression(ext, storage, token) + ";")
    for source in entry.get("js_sources") or []:
        parts.append(
            "try {\n(function (chrome) {\n%s\n})(chrome);\n} catch (e) {"
            " try { console.error('[Mei extension %s]', e); } catch (_e) {} }"
            % (source, ext["id"].replace("'", ""))
        )
    parts.append("})();")
    return "\n".join(parts)


def _bounded_page_path(ext: dict, page_path: str) -> str:
    """Resolve a popup/options HTML path inside the installed extension."""
    folder = ext.get("folder") or ""
    if not page_path or not folder:
        return ""
    folder_abs = os.path.abspath(folder)
    if os.path.isabs(page_path):
        candidate = os.path.abspath(page_path)
    else:
        candidate = os.path.abspath(safe_child_path(folder, page_path) or "")
    if not candidate:
        return ""
    try:
        if os.path.commonpath([folder_abs, candidate]) != folder_abs:
            return ""
    except ValueError:
        return ""
    return candidate if os.path.isfile(candidate) else ""


def build_extension_page_document(
    ext: dict,
    storage: dict,
    token: str,
    page_path: str = "",
    *,
    active_tab: dict | None = None,
) -> str:
    """Build a self-contained popup/options HTML document for an extension.

    Local stylesheets and scripts referenced by the HTML are inlined so the
    document works without a ``chrome-extension://`` handler.  Relative images
    are left as-is (they may not load); the page never gets native privileges
    beyond the same bounded ``chrome.*`` shim the content scripts use.
    """
    folder = ext.get("folder") or ""
    resolved_path = _bounded_page_path(ext, page_path)
    html = ""
    if resolved_path:
        html, _problem = _read_text(resolved_path, MAX_POPUP_BYTES)
    if not html.strip():
        title = _clean_text(ext.get("action", {}).get("default_title") or ext.get("name") or ext["id"], 120)
        message = "Page file is missing." if page_path else "This extension has no action popup."
        html = (
            "<!doctype html><meta charset='utf-8'><body style='font:14px sans-serif;padding:12px'>"
            f"<h3>{title}</h3><p>{message}</p></body>"
        )
    base_dir = os.path.dirname(resolved_path) if resolved_path else folder

    def inline_css(match):
        rel = _safe_relative_path(match.group(1))
        path = safe_child_path(base_dir, rel) if rel else ""
        if not path:
            path = safe_child_path(folder, rel) if rel else ""
        text, problem = _read_text(path) if path else ("", "missing")
        if problem:
            return ""
        return "<style>" + text.replace("</style", "<\\/style") + "</style>"

    def inline_js(match):
        rel = _safe_relative_path(match.group(1))
        path = safe_child_path(base_dir, rel) if rel else ""
        if not path:
            path = safe_child_path(folder, rel) if rel else ""
        text, problem = _read_text(path) if path else ("", "missing")
        if problem:
            return ""
        return "<script>" + text.replace("</script", "<\\/script") + "</script>"

    html = re.sub(
        r"""<link\b[^>]*\bhref\s*=\s*["']([^"']+)["'][^>]*>""",
        inline_css,
        html,
        flags=re.IGNORECASE,
    )
    html = re.sub(
        r"""<script\b[^>]*\bsrc\s*=\s*["']([^"']+)["'][^>]*>\s*</script>""",
        inline_js,
        html,
        flags=re.IGNORECASE,
    )
    shim = (
        "<script>(function(){try{window.chrome="
        + _shim_expression(ext, storage, token, active_tab=active_tab)
        + ";}catch(e){}})();</script>"
    )
    if re.search(r"<head\b[^>]*>", html, re.IGNORECASE):
        html = re.sub(r"(<head\b[^>]*>)", lambda m: m.group(1) + shim, html, count=1, flags=re.IGNORECASE)
    elif re.search(r"<html\b[^>]*>", html, re.IGNORECASE):
        html = re.sub(r"(<html\b[^>]*>)", lambda m: m.group(1) + shim, html, count=1, flags=re.IGNORECASE)
    else:
        html = shim + html
    return html


def build_popup_document(
    ext: dict,
    storage: dict,
    token: str,
    *,
    active_tab: dict | None = None,
) -> str:
    """Build the action popup document (kept as the stable public helper)."""
    return build_extension_page_document(
        ext, storage, token, ext.get("popup_path") or "", active_tab=active_tab
    )


def build_storage_message_url(ext_id: str, token: str, op: str, **params) -> str:
    """Helper used by tests and diagnostics to build the capture URL."""
    from urllib.parse import quote

    query = [f"ext={quote(str(ext_id), safe='')}", f"token={quote(str(token), safe='')}", f"op={quote(str(op), safe='')}"]
    for key, value in params.items():
        query.append(f"{quote(str(key), safe='')}={quote(str(value), safe='')}")
    return "mei-capture://ext-storage?" + "&".join(query)


def handle_storage_message(ext_dir: str, target: str, expected_token: str) -> bool:
    """Apply one ``mei-capture://ext-storage`` message; False if rejected.

    The per-page token lives only in the isolated world; a forged message from
    page script is rejected. Operations are bounded (512 KB storage, 128 KB
    per value, 1000 dynamic DNR rules/extension, 16 rulesets) and DNR
    operations require the declared ``declarativeNetRequest`` permission, so
    even a hostile extension cannot grow the profile unbounded.
    """
    try:
        parsed = urlparse(str(target or ""))
    except Exception:
        return False
    if parsed.scheme != "mei-capture" or parsed.netloc != "ext-storage":
        return False
    query = parse_qs(parsed.query, keep_blank_values=True)
    ext_id = (query.get("ext") or [""])[0]
    token = (query.get("token") or [""])[0]
    op = (query.get("op") or [""])[0]
    if not expected_token or not token or not secrets.compare_digest(str(token), str(expected_token)):
        _log.warning("rejected extension storage message with an invalid page token")
        return False
    folder = _ext_dir(ext_dir, ext_id)
    if not folder or not os.path.isfile(os.path.join(folder, "manifest.json")):
        return False
    if op in ("dnr", "rulesets"):
        raw_manifest = _read_json(os.path.join(folder, "manifest.json"), None)
        try:
            manifest = parse_manifest(raw_manifest)
        except ValueError:
            return False
        if "declarativeNetRequest" not in manifest["permissions"]:
            _log.warning("rejected extension DNR update without the declarativeNetRequest permission")
            return False
        if len(str(target)) > 1024 * 1024:
            return False
        if op == "dnr":
            try:
                remove_ids = json.loads((query.get("remove") or ["[]"])[0])
                add_rules = json.loads((query.get("add") or ["[]"])[0])
            except ValueError:
                return False
            ok, reason = _update_dynamic_dnr_rules(folder, ext_id, remove_ids, add_rules)
            if not ok:
                _log.warning("extension dynamic DNR update refused: %s", reason)
            return ok
        try:
            enable_ids = json.loads((query.get("enable") or ["[]"])[0])
            disable_ids = json.loads((query.get("disable") or ["[]"])[0])
        except ValueError:
            return False
        ok, reason = _update_dnr_rulesets(folder, manifest, enable_ids, disable_ids)
        if not ok:
            _log.warning("extension ruleset update refused: %s", reason)
        return ok
    data = extension_storage(ext_dir, ext_id)
    if op == "set":
        try:
            incoming = json.loads((query.get("data") or ["{}"])[0])
        except ValueError:
            return False
        if not isinstance(incoming, dict):
            return False
        data.update(incoming)
    elif op == "remove":
        try:
            keys = json.loads((query.get("keys") or ["[]"])[0])
        except ValueError:
            return False
        if not isinstance(keys, list):
            return False
        for key in keys:
            if isinstance(key, str):
                data.pop(key, None)
    elif op == "clear":
        data = {}
    else:
        return False
    try:
        return save_extension_storage(ext_dir, ext_id, data)
    except ValueError as exc:
        _log.warning("extension storage write refused: %s", exc)
        return False


__all__ = [
    "MAX_EXTENSION_BYTES",
    "MAX_STORAGE_BYTES",
    "MV3_DIRNAME",
    "build_extension_content_js",
    "build_extension_page_document",
    "build_popup_document",
    "build_storage_message_url",
    "enabled_dnr_rules",
    "enabled_extensions",
    "extension_storage",
    "get_extension",
    "handle_storage_message",
    "install_extension",
    "install_extension_from_crx",
    "list_extensions",
    "normalize_extension_id",
    "parse_manifest",
    "read_config",
    "remove_extension",
    "save_extension_storage",
    "set_enabled",
    "write_config",
]
