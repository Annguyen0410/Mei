"""MV3 v1.7: options page, read-only chrome.tabs subset, static DNR, .crx install."""
import io
import json
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
import zipfile
from unittest import mock

from litebrowser.qt import QtCore, QtWidgets
from litebrowser.services import extension_runtime, userscript_service

_APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["mei-extension-dialog-tests"])

NODE = shutil.which("node")


def _make_extension(root: str) -> None:
    os.makedirs(root, exist_ok=True)
    manifest = {
        "manifest_version": 3,
        "name": "Options And Rules",
        "version": "2.0.0",
        "description": "Options page, tabs, DNR",
        "permissions": ["storage", "tabs", "declarativeNetRequest"],
        "action": {"default_popup": "popup.html", "default_title": "Rules"},
        "options_ui": {"page": "options.html", "open_in_tab": False},
        "declarative_net_request": {
            "rule_resources": [
                {"id": "ruleset_1", "enabled": True, "path": "rules.json"},
                {"id": "ruleset_2", "enabled": False, "path": "rules.json"},
            ]
        },
        "content_scripts": [{
            "matches": ["https://example.test/*"],
            "js": ["content.js"],
            "run_at": "document_idle",
        }],
    }
    with open(os.path.join(root, "manifest.json"), "w", encoding="utf-8") as handle:
        json.dump(manifest, handle)
    with open(os.path.join(root, "content.js"), "w", encoding="utf-8") as handle:
        handle.write("document.title = chrome.i18n.getUILanguage();")
    with open(os.path.join(root, "popup.html"), "w", encoding="utf-8") as handle:
        handle.write("<!doctype html><html><body><button id='go'>Go</button></body></html>")
    with open(os.path.join(root, "options.html"), "w", encoding="utf-8") as handle:
        handle.write(
            "<!doctype html><html><head><link rel='stylesheet' href='options.css'></head>"
            "<body><h1>Options page</h1><script src='options.js'></script></body></html>"
        )
    with open(os.path.join(root, "options.css"), "w", encoding="utf-8") as handle:
        handle.write("h1 { color: rgb(1, 2, 3); }")
    with open(os.path.join(root, "options.js"), "w", encoding="utf-8") as handle:
        handle.write("chrome.tabs.query({active: true}, function(t){ document.title = t[0].title; });")
    rules = [
        {
            "id": 1,
            "priority": 1,
            "action": {"type": "block"},
            "condition": {"urlFilter": "||ads.example^", "resourceTypes": ["script", "image"]},
        },
        {
            "id": 2,
            "priority": 2,
            "action": {"type": "allow"},
            "condition": {"urlFilter": "||ads.example/ok.js", "requestDomains": ["ads.example"]},
        },
    ]
    with open(os.path.join(root, "rules.json"), "w", encoding="utf-8") as handle:
        json.dump(rules, handle)


class TestOptionsTabsAndDnr(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = os.path.join(self._tmp.name, "profile")
        self.ext_dir = os.path.join(self.base, "Extensions")
        self.source = os.path.join(self._tmp.name, "src")
        os.makedirs(self.ext_dir)
        _make_extension(self.source)

    def tearDown(self):
        self._tmp.cleanup()

    def test_manifest_options_and_rule_resources_are_parsed(self):
        manifest = extension_runtime.parse_manifest(
            json.load(open(os.path.join(self.source, "manifest.json"), encoding="utf-8"))
        )
        self.assertEqual(manifest["options_page"], "options.html")
        self.assertEqual(len(manifest["rule_resources"]), 2)
        self.assertEqual(manifest["rule_resources"][0]["path"], "rules.json")
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        self.assertTrue(installed["options_path"].endswith("options.html"))
        self.assertEqual(installed["dnr_rule_count"], 2)
        self.assertEqual(installed["dnr_errors"], [])
        listed = extension_runtime.get_extension(self.ext_dir, installed["id"])
        self.assertTrue(listed["options_path"])

    def test_options_page_document_inlines_assets_and_active_tab(self):
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        html = extension_runtime.build_extension_page_document(
            installed,
            {"theme": "dark"},
            "tok-options",
            installed["options_path"],
            active_tab={"id": 7, "url": "https://example.test/page", "title": "Example"},
        )
        self.assertIn("Options page", html)
        self.assertIn("h1 { color: rgb(1, 2, 3); }", html)
        self.assertIn("chrome.tabs.query({active: true}", html)
        self.assertIn("https://example.test/page", html)
        self.assertIn("window.chrome=", html)
        self.assertNotIn("src='options.js'", html)
        self.assertNotIn("href='options.css'", html)

    def test_missing_options_page_reports_error_but_installs(self):
        os.remove(os.path.join(self.source, "options.html"))
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        self.assertTrue(installed["options_errors"])
        self.assertEqual(installed["options_path"], "")

    def test_shim_exposes_tabs_storage_sync_i18n_platform_and_dnr(self):
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        entry = installed["content_scripts"][0]
        js = extension_runtime.build_extension_content_js(
            installed, entry, {"k": 1}, "tok-tabs"
        )
        self.assertIn("tabs: {", js)
        self.assertIn("query: tabsQuery", js)
        self.assertIn("getCurrent: tabsGetCurrent", js)
        self.assertIn("storage: {", js)
        self.assertIn("sync: localApi", js)
        self.assertIn("getPlatformInfo", js)
        self.assertIn("getUILanguage", js)
        self.assertIn("onInstalled", js)
        self.assertIn("declarativeNetRequest", js)
        self.assertIn("updateEnabledRulesets", js)
        self.assertIn("ruleset_1", js)
        if NODE:
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as handle:
                handle.write("var chrome = " + extension_runtime._shim_expression(
                    installed, {"k": 1}, "tok-tabs", active_tab={"url": "https://example.test/"}
                ) + ";\n")
                path = handle.name
            try:
                done = subprocess.run([NODE, "--check", path], capture_output=True, text=True, timeout=30)
                self.assertEqual(done.returncode, 0, done.stderr)
            finally:
                os.unlink(path)

    def test_enabled_dnr_rules_only_include_enabled_rulesets_and_extensions(self):
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        rules = extension_runtime.enabled_dnr_rules(self.ext_dir)
        self.assertEqual(len(rules), 2)
        self.assertEqual({rule["extension_id"] for rule in rules}, {installed["id"]})
        self.assertEqual(rules[0]["action"], "block")
        self.assertEqual(rules[1]["action"], "allow")
        extension_runtime.set_enabled(self.ext_dir, installed["id"], False)
        self.assertEqual(extension_runtime.enabled_dnr_rules(self.ext_dir), [])

    def test_dynamic_dnr_rules_persist_validate_and_feed_interceptor(self):
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        ext_id = installed["id"]
        token = "tok-dnr"
        add = json.dumps([{
            "id": 10,
            "priority": 3,
            "action": {"type": "block"},
            "condition": {"urlFilter": "||tracker.example^", "resourceTypes": ["script"]},
        }])
        url = extension_runtime.build_storage_message_url(
            ext_id, token, "dnr", remove="[]", add=add
        )
        self.assertTrue(extension_runtime.handle_storage_message(self.ext_dir, url, token))
        self.assertFalse(extension_runtime.handle_storage_message(self.ext_dir, url, "wrong-token"))
        info = extension_runtime.get_extension(self.ext_dir, ext_id)
        self.assertEqual(info["dynamic_rule_count"], 1)
        self.assertEqual(info["dnr_rule_count"], 3)
        self.assertEqual(info["dynamic_rules"][0]["id"], 10)
        self.assertEqual(info["dynamic_rules"][0]["action"], {"type": "block"})
        rules = extension_runtime.enabled_dnr_rules(self.ext_dir)
        dynamic = [rule for rule in rules if rule["id"] == "10"]
        self.assertEqual(len(dynamic), 1)
        self.assertEqual(dynamic[0]["url_filter"], "||tracker.example^")

        # Duplicate ids and malformed rules are rejected without changing state.
        duplicate = extension_runtime.build_storage_message_url(
            ext_id, token, "dnr", remove="[]", add=add,
        )
        self.assertFalse(extension_runtime.handle_storage_message(self.ext_dir, duplicate, token))
        malformed = extension_runtime.build_storage_message_url(
            ext_id, token, "dnr", remove="[]",
            add=json.dumps([{"id": 11, "action": {"type": "redirect"}, "condition": {}}]),
        )
        self.assertFalse(extension_runtime.handle_storage_message(self.ext_dir, malformed, token))
        self.assertEqual(
            extension_runtime.get_extension(self.ext_dir, ext_id)["dynamic_rule_count"], 1
        )

        remove = extension_runtime.build_storage_message_url(
            ext_id, token, "dnr", remove=json.dumps([10]), add="[]",
        )
        self.assertTrue(extension_runtime.handle_storage_message(self.ext_dir, remove, token))
        info = extension_runtime.get_extension(self.ext_dir, ext_id)
        self.assertEqual(info["dynamic_rule_count"], 0)
        self.assertEqual(info["dnr_rule_count"], 2)

    def test_dynamic_dnr_requires_declarative_net_request_permission(self):
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        manifest_path = os.path.join(installed["folder"], "manifest.json")
        raw = json.load(open(manifest_path, encoding="utf-8"))
        raw["permissions"] = ["storage"]
        with open(manifest_path, "w", encoding="utf-8") as handle:
            json.dump(raw, handle)
        url = extension_runtime.build_storage_message_url(
            installed["id"], "tok", "dnr", remove="[]",
            add=json.dumps([{
                "id": 1, "action": {"type": "block"},
                "condition": {"urlFilter": "||ads.example^"},
            }]),
        )
        self.assertFalse(extension_runtime.handle_storage_message(self.ext_dir, url, "tok"))
        self.assertEqual(
            extension_runtime.get_extension(self.ext_dir, installed["id"])["dynamic_rule_count"],
            0,
        )

    def test_update_enabled_rulesets_persists_and_changes_compiled_rules(self):
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        ext_id = installed["id"]
        token = "tok-rulesets"
        self.assertEqual(installed["enabled_rulesets"], ["ruleset_1"])
        toggle = extension_runtime.build_storage_message_url(
            ext_id, token, "rulesets",
            enable=json.dumps(["ruleset_2"]),
            disable=json.dumps(["ruleset_1"]),
        )
        self.assertTrue(extension_runtime.handle_storage_message(self.ext_dir, toggle, token))
        info = extension_runtime.get_extension(self.ext_dir, ext_id)
        self.assertEqual(info["enabled_rulesets"], ["ruleset_2"])
        enabled_by_id = {r["id"]: r["enabled"] for r in info["rule_resources"]}
        self.assertEqual(enabled_by_id, {"ruleset_1": False, "ruleset_2": True})
        # Both rulesets point at the same rules.json, so the loaded rule count stays 2.
        self.assertEqual(len(extension_runtime.enabled_dnr_rules(self.ext_dir)), 2)

        disable_all = extension_runtime.build_storage_message_url(
            ext_id, token, "rulesets", enable="[]", disable=json.dumps(["ruleset_2"]),
        )
        self.assertTrue(extension_runtime.handle_storage_message(self.ext_dir, disable_all, token))
        info = extension_runtime.get_extension(self.ext_dir, ext_id)
        self.assertEqual(info["enabled_rulesets"], [])
        self.assertEqual(extension_runtime.enabled_dnr_rules(self.ext_dir), [])

        unknown = extension_runtime.build_storage_message_url(
            ext_id, token, "rulesets", enable=json.dumps(["nope"]), disable="[]",
        )
        self.assertFalse(extension_runtime.handle_storage_message(self.ext_dir, unknown, token))

    def test_dynamic_dnr_and_ruleset_shim_execute_in_node(self):
        if not NODE:
            self.skipTest("node is not installed")
        installed = extension_runtime.install_extension(self.ext_dir, self.source)
        shim = extension_runtime._shim_expression(installed, {}, "tok-node")
        script = (
            "global.window = global;\n"
            "global.location = { href: 'https://example.test/page' };\n"
            "global.document = { title: '', createElement: function(){ return { style:{}, click:function(){}, parentNode:null }; }, "
            "documentElement:{ appendChild:function(){} }, body:{ appendChild:function(){} } };\n"
            "var chrome = " + shim + ";\n"
            "(async function(){\n"
            "  var before = await chrome.declarativeNetRequest.getDynamicRules();\n"
            "  if (!Array.isArray(before) || before.length !== 0) throw new Error('initial dynamic rules');\n"
            "  await chrome.declarativeNetRequest.updateDynamicRules({addRules:[{id:5, priority:2, "
            "action:{type:'block'}, condition:{urlFilter:'||ads.example^'}}]});\n"
            "  var after = await chrome.declarativeNetRequest.getDynamicRules();\n"
            "  if (after.length !== 1 || after[0].id !== 5) throw new Error('dynamic rule add');\n"
            "  var sets = await chrome.declarativeNetRequest.getEnabledRulesets();\n"
            "  if (sets.join(',') !== 'ruleset_1') throw new Error('initial rulesets');\n"
            "  await chrome.declarativeNetRequest.updateEnabledRulesets({enableRulesetIds:['ruleset_2'], disableRulesetIds:['ruleset_1']});\n"
            "  sets = await chrome.declarativeNetRequest.getEnabledRulesets();\n"
            "  if (sets.join(',') !== 'ruleset_2') throw new Error('updated rulesets');\n"
            "  await chrome.declarativeNetRequest.updateDynamicRules({removeRuleIds:[5]});\n"
            "  after = await chrome.declarativeNetRequest.getDynamicRules();\n"
            "  if (after.length !== 0) throw new Error('dynamic rule remove');\n"
            "  console.log('ok');\n"
            "})().catch(function(e){ console.error(e && e.stack || e); process.exit(1); });\n"
        )
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as handle:
            handle.write(script)
            path = handle.name
        try:
            done = subprocess.run([NODE, path], capture_output=True, text=True, timeout=30)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("ok", done.stdout)
        finally:
            os.unlink(path)


class TestCrxInstall(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ext_dir = os.path.join(self._tmp.name, "Extensions")
        self.source = os.path.join(self._tmp.name, "src")
        os.makedirs(self.ext_dir)
        _make_extension(self.source)

    def tearDown(self):
        self._tmp.cleanup()

    def _zip_bytes(self) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name in ("manifest.json", "popup.html", "content.js", "options.html", "options.js", "options.css", "rules.json"):
                archive.write(os.path.join(self.source, name), name)
        return buffer.getvalue()

    def _write_crx(self, version: int, payload: bytes) -> str:
        path = os.path.join(self._tmp.name, f"ext-{version}.crx")
        if version == 3:
            header = b"\x00" * 12  # opaque protobuf bytes: parser does not verify signatures
            blob = b"Cr24" + struct.pack("<II", 3, len(header)) + header + payload
        else:
            pub, sig = b"pub", b"sig"
            blob = b"Cr24" + struct.pack("<III", 2, len(pub), len(sig)) + pub + sig + payload
        with open(path, "wb") as handle:
            handle.write(blob)
        return path

    def test_crx3_and_crx2_install_as_unpacked_equivalent(self):
        for version in (3, 2):
            crx = self._write_crx(version, self._zip_bytes())
            installed = extension_runtime.install_extension_from_crx(self.ext_dir, crx)
            self.assertEqual(installed["name"], "Options And Rules")
            self.assertEqual(installed["dnr_rule_count"], 2)
            self.assertTrue(installed["enabled"])

    def test_bad_crx_and_unsafe_zip_path_are_rejected(self):
        bad = os.path.join(self._tmp.name, "bad.crx")
        with open(bad, "wb") as handle:
            handle.write(b"not a crx")
        with self.assertRaises(ValueError):
            extension_runtime.install_extension_from_crx(self.ext_dir, bad)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("../evil.js", "x")
            archive.writestr("manifest.json", json.dumps({"manifest_version": 3, "name": "Bad", "version": "1"}))
        crx = self._write_crx(3, buffer.getvalue())
        with self.assertRaises(ValueError):
            extension_runtime.install_extension_from_crx(self.ext_dir, crx)


class TestExtensionsDialogSimpleUX(unittest.TestCase):
    def test_dialog_has_one_install_button_and_toggles_apply_immediately(self):
        from litebrowser.ui.dialogs import sessions

        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, "profile")
            os.makedirs(os.path.join(base, "Extensions"))
            source = os.path.join(tmp, "src")
            _make_extension(source)
            host = QtWidgets.QWidget()
            host.base_dir = base
            host.ext_path = os.path.join(base, "Extensions")
            host.browsers = []
            host._dialog_stylesheet = lambda: ""
            host.invalidate_extension_cache = lambda: None
            installed = extension_runtime.install_extension(host.ext_path, source)
            script = userscript_service.install_from_text(
                host.ext_path,
                "toggle-me.user.js",
                "// ==UserScript==\n// @name Toggle Me\n// @match *://*/*\n// ==/UserScript==\n",
            )
            captured = []

            def fake_exec(dialog, *_args, **_kwargs):
                captured.append(dialog)
                return 0

            with mock.patch.object(sessions.QDialog, "exec_", fake_exec):
                sessions.show_extensions_dialog(host)
            self.assertEqual(len(captured), 1)
            dialog = captured[0]
            buttons = dialog.findChildren(QtWidgets.QPushButton)
            primaries = [b for b in buttons if b.objectName() == "PrimaryButton"]
            self.assertEqual([b.text() for b in primaries], ["Install extension…"])
            texts = {b.text() for b in buttons}
            for expected in ("Close", "Open popup", "Options", "Remove", "Install userscript…"):
                self.assertIn(expected, texts)

            ext_list = dialog.findChild(QtWidgets.QListWidget, "ExtensionsList")
            self.assertIsNotNone(ext_list)
            self.assertEqual(ext_list.count(), 1)
            self.assertEqual(ext_list.currentRow(), 0)
            item = ext_list.item(0)
            self.assertEqual(item.checkState(), QtCore.Qt.CheckState.Checked)
            item.setCheckState(QtCore.Qt.CheckState.Unchecked)
            _APP.processEvents()
            self.assertFalse(extension_runtime.get_extension(host.ext_path, installed["id"])["enabled"])
            item.setCheckState(QtCore.Qt.CheckState.Checked)
            _APP.processEvents()
            self.assertTrue(extension_runtime.get_extension(host.ext_path, installed["id"])["enabled"])

            user_list = dialog.findChild(QtWidgets.QListWidget, "UserscriptsList")
            self.assertIsNotNone(user_list)
            self.assertEqual(user_list.count(), 1)
            user_item = user_list.item(0)
            self.assertEqual(user_item.checkState(), QtCore.Qt.CheckState.Checked)
            user_item.setCheckState(QtCore.Qt.CheckState.Unchecked)
            _APP.processEvents()
            self.assertFalse(userscript_service.get_script(host.ext_path, script["file_name"])["enabled"])

            dialog.accept()
            host.deleteLater()
            _APP.processEvents()

    def test_popup_and_options_receive_the_browser_host_not_the_dialog(self):
        from litebrowser.ui.dialogs import sessions

        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, "profile")
            os.makedirs(os.path.join(base, "Extensions"))
            source = os.path.join(tmp, "src")
            _make_extension(source)
            host = QtWidgets.QWidget()
            host.base_dir = base
            host.ext_path = os.path.join(base, "Extensions")
            host.browsers = []
            host._dialog_stylesheet = lambda: ""
            host.invalidate_extension_cache = lambda: None
            extension_runtime.install_extension(host.ext_path, source)
            captured = []
            popup_calls = []

            def fake_exec(dialog, *_args, **_kwargs):
                captured.append(dialog)
                return 0

            def fake_popup(*args, **kwargs):
                popup_calls.append((args, kwargs))

            with mock.patch.object(sessions.QDialog, "exec_", fake_exec), \
                    mock.patch.object(sessions, "show_extension_popup", fake_popup):
                sessions.show_extensions_dialog(host)
                dialog = captured[0]
                buttons = {b.text(): b for b in dialog.findChildren(QtWidgets.QPushButton)}
                buttons["Open popup"].click()
                buttons["Options"].click()
            self.assertEqual(len(popup_calls), 2)
            for args, kwargs in popup_calls:
                self.assertIs(kwargs.get("host"), host)
                self.assertIsNot(args[0], host, "popup dialog is parented on the manager, host is separate")
            dialog.accept()
            host.deleteLater()
            _APP.processEvents()

    def test_extensions_manager_accepts_an_appshell_style_wrapper(self):
        from litebrowser.ui.dialogs import sessions

        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, "profile")
            os.makedirs(os.path.join(base, "Extensions"))
            source = os.path.join(tmp, "src")
            _make_extension(source)
            browser = QtWidgets.QWidget()
            browser.base_dir = base
            browser.ext_path = os.path.join(base, "Extensions")
            browser.browsers = []
            browser._dialog_stylesheet = lambda: ""
            browser.invalidate_extension_cache = lambda: None
            extension_runtime.install_extension(browser.ext_path, source)
            shell = QtWidgets.QWidget()
            shell.browser_page = browser
            captured = []
            popup_calls = []

            def fake_exec(dialog, *_args, **_kwargs):
                captured.append(dialog)
                return 0

            with mock.patch.object(sessions.QDialog, "exec_", fake_exec), \
                    mock.patch.object(
                        sessions,
                        "show_extension_popup",
                        lambda *args, **kwargs: popup_calls.append((args, kwargs)),
                    ):
                sessions.show_extensions_dialog(shell)
                dialog = captured[0]
                buttons = {b.text(): b for b in dialog.findChildren(QtWidgets.QPushButton)}
                buttons["Open popup"].click()
            self.assertEqual(len(popup_calls), 1)
            self.assertIs(popup_calls[0][1].get("host"), browser)
            dialog.accept()
            shell.deleteLater()
            browser.deleteLater()
            _APP.processEvents()


if __name__ == "__main__":
    unittest.main()
