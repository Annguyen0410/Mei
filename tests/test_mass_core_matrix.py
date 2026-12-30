"""Large generated matrix over pure core/browser helpers.

Every parametrized row below is a real test item, so the suite reports one
result per input combination.  These are the pure-function surfaces (parsers,
validators, policy gates, theme tokens, adblock rules) where a regression is
easy to introduce and cheap to catch without a display or a network.
"""
from __future__ import annotations

import json
import os
import urllib.parse

import pytest

import litebrowser  # noqa: F401  activates the Qt compatibility shim
from litebrowser.browser import adblock, engine_identity, hibernation_policy, local_content_policy
from litebrowser.core import (
    commands,
    engine_security,
    greetings,
    ids,
    product,
    storage_catalog,
    storage_health,
    storage_utils,
    theme_data,
    time_utils,
    update_keys,
    userscript_header,
)
from litebrowser.services import safe_http, update_service

# --------------------------------------------------------------------------- #
# Userscript metadata / URL pattern matching
# --------------------------------------------------------------------------- #

_URLS = [
    "https://example.com/",
    "https://example.com/path/page?x=1#frag",
    "https://www.example.com/a/b",
    "https://sub.example.com/a",
    "http://example.com/plain",
    "http://example.org/other",
    "https://example.org/",
    "https://notexample.com/",
    "https://example.com.evil.test/",
    "https://evil-example.com/x",
    "file:///C:/temp/page.html",
    "about:blank",
    "ftp://example.com/file",
    "https://EXAMPLE.COM/Path",
    "https://example.com:8443/a",
    "https://example.com/a%20b",
    "https://example.com/a/b/c/d",
    "ws://example.com/socket",
    "",
    "not a url",
]

_PATTERNS = [
    ("*://*/*", True),
    ("https://example.com/*", True),
    ("https://example.com/", True),
    ("https://www.example.com/*", True),
    ("https://*.example.com/*", True),
    ("http://example.com/*", True),
    ("http://example.org/*", True),
    ("https://example.org/*", True),
    ("https://*.example.org/*", True),
    ("https://evil-example.com/*", False),
    ("*://example.com/a/*", True),
    ("*://example.com/a/b", False),
]

@pytest.mark.parametrize("url,pattern", [(u, p) for u in _URLS for p in ("*://*/*", "https://*.example.com/*", "http://example.com/*", "https://example.org/*", "ftp://*/*")])
def test_url_pattern_matching_returns_a_bool_and_respects_scheme_and_host(url, pattern):
    result = userscript_header.url_matches_pattern(url, pattern)
    assert isinstance(result, bool)
    parsed = urllib.parse.urlsplit(url)
    scheme = pattern.split("://", 1)[0]
    if scheme != "*" and parsed.scheme and parsed.scheme.lower() != scheme:
        assert result is False


@pytest.mark.parametrize("pattern,expected", [
    ("*://*/*", True),
    ("https://example.com/*", True),
    ("http://example.com/path", True),
    ("https://*.example.com/*", True),
    ("*://*.example.org/a?b*", True),
    ("https://example.com/", True),
    ("", False),
    ("   ", False),
    ("example.com", False),
    ("https://", False),
    ("https:///path", False),
    ("https://exa mple.com/*", False),
    ("ftp://example.com/*", True),
    ("*://*/a", True),
    ("https://*.example.com", True),
    ("https://example.com/a b", False),
    (123, False),
    (None, False),
])
def test_validate_match_pattern_accepts_or_rejects_cleanly(pattern, expected):
    error = userscript_header.validate_match_pattern(pattern)
    assert (error == "") is expected


@pytest.mark.parametrize("url,matches,excludes,expected", [
    ("https://example.com/a", ["https://example.com/*"], [], True),
    ("https://example.com/a", ["https://other.com/*"], [], False),
    ("https://example.com/a", ["https://example.com/*"], ["https://example.com/a"], False),
    ("https://example.com/a", [], [], True),
    ("https://example.com/a", [], ["*://*/*"], False),
    ("https://example.com/a", ["*://*/*"], ["https://other.com/*"], True),
    ("http://example.com/a", ["https://example.com/*"], [], False),
    ("https://sub.example.com/a", ["https://*.example.com/*"], [], True),
    ("https://example.com/a", ["https://*.example.com/*"], [], True),
    ("https://example.com.evil/a", ["https://*.example.com/*"], [], False),
])
def test_script_matches_combines_matches_and_excludes(url, matches, excludes, expected):
    assert userscript_header.script_matches(url, matches, excludes) is expected


_HEADER_TEMPLATES = [
    "// ==UserScript==\n// @name Demo\n// @match https://example.com/*\n// ==/UserScript==\nconsole.log(1);",
    "// ==UserScript==\n// @name Demo\n// @grant none\n// @match *://*/*\n// ==/UserScript==",
    "// ==UserScript==\n// @name Demo\n// @mei-world main\n// ==/UserScript==",
    "// ==UserScript==\n// @name Demo\n// @mei-world isolated\n// ==/UserScript==",
    "// ==UserScript==\n// @name Demo\n// @world side\n// ==/UserScript==",
    "// ==UserScript==\n// @name Demo\n// @run-at document-start\n// ==/UserScript==",
    "// ==UserScript==\n// @name Demo\n// @run-at document-end\n// ==/UserScript==",
    "// ==UserScript==\n// @name Demo\n// @run-at nonsense\n// ==/UserScript==",
    "// ==UserScript==\n// @name Demo\n// @grant GM_setValue\n// ==/UserScript==",
    "// ==UserScript==\n// @name Demo\n// @require https://example.com/lib.js\n// ==/UserScript==",
    "// ==UserScript==\n// @name Demo\n// @match not-a-pattern\n// ==/UserScript==",
    "// ==UserScript==\n// @name Demo",
    "// ==UserScript==\n// @name Demo\n// @match https://example.com/*\n// @exclude https://example.com/private/*\n// ==/UserScript==",
    "// ==UserScript==\n// @name\n// ==/UserScript==",
    "console.log('legacy');",
    "",
    "   \n\t",
    "// ==UserScript==\n// @NAME Upper\n// @VERSION 1.2\n// ==/UserScript==",
]
_HEADER_CASES = _HEADER_TEMPLATES + [
    f"// ==UserScript==\n// @name Script {i}\n// @version {i}.0\n// @match https://site{i}.test/*\n// ==/UserScript==\n"
    for i in range(20)
]


@pytest.mark.parametrize("source", _HEADER_CASES)
def test_parse_user_script_details_is_structurally_valid(source):
    details = userscript_header.parse_user_script_details(source)
    assert set(details) >= {"has_header", "name", "matches", "excludes", "run_at", "grants", "world", "errors", "warnings"}
    assert isinstance(details["errors"], list)
    assert isinstance(details["warnings"], list)
    assert details["world"] in ("main", "isolated")
    if details["errors"]:
        assert details["errors"] and all(isinstance(item, str) for item in details["errors"])
    matches, excludes, name = userscript_header.parse_user_script_metadata(source)
    assert matches == details["matches"] and excludes == details["excludes"] and name == details["name"]


# --------------------------------------------------------------------------- #
# Engine identity / security / local content policy
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("host,expected", [
    ("accounts.google.com", True),
    ("accounts.youtube.com", True),
    ("chatgpt.com", True),
    ("auth.openai.com", True),
    ("login.microsoftonline.com", True),
    ("copilot.microsoft.com", True),
    ("sub.accounts.google.com", True),
    ("ACCOUNTS.GOOGLE.COM", True),
    ("accounts.google.com.", True),
    ("google.com", False),
    ("evil-accounts.google.com", False),
    ("accounts.google.com.evil.test", False),
    ("example.com", False),
    ("", False),
    (None, False),
    (123, False),
])
def test_sign_in_compat_hosts_are_exact_or_subdomain(host, expected):
    assert engine_identity.is_sign_in_host(host) is expected


@pytest.mark.parametrize("major,full,mei", [
    ("140", "140.0.7339.264", "1.3.3.0"),
    ("140", "140.0.7339.264", ""),
    ("", "140.0.7339.264", "1.0.0.0"),
    ("140", "", "1.0.0.0"),
    ("140", "139.0.0.0", "1.0.0.0"),
    ("abc", "140.0.0.0", "1.0.0.0"),
])
def test_client_hint_headers_use_the_given_engine_version(major, full, mei):
    headers = engine_identity.client_hint_headers(major, full, mei)
    if not major:
        assert headers == {}
        return
    assert b"sec-ch-ua" in headers
    assert b"Google Chrome" not in headers[b"sec-ch-ua"]
    assert b"Mei" in headers[b"sec-ch-ua"]
    version = mei or product.APP_VERSION
    assert version.encode() in headers[b"sec-ch-ua"]
    assert headers[b"sec-ch-ua-mobile"] == b"?0"
    assert headers[b"sec-ch-ua-platform"] == b'"Windows"'


@pytest.mark.parametrize("version,expected", [
    ("6.11.0", (140, 146)),
    ("6.11.1", (140, 148)),
    ("6.11.2", (140, 151)),
    ("6.11.3", (140, 155)),
    ("6.140.0", (140, 157)),
    ("6.140.1", (140, 158)),
    ("6.140.2", None),
    ("5.15.2", None),
    ("", None),
    (None, None),
    (6140, None),
])
def test_known_engine_table_is_exact(version, expected):
    assert engine_security.known_engine(version) == expected


@pytest.mark.parametrize("version,floor,expected", [
    ("6.140.1", 158, True),
    ("6.140.1", 159, False),
    ("6.11.3", 155, True),
    ("6.11.3", 156, False),
    ("6.140.0", 158, False),
    ("6.140.0", 157, True),
    ("unknown", 1, False),
    ("", 0, False),
    (None, 0, False),
])
def test_meets_floor_refuses_unknown_or_low_versions(version, floor, expected):
    assert engine_security.meets_floor(engine_security.security_version_for(version), floor) is expected


@pytest.mark.parametrize("url,expected", [
    ("file:///C:/x/y.html", True),
    ("file://localhost/C:/x.html", True),
    ("file://server/share/x.html", True),
    ("FILE:///C:/x.html", True),
    ("file:/C:/x.html", True),
    ("https://example.com", False),
    ("about:blank", False),
    ("data:text/html,hi", False),
    ("", False),
    ("not a url", False),
    (None, False),
    (123, False),
])
def test_is_file_url_detects_only_file_scheme(url, expected):
    assert local_content_policy.is_file_url(url) is expected


@pytest.mark.parametrize("url,non_empty", [
    ("file:///C:/Users/me/page.html", True),
    ("file://localhost/C:/x.html", True),
    ("file://D:/a/b/c.html", True),
    ("file://server/share/x.html", False),
    ("file:////server/share/x.html", False),
    ("file:///\\\\host\\share\\x.html", False),
    ("file://", False),
    ("https://example.com/x", False),
    ("about:blank", False),
    ("", False),
])
def test_local_path_refuses_unc_network_documents(url, non_empty):
    assert bool(local_content_policy.local_path(url)) is non_empty


@pytest.mark.parametrize("url,allow_untrusted,expected", [
    ("https://example.com/", False, local_content_policy.ALLOW),
    ("about:blank", False, local_content_policy.ALLOW),
    ("http://example.com/", True, local_content_policy.ALLOW),
    ("file://server/share/page.html", False, local_content_policy.BLOCK),
    ("file://server/share/page.html", True, local_content_policy.BLOCK),
    ("file:///C:/definitely/not/trusted/page.html", False, local_content_policy.BLOCK),
    ("file:///C:/definitely/not/trusted/page.html", True, local_content_policy.ALLOW),
])
def test_navigation_decision_fails_closed_for_untrusted_local(url, allow_untrusted, expected):
    roots = [os.path.join(os.path.dirname(__file__), "never_a_root")]
    assert local_content_policy.navigation_decision(url, roots, allow_untrusted) == expected


# --------------------------------------------------------------------------- #
# Storage utilities and health
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("relative,expected_non_empty", [
    ("a.txt", True),
    ("sub/a.txt", True),
    ("sub\\a.txt", True),
    ("a/./b.txt", False),
    ("../escape.txt", False),
    ("sub/../../escape.txt", False),
    ("/abs.txt", False),
    ("C:/abs.txt", False),
    ("a\x00b", False),
    ("", False),
    (".", False),
    ("..", False),
    ("sub//a.txt", False),
    ("sub/.", False),
    (None, False),
    (123, False),
    ("SafeVault/notes/hello world.md", True),
    ("a" * 100 + ".txt", True),
])
def test_safe_child_path_stays_inside_root(tmp_path, relative, expected_non_empty):
    resolved = storage_utils.safe_child_path(str(tmp_path), relative)
    assert bool(resolved) is expected_non_empty
    if resolved:
        assert os.path.commonpath([os.path.realpath(str(tmp_path)), os.path.realpath(resolved)]) == os.path.realpath(str(tmp_path))


@pytest.mark.parametrize("value", [
    None, True, False, 0, 1, -7, 3.14, "text", "", "unicode orchestration", [1, 2, 3], [], {"a": 1}, {},
    {"nested": {"dict": [True, None, "x"]}},
])
def test_write_json_and_read_json_round_trip(tmp_path, value):
    path = tmp_path / "store.json"
    storage_utils.write_json(str(path), value)
    assert storage_utils.read_json(str(path), "missing") == value


_JSON_STATES = [
    ("missing", None, storage_health.STATUS_MISSING),
    ("empty", b"", storage_health.STATUS_EMPTY),
    ("ok_object", b'{"a": 1}', storage_health.STATUS_OK),
    ("ok_bom", b'\xef\xbb\xbf{"a": 1}', storage_health.STATUS_OK),
    ("malformed", b"{not json", storage_health.STATUS_MALFORMED_JSON),
    ("truncated", b'{"a": ', storage_health.STATUS_MALFORMED_JSON),
    ("array_not_object", b"[1, 2]", storage_health.STATUS_WRONG_ROOT),
    ("string_not_object", b'"hello"', storage_health.STATUS_WRONG_ROOT),
    ("number_not_object", b"12", storage_health.STATUS_WRONG_ROOT),
    ("bad_utf8", b"\xff\xfe\xfa", storage_health.STATUS_INVALID_ENCODING),
    ("nul_bytes", b'{"a": "\\u0000"}', storage_health.STATUS_OK),
    ("whitespace_only", b"   \n\t", storage_health.STATUS_MALFORMED_JSON),
    ("nan", b'{"a": NaN}', storage_health.STATUS_OK),
]


@pytest.mark.parametrize("name,payload,expected", _JSON_STATES)
def test_read_json_checked_reports_exact_status(tmp_path, name, payload, expected):
    path = tmp_path / (name + ".json")
    if payload is not None:
        path.write_bytes(payload)
    result = storage_health.read_json_checked(str(path), dict)
    assert result.status == expected
    if expected == storage_health.STATUS_OK:
        assert result.ok is True and isinstance(result.value, dict)
    else:
        assert result.ok is False
        assert result.sha256 == (storage_health.file_sha256(str(path)) if payload else "")


@pytest.mark.parametrize("payload", [
    b"{" + b" " * 64 + b"}",
    b'{"k":"' + b"x" * 100 + b'"}',
    b'{"k": [1,2,3,4,5]}',
])
def test_read_json_checked_enforces_max_bytes(tmp_path, payload):
    path = tmp_path / "big.json"
    path.write_bytes(payload)
    result = storage_health.read_json_checked(str(path), dict, max_bytes=10)
    assert result.status == storage_health.STATUS_TOO_LARGE
    assert result.value is None


@pytest.mark.parametrize("name", [descriptor.name for descriptor in storage_catalog.STORES])
def test_every_catalog_store_has_a_consistent_descriptor(name):
    descriptor = storage_catalog.descriptor_for(name)
    assert descriptor is not None
    assert descriptor.name == name
    assert descriptor.root in ("list", "dict")
    assert descriptor.restore_group
    assert descriptor.category
    row = next(item for item in storage_catalog.migration_coverage()["stores"] if item["name"] == name.replace("\\", "/"))
    assert row["name"] == name.replace("\\", "/")
    assert row["manager"] in ("storespec", "legacy")


def test_migration_coverage_counts_match_catalog_and_journaled_set():
    coverage = storage_catalog.migration_coverage()
    assert coverage["total"] == len(storage_catalog.STORES)
    assert coverage["journaled"] == len(storage_catalog.JOURNALED_STORES)
    assert coverage["legacy"] == coverage["total"] - coverage["journaled"]
    assert coverage["journaled"] + coverage["legacy"] == coverage["total"]
    journaled_rows = {row["name"] for row in coverage["stores"] if row["manager"] == "storespec"}
    assert journaled_rows == set(storage_catalog.JOURNALED_STORES)


# --------------------------------------------------------------------------- #
# Hibernation / crash policy
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("flags", [
    (False,) * 7,
    (True,) * 7,
] + [
    tuple(bool((mask >> bit) & 1) for bit in range(7))
    for mask in range(1, 128, 3)
])
def test_hibernate_policy_precedence_holds_for_every_flag_combination(flags):
    active, pinned, never, incognito, audible, navigating, downloading = flags
    state = hibernation_policy.TabState(
        is_active=active,
        is_pinned=pinned,
        never_hibernate=never,
        is_incognito=incognito,
        is_audible=audible,
        is_navigating=navigating,
        has_active_download=downloading,
        ms_since_last_active=60_000,
    )
    reason = hibernation_policy.hibernate_block_reason(state, 60)
    ordered = [
        (active, hibernation_policy.REASON_ACTIVE),
        (pinned, hibernation_policy.REASON_PINNED),
        (never, hibernation_policy.REASON_NEVER),
        (incognito, hibernation_policy.REASON_INCOGNITO),
        (audible, hibernation_policy.REASON_AUDIBLE),
        (navigating, hibernation_policy.REASON_NAVIGATING),
        (downloading, hibernation_policy.REASON_DOWNLOAD),
    ]
    expected = next((reason_text for flag, reason_text in ordered if flag), "")
    assert reason == expected
    if reason:
        assert hibernation_policy.describe_reason(reason)


@pytest.mark.parametrize("idle_seconds,ms_since,expected", [
    (0, 0, "disabled"),
    (-1, 100000, "disabled"),
    (60, -1, hibernation_policy.REASON_TOO_SOON),
    (60, 0, hibernation_policy.REASON_TOO_SOON),
    (60, 59999, hibernation_policy.REASON_TOO_SOON),
    (60, 60000, ""),
    (60, 60001, ""),
    (1, 999, hibernation_policy.REASON_TOO_SOON),
    (1, 1000, ""),
    (300, 299000, hibernation_policy.REASON_TOO_SOON),
    (300, 300000, ""),
])
def test_idle_threshold_decides_hibernation(idle_seconds, ms_since, expected):
    state = hibernation_policy.TabState(ms_since_last_active=ms_since)
    assert hibernation_policy.hibernate_block_reason(state, idle_seconds) == expected


@pytest.mark.parametrize("reloads,crashes,expected", [
    (0, 0, True),
    (0, 1, True),
    (0, 3, True),
    (0, 4, False),
    (1, 0, False),
    (1, 3, False),
    (-1, 0, False),
    (0, -1, False),
    (2, 0, False),
])
def test_crash_reload_budget(reloads, crashes, expected):
    assert hibernation_policy.crash_reload_allowed(reloads, crashes) is expected


@pytest.mark.parametrize("base_limit,rss,expected", [
    (90, 1000, 90),
    (100, None, 100),
    (0, 100, 1),
    (1, 100, 3),
    (5, 100, 7),
    (10, 100, 12),
    (12, 100, 12),
    (5, None, 5),
    (5, 450, 5),
    (5, 700, 4),
    (5, 900, 3),
    (3, 900, 2),
    (2, 900, 2),
    (5, "not-a-number", 5),
])
def test_adaptive_live_tab_limit(base_limit, rss, expected):
    assert hibernation_policy.adaptive_live_tab_limit(base_limit, rss) == expected


# --------------------------------------------------------------------------- #
# Theme tokens
# --------------------------------------------------------------------------- #

_THEME_NAMES = sorted(theme_data.PALETTES)
_ACCENT_NAMES = sorted(theme_data.ACCENTS)


@pytest.mark.parametrize("mode", _THEME_NAMES)
def test_every_theme_palette_has_required_tokens_and_display_metadata(mode):
    palette = theme_data.PALETTES[mode]
    for key in (
        "MAIN_BG", "MAIN_BG_ALT", "SIDEBAR_BG", "CARD_BG", "INPUT_BG", "TEXT", "TEXT_MUTED",
        "ACCENT", "ACCENT_HOVER", "ACCENT_SOFT", "BUTTON_BG", "BUTTON_TEXT", "MENU_BG",
        "BORDER_SOFT", "DANGER", "SUCCESS",
    ):
        assert palette.get(key), (mode, key)
        assert palette[key].startswith("#") and len(palette[key]) == 7
    assert theme_data.theme_display_name(mode)
    assert theme_data.theme_title(mode)
    assert isinstance(theme_data.theme_tagline(mode), str)
    assert theme_data.theme_group(mode) in {"cafe", "wada", "art"}
    assert theme_data.theme_mood(mode) in theme_data.THEME_MOOD_LABELS
    assert isinstance(theme_data.theme_is_flat(mode), bool)
    assert isinstance(theme_data.is_night_theme(mode), bool)
    assert theme_data.theme_variant(mode, True) in theme_data.PALETTES
    assert theme_data.theme_variant(mode, False) in theme_data.PALETTES


@pytest.mark.parametrize("mode", _THEME_NAMES)
@pytest.mark.parametrize("accent", ["sage", "rose", "teal", "#336699", None])
def test_palette_tokens_are_readable_for_every_theme_and_accent(mode, accent):
    tokens = theme_data.palette_tokens(mode, accent)
    assert tokens["MAIN_BG"].startswith("#")
    assert theme_data.contrast_ratio(tokens["TEXT"], tokens["MAIN_BG"]) >= 4.5
    assert theme_data.contrast_ratio(tokens["TEXT_MUTED"], tokens["MAIN_BG"]) >= 4.5
    assert theme_data.contrast_ratio(tokens["TEXT_ON_ACCENT"], tokens["ACCENT"]) >= 4.5
    assert tokens["SURFACE"] == tokens["CARD_BG"]
    assert tokens["ON_WARM"] in ("#171a1c", "#ffffff")
    # Returned dict is a copy: mutating it must not poison the cache.
    tokens["MAIN_BG"] = "#000000"
    again = theme_data.palette_tokens(mode, accent)
    assert again["MAIN_BG"] != "#000000" or mode == "midnight-amoled"


@pytest.mark.parametrize("accent,expected", [
    ("sage", True), ("rose", True), ("#336699", True), ("#ABCDEF", True),
    ("#12345", False), ("#GGGGGG", False), ("", False), ("unknown", False),
    (None, False), (123, False), ("red", False),
])
def test_valid_accent_accepts_presets_and_six_digit_hex_only(accent, expected):
    assert theme_data.valid_accent(accent) is expected


@pytest.mark.parametrize("accent", _ACCENT_NAMES)
def test_every_accent_preset_has_four_hex_tokens(accent):
    preset = theme_data.ACCENTS[accent]
    assert len(preset) == 4
    assert all(isinstance(value, str) and value.startswith("#") and len(value) == 7 for value in preset)
    assert theme_data.accent_display_name(accent) == accent.capitalize()
    assert theme_data.valid_accent(accent) is True


@pytest.mark.parametrize("first,second", [
    ("#000000", "#ffffff"),
    ("#ffffff", "#000000"),
    ("#777777", "#ffffff"),
    ("#336699", "#ffffff"),
    ("#101010", "#101010"),
    ("#f7f3ea", "#302d27"),
    ("#ff0000", "#00ff00"),
])
def test_contrast_ratio_is_symmetric_and_bounded(first, second):
    ratio = theme_data.contrast_ratio(first, second)
    assert 1.0 <= ratio <= 21.0
    assert abs(ratio - theme_data.contrast_ratio(second, first)) < 1e-9


# --------------------------------------------------------------------------- #
# Core identifiers, greetings, time, commands, update helper matrix
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("value,valid", [
    ("abc", True), ("ABC_123", True), ("a-b_c.d", True), ("a" * 64, True),
    ("a" * 65, False), ("", False), (None, False), ("..", False), (".hidden", False),
    ("-dash", True), ("_under", True), ("has space", False), ("a/b", False),
    ("a\\b", False), ("a:b", False), ("a\x00b", False), (123, True),
])
def test_identity_parsers_enforce_one_safe_shape(value, valid):
    for parser in (ids.parse_workspace_id, ids.parse_profile_id):
        if valid:
            assert str(parser(value)) == str(value).strip()
        else:
            with pytest.raises(ValueError):
                parser(value)


@pytest.mark.parametrize("hour", list(range(-2, 28)))
def test_greeting_period_is_defined_for_any_numeric_hour(hour):
    period = greetings.greeting_period(hour)
    assert period in greetings.CAFE_GREETINGS
    eyebrow, headline = greetings.cafe_greeting(hour)
    assert eyebrow and headline
    assert (eyebrow, headline) == greetings.CAFE_GREETINGS[period]


@pytest.mark.parametrize("value", [0, 1, -1, 1_700_000_000, 2**31 - 1, None, "", "abc", "1700000000", 10**20, [], {}])
def test_format_ts_never_raises_and_is_short(value):
    text = time_utils.format_ts(value)
    assert isinstance(text, str)
    if not value:
        assert text == "-"
    else:
        assert text == "-" or len(text) == 16


@pytest.mark.parametrize("cmd", commands.COMMANDS)
def test_command_completion_hint_and_registry_lookup(cmd):
    assert cmd.name.startswith("/")
    assert cmd.kind in ("action", "nav")
    assert cmd.description
    completion = cmd.completion()
    assert completion == cmd.name + (" " if cmd.takes_arg else "")
    assert cmd.hint() == (f"{cmd.description} · {cmd.example}" if cmd.example else cmd.description)
    assert commands.by_name(cmd.name) == cmd
    assert cmd.name in commands.command_names()
    assert cmd.completion() in commands.completions()
    assert commands.hints()[cmd.name] == cmd.hint()
    if cmd.kind == "nav":
        assert cmd.name in commands.nav_names()
    else:
        assert cmd.name in commands.action_names()


@pytest.mark.parametrize("name", ["", "/missing", "home", "/HOME", None, 123, "/task "])
def test_unknown_command_lookup_is_none(name):
    assert commands.by_name(name) is None


@pytest.mark.parametrize("text,expected", [
    ("1.2.3.4", (1, 2, 3, 4)),
    ("0.0.0.0", (0, 0, 0, 0)),
    ("10.20.30.40", (10, 20, 30, 40)),
    (" 1.2.3.4 ", (1, 2, 3, 4)),
    ("1.2.3.4-alpha", None),
    ("1.2.3", None),
    ("1.2.3.4.5", None),
    ("v1.2.3.4", None),
    ("", None),
    (None, None),
    (123, None),
    ("1.a.3.4", None),
])
def test_update_version_parser_accepts_only_four_numeric_parts(text, expected):
    if expected is None:
        with pytest.raises(ValueError):
            update_service.parse_version(text)
    else:
        assert update_service.parse_version(text) == expected


@pytest.mark.parametrize("latest,current,newer", [
    ("1.0.0.1", "1.0.0.0", True),
    ("1.0.0.0", "1.0.0.1", False),
    ("1.0.0.0", "1.0.0.0", False),
    ("2.0.0.0", "1.9.9.9", True),
    ("1.10.0.0", "1.9.0.0", True),
    ("1.0.0.2", "1.0.0.10", False),
])
def test_version_comparison_is_numeric(latest, current, newer):
    assert update_service._version_is_newer(latest, current) is newer
    with pytest.raises(ValueError):
        update_service._version_is_newer("bad", current)


@pytest.mark.parametrize("url,expected", [
    ("https://example.com/path?token=abc&x=1", "https://example.com/path?token=REDACTED&x=1"),
    ("https://user:pass@example.com/a?key=secret", "https://example.com/a?key=REDACTED"),
    ("https://example.com/?access_token=1&signature=2&sig=3", "https://example.com/?access_token=REDACTED&signature=REDACTED&sig=REDACTED"),
    ("https://example.com/?password=p&auth=a", "https://example.com/?password=REDACTED&auth=REDACTED"),
    ("https://example.com/?q=normal", "https://example.com/?q=normal"),
    ("", ""),
    (None, ""),
    ("not a url with secret=1", "not a url with secret=1"),
])
def test_redact_url_hides_credentials_and_token_query_values(url, expected):
    redacted = update_service.redact_url(url)
    assert redacted == expected
    assert "token=abc" not in redacted
    assert "key=secret" not in redacted
    assert "password=p" not in redacted


@pytest.mark.parametrize("url,name,ours", [
    ("https://github.com/a/b/releases/download/v1/Mei.exe", "Mei.exe", True),
    ("https://github.com/a/b/releases/download/v1/mei.exe", "mei.exe", True),
    ("https://github.com/a/b/releases/download/v1/MeiSetup.exe", "MeiSetup.exe", False),
    ("https://example.com/Mei.exe?x=1", "Mei.exe", True),
    ("https://example.com/other.bin", "other.bin", False),
    ("", "", False),
    ("https://example.com/", "", False),
])
def test_update_asset_name_and_ownership(url, name, ours):
    assert update_service.asset_name(url) == name
    assert update_service.asset_is_ours(url) is ours
    assert update_service.asset_is_ours(url) is (name.lower() == product.ASSET_NAME.lower() and bool(name))


@pytest.mark.parametrize("url,is_local", [
    ("file:///C:/builds/Mei.exe", True),
    ("C:\\builds\\Mei.exe", True),
    ("D:\\x\\Mei.exe", True),
    ("https://example.com/Mei.exe", False),
    ("http://example.com/Mei.exe", False),
    ("ftp://example.com/Mei.exe", False),
    ("", False),
    (None, False),
])
def test_local_source_distinguishes_filesystem_and_remote(url, is_local):
    source = update_service.local_source(url)
    assert bool(source) is is_local


@pytest.mark.parametrize("metadata,valid", [
    ({"web_support": None}, True),
    ({"web_support": {}}, True),
    ({"web_support": {"size": 10, "sha256": "a" * 64}}, True),
    ({"web_support": {"size": "10"}}, True),
    ({"web_support": {"size": -5}}, True),
    ({"web_support": {"sha256": "not-a-hash"}}, False),
    ({"web_support": {"size": update_service.MAX_PACKAGE_BYTES + 1}}, False),
    ({"web_support": "string"}, False),
    ({}, True),
])
def test_web_support_manifest_validation(metadata, valid):
    if valid:
        url, sha, size = update_service._web_support_fields(metadata)
        assert isinstance(url, str) and isinstance(sha, str) and isinstance(size, int)
    else:
        with pytest.raises(ValueError):
            update_service._web_support_fields(metadata)


@pytest.mark.parametrize("metadata,expected", [
    ({"size": 0}, 0),
    ({"size": 10}, 10),
    ({"size": "10"}, 10),
    ({"size": None}, 0),
    ({"size": "abc"}, 0),
    ({"size": -1}, 0),
    ({"size": update_service.MAX_PACKAGE_BYTES}, update_service.MAX_PACKAGE_BYTES),
    ({"size": update_service.MAX_PACKAGE_BYTES + 1}, -1),
])
def test_manifest_size_is_bounded(metadata, expected):
    if expected < 0:
        with pytest.raises(ValueError):
            update_service._parse_manifest_size(metadata, "package")
    else:
        assert update_service._parse_manifest_size(metadata, "package") == expected


def test_pinned_update_key_is_a_public_32_byte_ed25519_key():
    assert update_keys.signing_configured() is True
    keys = update_keys.trusted_keys()
    assert update_keys.CURRENT_UPDATE_KEY_ID in keys
    import base64

    raw = base64.b64decode(keys[update_keys.CURRENT_UPDATE_KEY_ID], validate=True)
    assert len(raw) == 32
    assert isinstance(update_keys.REVOKED_UPDATE_KEY_IDS, frozenset)
    assert update_keys.CURRENT_UPDATE_KEY_ID not in update_keys.REVOKED_UPDATE_KEY_IDS
    copy = update_keys.trusted_keys()
    copy.clear()
    assert update_keys.trusted_keys(), "trusted_keys must return a copy"


# --------------------------------------------------------------------------- #
# safe_http validation matrix
# --------------------------------------------------------------------------- #

_PUBLIC_IPS = ["8.8.8.8", "1.1.1.1", "93.184.216.34", "2606:4700:4700::1111"]
_PRIVATE_IPS = [
    "127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1", "169.254.1.1",
    "0.0.0.0", "::1", "fc00::1", "fe80::1", "ff02::1", "::ffff:127.0.0.1",
    "100.64.0.1", "192.0.2.1", "198.18.0.1",
]


@pytest.mark.parametrize("address", _PUBLIC_IPS + _PRIVATE_IPS + ["not-an-ip", "", None, 123])
def test_is_public_address(address):
    assert safe_http.is_public_address(address) is (address in _PUBLIC_IPS)


@pytest.mark.parametrize("url,expected", [
    ("https://example.com", "https://example.com/"),
    ("HTTPS://EXAMPLE.COM/Path?x=1#frag", "https://example.com/Path?x=1"),
    ("http://example.com:80/a", "http://example.com/a"),
    ("https://example.com:443/a", "https://example.com/a"),
    ("https://example.com:8443/a", "https://example.com:8443/a"),
    ("https://example.com.", "https://example.com/"),
    ("https://[2606:4700:4700::1111]/x", "https://[2606:4700:4700::1111]/x"),
    ("http://8.8.8.8/", "http://8.8.8.8/"),
])
def test_normalize_http_url_accepts_public_forms(url, expected):
    assert safe_http.normalize_http_url(url) == expected


@pytest.mark.parametrize("url", [
    "", "   ", "ftp://example.com/x", "file:///C:/x", "javascript:alert(1)",
    "https://user:pass@example.com/", "https://user@example.com/",
    "https://example.com/a b", "https://example.com/a\nb", "https://example.com/\x00",
    "https://", "http://", "https://example.com:0/", "https://example.com:70000/",
    "https://example.com:abc/", "not a url", None, 123,
    "https://example.com/" + "a" * 5000,
])
def test_normalize_http_url_refuses_unsafe_forms(url):
    with pytest.raises(safe_http.UnsafeUrl):
        safe_http.normalize_http_url(url)


@pytest.mark.parametrize("current,location,allow_downgrade,expected", [
    ("https://example.com/a", "/b", False, "https://example.com/b"),
    ("https://example.com/a", "http://example.com/b", False, None),
    ("https://example.com/a", "http://example.com/b", True, "http://example.com/b"),
    ("http://example.com/a", "https://example.com/b", False, "https://example.com/b"),
    ("https://example.com/a/b", "c", False, "https://example.com/a/c"),
    ("https://example.com/a/b", "//other.com/x", False, "https://other.com/x"),
    ("https://example.com/a", "https://example.com/a#x", False, "https://example.com/a"),
    ("https://example.com/a", "", False, None),
    ("https://example.com/a", "javascript:alert(1)", False, None),
    ("https://example.com/a", "file:///C:/x", False, None),
])
def test_redirect_target_policy(current, location, allow_downgrade, expected):
    if expected is None:
        with pytest.raises(safe_http.SafeHttpError):
            safe_http.redirect_target(current, location, allow_downgrade=allow_downgrade)
    else:
        assert safe_http.redirect_target(current, location, allow_downgrade=allow_downgrade) == expected


@pytest.mark.parametrize("host,answers,ok", [
    ("example.com", ["93.184.216.34"], True),
    ("example.com", ["93.184.216.34", "8.8.8.8"], True),
    ("example.com", ["93.184.216.34", "127.0.0.1"], False),
    ("example.com", ["127.0.0.1"], False),
    ("example.com", [], False),
    ("example.com", ["not-an-ip"], False),
    ("127.0.0.1", [], False),
    ("8.8.8.8", [], True),
])
def test_resolve_public_addresses_rejects_any_private_answer(host, answers, ok):
    def resolver(_host, _port):
        return list(answers)

    if ok:
        assert safe_http.resolve_public_addresses(host, 443, resolver=resolver)
    else:
        with pytest.raises(safe_http.UnsafeDestination):
            safe_http.resolve_public_addresses(host, 443, resolver=resolver)


@pytest.mark.parametrize("proxy_config,expected", [
    (None, False),
    ({}, False),
    ({"enabled": False, "host": "127.0.0.1"}, False),
    ({"enabled": True, "host": ""}, False),
    ({"enabled": True, "host": "proxy.local"}, True),
    ({"enabled": True, "pac_url": "https://example.com/p.pac"}, True),
    ("bad", False),
])
def test_application_proxy_configured(proxy_config, expected):
    assert safe_http.application_proxy_configured(proxy_config) is expected


# --------------------------------------------------------------------------- #
# Adblock rule grammar matrix
# --------------------------------------------------------------------------- #

_FILTER_LINES = [
    "||ads.example.com^",
    "||ads.example.com^$script",
    "||ads.example.com^$image,third-party",
    "||ads.example.com^$domain=site.com|~ok.site.com",
    "@@||ads.example.com^$script",
    "||ads.example.com^$removeparam=utm_source",
    "||ads.example.com^$badfilter",
    "||ads.example.com^$important",
    "/ads/*",
    "/ads/banner*$image",
    "/regex[0-9]+/$regex",
    "example.com##.ad",
    "example.com#@#.ad",
    "example.com,other.com##div.ad",
    "~example.com##div.ad",
    "example.com#?#.ad",
    "example.com#$#.ad",
    "example.com#%#//scriptlet()",
    "example.com##.ad +js(set-constant)",
    "example.com##",
    "! comment",
    "[Adblock Plus 2.0]",
    "",
    "   ",
    "||",
    "||x.com^$unknown",
    "||x.com^$domain=",
    "||x.com^$domain=bad domain",
    "||x.com^$third-party,~third-party",
    "||x.com^$popup",
    "||x.com^$xmlhttprequest",
    "||x.com^$websocket",
    "||x.com^$media",
    "||x.com^$font",
    "||x.com^$stylesheet",
    "||x.com^$document",
    "||x.com^$subdocument",
    "||x.com^$match-case",
    "||x.com^$~script",
    "||x.com^$script,domain=foo.com,bar.com",
    "||x.com^|",
    "|https://x.com/",
    "https://x.com/a*b",
    "||x.com:8080^",
    "||*.x.com^",
    "||x.com^$removeparam",
    "||x.com^$removeparam=/^utm_/",
    "||x.com^$removeparam=~keep",
    "||x.com^$csp=script-src 'self'",
    "||x.com^$redirect=noopjs",
    "||x.com^$script,image,font,media,object,ping",
    "||x.com^$all",
    "||x.com^$network",
    "||x.com^$third-party,domain=site.com",
    "||telemetry.*/collect^",
    "*/ads/*",
    "ads*",
]


@pytest.mark.parametrize("line", _FILTER_LINES)
def test_parse_filter_rule_returns_stable_shape_or_none(line):
    parsed = adblock._parse_filter_rule(line)
    if parsed is not None:
        assert parsed["kind"] in ("block", "allow")
        assert isinstance(parsed["domain"], str)
        assert isinstance(parsed["options"], dict)
        assert isinstance(parsed["badfilter"], bool)
        assert parsed["plain"] in (True, False)
        if parsed["kind"] == "allow":
            assert line.startswith("@@") or parsed.get("options")
    assert adblock._parse_filter_rule(None) is None
    assert isinstance(adblock._parse_filter_rule(123), (dict, type(None)))


@pytest.mark.parametrize("raw", [
    "script", "image,script", "third-party", "~third-party", "domain=a.com",
    "domain=a.com|~b.a.com", "domain=~a.com", "script,domain=a.com",
    "unknown", "match-case", "important", "badfilter", "popup",
    "xmlhttprequest", "subdocument", "document", "websocket", "webrtc",
    "all", "removeparam=utm_source", "removeparam=/^utm_/", "csp=script-src 'self'",
    "redirect=noopjs", "~script", "third-party,script,domain=a.com|b.com",
    "", "   ", "script,", ",script", "domain=", "domain=bad domain",
])
def test_parse_options_is_total_and_typed(raw):
    options, badfilter = adblock._parse_options(raw)
    assert isinstance(options, dict)
    assert isinstance(badfilter, bool)


@pytest.mark.parametrize("host,domains,expected", [
    ("example.com", ["example.com"], True),
    ("sub.example.com", ["example.com"], True),
    ("notexample.com", ["example.com"], False),
    ("example.com.evil", ["example.com"], False),
    ("EXAMPLE.COM", ["example.com"], True),
    ("example.com", [], False),
    ("example.com", ["foo.com", "example.com"], True),
    ("example.com", ["foo.com"], False),
    ("a.b.example.com", ["example.com"], True),
    ("example.com", ["~example.com"], False),
    ("sub.example.com", ["~example.com"], False),
])
def test_matches_domain(host, domains, expected):
    assert adblock._matches_domain(host, domains) is expected


@pytest.mark.parametrize("line,valid", [
    ("example.com##.ad", True),
    ("example.com,other.com##div.ad", True),
    ("example.com#@#.ad", True),
    ("~example.com##.ad", True),
    ("##.ad", True),
    ("example.com##div[data-ad='1']", True),
    ("example.com##.ad > .banner", True),
    ("example.com##.ad", True),
    ("example.com##", False),
    ("example.com##.ad{display:none}", False),
    ("example.com##.ad;body{color:red}", False),
    ("example.com##.ad/*comment*/", False),
    ("example.com##.ad +js(x)", False),
    ("example.com#?#.ad", False),
    ("example.com#$#.ad", False),
    ("example.com#%#x", False),
    ("! comment", False),
    ("[Adblock Plus 2.0]", False),
    ("", False),
    ("   ", False),
    ("bad domain##.ad", False),
    ("example.com##@@", False),
])
def test_parse_cosmetic_rule_security_boundaries(line, valid):
    parsed = adblock._parse_cosmetic_rule(line)
    if valid:
        assert parsed is not None
        assert parsed["kind"] in ("hide", "allow")
        assert isinstance(parsed["domains"], list)
        assert parsed["selector"]
        assert "{" not in parsed["selector"] and "}" not in parsed["selector"]
    else:
        assert parsed is None


@pytest.mark.parametrize("rule,url,expected_selector", [
    ({"kind": "hide", "domains": ["example.com"], "exclude_domains": [], "selector": ".ad"}, "https://example.com/a", ".ad"),
    ({"kind": "hide", "domains": ["example.com"], "exclude_domains": [], "selector": ".ad"}, "https://sub.example.com/a", ".ad"),
    ({"kind": "hide", "domains": ["example.com"], "exclude_domains": [], "selector": ".ad"}, "https://other.com/a", None),
    ({"kind": "hide", "domains": [], "exclude_domains": ["example.com"], "selector": ".ad"}, "https://example.com/a", None),
    ({"kind": "hide", "domains": [], "exclude_domains": ["example.com"], "selector": ".ad"}, "https://other.com/a", ".ad"),
    ({"kind": "hide", "domains": ["example.com"], "exclude_domains": [], "selector": ".ad"}, "https://example.com/a", ".ad"),
])
def test_cosmetic_css_for_url_scopes_rules(rule, url, expected_selector):
    rules = [rule]
    if expected_selector and rule["kind"] == "hide":
        rules.append({"kind": "allow", "domains": rule["domains"], "exclude_domains": [], "selector": ".ad2"})
    css = adblock.cosmetic_css_for_url(rules, url)
    if expected_selector:
        assert f"{expected_selector}{{display:none !important;}}" in css
    else:
        assert css == ""


def test_cosmetic_css_allow_rule_cancels_hide():
    rules = [
        {"kind": "hide", "domains": ["example.com"], "exclude_domains": [], "selector": ".ad"},
        {"kind": "hide", "domains": ["example.com"], "exclude_domains": [], "selector": ".advert"},
        {"kind": "allow", "domains": ["example.com"], "exclude_domains": [], "selector": ".ad"},
    ]
    css = adblock.cosmetic_css_for_url(rules, "https://example.com/")
    assert ".advert{display:none !important;}" in css
    assert ".ad{display:none !important;}" not in css


@pytest.mark.parametrize("css", ["", ".ad{display:none !important;}", "</script><script>alert(1)</script>", 'a[title="x"]{color:red}\n'])
def test_build_cosmetic_css_js_is_valid_javascript_string(css):
    script = adblock.build_cosmetic_css_js(css)
    assert isinstance(script, str) and script
    if not css:
        assert "removeChild" in script
    else:
        assert "mei-adblock-cosmetic" in script
        assert json.dumps(css) in script


_DNR_RULES = [
    ({"id": "1", "action": "block", "url_filter": "*", "resource_types": ["script"]}, True),
    ({"id": "2", "action": "allow", "url_filter": "||example.com^", "priority": 5}, True),
    ({"id": "3", "action": "block", "url_filter": "||ads.example.com^", "request_domains": ["example.com"]}, True),
    ({"id": "4", "action": "block", "url_filter": "|https://a.test/|", "request_methods": ["get"]}, True),
    ({"id": "5", "action": "block", "url_filter": "||x.com^", "excluded_request_methods": ["post"]}, True),
    ({"id": "6", "action": "allow", "regex_filter": "^https://ok\\.test/"}, True),
    ({"id": "7", "action": "block", "url_filter": "||x.com^", "initiator_domains": ["site.test"]}, True),
    ({"id": "8", "action": "block", "url_filter": "||x.com^", "excluded_initiator_domains": ["site.test"]}, True),
    ({"id": "9", "action": "block", "url_filter": "||x.com^", "excluded_resource_types": ["image"]}, True),
    ({"id": "10", "action": "redirect", "url_filter": "||x.com^"}, False),
    ({"id": "11", "action": "block", "url_filter": "||"}, False),
    ({"id": "11b", "action": "block", "url_filter": "|"}, False),
    ({"id": "12", "action": "block", "url_filter": "", "resource_types": ["script"]}, True),
    ({"id": "13", "action": "block", "url_filter": "", "resource_types": []}, False),
    ({"id": "14", "action": "block", "url_filter": "||x.com^", "priority": "not-int"}, True),
    ({"id": "15", "action": "block", "url_filter": "||x.com^", "priority": 5000}, True),
    ({"id": "16", "action": "block", "url_filter": "||x.com^", "resource_types": ["main_frame", "sub_frame"]}, True),
    ({"id": "17", "action": "allow", "url_filter": "*"}, True),
    ({"id": "18", "action": "block", "url_filter": "||x.com^", "case_sensitive": True}, True),
    (None, False),
    ("not a dict", False),
]


@pytest.mark.parametrize("rule,expected_compiled", _DNR_RULES)
def test_compile_dnr_rule_never_raises_and_bounds_priority(rule, expected_compiled):
    compiled = adblock._compile_dnr_rule(rule)
    assert (compiled is not None) is expected_compiled
    if compiled is not None:
        assert compiled["action"] in ("block", "allow")
        assert 1 <= compiled["priority"] <= 1000
        assert isinstance(compiled["resource_types"], frozenset)
        assert isinstance(compiled["request_methods"], frozenset)


_DNR_MATCH_CASES = []
for _rule in [
    {"id": "a", "action": "block", "url_filter": "||ads.example.com^"},
    {"id": "b", "action": "block", "url_filter": "||ads.example.com^", "resource_types": ["image"]},
    {"id": "c", "action": "block", "url_filter": "||ads.example.com^", "request_domains": ["ads.example.com"], "initiator_domains": ["site.test"]},
    {"id": "d", "action": "block", "url_filter": "||ads.example.com^", "resource_types": ["script"], "initiator_domains": ["site.test"]},
    {"id": "e", "action": "allow", "url_filter": "*", "resource_types": ["script"]},
    {"id": "f", "action": "block", "url_filter": "||ads.example.com^", "request_methods": ["post"]},
    {"id": "g", "action": "block", "url_filter": "||ads.example.com^", "excluded_request_methods": ["post"]},
    {"id": "h", "action": "block", "url_filter": "||ads.example.com^", "excluded_resource_types": ["image"]},
]:
    _compiled = adblock._compile_dnr_rule(_rule)
    if _compiled is None:
        continue
    for _url, _host, _page, _rtype, _method in [
        ("https://ads.example.com/banner.png", "ads.example.com", "site.test", "image", "GET"),
        ("https://ads.example.com/script.js", "ads.example.com", "site.test", "script", "GET"),
        ("https://ads.example.com/x", "ads.example.com", "other.test", "image", "GET"),
        ("https://safe.example.com/x", "safe.example.com", "site.test", "image", "GET"),
        ("https://ads.example.com/x", "ads.example.com", "site.test", "script", "POST"),
    ]:
        _DNR_MATCH_CASES.append((_rule["id"], _compiled, _url, _host, _page, _rtype, _method))


@pytest.mark.parametrize("rule_id,compiled,url,host,page,rtype,method", _DNR_MATCH_CASES)
def test_dnr_rule_matching_is_consistent_with_its_filters(rule_id, compiled, url, host, page, rtype, method):
    matched = adblock._dnr_rule_matches(compiled, url, host, page, rtype, method)
    assert isinstance(matched, bool)
    if rule_id == "a":
        assert matched is (host == "ads.example.com")
    elif rule_id == "b":
        assert matched is (host == "ads.example.com" and rtype == "image" and method == "GET")
    elif rule_id == "c":
        assert matched is (host == "ads.example.com" and page == "site.test")
    elif rule_id == "d":
        assert matched is (host == "ads.example.com" and page == "site.test" and rtype == "script")
    elif rule_id == "e":
        assert matched is (rtype == "script")
    elif rule_id == "f":
        assert matched is (host == "ads.example.com" and method == "POST")
    elif rule_id == "g":
        assert matched is (host == "ads.example.com" and method != "POST")
    elif rule_id == "h":
        assert matched is (host == "ads.example.com" and rtype != "image")


@pytest.mark.parametrize("pattern", [
    "ads", "/ads/*", "||example.com^", "|https://a.test/", "*", "a*b?c=d",
    "^", "||x.com^|", "", "||", "||x.com/path|", "http://x.com/*",
])
def test_translation_and_safe_regex_compile(pattern):
    translated = adblock._translate_url_pattern(pattern)
    assert isinstance(translated, str)
    if translated:
        compiled = adblock._compile_safe_regex(translated)
        assert compiled is None or hasattr(compiled, "search")
    assert adblock._compile_safe_regex("(") is None


@pytest.mark.parametrize("host,expected", [
    ("example.com", "example.com"),
    ("sub.example.com", "example.com"),
    ("a.b.example.co.uk", "example.co.uk"),
    ("localhost", "localhost"),
    ("127.0.0.1", "0.1"),
    ("", ""),
])
def test_registrable_domain(host, expected):
    assert adblock._registrable_domain(host) == expected
