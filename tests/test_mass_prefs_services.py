"""Mass input matrix over preferences, themes, and pure service helpers.

Every row is its own pytest item: this file intentionally parametrizes a large
number of small, deterministic cases so a regression names the exact pref pair,
theme/accent, URL, filter rule, or parser input that broke.
"""
from __future__ import annotations

import urllib.parse

import pytest

import litebrowser  # noqa: F401  activates the Qt compatibility shim
from litebrowser.core import (
    prefs,
    theme_data,
    time_utils,
    userscript_header,
)
from litebrowser.browser import adblock, engine_identity, hibernation_policy, local_content_policy
from litebrowser.services import (
    browser_agent_service,
    browser_import,
    highlight_service,
    ics_service,
    page_monitor,
    password_manager,
    reading_memory_service,
    routines_service,
    safe_http,
    sync_service,
    translation_service,
    update_service,
    userscript_service,
)

# --------------------------------------------------------------------------- #
# Preferences: every boolean / numeric / enum helper round-trips
# --------------------------------------------------------------------------- #

_BOOL_PAIRS = [
    ("set_https_only", "get_https_only"),
    ("set_password_manager_enabled", "get_password_manager_enabled"),
    ("set_autofill_passwords", "get_autofill_passwords"),
    ("set_text_highlight_enabled", "get_text_highlight_enabled"),
    ("set_ui_dynamic_background", "get_ui_dynamic_background"),
    ("set_show_bundled_sites", "get_show_bundled_sites"),
    ("set_defer_background_tabs", "get_defer_background_tabs"),
    ("set_new_tab_steam", "get_new_tab_steam"),
    ("set_new_tab_greeting", "get_new_tab_greeting"),
    ("set_show_morning_brief", "get_show_morning_brief"),
    ("set_sync_enabled", "get_sync_enabled"),
    ("set_inline_translate_ack", "get_inline_translate_ack"),
    ("set_browser_data_saver", "get_browser_data_saver"),
    ("set_disable_webgl", "get_disable_webgl"),
    ("set_webrtc_public_only", "get_webrtc_public_only"),
    ("set_adaptive_hibernation", "get_adaptive_hibernation"),
    ("set_web_spellcheck_enabled", "get_web_spellcheck_enabled"),
    ("set_block_third_party_cookies", "get_block_third_party_cookies"),
    ("set_strip_client_hints", "get_strip_client_hints"),
    ("set_chrome_compat_shim", "get_chrome_compat_shim"),
    ("set_mobile_bridge_enabled", "get_mobile_bridge_enabled"),
    ("set_mobile_bridge_tls", "get_mobile_bridge_tls"),
    ("set_mobile_bridge_lan", "get_mobile_bridge_lan"),
    ("set_show_neural_notes_graph", "get_show_neural_notes_graph"),
    ("set_page_monitor_direct", "get_page_monitor_direct"),
    ("set_auto_connect_vpn", "get_auto_connect_vpn"),
    ("set_auto_theme", "get_auto_theme"),
]

_BOOL_VALUES = [True, False, 1, 0, "yes", "", None, 2.5]


@pytest.mark.parametrize(
    "setter_name,getter_name,value",
    [(s, g, v) for s, g in _BOOL_PAIRS for v in _BOOL_VALUES],
)
def test_mass_bool_pref_roundtrip(tmp_path, setter_name, getter_name, value):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    setter = getattr(prefs, setter_name)
    getter = getattr(prefs, getter_name)
    setter(base, value)
    assert getter(base) is bool(value)


@pytest.mark.parametrize(
    "setter_name,getter_name,values,expected",
    [
        (
            "save_hibernate_seconds",
            "get_hibernate_seconds",
            [0, 30, 300, 3600, -5, "600", None],
            lambda v: int(v or 0),
        ),
        (
            "set_max_live_tabs",
            "get_max_live_tabs",
            [-5, 0, 1, 6, 32, 33, 999, "abc", None],
            lambda v: 6 if v == "abc" or v is None else max(1, min(32, v)),
        ),
        (
            "set_study_reminder_minutes",
            "get_study_reminder_minutes",
            [-1, 0, 1, 120, 480, 481, "abc", None],
            lambda v: 120 if v == "abc" or v is None else max(0, min(480, v)),
        ),
    ],
)
def test_mass_numeric_pref_roundtrip(tmp_path, setter_name, getter_name, values, expected):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    setter = getattr(prefs, setter_name)
    getter = getattr(prefs, getter_name)
    for value in values:
        setter(base, value)
        result = getter(base)
        assert isinstance(result, int)
        assert result == expected(value), (value, result)


@pytest.mark.parametrize("engine", list(prefs.SEARCH_ENGINES))
def test_mass_search_engine_roundtrip_and_home(tmp_path, engine):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.set_search_engine(base, engine)
    assert prefs.get_search_engine(base) == engine
    assert prefs.search_engine_home_url(engine).startswith("https://")
    assert "{q}" in prefs.search_engine_search_template(engine)


@pytest.mark.parametrize("name", ["", "Bing ", "bing", "Yandex", None, 123, "<script>"])
def test_mass_invalid_search_engine_falls_back(tmp_path, name):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.set_search_engine(base, name)
    assert prefs.get_search_engine(base) == prefs.DEFAULT_SEARCH_ENGINE


@pytest.mark.parametrize("engine", list(prefs.SEARCH_ENGINES))
@pytest.mark.parametrize(
    "query",
    ["", "hello world", "a+b&c=d", "ứng dụng 日本語", "https://example.com/?x=1", "x" * 300],
)
def test_mass_search_query_is_url_encoded(tmp_path, engine, query):
    url = prefs.search_engine_query_url(engine, query)
    assert url.startswith(prefs.search_engine_search_template(engine).split("?")[0])
    assert "{" not in url
    assert urllib.parse.quote_plus(str(query or "")) in url


@pytest.mark.parametrize("accent", list(theme_data.ACCENTS) + ["#336699", "#abcdef"])
def test_mass_accent_roundtrip(tmp_path, accent):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.set_accent(base, accent)
    assert prefs.get_accent(base) == accent


@pytest.mark.parametrize("accent", ["", "unknown", "#12345", "#GGGGGG", None, 12])
def test_mass_invalid_accent_falls_back(tmp_path, accent):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.set_accent(base, accent)
    assert prefs.get_accent(base) == theme_data.DEFAULT_ACCENT


@pytest.mark.parametrize("theme", list(theme_data.PALETTES))
def test_mass_shell_theme_roundtrip(tmp_path, theme):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.set_shell_theme(base, theme)
    assert prefs.get_shell_theme(base) == theme


@pytest.mark.parametrize("theme", ["", "nope", None, 42, "Minimal"])
def test_mass_invalid_shell_theme_falls_back(tmp_path, theme):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.set_shell_theme(base, theme)
    assert prefs.get_shell_theme(base) == theme_data.DEFAULT_THEME


_HOSTS = ["example.com", "www.example.com", "sub.domain.example.org", "localhost", "127.0.0.1", "EXAMPLE.COM"]
_FACTORS = [None, 0, -1, 0.5, 1.0, 1.25, 1.3333, 3.0, 10]


@pytest.mark.parametrize("host,factor", [(h, f) for h in _HOSTS for f in _FACTORS])
def test_mass_site_zoom_roundtrip(tmp_path, host, factor):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.set_site_zoom(base, host, factor)
    result = prefs.get_site_zoom(base, host)
    if factor is None or factor <= 0:
        assert result is None
    else:
        assert result == round(float(factor), 2)


@pytest.mark.parametrize("host", ["", "   ", None])
def test_mass_site_zoom_ignores_empty_host(tmp_path, host):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.set_site_zoom(base, host, 1.5)
    assert prefs.get_site_zoom_map(base) == {}


_POLICY_ORIGINS = [
    "https://example.com",
    "https://sub.example.com",
    "http://localhost:3000",
    "https://accounts.google.com",
    "https://camera.test",
    "file://",
    "",
    "https://EXAMPLE.com",
]
_PERMISSION_FEATURES = ["notifications", "geolocation", "camera", "microphone", "clipboard", "unknown-feature"]
_POLICY_VALUES = ["allow", "deny", "ask", ""]


@pytest.mark.parametrize(
    "origin,feature,policy",
    [(o, f, p) for o in _POLICY_ORIGINS for f in _PERMISSION_FEATURES for p in _POLICY_VALUES],
)
def test_mass_permission_matrix_roundtrip(tmp_path, origin, feature, policy):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.set_permission(base, origin, feature, policy)
    assert prefs.get_permission(base, origin, feature) == policy
    assert prefs.get_permission(base, origin, "missing") is None


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("en-US,en;q=0.9", "en-US,en;q=0.9"),
        ("vi", "vi"),
        ("fr-CA,fr;q=0.8,en;q=0.5", "fr-CA,fr;q=0.8,en;q=0.5"),
        ("", prefs.DEFAULT_ACCEPT_LANGUAGE),
        ("en\r\nX-Evil: 1", prefs.DEFAULT_ACCEPT_LANGUAGE),
        ("<script>", prefs.DEFAULT_ACCEPT_LANGUAGE),
        ("a" * 500, prefs.DEFAULT_ACCEPT_LANGUAGE),
        (None, prefs.DEFAULT_ACCEPT_LANGUAGE),
        ("*", "*"),
        ("en;q=abc", "en"),
        ("en;q=2", "en;q=2"),
        ("zh-Hans-CN", "zh-Hans-CN"),
        ("pt_BR", prefs.DEFAULT_ACCEPT_LANGUAGE),
        ("en, en;q=0.5", "en,en;q=0.5"),
        ("123", "123"),
    ],
)
def test_mass_accept_language_is_header_safe(tmp_path, raw, expected):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.set_accept_language(base, raw)
    assert prefs.get_accept_language(base) == expected


@pytest.mark.parametrize("salt,digest,rounds", [("", "", 0), ("abc", "def", 1000), ("x" * 64, "y" * 64, 200000)])
def test_mass_passcode_record_roundtrip(tmp_path, salt, digest, rounds):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.set_passcode_record(base, salt, digest, rounds)
    assert prefs.get_passcode_record(base) == (salt, digest, rounds)


@pytest.mark.parametrize(
    "site",
    [
        {"url": "https://example.com/", "title": "Example"},
        {"url": "https://example.org/a", "title": "A"},
        {"url": "http://localhost:3000/", "title": ""},
    ],
)
def test_mass_personal_sites_roundtrip(tmp_path, site):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.save_personal_sites(base, [site])
    assert prefs.get_personal_sites(base) == [site]
    prefs.add_personal_site(base, site["url"], site["title"])
    assert len(prefs.get_personal_sites(base)) == 1
    prefs.remove_personal_site(base, site["url"])
    assert prefs.get_personal_sites(base) == []


# --------------------------------------------------------------------------- #
# Theme matrix: all themes x all accents
# --------------------------------------------------------------------------- #

_THEME_NAMES = list(theme_data.PALETTES)
_ACCENT_NAMES = list(theme_data.ACCENTS)


@pytest.mark.parametrize("mode", _THEME_NAMES)
@pytest.mark.parametrize("accent", _ACCENT_NAMES)
def test_mass_palette_tokens_readable_for_every_theme_accent(mode, accent):
    tokens = theme_data.palette_tokens(mode, accent)
    assert tokens["MAIN_BG"].startswith("#")
    assert theme_data.contrast_ratio(tokens["TEXT"], tokens["MAIN_BG"]) >= 4.5
    assert theme_data.contrast_ratio(tokens["TEXT_MUTED"], tokens["MAIN_BG"]) >= 4.5
    assert theme_data.contrast_ratio(tokens["TEXT_ON_ACCENT"], tokens["ACCENT"]) >= 4.5
    assert tokens["SURFACE"] == tokens["CARD_BG"]
    assert tokens["ON_WARM"] in ("#171a1c", "#ffffff")


@pytest.mark.parametrize("mode", _THEME_NAMES)
@pytest.mark.parametrize(
    "func_name",
    ["theme_display_name", "theme_group", "theme_mood", "theme_title", "theme_tagline"],
)
def test_mass_theme_metadata_is_non_empty(mode, func_name):
    value = getattr(theme_data, func_name)(mode)
    assert isinstance(value, str) and value.strip()


@pytest.mark.parametrize("mode", _THEME_NAMES)
@pytest.mark.parametrize("dark", [True, False])
def test_mass_theme_variant_and_night_flag(mode, dark):
    variant = theme_data.theme_variant(mode, dark)
    assert variant in theme_data.PALETTES
    assert isinstance(theme_data.is_night_theme(mode), bool)
    assert isinstance(theme_data.theme_is_flat(mode), bool)


@pytest.mark.parametrize("foreground", ["#000000", "#ffffff", "#336699", "#f7edd9"])
@pytest.mark.parametrize("background", ["#000000", "#ffffff", "#1f1810", "#fbf7ef"])
def test_mass_contrast_ratio_symmetric_and_bounded(foreground, background):
    first = theme_data.contrast_ratio(foreground, background)
    second = theme_data.contrast_ratio(background, foreground)
    assert 1.0 <= first <= 21.0
    assert abs(first - second) < 0.02


# --------------------------------------------------------------------------- #
# Userscript URL pattern matching matrix
# --------------------------------------------------------------------------- #

_MASS_URLS = [
    "https://example.com/",
    "https://example.com/a",
    "https://example.com/a/b/c?x=1#frag",
    "https://www.example.com/a",
    "https://sub.example.com/a",
    "https://deep.sub.example.com/a/b",
    "http://example.com/plain",
    "http://www.example.com/plain",
    "https://example.org/",
    "https://notexample.com/a",
    "https://example.com.evil.test/a",
    "https://evil-example.com/a",
    "file:///C:/temp/page.html",
    "about:blank",
    "ftp://example.com/file",
    "https://EXAMPLE.COM/Path",
    "https://example.com:8443/a",
    "https://example.com/a%20b",
    "ws://example.com/socket",
    "",
    "not a url",
    "https://example.com//double",
    "https://example.com/a?x=https://other.test/",
    "https://example.com/A/B",
]

_MASS_PATTERNS = [
    "*://*/*",
    "https://example.com/*",
    "https://example.com/a*",
    "https://example.com/a",
    "https://www.example.com/*",
    "https://*.example.com/*",
    "http://example.com/*",
    "http://*.example.com/*",
    "https://example.org/*",
    "https://*.example.org/*",
    "https://evil-example.com/*",
    "*://example.com/a/*",
    "*://example.com/*/c",
    "https://example.com/*/c",
    "https://example.com/a%20b",
    "ftp://*.example.com/*",
]


def _ref_matches(url: str, pattern: str) -> bool:
    scheme, rest = pattern.split("://", 1)
    parsed = urllib.parse.urlparse(url or "")
    url_scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    path = parsed.path or "/"
    if scheme != "*" and url_scheme and url_scheme != scheme.lower():
        return False
    if "/" in rest:
        pattern_host, pattern_path = rest.split("/", 1)
        pattern_path = "/" + pattern_path
    else:
        pattern_host, pattern_path = rest, "/*"
    if pattern_host != "*":
        if pattern_host.startswith("*."):
            base = pattern_host[2:].lower()
            if not (host == base or host.endswith("." + base)):
                return False
        elif host != pattern_host.lower():
            return False
    import fnmatch

    return fnmatch.fnmatchcase(path, pattern_path)


@pytest.mark.parametrize("url", _MASS_URLS)
@pytest.mark.parametrize("pattern", _MASS_PATTERNS)
def test_mass_userscript_url_pattern_matrix(url, pattern):
    result = userscript_header.url_matches_pattern(url, pattern)
    assert isinstance(result, bool)
    assert result is _ref_matches(url, pattern), (url, pattern, result)


@pytest.mark.parametrize(
    "pattern,valid",
    [
        ("*://*/*", True),
        ("https://example.com/*", True),
        ("http://example.com/path", True),
        ("https://*.example.com/*", True),
        ("https://example.com:8443/*", False),
        ("https://example.com/a?b*", True),
        ("https://example.com/", True),
        ("", False),
        (" ", False),
        ("example.com", False),
        ("https://", False),
        ("https:///path", False),
        ("https://exa mple.com/*", False),
        ("ftp://example.com/*", True),
        ("*://*/a", True),
        ("https://*.example.com", True),
        ("https://example.com/a b", False),
        ("https://[::1]/*", True),
        ("https://*.com/*", True),
        ("https://*./*", False),
        ("://example.com/*", False),
        ("https://example..com/*", True),
        (123, False),
        (None, False),
        (b"https://example.com/*", False),
    ],
)
def test_mass_validate_match_pattern_matrix(pattern, valid):
    error = userscript_header.validate_match_pattern(pattern)
    assert (error == "") is valid, (pattern, error)


_HEADER_BODIES = [
    ("// ==UserScript==\n// @name A\n// @match https://example.com/*\n// ==/UserScript==\nvar a;", True, [], "isolated"),
    ("// ==UserScript==\n// @name A\n// @grant none\n// @match *://*/*\n// ==/UserScript==\nvar a;", True, [], "main"),
    ("// ==UserScript==\n// @name A\n// @mei-world main\n// ==/UserScript==\nvar a;", True, [], "main"),
    ("// ==UserScript==\n// @name A\n// @mei-world isolated\n// ==/UserScript==\nvar a;", True, [], "isolated"),
    ("// ==UserScript==\n// @name A\n// @world main\n// ==/UserScript==\nvar a;", True, [], "main"),
    ("// ==UserScript==\n// @name A\n// ==/UserScript==\nvar a;", True, [], "isolated"),
    ("var a = 1;", True, [], "main"),
    ("", False, [], "main"),
    ("   \n\t", False, [], "isolated"),
    ("// ==UserScript==", False, [], "isolated"),
    ("// ==UserScript==\n// @name A\nvar a;", False, ["Unclosed"], "isolated"),
    ("// ==UserScript==\n// @mei-world nope\n// ==/UserScript==", False, ["must be 'isolated' or 'main'"], "isolated"),
    ("// ==UserScript==\n// @name A\n// @match bad\n// ==/UserScript==", False, ["Invalid pattern"], "isolated"),
    ("// ==UserScript==\n// @name A\n// @run-at weird\n// ==/UserScript==", True, ["Unsupported @run-at"], "isolated"),
    ("// ==UserScript==\n// @name A\n// @grant GM_setValue\n// ==/UserScript==", True, ["GM_* APIs"], "isolated"),
    ("// ==UserScript==\n// @name A\n// @require https://x.test/a.js\n// ==/UserScript==", True, ["@require"], "isolated"),
    ("// ==UserScript==\n// ==/UserScript==", True, ["No @name"], "isolated"),
    ("// ==UserScript==\n// @name First\n// @name Second\n// ==/UserScript==", True, [], "isolated"),
    ("// ==UserScript==\n// @name A\n// @grant none\n// @grant GM_xmlhttpRequest\n// ==/UserScript==", True, [], "isolated"),
    ("// ==UserScript==\n// @name A\n// @match *://*/*\n// @exclude https://bank.test/*\n// ==/UserScript==", True, [], "isolated"),
    ("// ==UserScript==\n// @name A\n// @version 1.2.3\n// @namespace ns\n// @description d\n// ==/UserScript==", True, [], "isolated"),
    ("// prefix\n// ==UserScript==\n// @name A\n// ==/UserScript==\n// suffix", True, [], "isolated"),
]


@pytest.mark.parametrize("source,no_errors,needles,world", _HEADER_BODIES)
def test_mass_userscript_metadata_matrix(source, no_errors, needles, world):
    details = userscript_header.parse_user_script_details(source)
    assert (not details["errors"]) is no_errors, (source[:60], details["errors"])
    combined = " ".join(details["warnings"] + details["errors"])
    for needle in needles:
        assert needle in combined
    assert details["world"] == world
    matches, excludes, _name = userscript_header.parse_user_script_metadata(source)
    assert isinstance(matches, list) and isinstance(excludes, list)


# --------------------------------------------------------------------------- #
# Safe HTTP validators
# --------------------------------------------------------------------------- #

_NORMALIZE_CASES = [
    ("https://example.com", "https://example.com/"),
    ("https://example.com/", "https://example.com/"),
    ("https://example.com/a/b?x=1#frag", "https://example.com/a/b?x=1"),
    ("https://EXAMPLE.COM/Path", "https://example.com/Path"),
    ("http://example.com:80/a", "http://example.com/a"),
    ("https://example.com:443/a", "https://example.com/a"),
    ("https://example.com:8443/a", "https://example.com:8443/a"),
    ("http://example.com:8080/", "http://example.com:8080/"),
    ("https://example.com./a", "https://example.com/a"),
    ("https://xn--bcher-kva.example/", "https://xn--bcher-kva.example/"),
    ("https://bücher.example/", "https://xn--bcher-kva.example/"),
    ("https://[::1]/x", "https://[::1]/x"),
    ("https://127.0.0.1/x", "https://127.0.0.1/x"),
    ("  https://example.com/a  ", "https://example.com/a"),
]


@pytest.mark.parametrize("raw,expected", _NORMALIZE_CASES)
def test_mass_safe_http_normalize_accepts(raw, expected):
    assert safe_http.normalize_http_url(raw) == expected


_UNSAFE_URLS = [
    "",
    "   ",
    "example.com",
    "ftp://example.com/",
    "file:///C:/x",
    "javascript:alert(1)",
    "data:text/html,y",
    "https://",
    "https:///path",
    "https://user:pass@example.com/",
    "https://user@example.com/",
    "https://example.com/a b",
    "https://example.com/a\nb",
    "https://example.com/a\x00b",
    "https://example.com:0/",
    "https://example.com:99999/",
    "https://exa mple.com/",
    "http://",
    "https://example.com/" + "a" * 5000,
]


@pytest.mark.parametrize("raw", _UNSAFE_URLS)
def test_mass_safe_http_normalize_refuses(raw):
    with pytest.raises(safe_http.UnsafeUrl):
        safe_http.normalize_http_url(raw)


_PUBLIC_IPS = ["8.8.8.8", "1.1.1.1", "93.184.216.34", "2606:4700:4700::1111"]
_PRIVATE_IPS = [
    "127.0.0.1",
    "10.0.0.1",
    "172.16.0.1",
    "192.168.1.1",
    "169.254.169.254",
    "0.0.0.0",
    "::1",
    "fe80::1",
    "fc00::1",
    "::ffff:127.0.0.1",
    "224.0.0.1",
    "100.64.0.1",
    "not-an-ip",
    "",
    None,
    123,
]


@pytest.mark.parametrize("address", _PUBLIC_IPS + _PRIVATE_IPS)
def test_mass_is_public_address_matrix(address):
    assert safe_http.is_public_address(address) is (address in _PUBLIC_IPS)


_REDIRECT_CASES = [
    ("https://example.com/a", "/b", "https://example.com/b"),
    ("https://example.com/a", "b", "https://example.com/b"),
    ("https://example.com/a/b", "../c", "https://example.com/c"),
    ("https://example.com/a", "https://other.test/x", "https://other.test/x"),
    ("https://example.com/a", "http://other.test/x", None),
    ("http://example.com/a", "https://other.test/x", "https://other.test/x"),
    ("http://example.com/a", "http://other.test/x", "http://other.test/x"),
    ("https://example.com/a", "", None),
    ("https://example.com/a", "javascript:alert(1)", None),
    ("https://example.com/a", "file:///C:/x", None),
    ("https://example.com/a", "//other.test/x", "https://other.test/x"),
    ("https://example.com/a", "?q=1", "https://example.com/a?q=1"),
]


@pytest.mark.parametrize("current,location,expected", _REDIRECT_CASES)
def test_mass_redirect_target_matrix(current, location, expected):
    if expected is None:
        with pytest.raises(safe_http.SafeHttpError):
            safe_http.redirect_target(current, location)
    else:
        assert safe_http.redirect_target(current, location) == expected


@pytest.mark.parametrize(
    "host,answers,expected_count",
    [
        ("example.com", ["93.184.216.34"], 1),
        ("example.com", ["93.184.216.34", "1.1.1.1"], 2),
        ("example.com", ["127.0.0.1"], 0),
        ("example.com", ["93.184.216.34", "10.0.0.1"], 0),
        ("example.com", [], 0),
        ("8.8.8.8", [], 1),
        ("127.0.0.1", [], 0),
        ("example.com", ["not-ip"], 0),
        ("example.com", ["::ffff:10.0.0.1"], 0),
        ("example.com", ["2606:4700:4700::1111"], 1),
    ],
)
def test_mass_resolve_public_addresses_matrix(host, answers, expected_count):
    calls = []

    def resolver(name, port):
        calls.append((name, port))
        return answers

    if expected_count:
        result = safe_http.resolve_public_addresses(host, 443, resolver=resolver)
        assert len(result) == expected_count
    else:
        with pytest.raises(safe_http.UnsafeDestination):
            safe_http.resolve_public_addresses(host, 443, resolver=resolver)


# --------------------------------------------------------------------------- #
# Adblock grammar / DNR matching matrix
# --------------------------------------------------------------------------- #

_FILTER_LINES = [
    "||ads.example.com^",
    "||ads.example.com",
    "ads.example.com",
    "@@||ads.example.com^",
    "||ads.example.com^$third-party",
    "||ads.example.com^$first-party",
    "||ads.example.com^$script,image",
    "||ads.example.com^$domain=example.org|~sub.example.org",
    "||ads.example.com^$match-case",
    "||ads.example.com^$important",
    "||ads.example.com^$badfilter",
    "||ads.example.com/ad/*",
    "|https://ads.example.com/",
    "/banner[0-9]+/",
    "||ads.example.com^$removeparam=utm_source",
    "||ads.example.com^$csp=script-src 'none'",
    "||ads.example.com^$redirect=noop.js",
    "##.ad-banner",
    "example.com##.ad",
    "@@||example.com^$third-party",
    "! comment",
    "[Adblock Plus 2.0]",
    "",
    "   ",
    "||",
    "|",
    "||*^",
    "||ads.example.com^$unknown",
    "||ads.example.com^$~third-party",
    "||ads.example.com^$domain=bad_domain",
]


@pytest.mark.parametrize("line", _FILTER_LINES)
def test_mass_parse_filter_rule_is_total(line):
    parsed = adblock._parse_filter_rule(line)
    assert parsed is None or isinstance(parsed, dict)
    if parsed is not None:
        assert parsed["kind"] in ("block", "allow")


_OPTION_CASES = [
    ("", True, {}),
    ("third-party", True, {"party": "third"}),
    ("3p", True, {"party": "third"}),
    ("first-party", True, {"party": "first"}),
    ("1p", True, {"party": "first"}),
    ("~third-party", False, {}),
    ("domain=example.com", True, {"domains": ["example.com"]}),
    ("domain=example.com|~sub.example.com", True, {"domains": ["example.com"], "exclude_domains": ["sub.example.com"]}),
    ("domain=bad_domain", False, {}),
    ("script,image,stylesheet", True, {}),
    ("match-case", True, {"match_case": True}),
    ("important", True, {"important": True}),
    ("badfilter", True, {"badfilter": True}),
    ("removeparam=utm_source", True, {"removeparam": "utm_source"}),
    ("removeparam=bad key", False, {}),
    ("csp=script-src 'none'", False, {}),
    ("redirect=noop.js", False, {}),
    ("unknown-option", False, {}),
    ("~script", False, {}),
    ("domain=", True, {}),
    ("script,unknown", False, {}),
]


@pytest.mark.parametrize("raw,supported,subset", _OPTION_CASES)
def test_mass_parse_options_matrix(raw, supported, subset):
    options, ok = adblock._parse_options(raw)
    assert ok is supported
    for key, value in subset.items():
        assert options.get(key) == value


_DOMAIN_HOSTS = ["example.com", "sub.example.com", "a.b.example.com", "example.org", "notexample.com", "example.com.evil.test", "EXAMPLE.COM", "", "localhost"]
_DOMAIN_LISTS = [
    {"example.com"},
    {"example.org"},
    {"sub.example.com"},
    {"example.com", "example.org"},
    {"com"},
    set(),
]


@pytest.mark.parametrize("host,domains", [(h, d) for h in _DOMAIN_HOSTS for d in _DOMAIN_LISTS])
def test_mass_matches_domain_matrix(host, domains):
    result = adblock._matches_domain(host, domains)
    lowered = host.lower()
    expected = bool(lowered and any(lowered == d or lowered.endswith("." + d) for d in domains))
    assert result is expected


_DNR_RULES = [
    ({"id": "1", "action": "block", "url_filter": "||ads.example.com^", "priority": 1}, [
        "https://ads.example.com/a.js", "http://ads.example.com/", "https://sub.ads.example.com/x",
    ], ["https://example.com/ads.js", "https://notads.example.com/"]),
    ({"id": "2", "action": "allow", "url_filter": "||example.com/ok^", "resource_types": ["script"]}, [
        "https://example.com/ok", "https://example.com/ok?x=1",
    ], ["https://example.com/okay", "https://example.com/bad", "https://example.com/ok"]),
    ({"id": "3", "action": "block", "url_filter": "*", "request_domains": ["tracker.test"]}, [
        "https://tracker.test/x", "http://sub.tracker.test/y",
    ], ["https://other.test/x"]),
    ({"id": "4", "action": "block", "regex_filter": "banner\\d+", "resource_types": ["image"]}, [
        "https://cdn.test/banner123.png", "https://cdn.test/a/banner9.jpg",
    ], ["https://cdn.test/banner.jpg", "https://cdn.test/x.jpg"]),
    ({"id": "5", "action": "block", "url_filter": "||ads.test^", "initiator_domains": ["news.test"]}, [
        "https://ads.test/x", "ftp://ads.test/x",
    ], ["https://ads.test/x"]),
    ({"id": "6", "action": "block", "url_filter": "||ads.test^", "request_methods": ["POST"]}, [
        "https://ads.test/x",
    ], ["https://ads.test/x"]),
    ({"id": "7", "action": "block", "url_filter": "|https://ads.test/", "excluded_resource_types": ["image"]}, [
        "https://ads.test/a", "https://ads.test/b",
    ], ["https://ads.test/a"]),
    ({"id": "8", "action": "block", "url_filter": "banner", "case_sensitive": True}, [
        "https://x.test/banner", "https://x.test/prefix/banner",
    ], ["https://x.test/Banner"]),
    ({"id": "9", "action": "block", "url_filter": "banner"}, [
        "https://x.test/banner", "https://x.test/Banner", "https://x.test/BANNER",
    ], ["https://x.test/other"]),
    ({"id": "10", "action": "block", "url_filter": "||ads.test/path|"}, [
        "https://ads.test/path", "https://sub.ads.test/path",
    ], ["https://ads.test/path2", "https://ads.test/path/x"]),
]


@pytest.mark.parametrize(
    "rule,url,expected",
    [
        (rule, url, url in matching)
        for rule, matching, _nonmatching in _DNR_RULES
        for url in matching + _nonmatching
    ],
)
def test_mass_dnr_rule_matching_matrix(rule, url, expected):
    compiled = adblock._compile_dnr_rule(rule)
    assert compiled is not None
    parsed = urllib.parse.urlsplit(url)
    declared = rule.get("resource_types") or []
    if declared:
        resource_type = declared[0]
    else:
        resource_type = "script" if url.endswith(".js") else ("image" if url.endswith((".png", ".jpg")) else "other")
    method = "POST" if rule.get("request_methods") else "GET"
    result = adblock._dnr_rule_matches(
        compiled, url, parsed.hostname or "", "news.test", resource_type, method
    )
    assert result is expected, (rule["id"], url)


# --------------------------------------------------------------------------- #
# Other pure service helpers
# --------------------------------------------------------------------------- #

_REMEMBERABLE = [
    ("https://example.com/a", True),
    ("http://example.com/a", True),
    ("http://localhost:3000/x", True),
    ("https://example.com/", True),
    ("https://www.example.com/a", True),
    ("https://accounts.google.com/x", True),
    ("https://bank.com/account", True),
    ("https://example.com/login?token=1", False),
    ("https://example.com/login", False),
    ("https://example.com/auth/callback", False),
    ("https://example.com/?code=abc", False),
    ("https://example.com/?access_token=x", False),
    ("https://user:pass@example.com/", False),
    ("file:///C:/x", False),
    ("javascript:alert(1)", False),
    ("chrome://settings", False),
    ("about:blank", False),
    ("ftp://x.com", False),
    ("", False),
    ("not a url", False),
    (None, False),
]


@pytest.mark.parametrize("url,expected", _REMEMBERABLE)
def test_mass_reading_memory_url_policy(url, expected):
    assert reading_memory_service.is_rememberable_url(url) is expected


@pytest.mark.parametrize(
    "url,canonical",
    [
        ("https://example.com/a", "https://example.com/a"),
        ("https://example.com", "https://example.com/"),
        ("https://example.com/a?utm_source=x&b=2", "https://example.com/a?b=2"),
        ("https://example.com/a?utm_medium=x&utm_campaign=y", "https://example.com/a"),
        ("https://example.com:443/a", "https://example.com/a"),
        ("https://example.com:8443/a#frag", "https://example.com:8443/a"),
        ("https://example.com/login", ""),
        ("notaurl", ""),
    ],
)
def test_mass_reading_memory_canonical_url(url, canonical):
    assert reading_memory_service._canonical_url(url) == canonical


_PASSWORD_URLS = [
    "https://example.com/",
    "https://example.com/login",
    "https://example.com:8443/path",
    "http://example.com/path",
    "https://user:pass@example.com/",
    "javascript:alert(1)",
    "chrome://settings",
    "https://EXAMPLE.com:443",
    "file:///C:/x",
    "https://sub.example.com/",
    "",
]


@pytest.mark.parametrize("url", _PASSWORD_URLS)
def test_mass_password_manager_url_helpers(url):
    origin = password_manager._normalize_origin(url)
    allowed = password_manager.autofill_allowed(url)
    assert isinstance(origin, str)
    assert isinstance(allowed, bool)
    if allowed:
        assert origin.startswith("https://")
    assert password_manager.same_origin(url, url) is bool(origin)


@pytest.mark.parametrize(
    "a,b,expected",
    [
        ("https://example.com/a", "https://example.com/b", True),
        ("https://example.com:443/a", "https://example.com/b", True),
        ("https://example.com/a", "https://sub.example.com/a", False),
        ("http://example.com/a", "https://example.com/a", False),
        ("https://example.com/a", "https://example.com:8443/a", False),
        ("notaurl", "notaurl", True),
    ],
)
def test_mass_password_same_origin_matrix(a, b, expected):
    assert password_manager.same_origin(a, b) is expected


_MONITOR_URLS = [
    ("https://example.com/", "https://example.com/"),
    ("http://example.com/", "http://example.com/"),
    ("https://example.com:443/", "https://example.com/"),
    ("https://example.com/path?x=1#f", "https://example.com/path?x=1"),
    ("example.com", "https://example.com/"),
    ("EXAMPLE.com/Path", "https://example.com/Path"),
    ("javascript:alert(1)", None),
    ("http://127.0.0.1/x", None),
    ("https://localhost/x", None),
    ("file:///c:/x", None),
    ("", None),
]


@pytest.mark.parametrize("raw,expected", _MONITOR_URLS)
def test_mass_page_monitor_normalize_url(raw, expected):
    if expected is None:
        with pytest.raises(page_monitor.MonitorError):
            page_monitor.normalize_url(raw)
    else:
        assert page_monitor.normalize_url(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("example.com", "example.com"),
        ("*.example.com", "example.com"),
        ("https://example.com/x", "example.com"),
        ("HTTP://Example.COM/", "example.com"),
        ("", ""),
        ("*", "*"),
        ("bad domain", ""),
        ("sub.example.com", "sub.example.com"),
        ("example.com/path", "example.com"),
        ("http://user@example.com", "example.com"),
        (None, ""),
        (123, "123"),
    ],
)
def test_mass_agent_domain_clean(raw, expected):
    assert browser_agent_service._clean_domain(raw) == expected


@pytest.mark.parametrize(
    "setter,getter,values,expected",
    [
        ("save_hibernate_seconds", "get_hibernate_seconds", [0, 1, 300, 99999], lambda v: int(v or 0)),
    ],
)
def test_mass_numeric_pref_matrix_placeholder(tmp_path, setter, getter, values, expected):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    for value in values:
        getattr(prefs, setter)(base, value)
        assert getattr(prefs, getter)(base) == expected(value)


@pytest.mark.parametrize("value", [0, 1, -1, 1_700_000_000, 2**31 - 1, None, "", "abc", "1700000000", 10**20, [], {}])
def test_mass_format_ts_total(value):
    assert isinstance(time_utils.format_ts(value), str)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/",
        "http://example.com/",
        "https://github.com/a/b/releases/download/v1/Mei.exe",
        "https://evil.test/Mei.exe",
        "file:///C:/x/Mei.exe",
        "https://x.test/Mei.exe?token=secret&x=1",
        "notaurl",
        "",
    ],
)
def test_mass_update_url_helpers_are_safe(url):
    assert isinstance(update_service.redact_url(url), str)
    assert "secret" not in update_service.redact_url(url)
    assert isinstance(update_service.asset_name(url), str)
    assert isinstance(update_service.asset_is_ours(url), bool)
    assert isinstance(update_service.local_source(url), str)


@pytest.mark.parametrize(
    "raw,valid",
    [
        ("1.2.3.4", True), ("0.0.0.0", True), ("999.999.999.999", True),
        ("1.2.3", False), ("1.2.3.4.5", False), ("v1.2.3.4", False),
        ("", False), (None, False), (123, False), ("1.2.3.x", False),
    ],
)
def test_mass_update_version_parser_matrix(raw, valid):
    if valid:
        assert update_service.parse_version(raw) == tuple(int(p) for p in raw.split("."))
    else:
        with pytest.raises(ValueError):
            update_service.parse_version(raw)


@pytest.mark.parametrize(
    "raw",
    ["en", "EN-us", "vi", "zh-CN", "bad lang!", "", None, "pt_BR", "es-419", "a" * 50, 12],
)
def test_mass_translation_language_clean(raw):
    result = translation_service._clean_language(raw, "en")
    assert isinstance(result, str) and len(result) <= 16


@pytest.mark.parametrize(
    "raw",
    ["a.js", "../evil.js", "CON.js", "a b.js", "", "x" * 300 + ".js", "tên.js", "a/b.js", "a\\b.js", "..", ".hidden"],
)
def test_mass_userscript_sanitize_filename(raw):
    result = userscript_service.sanitize_filename(raw)
    assert result and "/" not in result and "\\" not in result
    assert result not in (".", "..")


@pytest.mark.parametrize(
    "text,valid",
    [
        ("", False), ("   ", False), ("var x = 1;", True),
        ("// ==UserScript==", False),
        ("// ==UserScript==\n// @name X\n// ==/UserScript==\nvar a = 1;", True),
        ("// ==UserScript==\n// @mei-world bad\n// ==/UserScript==", False),
    ],
)
def test_mass_userscript_validate_source(text, valid):
    if valid:
        details = userscript_service.validate_source(text)
        assert isinstance(details, dict)
    else:
        with pytest.raises(ValueError):
            userscript_service.validate_source(text)


@pytest.mark.parametrize(
    "clock,expected",
    [
        ("07:30", "07:30"), ("00:00", "00:00"), ("23:59", "23:59"),
        ("7:30", "07:30"), ("24:00", "07:30"), ("12:60", "07:30"),
        ("", "07:30"), ("abc", "07:30"), (None, "07:30"), ("-1:00", "07:30"),
    ],
)
def test_mass_routine_time_validation(clock, expected):
    assert routines_service._normal_time(clock) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "https://sync.example.com",
        "https://sync.example.com/api",
        "http://sync.example.com",
        "http://127.0.0.1:9000",
        "http://localhost:9000",
        "https://user:pass@sync.example.com",
        "javascript:alert(1)",
        "ftp://example.com",
        "",
        "notaurl",
        "https://example.com/" + "a" * 5000,
    ],
)
def test_mass_sync_endpoint_validation(raw):
    base, error = sync_service.validate_endpoint(raw)
    assert isinstance(base, str) and isinstance(error, str)
    assert bool(base) != bool(error)
    assert isinstance(sync_service.endpoint_warning(raw), str)


@pytest.mark.parametrize(
    "value",
    [
        {"url": "https://Example.com/a", "title": " T ", "text": " hello ", "color": "red", "kind": "highlight", "tags": ["a", " A ", ""]},
        {"url": "javascript:alert(1)", "text": "x"},
        {"url": "https://example.com", "text": ""},
        {"url": "file:///C:/x", "text": "y", "color": "blue", "kind": "pdf"},
        {"url": "https://example.com", "text": "z", "tags": "a,b,c", "page": "3"},
        {"url": "https://example.com", "text": "q", "page": "bad"},
        "junk",
        None,
        123,
    ],
)
def test_mass_highlight_normalize_matrix(value):
    result = highlight_service.normalize_highlight(value)
    if isinstance(value, dict) and str(value.get("text") or "").strip():
        assert isinstance(result, dict)
        assert result["url"] == "" or result["url"].startswith(("http://", "https://", "file://"))
        assert result["kind"] in highlight_service.KINDS
        assert result["color"] in highlight_service.COLORS
        assert isinstance(result["tags"], list)
    elif isinstance(value, dict):
        assert result is None
    else:
        assert result is None


_ICS_CASES = [
    ("BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Hello\nDTSTART:20260903T090000Z\nEND:VEVENT\nEND:VCALENDAR", ["Hello"]),
    ("BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:All Day\nDTSTART;VALUE=DATE:20260903\nEND:VEVENT\nEND:VCALENDAR", ["All Day"]),
    ("BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:No start\nEND:VEVENT\nEND:VCALENDAR", []),
    ("BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20260903T090000Z\nEND:VEVENT\nEND:VCALENDAR", []),
    ("", []),
    ("BEGIN:VEVENT\nSUMMARY:A\\, B\\; C\nDTSTART:20260903T090000Z\nEND:VEVENT", ["A\\, B\\; C"]),
]


@pytest.mark.parametrize("text,titles", _ICS_CASES)
def test_mass_ics_parse_matrix(text, titles):
    events = ics_service.parse_ics(text)
    assert [event["title"] for event in events] == titles


@pytest.mark.parametrize(
    "value,expected",
    [
        (0, 0), (1, 0), (-5, 0), (13300000000000000, 1_700_000_000),
        ("bad", 0), (None, 0), (True, 0), (2**70, 0),
    ],
)
def test_mass_chromium_time_conversion(value, expected):
    result = browser_import.chromium_time_to_unix(value)
    assert isinstance(result, int)
    if expected == 0:
        assert result == 0
    else:
        assert result > 1_000_000_000


@pytest.mark.parametrize(
    "csv_text,expected_count,raises",
    [
        ("name,url,username,password\n", 0, False),
        ("name,url,username,password\nExample,https://example.com,alice,secret\n", 1, False),
        ("name,url,username,password\nBad,notaurl,alice,secret\n", 0, False),
        ("not,a,csv\n", 0, True),
        ("", 0, False),
    ],
)
def test_mass_password_csv_parse_counts(csv_text, expected_count, raises):
    if raises:
        with pytest.raises(ValueError):
            browser_import.parse_password_csv_text(csv_text)
        return
    rows = browser_import.parse_password_csv_text(csv_text)
    assert isinstance(rows, list)
    assert len(rows) == expected_count


@pytest.mark.parametrize(
    "urls",
    [
        ["https://example.com/"],
        ["https://example.com/", "https://example.org/a"],
        ["javascript:alert(1)"],
        [],
    ],
)
def test_mass_extension_patterns_reexports(urls):
    from litebrowser.browser import extension_patterns

    for url in urls:
        assert isinstance(extension_patterns.url_matches_pattern(url, "*://*/*"), bool)
        assert isinstance(extension_patterns.parse_user_script_metadata("var x=1;")[0], list)


@pytest.mark.parametrize(
    "url,roots,allow,expected",
    [
        ("https://example.com/", [], False, local_content_policy.ALLOW),
        ("about:blank", [], False, local_content_policy.ALLOW),
        ("file:///C:/unknown/x.html", [], False, local_content_policy.BLOCK),
        ("file:///C:/unknown/x.html", [], True, local_content_policy.ALLOW),
        ("file://server/share/x.html", [], True, local_content_policy.BLOCK),
        ("file:///C:/root/x.html", ["C:/root"], False, local_content_policy.ALLOW),
        ("file:///C:/root2/x.html", ["C:/root"], False, local_content_policy.BLOCK),
        ("file:///C:/root2/x.html", ["C:/root"], True, local_content_policy.ALLOW),
        (123, [], False, local_content_policy.ALLOW),
        (None, [], False, local_content_policy.ALLOW),
    ],
)
def test_mass_navigation_decision_matrix(url, roots, allow, expected):
    assert local_content_policy.navigation_decision(url, roots, allow_untrusted=allow) == expected


@pytest.mark.parametrize(
    "host,expected",
    [
        ("accounts.google.com", True),
        ("sub.accounts.google.com", True),
        ("accounts.google.com.evil.test", False),
        ("accounts.youtube.com", True),
        ("gemini.google.com", True),
        ("chatgpt.com", True),
        ("auth.openai.com", True),
        ("claude.ai", True),
        ("login.microsoftonline.com", True),
        ("example.com", False),
        ("", False),
        (None, False),
        ("ACCOUNTS.GOOGLE.COM", True),
        ("accounts.google.com.", True),
    ],
)
def test_mass_sign_in_host_matrix(host, expected):
    assert engine_identity.is_sign_in_host(host) is expected


@pytest.mark.parametrize(
    "major,full,mei",
    [
        ("140", "140.0.7339.264", "1.3.4.0"),
        ("140", "", "1.3.4.0"),
        ("", "140.0.0.0", "1.3.4.0"),
        ("140", "141.0.0.0", "2.0.0.0"),
        (None, None, None),
    ],
)
def test_mass_client_hint_headers_matrix(major, full, mei):
    headers = engine_identity.client_hint_headers(major, full, mei)
    if not major:
        assert headers == {}
    else:
        assert all(isinstance(k, bytes) and isinstance(v, bytes) for k, v in headers.items())
        assert b"Mei" in headers[b"sec-ch-ua"]
        assert b"Google Chrome" not in headers[b"sec-ch-ua"]
        if not full or not str(full).startswith(str(major) + "."):
            assert headers[b"sec-ch-ua-full-version"] == f'"{major}.0.0.0"'.encode()


@pytest.mark.parametrize(
    "flags,expected_reason",
    [
        ((False, False, False), ""),
        ((True, False, False), hibernation_policy.REASON_AUDIBLE),
        ((False, True, False), hibernation_policy.REASON_DOWNLOAD),
        ((False, False, True), hibernation_policy.REASON_NAVIGATING),
        ((True, True, False), hibernation_policy.REASON_AUDIBLE),
        ((True, False, True), hibernation_policy.REASON_AUDIBLE),
        ((False, True, True), hibernation_policy.REASON_NAVIGATING),
        ((True, True, True), hibernation_policy.REASON_AUDIBLE),
    ],
)
def test_mass_hibernate_policy_flag_combos(flags, expected_reason):
    audio, download, form = flags
    state = hibernation_policy.TabState(
        is_audible=audio,
        has_active_download=download,
        is_navigating=form,
        ms_since_last_active=900_000,
    )
    assert hibernation_policy.hibernate_block_reason(state, 600) == expected_reason


@pytest.mark.parametrize(
    "base_limit,rss,expected",
    [
        (6, 0, 8), (6, 100, 8), (6, 449, 8), (6, 450, 6), (6, 674, 6),
        (6, 675, 5), (6, 899, 5), (6, 900, 4), (6, 1200, 4),
        (2, 1200, 2), (1, 1200, 2), (11, 100, 12), (11, 1200, 9),
        (90, 100, 90), (95, 1200, 95), (0, 100, 1), (6, None, 6),
    ],
)
def test_mass_adaptive_live_tab_limit_matrix(base_limit, rss, expected):
    assert hibernation_policy.adaptive_live_tab_limit(base_limit, rss) == expected
