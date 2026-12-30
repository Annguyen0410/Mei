"""Manifest V3 extension runtime subset (services/extension_runtime.py)."""
import json
import os
import tempfile
import unittest

from litebrowser.services import extension_runtime


def _manifest(**overrides):
    data = {
        "manifest_version": 3,
        "name": "Sample Reader",
        "version": "1.2.3",
        "description": "A small content-script extension",
        "permissions": ["storage", "tabs"],
        "content_scripts": [
            {
                "matches": ["https://example.test/*"],
                "js": ["content.js"],
                "css": ["content.css"],
                "run_at": "document_idle",
            }
        ],
        "action": {"default_popup": "popup.html", "default_title": "Sample"},
    }
    data.update(overrides)
    return data


class _ExtCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = os.path.join(self._tmp.name, "profile")
        self.ext_dir = os.path.join(self.base, "Extensions")
        self.source = os.path.join(self._tmp.name, "src-ext")
        os.makedirs(self.ext_dir)
        os.makedirs(self.source)
        with open(os.path.join(self.source, "manifest.json"), "w", encoding="utf-8") as handle:
            json.dump(_manifest(), handle)
        with open(os.path.join(self.source, "content.js"), "w", encoding="utf-8") as handle:
            handle.write("document.documentElement.dataset.meiSample = chrome.runtime.id;")
        with open(os.path.join(self.source, "content.css"), "w", encoding="utf-8") as handle:
            handle.write("body { outline: 1px solid transparent; }")
        with open(os.path.join(self.source, "popup.html"), "w", encoding="utf-8") as handle:
            handle.write(
                "<!doctype html><html><head><link rel='stylesheet' href='content.css'></head>"
                "<body><button id='go'>Save</button><script src='popup.js'></script></body></html>"
            )
        with open(os.path.join(self.source, "popup.js"), "w", encoding="utf-8") as handle:
            handle.write("chrome.storage.local.set({opened: true});")

    def tearDown(self):
        self._tmp.cleanup()


class TestManifestParsing(unittest.TestCase):
    def test_valid_v3_manifest_is_normalised(self):
        parsed = extension_runtime.parse_manifest(_manifest())
        self.assertEqual(parsed["name"], "Sample Reader")
        self.assertEqual(parsed["version"], "1.2.3")
        self.assertEqual(parsed["permissions"], ["storage", "tabs"])
        self.assertEqual(parsed["action"]["default_popup"], "popup.html")
        self.assertTrue(any("tabs" in warning for warning in parsed["warnings"]))
        self.assertEqual(parsed["content_scripts"][0]["js"], ["content.js"])
        self.assertEqual(parsed["content_scripts"][0]["css"], ["content.css"])

    def test_manifest_version_must_be_three(self):
        with self.assertRaises(ValueError):
            extension_runtime.parse_manifest(_manifest(manifest_version=2))
        with self.assertRaises(ValueError):
            extension_runtime.parse_manifest({"manifest_version": 3})

    def test_paths_cannot_escape_the_extension(self):
        parsed = extension_runtime.parse_manifest(
            _manifest(
                content_scripts=[{
                    "matches": ["https://example.test/*"],
                    "js": ["../evil.js", "/abs.js", "ok.js"],
                    "css": ["../evil.css"],
                }]
            )
        )
        entry = parsed["content_scripts"][0]
        self.assertEqual(entry["js"], ["ok.js"])
        self.assertEqual(entry["css"], [])

    def test_background_worker_is_reported_unsupported(self):
        parsed = extension_runtime.parse_manifest(
            _manifest(background={"service_worker": "background.js"})
        )
        self.assertTrue(any("service_worker" in warning for warning in parsed["warnings"]))

    def test_extension_id_is_safe(self):
        self.assertEqual(extension_runtime.normalize_extension_id("My Extension!!"), "my-extension")
        self.assertEqual(extension_runtime.normalize_extension_id("../../etc"), "etc")
        self.assertTrue(extension_runtime.normalize_extension_id("!!!").isalnum())


class TestInstallAndStorage(_ExtCase):
    def test_install_copies_files_and_lists_extension(self):
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        self.assertEqual(installed["id"], "sample-reader")
        self.assertTrue(installed["enabled"])
        self.assertEqual(len(installed["content_scripts"]), 1)
        self.assertEqual(
            installed["content_scripts"][0]["js_sources"][0][:14],
            "document.docum",
        )
        self.assertEqual(installed["popup_path"].replace("\\", "/").rsplit("/", 1)[-1], "popup.html")
        listed = extension_runtime.list_extensions(self.ext_dir)
        self.assertEqual(len(listed), 1)
        self.assertEqual(extension_runtime.get_extension(self.ext_dir, "sample-reader")["name"], "Sample Reader")

    def test_install_skips_hidden_and_unsupported_files(self):
        with open(os.path.join(self.source, "payload.exe"), "wb") as handle:
            handle.write(b"MZ")
        with open(os.path.join(self.source, ".secret"), "w", encoding="utf-8") as handle:
            handle.write("nope")
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        files = os.listdir(installed["folder"])
        self.assertNotIn("payload.exe", files)
        self.assertNotIn(".secret", files)

    def test_reinstall_preserves_storage_and_can_disable(self):
        extension_runtime.install_extension(self.ext_dir, self.source)
        self.assertTrue(extension_runtime.save_extension_storage(self.ext_dir, "sample-reader", {"count": 2}))
        self.assertTrue(extension_runtime.set_enabled(self.ext_dir, "sample-reader", False))
        self.assertEqual(extension_runtime.enabled_extensions(self.ext_dir), [])
        reinstalled = extension_runtime.install_extension(self.ext_dir, self.source)
        self.assertEqual(reinstalled["storage"], {"count": 2})

    def test_storage_budget_rejects_oversized_value(self):
        extension_runtime.install_extension(self.ext_dir, self.source)
        with self.assertRaises(ValueError):
            extension_runtime.save_extension_storage(
                self.ext_dir, "sample-reader", {"big": "x" * (extension_runtime.MAX_STORAGE_BYTES + 10)}
            )

    def test_remove_deletes_extension_and_config_entry(self):
        extension_runtime.install_extension(self.ext_dir, self.source)
        self.assertTrue(extension_runtime.remove_extension(self.ext_dir, "sample-reader"))
        self.assertIsNone(extension_runtime.get_extension(self.ext_dir, "sample-reader"))
        self.assertEqual(extension_runtime.read_config(self.ext_dir), {})
        self.assertFalse(extension_runtime.remove_extension(self.ext_dir, "../outside"))

    def test_reinject_with_unreadable_manifest_is_reported_not_crashed(self):
        extension_runtime.install_extension(self.ext_dir, self.source)
        # An existing id folder whose manifest got corrupted stays listed with an error.
        folder = os.path.join(self.ext_dir, "mv3", "sample-reader")
        with open(os.path.join(folder, "manifest.json"), "w", encoding="utf-8") as handle:
            handle.write("{not json")
        listed = extension_runtime.list_extensions(self.ext_dir)
        self.assertEqual(len(listed), 1)
        self.assertTrue(listed[0]["errors"])


class TestGeneratedJavaScript(_ExtCase):
    def test_content_script_carries_shim_and_sources(self):
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        entry = installed["content_scripts"][0]
        js = extension_runtime.build_extension_content_js(
            installed, entry, {"saved": "yes"}, "tok-abc"
        )
        self.assertIn("chrome.runtime.id", js)
        self.assertIn("mei-capture://ext-storage", js)
        self.assertIn("storage: {", js)
        self.assertIn("local: {", js)
        self.assertIn("saved", js)
        self.assertIn("tok-abc", js)
        self.assertIn("mei-ext-style-", js)
        self.assertIn("document.documentElement.dataset.meiSample", js)

    def test_popup_document_inlines_scripts_styles_and_shim(self):
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        html = extension_runtime.build_popup_document(installed, {"k": 1}, "tok-pop")
        self.assertIn("window.chrome=", html)
        self.assertIn("chrome.storage.local.set({opened: true});", html)
        self.assertIn("body { outline:", html)
        self.assertNotIn("src='popup.js'", html)
        self.assertNotIn("href='content.css'", html)

    def test_popup_without_file_gets_placeholder(self):
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        installed["popup_path"] = ""
        html = extension_runtime.build_popup_document(installed, {}, "t")
        self.assertIn("no action popup", html)
        self.assertIn("window.chrome=", html)


class TestStorageMessages(_ExtCase):
    def _install(self):
        extension_runtime.install_extension(self.ext_dir, self.source)

    def test_storage_set_remove_clear_roundtrip(self):
        self._install()
        token = "page-token-123"
        url = extension_runtime.build_storage_message_url(
            "sample-reader", token, "set", data=json.dumps({"a": 1, "b": "two"})
        )
        self.assertTrue(extension_runtime.handle_storage_message(self.ext_dir, url, token))
        self.assertEqual(
            extension_runtime.extension_storage(self.ext_dir, "sample-reader"), {"a": 1, "b": "two"}
        )
        url = extension_runtime.build_storage_message_url(
            "sample-reader", token, "remove", keys=json.dumps(["a"])
        )
        self.assertTrue(extension_runtime.handle_storage_message(self.ext_dir, url, token))
        self.assertEqual(extension_runtime.extension_storage(self.ext_dir, "sample-reader"), {"b": "two"})
        url = extension_runtime.build_storage_message_url("sample-reader", token, "clear")
        self.assertTrue(extension_runtime.handle_storage_message(self.ext_dir, url, token))
        self.assertEqual(extension_runtime.extension_storage(self.ext_dir, "sample-reader"), {})

    def test_wrong_token_or_scheme_is_rejected(self):
        self._install()
        url = extension_runtime.build_storage_message_url(
            "sample-reader", "stolen", "set", data=json.dumps({"pwn": True})
        )
        self.assertFalse(extension_runtime.handle_storage_message(self.ext_dir, url, "real-token"))
        self.assertFalse(
            extension_runtime.handle_storage_message(
                self.ext_dir, "mei-capture://capture/note?text=hi", "real-token"
            )
        )
        self.assertEqual(extension_runtime.extension_storage(self.ext_dir, "sample-reader"), {})

    def test_unknown_extension_and_bad_payloads_are_rejected(self):
        self._install()
        url = extension_runtime.build_storage_message_url(
            "missing-ext", "t", "set", data=json.dumps({"a": 1})
        )
        self.assertFalse(extension_runtime.handle_storage_message(self.ext_dir, url, "t"))
        url = extension_runtime.build_storage_message_url(
            "sample-reader", "t", "set", data="not-json"
        )
        self.assertFalse(extension_runtime.handle_storage_message(self.ext_dir, url, "t"))
        url = extension_runtime.build_storage_message_url("sample-reader", "t", "bogus")
        self.assertFalse(extension_runtime.handle_storage_message(self.ext_dir, url, "t"))


if __name__ == "__main__":
    unittest.main()
