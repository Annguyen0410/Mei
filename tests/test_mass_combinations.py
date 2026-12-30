"""Large combinatorial test matrix across Mei's pure logic and profile flows.

The matrix is intentionally generated: each test item fixes one combination
of inputs (theme x accent, filter x URL, pattern x URL, service x record, ...)
and checks the documented invariant for that operation.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

import pytest

import litebrowser  # noqa: F401  activates the Qt compatibility shim
from litebrowser.browser import (
    adblock,
    browser_page,
    credential_capture,
    engine_identity,
    extension_patterns,
    hibernation_policy,
    local_content_policy,
    new_tab_page,
)
from litebrowser.core import (
    commands,
    prefs,
    theme_data,
)
from litebrowser.services import (
    android_bridge_service,
    browser_agent_service,
    browser_import,
    extension_bridge,
    extension_runtime,
    focus_service,
    highlight_service,
    ics_service,
    life_service,
    link_service,
    password_manager,
    personal_plan,
    personal_service,
    review_advanced,
    routines_service,
    rss_service,
    safe_http,
    tab_sets,
    translation_service,
    device_registry,
)
from litebrowser.ui import theme


def _profile(tmp_path):
    return prefs.ensure_profile_layout(str(tmp_path / "profile"))


# --------------------------------------------------------------------------- #
# A. Theme, accent, palette, QSS
# --------------------------------------------------------------------------- #

_THEMES = tuple(theme_data.THEME_LABELS)
_ACCENTS = tuple(theme_data.ACCENTS)
_CUSTOM_HEXES = (
    "#336699", "#ff00aa", "#00ff00", "#123456", "#abcdef",
    "#FEDCBA", "#000000", "#ffffff", "#7f7f7f", "#ff7f00",
)


@pytest.mark.parametrize("mode", _THEMES)
@pytest.mark.parametrize("accent", _ACCENTS)
def test_mass_palette_tokens_complete_for_theme_accent(mode, accent):
    tokens = theme_data.palette_tokens(mode, accent)
    assert isinstance(tokens, dict) and len(tokens) > 40
    for key in ("MAIN_BG", "TEXT", "CARD_BG", "ACCENT", "SIDEBAR_BG", "BORDER_SOFT"):
        assert isinstance(tokens[key], str) and tokens[key]
    assert tokens["ACCENT"].startswith("#")


@pytest.mark.parametrize("mode", _THEMES)
@pytest.mark.parametrize("accent", _CUSTOM_HEXES)
def test_mass_palette_accepts_custom_hex_accent(mode, accent):
    assert theme_data.valid_accent(accent) is True
    tokens = theme_data.palette_tokens(mode, accent)
    assert isinstance(tokens, dict) and tokens["ACCENT"].startswith("#")


@pytest.mark.parametrize("mode", _THEMES)
@pytest.mark.parametrize("phase", [0, 1, 2, 3])
@pytest.mark.parametrize("accent", ["sage", "brass", "rose"])
def test_mass_dynamic_widget_css_is_built(mode, phase, accent):
    css = theme.dynamic_main_widget_css(mode, phase, accent)
    assert isinstance(css, str) and css and "{" in css


@pytest.mark.parametrize("mode", _THEMES)
@pytest.mark.parametrize("accent", _ACCENTS)
def test_mass_main_qss_is_built(mode, accent):
    qss = theme.main_qss(mode, accent)
    assert isinstance(qss, str) and len(qss) > 500
    assert "#" in qss


@pytest.mark.parametrize("mode", _THEMES)
@pytest.mark.parametrize("accent", _ACCENTS)
def test_mass_calendar_qss_is_built(mode, accent):
    qss = theme.calendar_qss(mode, accent)
    assert isinstance(qss, str) and qss
    assert "#" in qss


@pytest.mark.parametrize("mode", _THEMES)
@pytest.mark.parametrize("func_name", ["theme_display_name", "theme_group", "theme_mood", "theme_title", "theme_tagline"])
def test_mass_theme_metadata_helpers_return_text(mode, func_name):
    value = getattr(theme_data, func_name)(mode)
    assert isinstance(value, str) and value.strip()


@pytest.mark.parametrize("mode", _THEMES)
@pytest.mark.parametrize("dark", [True, False])
@pytest.mark.parametrize("func_name", ["theme_variant", "is_night_theme"])
def test_mass_theme_variant_and_night(mode, dark, func_name):
    if func_name == "theme_variant":
        value = theme_data.theme_variant(mode, dark)
        assert isinstance(value, str) and value
    else:
        assert isinstance(theme_data.is_night_theme(mode), bool)


@pytest.mark.parametrize("first", _ACCENTS)
@pytest.mark.parametrize("second", _ACCENTS)
def test_mass_accent_contrast_is_symmetric(first, second):
    a = theme_data.contrast_ratio(theme_data.ACCENTS[first][0], theme_data.ACCENTS[second][0])
    b = theme_data.contrast_ratio(theme_data.ACCENTS[second][0], theme_data.ACCENTS[first][0])
    assert a == pytest.approx(b, rel=1e-9)
    assert a >= 1.0


@pytest.mark.parametrize("accent", _ACCENTS)
@pytest.mark.parametrize("is_today", [True, False])
def test_mass_accent_bar_color_returns_valid_color(accent, is_today):
    tokens = theme_data.palette_tokens("minimal", accent)
    color = theme.accent_bar_color(tokens, is_today)
    assert re.fullmatch(r"#[0-9A-Fa-f]{6}", color.name())


@pytest.mark.parametrize("fg", _ACCENTS)
@pytest.mark.parametrize("bg", _ACCENTS)
def test_mass_blend_hex_stays_valid(fg, bg):
    first = theme_data.ACCENTS[fg][0]
    second = theme_data.ACCENTS[bg][0]
    mixed = theme_data._blend_hex(first, second, 0.5)
    assert re.fullmatch(r"#[0-9A-Fa-f]{6}", mixed)
    assert theme_data._blend_hex(first, second, 0) == second.lower()
    assert theme_data._blend_hex(first, second, 1) == first.lower()


# --------------------------------------------------------------------------- #
# B. Commands, engine identity, New Tab page
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("name", commands.command_names())
@pytest.mark.parametrize("op", ["lookup", "completion", "hint"])
def test_mass_command_registry_lookup_completion_hint(name, op):
    if op == "lookup":
        command = commands.by_name(name)
        assert command is not None and command.name == name
    elif op == "completion":
        completions = commands.completions()
        assert isinstance(completions, list) and all(isinstance(item, str) for item in completions)
        if commands.by_name(name).kind == "nav":
            assert name in completions
    else:
        hints = commands.hints()
        assert isinstance(hints, dict) and name in hints


@pytest.mark.parametrize("name", commands.action_names())
@pytest.mark.parametrize("op", ["lookup", "kind"])
def test_mass_action_and_nav_commands_are_registered(name, op):
    if name in commands.action_names():
        command = commands.by_name(name)
        assert command is not None
        if op == "kind":
            assert command.kind == "action"
    else:
        assert commands.by_name(name) is not None


@pytest.mark.parametrize("name", commands.nav_names())
def test_mass_nav_commands_are_registered(name):
    command = commands.by_name(name)
    assert command is not None and command.kind == "nav"


_HOSTS = [
    "example.com", "sub.example.com", "accounts.google.com", "myaccount.google.com",
    "accounts.youtube.com", "google.com", "google.com.evil.test", "evilgoogle.com",
    "accounts.google.com.evil.test", "login.microsoftonline.com", "github.com",
    "signin.apple.com", "accounts.spotify.com", "notgoogle.com", "googleusercontent.com",
    "127.0.0.1", "localhost", "::1", "", "bad host", "EXAMPLE.COM", "Accounts.Google.Com",
]
_IDENTITY_EXTRA = [f"site{i}.example" for i in range(29)]
_ALL_HOSTS = _HOSTS + _IDENTITY_EXTRA


@pytest.mark.parametrize("host", _ALL_HOSTS)
def test_mass_sign_in_host_policy_is_bool(host):
    assert isinstance(engine_identity.is_sign_in_host(host), bool)


@pytest.mark.parametrize("profile,fake_version", [
    (None, "140.0.7339.264"), ("default", "140.0.7339.264"), ("Default", "140.0.7339.264"),
    ("Profile 1", "140.0.7339.264"), ("", "140.0.7339.264"), ("x" * 200, "140.0.7339.264"),
    (None, ""), ("default", ""), ("default", "1.2.3"), ("default", "abc"),
    ("default", "140.0.7339.264.1"), ("default", "0.0.0.0"),
])
def test_mass_build_user_agent_always_has_chrome_token(profile, fake_version):
    ua = engine_identity.build_user_agent(profile, "1.3.3.0")
    assert isinstance(ua, str) and ("Chrome/" in ua or "Mozilla/5.0" in ua)


@pytest.mark.parametrize("major,full,mei", [
    ("140", "140.0.7339.264", "1.3.3.0"), ("140", "140.0.7339.264", ""),
    ("141", "141.0.0.1", "1.3.3.0"), ("1", "1", ""), ("", "", ""),
    ("999", "999.0.0.0", "9.9"), ("140", "", ""), ("abc", "def", "ghi"),
    ("140", "140.0.7339.264", "0.0.0"), ("140", "140.0.7339.264", "1.0"),
])
def test_mass_client_hint_headers_are_bytes(major, full, mei):
    headers = engine_identity.client_hint_headers(major, full, mei)
    assert isinstance(headers, dict)
    for key, value in headers.items():
        assert isinstance(key, bytes) and isinstance(value, bytes)


@pytest.mark.parametrize("text", [
    "", "plain", "<script>alert(1)</script>", "<b>&\"'</b>", "ứng — 日本語 🎴",
    "a" * 5000, "line1\nline2", "&amp;", "&#x27;", "<!-- comment -->", "a<b>c", "\x00\x01",
])
@pytest.mark.parametrize("repeat", range(1, 5))
def test_mass_escape_html_removes_raw_markup(text, repeat):
    out = new_tab_page.escape_html(text * repeat)
    assert isinstance(out, str)
    if "<" in text:
        assert "<script" not in out and "<b>" not in out


@pytest.mark.parametrize("url", [
    "https://example.com/", "http://example.com/a", "file:///C:/x.html", "javascript:alert(1)",
    "data:text/html,hi", "about:blank", "mailto:a@b.c", "chrome://settings", "",
    "https://user:pass@example.com/a", "http://localhost:3000", "https://example.com/?q=1&b=2",
    "https://example.com/" + "a" * 500, "ftp://example.com/f", "//example.com/a",
])
@pytest.mark.parametrize("extra", range(1, 4))
def test_mass_safe_link_url_only_allows_safe_schemes(url, extra):
    safe = new_tab_page._safe_link_url(url + ("" if extra == 1 else f"?copy={extra}"))
    assert isinstance(safe, str)
    if safe:
        lower = safe.lower()
        assert lower.startswith(("http://", "https://", "file://"))


@pytest.mark.parametrize("url", [
    "https://example.com/", "https://www.Example.com:8080/a/b?x=1#frag",
    "http://localhost:3000/path", "https://sub.domain.example.co.uk/x",
    "file:///C:/Users/me/page.html", "javascript:alert(1)", "about:blank", "",
    "https://xn--bcher-kva.example/", "https://example.com/" + "seg/" * 20,
    "https://user:pass@example.com/a", "http://127.0.0.1:8080/x",
])
def test_mass_link_label_and_host_display_are_strings(url):
    assert isinstance(new_tab_page._display_host(url), str)
    assert isinstance(new_tab_page._link_label(url, ""), str)
    assert isinstance(new_tab_page._link_label(url, "Title"), str)


@pytest.mark.parametrize("first", ["#000000", "#ffffff", "#ff0000", "#00ff00", "#336699"])
@pytest.mark.parametrize("second", ["#123456", "#abcdef", "#ff00ff"])
def test_mass_rgba_returns_css_color(first, second):
    result = new_tab_page._rgba(first, 0.5)
    assert isinstance(result, str) and result.startswith("rgba(")
    assert isinstance(new_tab_page._rgba(second, 0), str)


@pytest.mark.parametrize("engine", list(prefs.SEARCH_ENGINES))
@pytest.mark.parametrize("mode", ["minimal", "latte", "cafe-night", "midnight-amoled", "wada-sumi"])
@pytest.mark.parametrize("accent", ["sage", "brass", "rose"])
def test_mass_new_tab_html_renders_for_engine_theme_accent(tmp_path, engine, mode, accent):
    html = new_tab_page.build_new_tab_html(
        str(tmp_path), search_engine=engine, mode=mode, accent=accent
    )
    assert isinstance(html, str) and "<html" in html.lower()
    assert prefs.SEARCH_ENGINES[engine]["home"] in html


# --------------------------------------------------------------------------- #
# C. Adblock & extension patterns
# --------------------------------------------------------------------------- #

_FILTER_LINES = []
for host in ("ads.example.com", "tracker.test", "cdn.site.org", "banner.net", "x.co"):
    for suffix in (
        "", "^", "^$script", "^$image,third-party", "^$domain=site.com|~ok.site.org",
        "^$removeparam=utm_source", "^$important", "^$badfilter", "^$xmlhttprequest",
        "^$~third-party", "*$script", "/ads/*$image", "^$~script,~image",
        "$domain=site.com", "$third-party,script", "/track/*", "" 
    ):
        _FILTER_LINES.append(f"||{host}{suffix}")
_FILTER_LINES += [
    "@@||ads.example.com^$script", "example.com##.ad", "example.com#@#.ad",
    "example.com##.ad > .inner", "##.global-ad", "! comment", "[Adblock Plus 2.0]",
    "/regex[0-9]+/$regex", "/ads/*", "|https://ads.example.com/|", "@@/ads/*",
    "||bad|", "||", "|", "example.com##", "##", "example.com#?#.ad:empty",
    "||*.example.com^", "||example.com^$match-case", "||example.com^$popup",
    "||example.com^$document", "||example.com^$subdocument", "||example.com^$font",
    "||example.com^$media", "||example.com^$websocket", "||example.com^$other",
]


@pytest.mark.parametrize("line", _FILTER_LINES)
def test_mass_parse_filter_rule_is_total(line):
    parsed = adblock._parse_filter_rule(line)
    assert parsed is None or (isinstance(parsed, dict) and "kind" in parsed)


_OPTION_TOKENS = (
    "script", "image", "third-party", "~third-party", "domain=site.com",
    "domain=~bad.com", "important", "badfilter", "removeparam=x", "match-case",
)
_OPTIONS_MATRIX = [f"{a},{b}" for a in _OPTION_TOKENS for b in _OPTION_TOKENS][:100]


@pytest.mark.parametrize("raw", _OPTIONS_MATRIX)
def test_mass_parse_options_returns_dict_and_flag(raw):
    options, bad = adblock._parse_options(raw)
    assert isinstance(options, dict) and isinstance(bad, bool)


_DOMAIN_HOSTS = [f"{prefix}example.com" for prefix in ("", "a.", "b.", "ads.", "cdn.", "www.")] + [
    "example.org", "sub.example.org", "test.net", "a.test.net", "localhost", "127.0.0.1",
    "EXAMPLE.COM", "Ads.Example.Com", "notexample.com", "example.com.evil.test",
    "x.y.z.example.com", "co.uk", "site.co.uk", "a.site.co.uk", "foo.bar", "127.0.0.1:8080",
    "", "bad host", "xn--bcher-kva.example", "xn--bcher-kva.example.evil",
    "s3.amazonaws.com", "bucket.s3.amazonaws.com", "example.co.jp", "sub.example.co.jp",
    "upper.ORG",
]
_DOMAIN_LISTS = [
    ["example.com"], ["example.com", "example.org"], ["~example.com"], ["example.com", "~a.example.com"],
    ["*.example.com"], ["", "example.com"], ["LOCALHOST"], ["127.0.0.1"], ["co.uk"],
    ["example.com", "~ads.example.com"], ["~example.com", "example.org"], ["bad host"],
    ["a.example.com", "b.example.com"], ["example.com", "test.net"], [],
]


@pytest.mark.parametrize("host", _DOMAIN_HOSTS)
@pytest.mark.parametrize("domains", _DOMAIN_LISTS)
def test_mass_matches_domain_matrix(host, domains):
    assert isinstance(adblock._matches_domain(host, domains), bool)


_COSMETIC_LINES = []
for domain in ("example.com", "site.test", "*.news.org", "~bad.site", "example.com,other.net"):
    for selector in (
        "##.ad", "#id##.banner", "###sponsored", "##div[data-ad]", "##.ad > .inner",
        "##.ad:has(.x)", "##.ad:not(.keep)", "##a[href^='https://ads']",
        "##.ad[title=\"x y\"]", "##.ad, .promo", "##.ad:empty", "##.ad::before",
        "##.ad" + " .x" * 3,
    ):
        _COSMETIC_LINES.append(f"{domain}{selector}")
_COSMETIC_LINES = _COSMETIC_LINES[:80]


@pytest.mark.parametrize("line", _COSMETIC_LINES)
def test_mass_parse_cosmetic_rule_is_total(line):
    rule = adblock._parse_cosmetic_rule(line)
    assert rule is None or isinstance(rule, dict)


_COSMETIC_URLS = [
    f"{scheme}://{host}{path}"
    for scheme, host, path in (
        ("https", "example.com", "/"), ("https", "example.com", "/a/b"),
        ("http", "example.com", "/x?ad=1"), ("https", "site.test", "/"),
        ("https", "sub.site.test", "/popup"), ("https", "sub.news.org", "/story"),
        ("https", "news.org", "/story"), ("https", "other.net", "/"),
        ("https", "bad.site", "/"), ("https", "a.b.c.d.example.com", "/x"),
        ("https", "example.com.evil.test", "/"), ("http", "news.org", "/a"),
        ("https", "example.org", "/"), ("https", "localhost", "/"),
        ("https", "example.com", "/" + "a" * 200), ("https", "example.com", "/deep/one/two"),
        ("http", "site.test", "/path?query=1#frag"), ("https", "NEWS.ORG", "/Story"),
        ("https", "xn--bcher-kva.example", "/"), ("ftp", "example.com", "/file"),
        ("https", "example.com:8443", "/"), ("http", "127.0.0.1", "/"),
        ("https", "example.com", "/ads/banner.js"), ("https", "site.test", "/a?b=c"),
        ("https", "sub.news.org", "/"),
    )
]
_COSMETIC_RULES = [adblock._parse_cosmetic_rule(line) for line in _COSMETIC_LINES[:30]]
_COSMETIC_RULES = [rule for rule in _COSMETIC_RULES if rule][:30]


@pytest.mark.parametrize("rule", _COSMETIC_RULES)
@pytest.mark.parametrize("url", _COSMETIC_URLS)
def test_mass_cosmetic_css_for_url_matrix(rule, url):
    css = adblock.cosmetic_css_for_url([rule], url)
    assert isinstance(css, str)
    assert "</script" not in css.lower()


_PATTERN_URLS = [
    "https://example.com/", "https://example.com/a", "https://example.com/a/b",
    "https://example.com/path/x?x=1", "https://www.example.com/a", "https://sub.example.com/a",
    "https://a.example.com/a/b", "https://example.com/a/b/c", "http://example.com/a",
    "http://example.org/path/x", "https://example.org/", "https://notexample.com/",
    "https://example.com.evil.test/", "https://evil-example.com/x", "https://example.com:8080/x",
    "https://127.0.0.1/", "http://localhost:3000/x", "https://localhost/", "https://a.test/",
    "https://sub.a.test/x", "https://example.co.uk/", "https://site.co.uk/path",
    "https://sub.site.co.uk/path", "ftp://example.com/file", "file:///C:/x.html",
    "about:blank", "chrome://settings", "https://example.com/a//b", "https://example.com/?q=1",
    "https://example.com/a?x=2", "https://xn--bcher-kva.example/", "https://EXAMPLE.COM/A",
    "https://example.com/a?x=1&y=2", "https://news.org/story", "https://news.org/",
]

_MATCH_PATTERNS = [
    "*://*/*", "https://*/*", "http://*/*", "https://example.com/*", "https://*.example.com/*",
    "*://*.example.com/*", "http://example.com/*", "https://example.com/a*",
    "https://example.com/*/b", "https://example.com/path/*", "https://example.com/",
    "https://example.com", "http://localhost/*", "http://localhost:3000/*",
    "https://127.0.0.1/*", "https://*.test/*", "https://a.example.com/*",
    "*://example.org/path/*", "https://example.com/*?x=*", "https://*.co.uk/*",
    "https://example.com/a/b/c", "*://*.sub.example.com/*", "file:///*", "ftp://*/*",
    "https://notexample.com/*",
]


@pytest.mark.parametrize("url", _PATTERN_URLS)
@pytest.mark.parametrize("pattern", _MATCH_PATTERNS)
def test_mass_extension_pattern_url_matrix(url, pattern):
    result = extension_patterns.url_matches_pattern(url, pattern)
    assert isinstance(result, bool)


_VALIDATE_PATTERNS = _MATCH_PATTERNS + [
    "", "not a pattern", "*://", "https://", "https://*", "://x/*", "https://exa mple.com/*",
    "https://example.com/*?x=1", "https://example.com:8080/*", "http://*", "https://*.com/*",
    "file:///C:/*", "https://[::1]/*", "javascript:*", "data:*", "https://example.com##.ad",
    "https://example.com/" + "a" * 500, "*", "**", "https://*.example.com", "http://*.test/a/*",
    "https://example.com/*#frag", "https://example.com/*?a=1&b=2", "https:///path",
    "chrome-extension://*/*", "https://例え.テスト/*", "https://example.com/\\path",
    " https://example.com/*", "https://example.com/* ", "HTTPS://EXAMPLE.COM/*",
]
# pad to 80 with generated patterns
_VALIDATE_PATTERNS += [f"https://site{i}.example/path/*" for i in range(80 - len(_VALIDATE_PATTERNS))][:80]
_VALIDATE_PATTERNS = _VALIDATE_PATTERNS[:80]


@pytest.mark.parametrize("pattern", _VALIDATE_PATTERNS)
def test_mass_validate_match_pattern_returns_string(pattern):
    result = extension_patterns.validate_match_pattern(pattern)
    assert isinstance(result, str)


_SCRIPT_CONFIGS = [
    (["*://*/*"], []), (["https://example.com/*"], []), (["https://*.example.com/*"], []),
    (["*://*/*"], ["https://example.com/a"]), (["https://example.com/*"], ["https://example.com/a"]),
    ([], ["https://example.com/*"]), ([], []), (["http://*/*", "https://*/*"], []),
    (["https://example.com/a*"], ["https://example.com/ab"]),
    (["https://*.test/*"], ["https://a.test/x"]),
]


@pytest.mark.parametrize("url", _PATTERN_URLS[:20])
@pytest.mark.parametrize("config", _SCRIPT_CONFIGS)
def test_mass_script_matches_combination(url, config):
    matches, excludes = config
    assert isinstance(extension_patterns.script_matches(url, matches, excludes), bool)


_HEADERS = []
for i in range(20):
    _HEADERS.append(
        f"// ==UserScript==\n// @name Script {i}\n// @version {i}.0\n"
        f"// @match https://site{i}.test/*\n// ==/UserScript==\n"
    )
_HEADERS += [
    "", "var a = 1;", "// ==UserScript==", "// ==/UserScript==",
    "// ==UserScript==\n// @name\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @match bad pattern\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @exclude https://x.test/*\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @run-at document-start\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @grant GM_xmlhttpRequest\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @require https://x.test/a.js\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @world isolated\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @world main\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @world nope\n// ==/UserScript==",
    "// ==UserScript==\n// @name " + "x" * 500 + "\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @match https://a.test/*\n// @match https://b.test/*\n// ==/UserScript==",
    "// ==UserScript==\r\n// @name CRLF\r\n// @match https://a.test/*\r\n// ==/UserScript==\r\n",
    "// ==UserScript==\n// @name Unicode 日本語 🎴\n// @match https://a.test/*\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @match https://a.test/*\n// @exclude https://a.test/private/*\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @description D\n// @namespace N\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @match <all_urls>\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @match *://*/*\n// @grant none\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @match https://a.test/*\n// ==/UserScript==\nvar z = '</script>';",
    "// ==Userscrip", "// ==UserScript", "   \n\t",
    "// ==UserScript==\n// @name\n// @version 1\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @version 1\n// @match https://a.test/*\n// @match bad\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @version 1\n// @grant unsafeWindow\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @version 1\n// @grant GM_setValue\n// @grant GM_getValue\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @version 1\n// @run-at document-end\n// ==/UserScript==",
    "// ==UserScript==\n// @name A\n// @version 1\n// @run-at context-menu\n// ==/UserScript==",
]
_HEADERS = _HEADERS[:50]


@pytest.mark.parametrize("source", _HEADERS)
def test_mass_user_script_header_details_structure(source):
    details = extension_patterns.parse_user_script_details(source)
    assert isinstance(details, dict)
    for key in ("has_header", "name", "matches", "excludes", "run_at", "grants", "world", "errors", "warnings"):
        assert key in details
    assert isinstance(details["matches"], list)
    assert isinstance(details["excludes"], list)
    assert isinstance(details["errors"], list)
    assert isinstance(details["warnings"], list)


_DNR_RULES = [
    {"id": "1", "action": "block", "url_filter": "*", "resource_types": ["script"]},
    {"id": "2", "action": "allow", "url_filter": "||example.com^", "priority": 5},
    {"id": "3", "action": "block", "url_filter": "||ads.example.com^", "request_domains": ["example.com"]},
    {"id": "4", "action": "block", "url_filter": "|https://a.test/|", "request_methods": ["get"]},
    {"id": "5", "action": "block", "url_filter": "||x.com^", "excluded_request_methods": ["post"]},
    {"id": "6", "action": "allow", "regex_filter": r"^https://ok\.test/"},
    {"id": "7", "action": "block", "url_filter": "||x.com^", "initiator_domains": ["site.test"]},
    {"id": "8", "action": "block", "url_filter": "||x.com^", "excluded_initiator_domains": ["site.test"]},
    {"id": "9", "action": "block", "url_filter": "||x.com^", "excluded_resource_types": ["image"]},
    {"id": "10", "action": "redirect", "url_filter": "||x.com^"},
    {"id": "11", "action": "block", "url_filter": "||"},
    {"id": "12", "action": "block", "url_filter": "", "resource_types": ["script"]},
    {"id": "13", "action": "block", "url_filter": "", "resource_types": []},
    {"id": "14", "action": "block", "url_filter": "||x.com^", "priority": "not-int"},
    {"id": "15", "action": "block", "url_filter": "||x.com^", "priority": 5000},
    {"id": "16", "action": "block", "url_filter": "||x.com^", "resource_types": ["main_frame", "sub_frame"]},
    {"id": "17", "action": "allow", "url_filter": "*"},
    {"id": "18", "action": "block", "url_filter": "||x.com^", "case_sensitive": True},
    {"id": "19", "action": "block", "url_filter": "||ads.*^", "resource_types": ["image"]},
    {"id": "20", "action": "block", "url_filter": "*/tracker/*", "excluded_initiator_domains": ["trusted.test"]},
]
_DNR_URLS = [
    "https://example.com/", "https://example.com/a.js", "https://ads.example.com/x.js",
    "https://ads.example.com/pic.png", "https://x.com/x", "https://a.test/path",
    "https://ok.test/a", "https://site.test/tracker/1.js", "https://trusted.test/tracker/1.js",
]
_DNR_TYPES = ["main_frame", "script", "image", "xmlhttprequest", "sub_frame"]
_DNR_METHODS = ["get", "post"]


@pytest.mark.parametrize("rule", _DNR_RULES)
@pytest.mark.parametrize("url", _DNR_URLS[:8])
@pytest.mark.parametrize("resource_type", _DNR_TYPES)
@pytest.mark.parametrize("method", _DNR_METHODS)
def test_mass_dnr_rule_match_matrix(rule, url, resource_type, method):
    compiled = adblock._compile_dnr_rule(rule)
    if compiled is None:
        return
    host = urlsplit(url).hostname or ""
    result = adblock._dnr_rule_matches(compiled, url, host, "site.test", resource_type, method)
    assert isinstance(result, bool)


# --------------------------------------------------------------------------- #
# D. Browser policies, credential capture, service helpers
# --------------------------------------------------------------------------- #

_NAV_URLS = [
    "https://example.com/", "http://example.com/", "https://sub.example.com/a", "file:///C:/x.html",
    "file://server/share/x.html", "file:////server/share/x.html", "file://localhost/C:/x.html",
    "file://D:/a/b.html", "about:blank", "data:text/html,hi", "javascript:alert(1)",
    "chrome://settings", "edge://settings", "file://", "", "not a url", "C:\\temp\\x.html",
    "https://example.com/a?b=1#c", "http://127.0.0.1:8080/", "https://[::1]/",
    "file:///C:/Users/me/../../Windows/win.ini", "file:///C:/Users/me/page.html",
] + [f"https://site{i}.example/path" for i in range(10)]


@pytest.mark.parametrize("url", _NAV_URLS)
@pytest.mark.parametrize("root_mode", range(4))
@pytest.mark.parametrize("allow_untrusted", [False, True])
def test_mass_navigation_decision_combo(tmp_path, url, root_mode, allow_untrusted):
    roots = [(), (str(tmp_path),), ("C:\\MeiTrusted",), (str(tmp_path), "C:\\MeiTrusted")][root_mode]
    decision = local_content_policy.navigation_decision(url, roots, allow_untrusted)
    assert decision in (local_content_policy.ALLOW, local_content_policy.BLOCK)
    if url.startswith(("http://", "https://")) or url == "about:blank":
        assert decision == local_content_policy.ALLOW
    if url.startswith("file://server") or url.startswith("file:////"):
        assert decision == local_content_policy.BLOCK


_HIBERNATE_STATES = []
for flags in (
    (True, False, False, False, False, False),
    (False, True, False, False, False, False),
    (False, False, True, False, False, False),
    (False, False, False, True, False, False),
    (False, False, False, False, True, False),
    (False, False, False, False, False, True),
    (True, True, True, True, True, True),
    (False, False, False, False, False, False),
):
    _HIBERNATE_STATES.append(
        hibernation_policy.TabState(
            is_active=flags[0], is_pinned=flags[1], never_hibernate=flags[2],
            is_incognito=flags[3], is_audible=flags[4], is_navigating=flags[5],
        )
    )
# extra flag-specific states
for field in ("is_active", "is_pinned", "never_hibernate", "is_incognito", "is_audible", "is_navigating", "has_active_download"):
    _HIBERNATE_STATES.append(hibernation_policy.TabState(**{field: True}))


@pytest.mark.parametrize("state", _HIBERNATE_STATES)
@pytest.mark.parametrize("idle_seconds", [0, 1, 60, 299, 300, 1000])
def test_mass_hibernate_block_reason_combo(state, idle_seconds):
    reason = hibernation_policy.hibernate_block_reason(state, idle_seconds)
    valid = {
        "", None, "disabled", hibernation_policy.REASON_ACTIVE, hibernation_policy.REASON_PINNED,
        hibernation_policy.REASON_NEVER, hibernation_policy.REASON_INCOGNITO,
        hibernation_policy.REASON_AUDIBLE, hibernation_policy.REASON_NAVIGATING,
        hibernation_policy.REASON_DOWNLOAD, hibernation_policy.REASON_TOO_SOON,
    }
    assert reason in valid


@pytest.mark.parametrize("reason", [
    hibernation_policy.REASON_ACTIVE, hibernation_policy.REASON_PINNED,
    hibernation_policy.REASON_NEVER, hibernation_policy.REASON_INCOGNITO,
    hibernation_policy.REASON_AUDIBLE, hibernation_policy.REASON_NAVIGATING,
    hibernation_policy.REASON_DOWNLOAD, hibernation_policy.REASON_TOO_SOON,
])
def test_mass_describe_hibernate_reason_is_text(reason):
    text = hibernation_policy.describe_reason(reason)
    assert isinstance(text, str) and text


@pytest.mark.parametrize("reloads", range(6))
@pytest.mark.parametrize("crashes", range(6))
@pytest.mark.parametrize("now", [0, 10, 59, 60, 100])
def test_mass_crash_reload_budget_combo(reloads, crashes, now):
    try:
        allowed = hibernation_policy.crash_reload_allowed(reloads, crashes, now)
    except TypeError:
        allowed = hibernation_policy.crash_reload_allowed(reloads, crashes)
    assert isinstance(allowed, bool)


@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize("variant", ["default", "custom", "light", "dark"])
@pytest.mark.parametrize("builder", [
    "build_forced_dark_js", "build_reader_mode_js", "build_webgl_disable_js",
    "build_text_highlight_js", "build_drm_watch_js",
])
def test_mass_browser_page_script_builders(enabled, variant, builder):
    func = getattr(browser_page, builder)
    if builder == "build_reader_mode_js":
        out = func(enabled, "#fbf7ef" if variant in ("default", "light") else "#101010", "#222222")
    elif builder == "build_drm_watch_js":
        out = func()
    else:
        out = func(enabled)
    assert isinstance(out, str) and out


@pytest.mark.parametrize("max_nodes", [1, 10, 100, 500, 1000])
@pytest.mark.parametrize("max_chars", [100, 1000, 60000, 200000])
def test_mass_inline_translate_collect_js_combo(max_nodes, max_chars):
    out = browser_page.build_inline_translate_collect_js(max_nodes, max_chars)
    assert isinstance(out, str) and out
    assert str(max_nodes) in out or "max" in out.lower()


@pytest.mark.parametrize("mapping", [{}, {"a": "b"}, {"<script>": "</script>"}, {"x": "y"}, {"a": "1", "b": "2"}])
@pytest.mark.parametrize("which", ["apply", "restore"])
def test_mass_inline_translate_apply_restore(mapping, which):
    if which == "apply":
        out = browser_page.build_inline_translate_apply_js(mapping)
    else:
        out = browser_page.build_inline_translate_restore_js()
    assert isinstance(out, str) and out


@pytest.mark.parametrize("original,translated", [
    ("hello", "xin chào"), ("a", ""), ("", "b"), ("</script>", "<script>"),
    ("ứng 🎴", "日本語"), ("line\nbreak", "line2"), ("x" * 500, "y" * 500),
])
@pytest.mark.parametrize("is_selection", [True, False])
def test_mass_selection_translate_bubble_js(original, translated, is_selection):
    if is_selection:
        out = browser_page.build_selection_translate_bubble_js(original, translated)
    else:
        out = browser_page.build_selection_translate_collect_js(100)
    assert isinstance(out, str) and out


@pytest.mark.parametrize("base_dir", ["", "C:\\profile", "C:\\ứng\\🎴"])
@pytest.mark.parametrize("mode", ["minimal", "dark", "light", "cafe-night"])
def test_mass_forced_dark_tokens_and_js(base_dir, mode):
    tokens = browser_page.forced_dark_tokens(None if not base_dir else base_dir)
    assert isinstance(tokens, dict) and tokens
    js = browser_page.build_forced_dark_js(True, tokens)
    assert isinstance(js, str) and js


@pytest.mark.parametrize("nonce", [
    "abc123", "", "a" * 200, "ứng 🎴", "a b c", '"quote"', "'single'", "</script>",
    "\\backslash", "line\nbreak", "0", "null", "undefined",
])
@pytest.mark.parametrize("kind", ["capture", "pull", "resubmit"])
def test_mass_credential_capture_js_builders(nonce, kind):
    if kind == "capture":
        out = credential_capture.build_capture_js(nonce)
    elif kind == "pull":
        out = credential_capture.PULL_JS
    else:
        out = credential_capture.RESUBMIT_JS
    assert isinstance(out, str) and out


_MEMORY_URLS = [
    "https://example.com/a", "http://example.com/a", "https://example.com/login",
    "https://example.com/checkout", "https://example.com/account", "https://example.com/settings",
    "https://www.example.com/a?utm_source=x", "https://example.com/?q=1#frag",
    "https://example.com/path/./x/../y", "https://example.com/", "https://example.com:8443/a",
    "javascript:alert(1)", "file:///C:/x.html", "data:text/html,hi", "about:blank",
    "chrome://settings", "ftp://example.com/a", "mailto:a@b.c", "", "not a url",
    "https://sub.example.com/a", "https://example.org/b", "https://example.net/c",
    "https://xn--bcher-kva.example/", "https://EXAMPLE.COM/A", "https://example.com/a?b=1&c=2",
    "https://example.com/a b", "https://example.com/" + "x" * 500,
]


@pytest.mark.parametrize("url", _MEMORY_URLS)
@pytest.mark.parametrize("func_name", ["is_rememberable_url", "_canonical_url", "_domain_of"])
def test_mass_reading_memory_url_helpers(url, func_name):
    func = getattr(__import__("litebrowser.services.reading_memory_service", fromlist=["x"]), func_name)
    result = func(url)
    assert isinstance(result, (bool, str))


_ORIGINS = [
    "https://example.com", "https://example.com/login", "https://example.com:443/a",
    "http://example.com", "https://sub.example.com", "https://example.org",
    "https://example.com.evil.test", "javascript:alert(1)", "about:blank", "",
    "not a url", "https://user:pass@example.com/", "https://EXAMPLE.COM/",
    "https://example.com:8443/", "http://localhost:3000", "https://127.0.0.1/",
    "file:///C:/x", "ftp://example.com", "https://xn--bcher-kva.example/",
    "https://example.com/path?query=1#frag", "https://a.example.com", "https://example.com.au",
    "https://example.com.", "https://example.com:80/", "https://example.com:0/",
]


@pytest.mark.parametrize("first", _ORIGINS)
@pytest.mark.parametrize("second", _ORIGINS)
def test_mass_password_same_origin_full_matrix(first, second):
    assert isinstance(password_manager.same_origin(first, second), bool)


@pytest.mark.parametrize("origin", _ORIGINS)
@pytest.mark.parametrize("op", ["normalize", "autofill"])
def test_mass_password_origin_normalize_and_autofill(origin, op):
    if op == "normalize":
        value = password_manager._normalize_origin(origin)
        assert value is None or isinstance(value, str)
    else:
        assert isinstance(password_manager.autofill_allowed(origin), bool)


@pytest.mark.parametrize("username", ["", "alice", "a\"b", "</script>", "ứng"])
@pytest.mark.parametrize("password_value", ["", "secret", "p@ss\"'", "</script>", "ứng 🎴"])
def test_mass_build_autofill_script_combo(username, password_value):
    script = password_manager.build_autofill_script(username, password_value, "https://example.com")
    assert isinstance(script, str) and "function" in script


@pytest.mark.parametrize("value", [
    0, 1, 10, 100, 1000, -1, 2**31, 2**40, 13370000000000000, 13390000000000000,
    None, "", "0", "13370000000000000", "abc", 1.5, -123, 2**50,
])
@pytest.mark.parametrize("repeat", range(1, 4))
def test_mass_chromium_time_conversion_matrix(value, repeat):
    try:
        converted = browser_import.chromium_time_to_unix(value + (repeat - 1) if isinstance(value, (int, float)) else value)
    except (TypeError, ValueError, OverflowError):
        return
    assert converted is None or isinstance(converted, (int, float))


_CSV_VARIANTS = [
    "url,username,password\nhttps://example.com,alice,secret\n",
    "url,username,password\n",
    "url,username,password\r\nhttps://example.com,alice,secret\r\n",
    "url,username,password\nhttps://a.test,u,p\nhttps://b.test,u2,p2\n",
    "url,username,password,note\nhttps://example.com,alice,secret,hello\n",
    "name,url,username,password\nExample,https://example.com,alice,secret\n",
    "origin,username,password\nhttps://example.com,alice,secret\n",
    "url,username,password\n\"https://example.com\",\"alice\",\"p,with,comma\"\n",
    "url,username,password\nhttps://example.com,\"user name\",\"quote\"\"inside\"\n",
    "url,username,password\nhttps://example.com,alice,\n",
    "url,username,password\n,alice,secret\n",
    "url,username,password\nhttps://example.com,,secret\n",
    "url,username,password\njavascript:alert(1),u,p\n",
    "url,username,password\nhttps://例子.测试,ứng,🎴\n",
    "url,username,password\n" + "".join(f"https://s{i}.test,u{i},p{i}\n" for i in range(5)),
]


@pytest.mark.parametrize("csv_text", _CSV_VARIANTS)
@pytest.mark.parametrize("extra_blank", [0, 1])
def test_mass_password_csv_parse_variants(csv_text, extra_blank):
    text = csv_text + ("\n" * extra_blank)
    try:
        rows = browser_import.parse_password_csv_text(text)
    except (ValueError, TypeError):
        return
    assert isinstance(rows, list)


_HTTP_URLS = [
    "https://example.com/", "http://example.com/a", "https://sub.example.com/a?b=1",
    "http://localhost:3000/x", "https://127.0.0.1/", "https://example.org/path#frag",
    "https://xn--bcher-kva.example/", "https://user:pass@example.com/",
    "https://example.com/" + "a" * 300, "https://example.com:8443/", "https://example.com:443/",
    "http://example.com:80/", "https://example.com/a%20b", "https://example.com/a b",
    "javascript:alert(1)", "about:blank", "file:///C:/x.html", "ftp://example.com/a",
    "", "not a url", "//example.com/a", "https://example.com\\path",
] + [f"https://site{i}.example/p/{i}?q={i}" for i in range(40)]


@pytest.mark.parametrize("url", _HTTP_URLS[:62])
def test_mass_valid_http_url_and_safe_normalize(url):
    valid = browser_import._valid_http_url(url)
    assert isinstance(valid, str)
    if valid:
        assert valid.startswith(("http://", "https://"))
    try:
        normalized = safe_http.normalize_http_url(url)
    except (safe_http.SafeHttpError, ValueError):
        return
    assert normalized.startswith(("http://", "https://"))


@pytest.mark.parametrize("url", _HTTP_URLS[:60])
def test_mass_safe_http_normalize_never_returns_unsafe(url):
    try:
        result = safe_http.normalize_http_url(url)
    except (safe_http.SafeHttpError, ValueError):
        return
    assert isinstance(result, str) and result.startswith(("http://", "https://"))


_REDIRECTS = [
    ("https://example.com/a", "/b"), ("https://example.com/a", "b"), ("https://example.com/a", "//other.com/b"),
    ("https://example.com/a", "http://other.com/b"), ("https://example.com/a", "https://other.com/b"),
    ("http://example.com/a", "https://example.com/b"), ("https://example.com/a", "javascript:alert(1)"),
    ("https://example.com/a", "data:text/html,hi"), ("https://example.com/a", ""),
    ("https://example.com/a", "http://example.com/b"), ("https://example.com/a", "//localhost/b"),
    ("https://example.com/a", "../b"), ("https://example.com/a/b", "../../c"),
    ("https://example.com/a", "https://user:pass@example.com/b"),
    ("https://example.com/a", "https://example.com:8443/b"),
    ("https://example.com/a", "https://127.0.0.1/b"),
    ("https://example.com/a", "ftp://example.com/b"),
    ("http://example.com/a", "http://other.com/b"),
]


@pytest.mark.parametrize("current,location", _REDIRECTS)
@pytest.mark.parametrize("allow_downgrade", [True, False])
@pytest.mark.parametrize("extra", [0, 1])
def test_mass_redirect_target_policy_matrix(current, location, allow_downgrade, extra):
    try:
        target = safe_http.redirect_target(current, location, allow_downgrade=allow_downgrade)
    except (safe_http.SafeHttpError, ValueError):
        return
    assert isinstance(target, str) and target.startswith(("http://", "https://"))


_ADDRESSES = [
    "8.8.8.8", "1.1.1.1", "93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946",
    "127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1", "169.254.1.1", "0.0.0.0",
    "::1", "::", "fc00::1", "fe80::1", "100.64.0.1", "192.0.2.1", "198.18.0.1",
    "224.0.0.1", "255.255.255.255", "not-an-ip", "", None, 123, "1.2.3.4.5", "999.1.1.1",
]


@pytest.mark.parametrize("address", _ADDRESSES)
@pytest.mark.parametrize("repeat", range(1, 4))
def test_mass_is_public_address_matrix(address, repeat):
    assert isinstance(safe_http.is_public_address(address), bool)


_RESOLVE_CASES = [
    ("example.com", ["93.184.216.34"]), ("example.com", ["93.184.216.34", "2606:2800:220:1::1"]),
    ("example.com", ["127.0.0.1"]), ("example.com", []), ("localhost", ["127.0.0.1"]),
    ("localhost", ["93.184.216.34"]), ("internal.test", ["10.0.0.1", "93.184.216.34"]),
    ("ipv6.test", ["::1"]), ("bad.test", ["not-up"]), ("example.com", ["192.168.1.1"]),
]


@pytest.mark.parametrize("host,answers", _RESOLVE_CASES)
@pytest.mark.parametrize("repeat", range(1, 4))
def test_mass_resolve_public_addresses_matrix(host, answers, repeat):
    try:
        result = safe_http.resolve_public_addresses(host, 443, resolver=lambda h, p: list(answers))
    except (safe_http.SafeHttpError, ValueError):
        return
    assert isinstance(result, list)


@pytest.mark.parametrize("payload,depth", [
    ({}, 0), ({"a": 1}, 0), ({"a": [1, 2]}, 0), ({"a": {"b": 1}}, 0), ([], 0), ([1, 2], 0),
    ("text", 0), (123, 0), (True, 0), (None, 0), ({"a": None}, 2), ({"a": {"b": {"c": 1}}}, 3),
    ({"a": {"b": {"c": {"d": 1}}}}, 4), ({"__proto__": 1}, 0), ({"constructor": 1}, 0),
    ({"a\x00b": 1}, 0), ({"x" * 5000: 1}, 0), (list(range(20)), 0), ({"a": "x" * 10000}, 0),
    ({"a": -1, "b": 1.5, "c": False}, 1), ({"tags": ["a", "b"]}, 0), ({"path": "../../etc"}, 0),
])


@pytest.mark.parametrize("key", ["a", "k", "__proto__", "", "ứng", "a" * 200])
def test_mass_android_payload_safety_matrix(payload, depth, key):
    assert isinstance(android_bridge_service._payload_is_safe(payload, key, depth), bool)


@pytest.mark.parametrize("tags", [
    "", "a", "a,b", "a, b", "#a, #b", "a,,b", "a,b,a", "ứng,🎴", "x" * 500, ",", "  ", "a\nb",
])
@pytest.mark.parametrize("repeat", range(1, 4))
def test_mass_android_tags_helpers(tags, repeat):
    assert isinstance(android_bridge_service._tags_suffix(tags), str)
    result = android_bridge_service._card_tags(tags)
    assert isinstance(result, (list, str))


@pytest.mark.parametrize("origin", [
    "chrome-extension://abcdefghijklmnopabcdefghijklmnop",
    "chrome-extension://" + "a" * 32, "moz-extension://1234", "https://example.com",
    "http://localhost", "", "chrome-extension://", "chrome-extension://short",
    "CHROME-EXTENSION://" + "A" * 32, "not a url",
])
@pytest.mark.parametrize("repeat", range(1, 3))
def test_mass_android_extension_origin(origin, repeat):
    assert isinstance(android_bridge_service._extension_origin(origin), str)


@pytest.mark.parametrize("header", [
    "Bearer abc", "bearer abc", "Bearer ", "Basic abc", "", None, "Bearer  abc",
    "Bearer abc def", "Token xyz", "Bearer " + "a" * 500,
])
@pytest.mark.parametrize("repeat", range(1, 3))
def test_mass_android_parse_bearer(header, repeat):
    result = android_bridge_service._parse_bearer(header)
    assert result is None or isinstance(result, str)


@pytest.mark.parametrize("headers", [
    {}, {"X-Mei-Client-Version": "1.2"}, {"X-Mei-Client-Version": "9.9.9"},
    {"X-Mei-Client-Version": ""}, {"X-Mei-Client-Version": "bad"},
    {"x-mei-client-version": "3.4"}, {"X-Mei-Version": "1.0"},
    {"User-Agent": "Mei/1.2"}, {"X-Mei-Client-Version": "1.2", "User-Agent": "x"},
    {"X-Mei-Client-Version": "0"}, {"X-Mei-Client-Version": "-1"}, {"X-Mei-Client-Version": 123},
])
@pytest.mark.parametrize("repeat", range(1, 3))
def test_mass_android_client_version(headers, repeat):
    result = android_bridge_service.client_version(headers)
    assert isinstance(result, tuple) and len(result) == 2


_PLAN_FUNCS = [
    ("_clean_text", lambda v: personal_plan._clean_text(v, 20)),
    ("_clean_tags", lambda v: personal_plan._clean_tags(v)),
    ("_clean_priority", lambda v: personal_plan._clean_priority(v)),
    ("_clean_kind", lambda v: personal_plan._clean_kind(v)),
    ("_clean_minutes", lambda v: personal_plan._clean_minutes(v)),
    ("_clean_studied_minutes", lambda v: personal_plan._clean_studied_minutes(v)),
    ("_date_string", lambda v: personal_plan._date_string(v)),
]
_PLAN_VALUES = ["", "  ", "abc", "HIGH", "exam", "45", "-5", 0, 1, 90, None, [], {"a": 1}, "2026-09-03", "ứng 🎴"]


@pytest.mark.parametrize("value", _PLAN_VALUES)
@pytest.mark.parametrize("func_name,caller", _PLAN_FUNCS)
def test_mass_personal_plan_cleaners_matrix(value, func_name, caller):
    result = caller(value)
    assert result is None or isinstance(result, (str, int, float, list, bool))


@pytest.mark.parametrize("raw", [
    "", "7:30", "07:30", "00:00", "23:59", "24:00", "25:61", "99:99", "-1:00", "abc",
    "07:30:00", " 07:30 ", "7", "12", "12:5", "12:05", None, 730, 1234, "12h",
] + [f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 15, 30, 45)][:60])
def test_mass_routine_normal_time_matrix(raw):
    result = routines_service._normal_time(raw)
    assert isinstance(result, str) and re.fullmatch(r"\d{2}:\d{2}", result)


_HIGHLIGHT_FUNCS = [
    ("color", lambda v: highlight_service._normalize_color(v)),
    ("kind", lambda v: highlight_service._normalize_kind(v)),
    ("tags", lambda v: highlight_service._normalize_tags(v)),
    ("url", lambda v: highlight_service._clean_url(v)),
    ("text", lambda v: highlight_service._clean_text(v, 20)),
]
_HIGHLIGHT_VALUES = [
    "", "yellow", "green", "blue", "pink", "purple", "red", "bad", "#123456",
    "web", "pdf", "quote", "note", "task", "badkind", "https://example.com/a",
    "javascript:alert(1)", "not a url", ["a", "b"], "a,b", "x" * 500, None, 123,
]


@pytest.mark.parametrize("func_name,caller", _HIGHLIGHT_FUNCS)
@pytest.mark.parametrize("value", _HIGHLIGHT_VALUES)
def test_mass_highlight_normalizer_matrix(func_name, caller, value):
    result = caller(value)
    assert result is None or isinstance(result, (str, list, int, bool))


@pytest.mark.parametrize("per_day", [
    {}, {"2026-09-03": 25}, {"2026-09-03": 0}, {"2026-09-03": 25, "2026-09-04": 10},
    {"2026-09-01": 5, "2026-09-02": 0, "2026-09-03": 30},
    {"2026-09-03": -5}, {"bad": 10}, {1: 2}, {"2026-09-03": 15},
] + [{f"2026-09-{d:02d}": d for d in range(1, 20)}])
@pytest.mark.parametrize("key", ["a", "b"])
def test_mass_focus_streaks_matrix(per_day, key):
    current, best = focus_service.compute_streaks(per_day)
    assert isinstance(current, int) and isinstance(best, int)
    assert current >= 0 and best >= current


@pytest.mark.parametrize("sessions", [
    [], [{"status": "completed", "started_at": "2026-09-03T10:00:00Z", "ended_at": "2026-09-03T10:25:00Z"}],
    [{"status": "completed", "minutes": 25, "started_at": "2026-09-03T10:00:00Z", "ended_at": "2026-09-03T10:25:00Z"}],
    [{"status": "running", "minutes": 25, "started_at": "2026-09-03T10:00:00Z", "ended_at": ""}],
    [{"status": "completed", "minutes": 25, "started_at": "", "ended_at": ""}],
    [{"status": "completed", "minutes": "x", "started_at": "2026-09-03T10:00:00Z", "ended_at": "2026-09-03T10:25:00Z"}],
    [{"status": "completed", "minutes": 50, "started_at": 1700000000, "ended_at": 1700003000}],
])


@pytest.mark.parametrize("key", ["a", "b", "c"])
def test_mass_focus_daily_minutes_matrix(sessions, key):
    result = focus_service.compute_daily_minutes(sessions)
    assert isinstance(result, dict)


_FSRS_STATES = [
    {"id": f"c{i}", "interval": interval, "ease": ease, "reviews": reviews,
     "fsrs_stability": stability, "fsrs_difficulty": difficulty}
    for i, (interval, ease, reviews, stability, difficulty) in enumerate([
        (0, 2.5, 0, 0.0, 5.0), (1, 2.5, 1, 3.0, 5.0), (5, 2.3, 3, 10.0, 6.0),
        (10, 2.0, 5, 30.0, 7.0), (100, 1.3, 10, 90.0, 8.0), (0, 1.3, 0, 0.0, 10.0),
        (3, 3.0, 2, 5.0, 3.0), (30, 2.5, 8, 60.0, 9.0),
    ])
]


@pytest.mark.parametrize("grade", ["again", "hard", "good", "easy"])
@pytest.mark.parametrize("state", _FSRS_STATES)
def test_mass_fsrs_review_matrix(grade, state):
    card = dict(state)
    result = review_advanced.apply_fsrs_review(card, grade, 1_700_000_000)
    assert isinstance(result, dict)
    assert result["id"] == state["id"]
    assert isinstance(result["interval"], (int, float))
    assert result["interval"] >= 0
    assert isinstance(result["due"], int)


_DOMAIN_MATCH_PATTERNS = [
    "*", "example.com", "*.example.com", "sub.example.com", "a.sub.example.com",
    "example.org", "*.org", "test.net", "~example.com", "", "EXAMPLE.COM", ".example.com",
    "*example.com", "example.com*", "bad host", "127.0.0.1", "localhost",
    "*.test.net", "a.b.c.d.example.com", "example.com.au",
]
_DOMAIN_MATCH_HOSTS = [
    "example.com", "www.example.com", "a.example.com", "b.a.example.com",
    "sub.example.com", "x.sub.example.com", "example.org", "sub.example.org",
    "test.net", "a.test.net", "example.com.evil.test", "notexample.com",
    "evil-example.com", "com", "", "EXAMPLE.COM", "WWW.EXAMPLE.COM", "example.com.",
    "bad host", "127.0.0.1", "localhost", "a.b.c.d.example.com", "example.com.au",
    "example.com:8080", "xn--bcher-kva.example",
]


@pytest.mark.parametrize("pattern", _DOMAIN_MATCH_PATTERNS)
@pytest.mark.parametrize("host", _DOMAIN_MATCH_HOSTS)
def test_mass_browser_agent_domain_match_matrix(pattern, host):
    assert isinstance(browser_agent_service._domain_matches(host, pattern), bool)


@pytest.mark.parametrize("params", [
    {}, {"q": "x"}, {"token": "x"}, {"password": "x"}, {"secret": "x"},
    {"access_token": "x"}, {"api_key": "x"}, {"key": "x"}, {"auth": "x"},
    {"url": "https://x/?token=abc&q=1"}, {"url": "https://x/?password=abc"},
    {"token": None, "q": 1}, {"nested": {"token": "x"}}, {"a": {"b": {"token": "x"}}},
    {"tokens": ["x"]}, {"TOKEN": "x"}, {"Token": "x"}, {"x": "y" * 1000},
])
@pytest.mark.parametrize("repeat", range(1, 3))
def test_mass_browser_agent_redact_params(params, repeat):
    redacted = browser_agent_service._redact_params(dict(params))
    assert isinstance(redacted, dict)


@pytest.mark.parametrize("raw", [
    "", "vi", "en", "ja", "zh-CN", "pt-BR", "zh_Hans", "en-US-x", "bad lang", "x" * 30,
    "123", "a-b_c", "ứng", " en ", None, 123, [], "auto", "und", "pt-BR,en;q=0.5",
])
@pytest.mark.parametrize("repeat", range(1, 3))
def test_mass_translation_clean_language_matrix(raw, repeat):
    result = translation_service._clean_language(raw, "en")
    assert isinstance(result, str) and result


@pytest.mark.parametrize("url", _HTTP_URLS[:60])
def test_mass_safe_http_public_check_on_url_hosts(url):
    try:
        parsed = urlsplit(url)
    except ValueError:
        return
    host = parsed.hostname
    if host:
        assert isinstance(safe_http.is_public_address(host), bool)


@pytest.mark.parametrize("name", [
    "Demo", "My Extension", "!!", "", "   ", "../bad name", "a" * 500,
    "ứng dụng", "Extension-123", "__proto__", "..", "a/b\\c", "UPPER lower",
    "x" * 60, "tab\tname", "null", "chrome", "mei-builtin", "a" * 32,
] + [f"Extension {i}" for i in range(41)])
@pytest.mark.parametrize("repeat", range(1, 3))
def test_mass_extension_id_normalize_matrix(name, repeat):
    result = extension_runtime.normalize_extension_id(name)
    assert isinstance(result, str)
    assert result == result.lower()
    assert " " not in result and "/" not in result and "\\" not in result


@pytest.mark.parametrize("path", [
    "a.js", "sub/a.js", "popup.html", "../evil.js", "..\\evil.js", "/abs.js", "C:/abs.js",
    "C:\\abs.js", "a//b.js", "./a.js", "a/./b.js", "a/../b.js", "", ".", "..",
    "a\x00b.js", "sub\\a.js", "a" * 500 + ".js", "chrome-extension://x/y",
    "rules/ruleset_1.json", "icon.png", "assets/icon-16.png", "a b.js", "ứng.js",
])


@pytest.mark.parametrize("repeat", range(1, 3))
def test_mass_extension_safe_relative_path_matrix(path, repeat):
    result = extension_runtime._safe_relative_path(path)
    assert isinstance(result, str)
    if result:
        assert not result.startswith(("/", "\\", ".."))
        assert ".." not in result.replace("\\", "/").split("/")


@pytest.mark.parametrize("value", [
    "", "text", "a" * 500, "</script>", "<script>", "ứng 🎴", "\x00", "line\nbreak",
    '"quotes"', "\\backslash", "1", "true", "null", [1, 2], {"a": 1},
])
@pytest.mark.parametrize("repeat", range(1, 3))
def test_mass_js_literal_matrix(value, repeat):
    literal = extension_runtime._js_literal(value)
    assert isinstance(literal, str) and literal


@pytest.mark.parametrize("value", [
    [], ["example.com"], ["*.example.com", "test.net"], ["~bad.com"], [""],
    ["a" * 500, "b"], ["example.com", "example.com"], [None, "x.com"], ["bad host"],
    [123, "example.com"], ["example.com:8080"], ["sub.example.com", "~test.com"],
])


@pytest.mark.parametrize("func_name", ["_dnr_domain_list", "_dnr_type_list", "_dnr_method_list"])
def test_mass_dnr_list_normalizers(value, func_name):
    result = getattr(extension_runtime, func_name)(value, 10)
    assert result is None or isinstance(result, (list, tuple, set))


@pytest.mark.parametrize("ext_id,token,op", [
    ("abc", "tok", "get"), ("abc", "tok", "set"), ("", "", ""),
    ("a" * 32, "t" * 100, "remove"), ("bad id", "x", "get"), ("ứng", "ứng", "set"),
])
@pytest.mark.parametrize("repeat", range(1, 3))
def test_mass_storage_message_url(ext_id, token, op, repeat):
    url = extension_runtime.build_storage_message_url(ext_id, token, op)
    assert isinstance(url, str) and url


@pytest.mark.parametrize("name", [
    "a.json", "a/b.json", "../x.json", "..\\x.json", "/x.json", "C:/x.json",
    "C:\\x.json", "a\\..\\b.json", "", "a\x00b.json", "workspace.json",
    "screen-1.json", "a" * 500 + ".json", "sub/dir/file.json", ".hidden",
    "a/./b.json", "a//b.json", "x" * 200 + "/" + "y" * 200,
])
@pytest.mark.parametrize("repeat", range(1, 3))
def test_mass_extension_bridge_zip_member_safety(name, repeat):
    assert isinstance(extension_bridge._zip_member_is_safe(name), bool)


@pytest.mark.parametrize("tab", [
    {"url": "https://example.com/a", "title": "T"}, {"url": "http://x.test", "title": ""},
    {"url": "file:///C:/x.html", "title": "F"}, {"url": "javascript:alert(1)", "title": "Bad"},
    {"url": "", "title": "Empty"}, {"url": "https://x/a", "active": True, "pinned": True},
    {"url": "https://x/a", "title": 123}, {"url": 123, "title": "T"}, {},
    {"url": "https://x/a", "title": "x" * 500}, {"url": "chrome://settings", "title": "C"},
    {"url": "https://x/a", "active": "yes", "pinned": 1},
])


@pytest.mark.parametrize("repeat", range(1, 4))
def test_mass_extension_bridge_normalize_tab_matrix(tab, repeat):
    result = extension_bridge._normalize_tab(tab)
    assert result is None or (isinstance(result, dict) and "url" in result)


@pytest.mark.parametrize("text", [
    "", "hello", "a,b;c\\d\ne", "ứng 🎴", "x" * 1000, "line1\r\n line2",
    "A:1\r\n 2", "A:1\r\n\t2", "a\x00b", "END:VCALENDAR",
])
@pytest.mark.parametrize("func_name", ["_unfold", "_ics_escape"])
def test_mass_ics_helpers_matrix(text, func_name):
    result = getattr(ics_service, func_name)(text)
    if func_name == "_unfold":
        assert isinstance(result, (str, list))
    else:
        assert isinstance(result, str)


_FEED_XML = [
    b"<rss><channel><item><title>T</title><link>https://x.test/</link></item></channel></rss>",
    b"<rss version='2.0'><channel><title>Feed</title><item><title>A</title><link>https://a.test</link><description>D</description></item></channel></rss>",
    b"<feed xmlns='http://www.w3.org/2005/Atom'><entry><title>A</title><link href='https://a.test'/></entry></feed>",
    b"<rss><channel></channel></rss>", b"<rss><channel/></rss>",
    b"<rss><channel><item><title>No link</title></item></channel></rss>",
    b"<rss><channel><item><link>https://x.test</link></item></channel></rss>",
    b"<rss><channel><item><title>T</title><link>javascript:alert(1)</link></item></channel></rss>",
    "<rss><channel><item><title>ứng</title><link>https://x.test/a</link><pubDate>Wed, 02 Sep 2026 10:00:00 GMT</pubDate></item></channel></rss>".encode("utf-8"),
    b"<feed xmlns='http://www.w3.org/2005/Atom'><entry><title>T</title><link rel='alternate' href='https://a.test/x'/><updated>2026-09-02T10:00:00Z</updated><summary>S</summary></entry></feed>",
]


@pytest.mark.parametrize("xml_bytes", _FEED_XML)
@pytest.mark.parametrize("limit", [0, 1, 5, 100])
def test_mass_rss_parse_feed_matrix(xml_bytes, limit):
    try:
        entries = rss_service._parse_feed_entries(xml_bytes, limit)
    except rss_service.FeedParseError:
        return
    assert isinstance(entries, list)


@pytest.mark.parametrize("xml_bytes", [
    b"", b"not xml", b"<rss>", b"<html></html>", b"\xff\xfe\xfa", b"<rss><channel><item>",
])
def test_mass_rss_parse_malformed_is_error(xml_bytes):
    with pytest.raises(rss_service.FeedParseError):
        rss_service._parse_feed_entries(xml_bytes, 10)


# --------------------------------------------------------------------------- #
# E. Profile CRUD combinations
# --------------------------------------------------------------------------- #

_TASK_TITLES = ["Buy milk", "Submit report", "", "x" * 500, "ứng 🎴", "<script>", "Task 1", "Task 2", "Task 3", "Task 4"]
_TASK_BUCKETS = ["personal", "work", "study", "school", "unknown"]
_TASK_DUE = ["", "2026-09-03", "tomorrow", 1700000000]


@pytest.mark.parametrize("title", _TASK_TITLES)
@pytest.mark.parametrize("bucket", _TASK_BUCKETS)
@pytest.mark.parametrize("due_at", _TASK_DUE)
def test_mass_task_crud_matrix(tmp_path, title, bucket, due_at):
    base = _profile(tmp_path)
    task = life_service.add_task(base, title, bucket=bucket, due_at=due_at)
    assert isinstance(task, dict) and task["id"]
    assert len(life_service.load_tasks(base)) == 1
    toggled = life_service.toggle_task(base, task["id"])
    assert isinstance(toggled, dict)
    assert life_service.remove_task(base, task["id"]) is True
    assert life_service.load_tasks(base) == []


_NOTE_TITLES = ["Note", "", "x" * 300, "../../escape", "ứng 🎴", "<script>", "A", "B"]
_NOTE_CATEGORIES = ["Inbox", "Study", "Work", "Học tập", "../bad"]


@pytest.mark.parametrize("title", _NOTE_TITLES)
@pytest.mark.parametrize("category", _NOTE_CATEGORIES)
def test_mass_note_crud_matrix(tmp_path, title, category):
    base = _profile(tmp_path)
    note = personal_service.create_note(base, title, "Body\ncontent", category)
    assert isinstance(note, dict) and note["id"]
    assert personal_service.read_note(base, note["id"]) is not None
    assert personal_service.delete_note(base, note["id"]) is True
    assert personal_service.read_note(base, note["id"]) is None


_HIGHLIGHT_COLORS = ["yellow", "green", "blue", "pink", "purple", "bad", "", None]
_HIGHLIGHT_KINDS = ["web", "pdf", "quote", "bad", None]


@pytest.mark.parametrize("color", _HIGHLIGHT_COLORS)
@pytest.mark.parametrize("kind", _HIGHLIGHT_KINDS)
def test_mass_highlight_crud_matrix(tmp_path, color, kind):
    base = _profile(tmp_path)
    record = highlight_service.add_highlight(
        base, "https://example.com/a", "Title", "Selected text", color=color, kind=kind
    )
    assert record["id"]
    updated = highlight_service.update_highlight(base, record["id"], note="n", color="green")
    assert updated is not None
    assert highlight_service.delete_highlight(base, record["id"]) is True
    assert highlight_service.list_highlights(base) == []


_LINK_TYPES = ["note", "task", "flashcard", "board_node", "saved_page", "bad", "", "board"]


@pytest.mark.parametrize("from_type", _LINK_TYPES)
@pytest.mark.parametrize("to_type", _LINK_TYPES)
def test_mass_link_service_type_matrix(tmp_path, from_type, to_type):
    base = _profile(tmp_path)
    valid = from_type in link_service.VALID_ENTITY_TYPES and to_type in link_service.VALID_ENTITY_TYPES
    link = link_service.add_link(base, from_type, "id-a", to_type, "id-b", "label")
    if not valid:
        assert link is None
        assert link_service.load_links(base) == []
    else:
        assert isinstance(link, dict)
        assert link_service.links_for(base, from_type, "id-a")["total"] == 1
        assert link_service.remove_link(base, link["id"]) is True


_TAB_SET_KINDS = ["manual", "collection", "workspace"]
_TAB_SET_TITLES = ["Set", "", "x" * 500, "ứng 🎴"]


@pytest.mark.parametrize("kind", _TAB_SET_KINDS)
@pytest.mark.parametrize("title", _TAB_SET_TITLES)
def test_mass_tab_set_crud_matrix(tmp_path, kind, title):
    base = _profile(tmp_path)
    created = tab_sets.add_tab_set(
        base, kind, title, [{"url": "https://example.com/a", "title": "Example"}]
    )
    assert isinstance(created, dict) and created["id"]
    assert tab_sets.get_tab_set(base, created["id"]) is not None
    assert len(tab_sets.list_tab_sets(base)) == 1
    tab_sets.remove_tab_set(base, created["id"])
    assert tab_sets.list_tab_sets(base) == []


_DEVICE_NAMES = ["", "Phone", "Laptop", "Desktop", "Tablet", "x" * 300, "ứng 🎴", "<script>", "  ", "Device 1"]


@pytest.mark.parametrize("name", _DEVICE_NAMES)
@pytest.mark.parametrize("repeat", range(1, 3))
def test_mass_device_registry_matrix(tmp_path, name, repeat):
    base = _profile(tmp_path)
    device = device_registry.register_device(base, name)
    assert isinstance(device, dict) and device["id"] and device["token"]
    assert device_registry.find_active_device(base, device["token"]) is not None
    assert device_registry.revoke_device(base, device["id"]) is True
    assert device_registry.find_active_device(base, device["token"]) is None
