"""Element-hiding (cosmetic) adblock subset in browser/adblock.py."""
import os
import tempfile
import unittest

from litebrowser.browser import adblock


class TestCosmeticParser(unittest.TestCase):
    def test_generic_and_domain_scoped_selectors(self):
        generic = adblock._parse_cosmetic_rule("##.ad-banner")
        self.assertEqual(
            generic, {"kind": "hide", "domains": [], "exclude_domains": [], "selector": ".ad-banner"}
        )
        scoped = adblock._parse_cosmetic_rule("example.com,news.example.org##div.sponsor > a")
        self.assertEqual(scoped["domains"], ["example.com", "news.example.org"])
        self.assertEqual(scoped["selector"], "div.sponsor > a")
        excluded = adblock._parse_cosmetic_rule("example.com,~shop.example.com##.promo")
        self.assertEqual(excluded["exclude_domains"], ["shop.example.com"])
        self.assertEqual(excluded["kind"], "hide")

    def test_exception_rules_are_recognised(self):
        parsed = adblock._parse_cosmetic_rule("example.com#@#.ad-banner")
        self.assertEqual(parsed["kind"], "allow")
        self.assertEqual(parsed["selector"], ".ad-banner")

    def test_dangerous_or_unsupported_filters_are_skipped(self):
        rejected = [
            "",
            "! comment",
            "example.com##.ad { background: url(https://evil) }",
            "example.com##.ad;color:red",
            "example.com##.ad\nbody{}",
            "example.com##+js(set-constant, foo, true)",
            "example.com#?#.ad:has-text(Sponsored)",
            "example.com#$#body { overflow: auto }",
            "###",
            "##@import 'https://evil'",
            "bad domain##.ad",
            "example.com##" + "a" * 400,
        ]
        for line in rejected:
            with self.subTest(line=line[:60]):
                self.assertIsNone(adblock._parse_cosmetic_rule(line))

    def test_rules_are_loaded_with_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "list.txt")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("! comment\n")
                handle.write("||ads.example.com^\n")
                handle.write("##.ad-slot\n")
                handle.write("example.com##.promo\n")
                handle.write("example.com#@#.promo\n")
                handle.write("example.com##.bad { color: red }\n")
            rules = adblock._load_cosmetic_rules(path)
            self.assertEqual([r["selector"] for r in rules], [".ad-slot", ".promo", ".promo"])


class TestCosmeticCss(unittest.TestCase):
    def _rules(self):
        return [
            {"kind": "hide", "domains": [], "exclude_domains": [], "selector": ".ad-slot"},
            {"kind": "hide", "domains": ["example.com"], "exclude_domains": [], "selector": ".promo"},
            {"kind": "hide", "domains": ["example.com"], "exclude_domains": ["shop.example.com"], "selector": ".cart-promo"},
            {"kind": "allow", "domains": ["example.com"], "exclude_domains": [], "selector": ".promo"},
        ]

    def test_domain_matching_and_exceptions(self):
        css = adblock.cosmetic_css_for_url(self._rules(), "https://example.com/article")
        self.assertIn(".ad-slot{display:none !important;}", css)
        self.assertIn(".cart-promo{display:none !important;}", css)
        self.assertNotIn(".promo{", css, "an #@# exception must cancel the hide rule")
        other = adblock.cosmetic_css_for_url(self._rules(), "https://other.test/")
        self.assertIn(".ad-slot", other)
        self.assertNotIn(".cart-promo", other)
        excluded = adblock.cosmetic_css_for_url(self._rules(), "https://shop.example.com/cart")
        self.assertNotIn(".cart-promo", excluded)
        self.assertEqual(adblock.cosmetic_css_for_url([], "https://example.com"), "")

    def test_css_is_capped_and_js_builder_cleans_styles(self):
        rules = [
            {"kind": "hide", "domains": [], "exclude_domains": [], "selector": f".ad-{i}"}
            for i in range(10)
        ]
        css = adblock.cosmetic_css_for_url(rules, "https://example.com")
        self.assertEqual(css.count("display:none"), 10)
        script_on = adblock.build_cosmetic_css_js(css)
        self.assertIn("mei-adblock-cosmetic", script_on)
        self.assertIn("textContent", script_on)
        script_off = adblock.build_cosmetic_css_js("")
        self.assertIn("removeChild", script_off)
        self.assertNotIn("mei-adblock-cosmetic',", script_off.replace("getElementById('mei-adblock-cosmetic')", ""))


if __name__ == "__main__":
    unittest.main()
