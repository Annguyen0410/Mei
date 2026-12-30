"""Evidence tools: site matrix helpers, soak probe, memory compare, auth diagnostics."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from litebrowser.core import prefs
from litebrowser.services import sync_folder
from tools import auth_diagnostics, memory_compare, site_matrix, soak_probe


class TestSiteMatrixHelpers(unittest.TestCase):
    def test_normalize_sites_cleans_dedupes_and_adds_scheme(self):
        sites = site_matrix.normalize_sites([
            "example.com",
            " https://example.com ",
            "http://github.com",
            "# comment",
            "",
            "https://example.com/path",
        ])
        self.assertEqual(
            sites,
            ["https://example.com", "http://github.com", "https://example.com/path"],
        )

    def test_summarize_and_markdown(self):
        results = [
            {"url": "https://a.test", "status": "loaded", "facts": {"title": "A", "bodyChars": 10, "mediaElements": 1}},
            {"url": "https://b.test", "status": "timeout", "error": "timeout", "facts": {}},
            {"url": "https://c.test", "status": "error", "error": "loadFinished(false)", "facts": {}},
        ]
        summary = site_matrix.summarize(results)
        self.assertEqual(summary["counts"], {"loaded": 1, "timeout": 1, "error": 1})
        self.assertEqual(len(summary["failed"]), 2)
        markdown = site_matrix.render_markdown({
            "generated_at": "2026-01-01T00:00:00",
            "engine": {"qtwebengine": "6.140.1", "chromium": "140.0.7339.264"},
            "results": results,
            "summary": summary,
        })
        self.assertIn("| https://a.test | loaded | A |", markdown)
        self.assertIn("1/3 loaded", markdown)


class TestSoakProbeHelpers(unittest.TestCase):
    def test_summarize_samples_computes_slope_and_maxima(self):
        samples = [
            {"t": 0, "alive": True, "rss_mb": 100.0, "cpu_percent": 10.0, "processes": 3, "gpu_processes": 1},
            {"t": 1800, "alive": True, "rss_mb": 110.0, "cpu_percent": 20.0, "processes": 4, "gpu_processes": 1},
            {"t": 3600, "alive": True, "rss_mb": 120.0, "cpu_percent": 30.0, "processes": 2, "gpu_processes": 0},
        ]
        summary = soak_probe.summarize_samples(samples)
        self.assertEqual(summary["alive_samples"], 3)
        self.assertEqual(summary["rss_max_mb"], 120.0)
        self.assertEqual(summary["processes_max"], 4)
        self.assertEqual(summary["slope_mb_per_hour"], 20.0)
        self.assertEqual(summary["cpu_avg_percent"], 20.0)
        self.assertEqual(soak_probe.summarize_samples([])["alive_samples"], 0)

    def test_sample_tree_reads_current_process(self):
        sample = soak_probe.sample_tree(os.getpid())
        self.assertTrue(sample["alive"])
        self.assertGreaterEqual(sample["processes"], 1)
        self.assertGreater(sample["rss_mb"], 0.0)

    def test_parse_duration_units(self):
        self.assertEqual(soak_probe._parse_duration("30"), 30.0)
        self.assertEqual(soak_probe._parse_duration("2m"), 120.0)
        self.assertEqual(soak_probe._parse_duration("8h"), 28800.0)
        self.assertEqual(soak_probe._parse_duration("1.5s"), 1.5)


class TestMemoryCompareHelpers(unittest.TestCase):
    def test_discover_browsers_uses_injected_existing_paths(self):
        fake = {"mei": r"C:\fake\Mei.exe", "chrome": r"C:\fake\chrome.exe"}
        found = memory_compare.discover_browsers(
            exists=lambda path: path in set(fake.values()),
            extra_paths=fake,
        )
        self.assertEqual(found["mei"], fake["mei"])
        self.assertEqual(found["chrome"], fake["chrome"])
        self.assertEqual(found["edge"], "")

    def test_launch_plan_isolates_data_for_every_browser(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = memory_compare.build_launch_plan("chrome", r"C:\x\chrome.exe", "https://example.com", tmp)
            self.assertIn("--user-data-dir=", " ".join(plan["argv"]))
            self.assertTrue(os.path.isdir(plan["data_dir"]))
            mei = memory_compare.build_launch_plan("mei", r"C:\x\Mei.exe", "https://example.com", tmp)
            self.assertEqual(mei["env"]["LITEBROWSER_DATA_DIR"], mei["data_dir"])
            self.assertTrue(os.path.isfile(os.path.join(mei["data_dir"], "last_profile.txt")))
            self.assertIn("--url", mei["argv"])

    def test_summarize_comparison_ranks_lowest_rss_and_ratios(self):
        summary = memory_compare.summarize_comparison([
            {"browser": "mei", "measured": True, "rss_avg_mb": 200.0},
            {"browser": "chrome", "measured": True, "rss_avg_mb": 300.0},
            {"browser": "edge", "measured": False, "error": "not installed"},
        ])
        self.assertEqual(summary["measured"], 2)
        self.assertEqual(summary["ranking_lowest_rss"], ["mei", "chrome"])
        self.assertEqual(summary["rss_avg_ratio_vs_mei"]["chrome"], 1.5)


class TestAuthDiagnostics(unittest.TestCase):
    def test_classify_signin_page(self):
        self.assertEqual(
            auth_diagnostics.classify_signin_page(
                "Sign in - Google Accounts",
                "This browser or app may not be secure. Try using a different browser.",
                "https://accounts.google.com/signin",
            ),
            "blocked",
        )
        self.assertEqual(
            auth_diagnostics.classify_signin_page(
                "Sign in - Google Accounts",
                "Sign in with your Google Account. Email or phone",
                "https://accounts.google.com/signin",
            ),
            "sign_in_page",
        )
        self.assertEqual(auth_diagnostics.classify_signin_page("Example", "hi", "https://example.com"), "unknown")

    def test_config_report_builds_pkce_url_without_secrets(self):
        report = auth_diagnostics.config_report()
        self.assertTrue(report["redirect_is_loopback"])
        self.assertTrue(report["pkce_url_builds"])
        self.assertTrue(report["pkce_url_has_code_challenge"])
        self.assertTrue(report["pkce_url_has_method_s256"])
        self.assertIn("accounts.google.com", report["compat_hosts"])
        self.assertNotIn("client_secret", str(report).lower())

    def test_offline_report_does_not_claim_real_signin(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = prefs.ensure_profile_layout(os.path.join(tmp, "profile"))
            with mock.patch.object(
                auth_diagnostics,
                "probe_webauthn",
                return_value={"loaded": True, "facts": {"publicKeyCredential": True}},
            ) as probe:
                report = auth_diagnostics.offline_report(base)
        self.assertTrue(probe.called)
        self.assertTrue(report["manual_checks"])
        self.assertFalse(report["config"]["client_id_configured"])


class TestFolderAutoSync(unittest.TestCase):
    def test_auto_sync_preference_roundtrips_and_clamps(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = prefs.ensure_profile_layout(os.path.join(tmp, "profile"))
            self.assertEqual(prefs.get_folder_sync_auto_minutes(base), 0)
            prefs.set_folder_sync_auto_minutes(base, 15)
            self.assertEqual(prefs.get_folder_sync_auto_minutes(base), 15)
            prefs.set_folder_sync_auto_minutes(base, 9999)
            self.assertEqual(prefs.get_folder_sync_auto_minutes(base), 240)
            prefs.set_folder_sync_auto_minutes(base, "junk")
            self.assertEqual(prefs.get_folder_sync_auto_minutes(base), 0)

    def test_sync_uses_lock_wrapper(self):
        self.assertTrue(hasattr(sync_folder, "_SYNC_LOCK"))
        with tempfile.TemporaryDirectory() as tmp:
            base = prefs.ensure_profile_layout(os.path.join(tmp, "profile"))
            report = sync_folder.sync(base, apply=False)
            self.assertFalse(report["enabled"])


if __name__ == "__main__":
    unittest.main()
