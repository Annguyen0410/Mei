"""Userscript header validation, manager service, and isolated-world injection."""
from __future__ import annotations

import os
import tempfile
import unittest

import litebrowser  # noqa: F401 - activates the Qt compatibility shim first
from litebrowser.core import userscript_header
from litebrowser.services import safe_http, userscript_service
from litebrowser.ui.main_window.window_nav_mixins import NavLifecycleMixin

SCRIPT = """// ==UserScript==
// @name        Example Tweak
// @namespace   https://example.test/
// @version     2.3
// @description Adds a button
// @match       https://example.com/*
// @exclude     https://example.com/private/*
// @run-at      document-end
// @grant       none
// ==/UserScript==
document.body.dataset.mei = "1";
"""

ISOLATED_SCRIPT = """// ==UserScript==
// @name        Isolated Tweak
// @match       https://example.com/*
// ==/UserScript==
document.body.dataset.iso = "1";
"""


class _FakeResponse:
    def __init__(self, body, *, status=200, headers=None, url="https://example.test/x.user.js"):
        self.body = body
        self.status = status
        self.headers = headers or {}
        self.url = url


class _FakePage:
    def __init__(self):
        self.calls = []

    def runJavaScript(self, script, worldId=None):
        self.calls.append((script, worldId))


class _FakeBrowser:
    def __init__(self, page):
        self._page = page

    def page(self):
        return self._page


class _OneArgPage:
    def __init__(self):
        self.scripts = []

    def runJavaScript(self, script):
        self.scripts.append(script)


class TestHeaderParsing(unittest.TestCase):
    def test_full_metadata_is_parsed(self):
        details = userscript_header.parse_user_script_details(SCRIPT)
        self.assertEqual(details["name"], "Example Tweak")
        self.assertEqual(details["namespace"], "https://example.test/")
        self.assertEqual(details["version"], "2.3")
        self.assertEqual(details["description"], "Adds a button")
        self.assertEqual(details["matches"], ["https://example.com/*"])
        self.assertEqual(details["excludes"], ["https://example.com/private/*"])
        self.assertEqual(details["run_at"], "document-end")
        self.assertEqual(details["grants"], ["none"])
        self.assertEqual(details["world"], "main", "@grant none keeps page-context scripts working")
        self.assertEqual(details["errors"], [])
        self.assertEqual(details["warnings"], [])

    def test_header_script_defaults_to_isolated_world(self):
        details = userscript_header.parse_user_script_details(ISOLATED_SCRIPT)
        self.assertEqual(details["world"], "isolated")
        self.assertEqual(details["errors"], [])

    def test_legacy_headerless_script_stays_in_main_world(self):
        details = userscript_header.parse_user_script_details("document.body.style.color = 'red';")
        self.assertFalse(details["has_header"])
        self.assertEqual(details["world"], "main")
        self.assertEqual(details["matches"], [])

    def test_explicit_world_override(self):
        main = userscript_header.parse_user_script_details(
            "// ==UserScript==\n// @name X\n// @mei-world main\n// ==/UserScript==\n1;"
        )
        self.assertEqual(main["world"], "main")
        iso = userscript_header.parse_user_script_details(
            "// ==UserScript==\n// @name X\n// @grant none\n// @mei-world isolated\n// ==/UserScript==\n1;"
        )
        self.assertEqual(iso["world"], "isolated")
        bad = userscript_header.parse_user_script_details(
            "// ==UserScript==\n// @name X\n// @mei-world sideways\n// ==/UserScript==\n1;"
        )
        self.assertTrue(any("isolated" in error for error in bad["errors"]))

    def test_invalid_patterns_and_unclosed_header_are_errors(self):
        invalid = userscript_header.parse_user_script_details(
            "// ==UserScript==\n// @name X\n// @match not-a-pattern\n// ==/UserScript==\n1;"
        )
        self.assertTrue(invalid["errors"])
        unclosed = userscript_header.parse_user_script_details(
            "// ==UserScript==\n// @name X\n// @match https://x.test/*\n1;"
        )
        self.assertTrue(any("Unclosed" in error for error in unclosed["errors"]))
        empty = userscript_header.parse_user_script_details("   \n")
        self.assertTrue(empty["errors"])

    def test_warnings_cover_missing_name_require_and_run_at(self):
        details = userscript_header.parse_user_script_details(
            "// ==UserScript==\n// @require https://cdn.test/lib.js\n// @run-at document-start\n// ==/UserScript==\n1;"
        )
        self.assertFalse(details["errors"])
        joined = " ".join(details["warnings"])
        self.assertIn("No @name", joined)
        self.assertIn("@require", joined)

    def test_legacy_metadata_tuple_is_unchanged(self):
        matches, excludes, name = userscript_header.parse_user_script_metadata(ISOLATED_SCRIPT)
        self.assertEqual(matches, ["https://example.com/*"])
        self.assertEqual(excludes, [])
        self.assertEqual(name, "Isolated Tweak")


class TestUserscriptService(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ext = os.path.join(self._tmp.name, "Extensions")

    def tearDown(self):
        self._tmp.cleanup()

    def test_install_toggle_list_and_remove(self):
        info = userscript_service.install_from_text(self.ext, "example.user.js", SCRIPT)
        self.assertEqual(info["file_name"], "example.user.js")
        self.assertTrue(info["enabled"])
        self.assertEqual(info["world"], "main")
        listed = userscript_service.list_scripts(self.ext)
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["version"], "2.3")

        userscript_service.set_enabled(self.ext, "example.user.js", False)
        self.assertFalse(userscript_service.list_scripts(self.ext)[0]["enabled"])
        self.assertEqual(userscript_service.enabled_scripts(self.ext), [])

        userscript_service.set_enabled(self.ext, "example.user.js", True)
        enabled = userscript_service.enabled_scripts(self.ext)
        self.assertEqual(len(enabled), 1)
        self.assertEqual(enabled[0]["world"], "main")
        self.assertIn("dataset.mei", enabled[0]["source"])

        self.assertTrue(userscript_service.remove_script(self.ext, "example.user.js"))
        self.assertFalse(os.path.exists(os.path.join(self.ext, "example.user.js")))
        self.assertEqual(userscript_service.read_config(self.ext), {})

    def test_invalid_script_is_rejected_before_writing(self):
        with self.assertRaises(ValueError):
            userscript_service.install_from_text(
                self.ext, "bad.js", "// ==UserScript==\n// @name Bad\n// @match nope\n// ==/UserScript==\n1;"
            )
        self.assertFalse(os.path.exists(os.path.join(self.ext, "bad.js")))

    def test_fatal_errors_keep_script_listed_but_never_injected(self):
        os.makedirs(self.ext, exist_ok=True)
        broken = "// ==UserScript==\n// @name Broken\n// @match nope\n// ==/UserScript==\n1;"
        with open(os.path.join(self.ext, "broken.js"), "w", encoding="utf-8") as handle:
            handle.write(broken)
        userscript_service.write_config(self.ext, {"broken.js": True})
        listed = userscript_service.list_scripts(self.ext)
        self.assertEqual(len(listed), 1)
        self.assertTrue(listed[0]["enabled"])
        self.assertTrue(listed[0]["errors"])
        self.assertEqual(userscript_service.enabled_scripts(self.ext), [])

    def test_duplicate_install_gets_a_unique_name_and_overwrite_replaces(self):
        userscript_service.install_from_text(self.ext, "tweak.js", ISOLATED_SCRIPT)
        second = userscript_service.install_from_text(self.ext, "tweak.js", ISOLATED_SCRIPT)
        self.assertEqual(second["file_name"], "tweak-2.js")
        replaced = userscript_service.install_from_text(
            self.ext, "tweak.js", SCRIPT.replace("Example Tweak", "Replaced"), overwrite=True
        )
        self.assertEqual(replaced["file_name"], "tweak.js")
        self.assertEqual(replaced["name"], "Replaced")
        self.assertEqual(len(userscript_service.list_scripts(self.ext)), 2)

    def test_filename_sanitising_keeps_files_inside_extensions(self):
        name = userscript_service.sanitize_filename("../../evil\u0000name")
        self.assertNotIn("/", name)
        self.assertNotIn("\\", name)
        self.assertTrue(name.endswith(".js"))
        info = userscript_service.install_from_text(self.ext, "../../outside.js", ISOLATED_SCRIPT)
        self.assertEqual(info["file_name"], "outside.js")
        self.assertTrue(os.path.isfile(os.path.join(self.ext, "outside.js")))
        self.assertFalse(os.path.exists(os.path.join(self._tmp.name, "outside.js")))

    def test_install_from_file_reads_local_script(self):
        path = os.path.join(self._tmp.name, "local.user.js")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(ISOLATED_SCRIPT)
        info = userscript_service.install_from_file(self.ext, path)
        self.assertEqual(info["file_name"], "local.user.js")
        self.assertEqual(info["world"], "isolated")

    def test_install_from_url_uses_safe_fetch_and_content_disposition(self):
        seen = {}

        def fake_fetch(url, max_bytes):
            seen["url"] = url
            seen["max_bytes"] = max_bytes
            return _FakeResponse(
                ISOLATED_SCRIPT.encode("utf-8"),
                headers={"Content-Disposition": 'attachment; filename="from-header.user.js"'},
                url="https://example.test/download",
            )

        info = userscript_service.install_from_url(self.ext, "https://example.test/download", fetch_impl=fake_fetch)
        self.assertEqual(info["file_name"], "from-header.user.js")
        self.assertEqual(seen["url"], "https://example.test/download")
        self.assertEqual(seen["max_bytes"], userscript_service.MAX_SCRIPT_BYTES)

    def test_install_from_url_rejects_html_errors_and_bad_schemes(self):
        with self.assertRaises(ValueError):
            userscript_service.install_from_url(self.ext, "file:///etc/passwd")
        with self.assertRaises(ValueError):
            userscript_service.install_from_url(
                self.ext,
                "https://example.test/page",
                fetch_impl=lambda url, max_bytes: _FakeResponse(b"<!DOCTYPE html><html>nope</html>"),
            )
        with self.assertRaises(ValueError):
            userscript_service.install_from_url(
                self.ext,
                "https://example.test/page",
                fetch_impl=lambda url, max_bytes: _FakeResponse(b"x", status=404),
            )
        with self.assertRaises(ValueError):
            userscript_service.install_from_url(
                self.ext,
                "https://127.0.0.1/script.js",
                fetch_impl=lambda url, max_bytes: (_ for _ in ()).throw(
                    safe_http.UnsafeDestination("The host is a local or private address.")
                ),
            )

    def test_existing_config_shape_stays_compatible(self):
        os.makedirs(self.ext, exist_ok=True)
        path = os.path.join(self.ext, "legacy.js")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("console.log('legacy');")
        with open(os.path.join(self.ext, "extensions.json"), "w", encoding="utf-8") as handle:
            handle.write('{"legacy.js": true, "gone.js": true}')
        listed = userscript_service.list_scripts(self.ext)
        self.assertEqual([item["file_name"] for item in listed], ["legacy.js"])
        self.assertTrue(listed[0]["enabled"])
        self.assertEqual(listed[0]["world"], "main")


class TestIsolatedInjection(unittest.TestCase):
    def test_isolated_script_requests_user_world(self):
        page = _FakePage()
        mixin = NavLifecycleMixin()
        result = mixin._inject_user_script(_FakeBrowser(page), "1;", "isolated")
        self.assertEqual(result, "isolated")
        self.assertEqual(page.calls, [("1;", 2)])

    def test_main_world_script_uses_plain_run(self):
        page = _OneArgPage()
        mixin = NavLifecycleMixin()
        result = mixin._inject_user_script(_FakeBrowser(page), "1;", "main")
        self.assertEqual(result, "main")
        self.assertEqual(page.scripts, ["1;"])

    def test_one_argument_page_falls_back_to_main_world(self):
        page = _OneArgPage()
        mixin = NavLifecycleMixin()
        result = mixin._inject_user_script(_FakeBrowser(page), "1;", "isolated")
        self.assertEqual(result, "main")
        self.assertEqual(page.scripts, ["1;"])


if __name__ == "__main__":
    unittest.main()
