"""Forced-dark page skip detection: hostname/path only, never query/fragment.

The script is executed in Qt's own QJSEngine against a mocked page rather than
only grepping its source, so URL parsing changes are exercised as JavaScript.
"""
from __future__ import annotations

from urllib.parse import urlsplit

import pytest

import litebrowser  # noqa: F401 - activates the Qt compatibility shim
from PyQt5.QtWidgets import QApplication

from litebrowser.browser import browser_page

_app = QApplication.instance() or QApplication(["forced-dark-tests"])
from PyQt5.QtQml import QJSEngine  # noqa: E402


def _applies(url: str) -> bool:
    parsed = urlsplit(url)
    script = browser_page.build_forced_dark_js(True)
    engine = QJSEngine()
    source = f"""
        var __applied = false;
        var location = {{hostname: {parsed.hostname or ""!r}, pathname: {(parsed.path or "/")!r}, href: {url!r}}};
        var window = {{matchMedia: function() {{ return {{matches: false}}; }}}};
        var document = {{
            getElementById: function() {{ return null; }},
            createElement: function() {{ return {{id: "", type: "", textContent: ""}}; }},
            head: {{appendChild: function(el) {{
                if (el.id === "lite-forced-dark") __applied = true;
            }}}},
            documentElement: {{appendChild: function(el) {{
                if (el.id === "lite-forced-dark") __applied = true;
            }}}}
        }};
        {script}
        __applied;
    """
    result = engine.evaluate(source)
    assert not result.isError(), result.toString()
    return result.toBool()


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/page?next=captcha",
        "https://example.com/page?q=challenge",
        "https://example.com/article#captcha",
        "https://example.com/article#challenge-platform",
        "https://example.com/article/security",
        "https://notgoogle.com/page",
    ],
)
def test_query_and_fragment_words_do_not_disable_forced_dark(url):
    assert _applies(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/captcha",
        "https://example.com/captcha/verify",
        "https://example.com/challenge",
        "https://example.com/challenges/verify",
        "https://example.com/cdn-cgi/challenge-platform/h/b",
        "https://example.com/security-verification",
        "https://example.com/security%20verification",
    ],
)
def test_real_challenge_paths_still_skip_forced_dark(url):
    assert _applies(url) is False


@pytest.mark.parametrize(
    "url",
    [
        "https://www.google.com/search?q=mei",
        "https://www.youtube.com/watch?v=1",
        "https://www.bing.com/search?q=mei",
        "https://claude.ai/chat",
        "https://chatgpt.com/",
        "https://gemini.google.com/app",
        "https://copilot.microsoft.com/",
        "https://www.perplexity.ai/",
    ],
)
def test_existing_skip_hosts_still_skip_forced_dark(url):
    assert _applies(url) is False
