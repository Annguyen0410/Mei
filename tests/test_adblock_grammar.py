"""Adblock grammar upgrade (P1-12, partial): domain rules with $ options.

Pins what the parser accepts and, just as importantly, what it still refuses.
Path/substring rules, regex rules, cosmetic filters and unsupported options
must be skipped — never silently interpreted as a domain block.
"""
from __future__ import annotations

import os
import tempfile
import unittest

from litebrowser.browser import adblock


class TestRuleParser(unittest.TestCase):
    def test_plain_and_exception_domains_still_parse(self):
        self.assertEqual(adblock._filter_rule("||ads.example^"), ("block", "ads.example"))
        self.assertEqual(adblock._filter_rule("bare.example"), ("block", "bare.example"))
        self.assertEqual(
            adblock._filter_rule("@@||good.example^"), ("allow", "good.example")
        )

    def test_supported_options_parse(self):
        rule = adblock._parse_filter_rule("||ads.example^$third-party,script")
        self.assertIsNotNone(rule)
        self.assertEqual(rule["domain"], "ads.example")
        self.assertEqual(rule["options"]["party"], "third")
        self.assertEqual(rule["options"]["types"], {"script"})

        scoped = adblock._parse_filter_rule(
            "@@||cdn.example^$domain=trusted.example|~skip.example,image"
        )
        self.assertEqual(scoped["kind"], "allow")
        self.assertEqual(scoped["options"]["domains"], ["trusted.example"])
        self.assertEqual(scoped["options"]["exclude_domains"], ["skip.example"])
        self.assertEqual(scoped["options"]["types"], {"image"})

        first_party = adblock._parse_filter_rule("ads.example$~third-party")
        self.assertIsNone(first_party, "negated third-party is not supported yet")

    def test_unsupported_syntax_is_skipped(self):
        for line in (
            "example.com##.ad-banner",
            "example.com#@#.ad-banner",
            "||ads.example^$redirect=noop.js",
            "||ads.example^$domain=not a domain",
            "not a domain",
            "/ads(group|alt)/",
            "/ads.*.*.*.*.*.*.*x/",
        ):
            self.assertIsNone(adblock._parse_filter_rule(line), line)

    def test_safe_regex_removeparam_and_badfilter_parse(self):
        regex_rule = adblock._parse_filter_rule("/ads[0-9]+/")
        self.assertIsNotNone(regex_rule)
        self.assertIsNotNone(regex_rule["regex"])
        remove = adblock._parse_filter_rule("||ads.example^$removeparam=utm_source")
        self.assertEqual(remove["options"]["removeparam"], "utm_source")
        bad = adblock._parse_filter_rule("||ads.example^$badfilter")
        self.assertTrue(bad["badfilter"])

    def test_unsafe_regex_subset_is_refused(self):
        for line in (
            "/(a|b)ads/",
            "/ads(?=x)/",
            "/ads{100,}/",
            "/(ads)\\1/",
            "/ads{1,999}/",
        ):
            self.assertIsNone(adblock._parse_filter_rule(line), line)

    def test_removeparam_redirects_instead_of_blocking(self):
        blocker = _blocker(["||site.example^$removeparam=utm_source"])
        info = _Info(
            "https://site.example/page?utm_source=news&id=7",
            first_party="https://site.example/",
            resource_type="MainFrame",
        )
        blocker.interceptRequest(info)
        self.assertFalse(info.blocked)
        self.assertEqual(info.redirected, "https://site.example/page?id=7")

    def test_badfilter_disables_the_matching_rule(self):
        blocker = _blocker(["||ads.example^", "||ads.example^$badfilter"])
        info = _Info(
            "https://ads.example/x.js",
            first_party="https://site.example/page",
            resource_type="Script",
        )
        blocker.interceptRequest(info)
        self.assertFalse(info.blocked)

    def test_safe_regex_blocks_matching_path(self):
        blocker = _blocker(["/ads[0-9]+/"])
        blocked = _Info(
            "https://cdn.example/ads123.js",
            first_party="https://site.example/",
            resource_type="Script",
        )
        blocker.interceptRequest(blocked)
        self.assertTrue(blocked.blocked)
        allowed = _Info(
            "https://cdn.example/content.js",
            first_party="https://site.example/",
            resource_type="Script",
        )
        blocker.interceptRequest(allowed)
        self.assertFalse(allowed.blocked)

    def test_path_and_wildcard_rules_parse(self):
        rule = adblock._parse_filter_rule("||example.com/ads/*.js$script")
        self.assertIsNotNone(rule)
        self.assertFalse(rule["plain"])
        self.assertEqual(rule["domain"], "example.com")
        self.assertEqual(rule["options"]["types"], {"script"})
        self.assertIsNotNone(rule["regex"])

        generic = adblock._parse_filter_rule("/ads/banner*")
        self.assertIsNotNone(generic)
        self.assertEqual(generic["domain"], "")
        self.assertEqual(generic["token"], "/ads/banner")

        anchored = adblock._parse_filter_rule("|https://ads.example^")
        self.assertIsNotNone(anchored)
        self.assertEqual(anchored["domain"], "")

        bounded = adblock._parse_filter_rule("||ads.example/" + "a" * 600)
        self.assertIsNone(bounded)
        self.assertIsNone(adblock._parse_filter_rule("||ads.example/" + "*" * 20))

    def test_bounded_rules_keeps_option_and_path_rules(self):
        rules, problem = adblock._bounded_rules(
            "! comment\n||ads.example^$third-party\n||plain.example^\n"
            "||example.com/ads/*.js\n/ads/banner*\n##.ad\n/ads[0-9]+/\n"
        )
        self.assertEqual(problem, "")
        self.assertIn("||ads.example^$third-party", rules)
        self.assertIn("||plain.example^", rules)
        self.assertIn("||example.com/ads/*.js", rules)
        self.assertIn("/ads/banner*", rules)
        self.assertIn("/ads[0-9]+/", rules)
        self.assertNotIn("##.ad", rules)

    def test_compiled_loader_splits_domain_sets_and_conditional_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "filters.txt")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    "||plain.example^\n"
                    "@@||good.example^\n"
                    "||ads.example^$third-party,script\n"
                    "@@||allowed.example^$domain=site.example\n"
                    "##.cosmetic\n"
                )
            blocked, allowed, conditional = adblock._load_filter_compiled(path)
            self.assertEqual(adblock.load_domains_from_filter_file(path), {"plain.example"})
        self.assertEqual(blocked, {"plain.example"})
        self.assertEqual(allowed, {"good.example"})
        self.assertEqual(len(conditional), 2)
        self.assertEqual(conditional[0]["domain"], "ads.example")
        self.assertEqual(conditional[1]["kind"], "allow")


class _Info:
    def __init__(self, url, first_party="", resource_type="Script"):
        self._url = url
        self._first_party = first_party
        self._type = resource_type
        self.blocked = False
        self.redirected = None
        self.headers = {}

    def requestUrl(self):
        from PyQt5.QtCore import QUrl

        return QUrl(self._url)

    def firstPartyUrl(self):
        from PyQt5.QtCore import QUrl

        return QUrl(self._first_party)

    def resourceType(self):
        return self._type

    def setHttpHeader(self, key, value):
        self.headers[key] = value

    def redirect(self, url):
        self.redirected = url.toString() if hasattr(url, "toString") else str(url)

    def block(self, value):
        self.blocked = value


def _blocker(rule_lines):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "filters.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(rule_lines) + "\n")
        blocker = adblock.TrackingBlocker(base_dir=None)
        (
            blocker._filter_file_domains,
            blocker._filter_file_allowed,
            blocker._filter_conditional,
        ) = adblock._load_filter_compiled(path)
        blocker._all_blocked_domains = blocker._blocked_domains | frozenset(
            blocker._filter_file_domains
        )
        return blocker


class TestConditionalInterception(unittest.TestCase):
    def test_third_party_script_is_blocked_but_first_party_is_not(self):
        blocker = _blocker(["||ads.example^$third-party,script"])
        third = _Info(
            "https://ads.example/t.js",
            first_party="https://site.example/page",
            resource_type="Script",
        )
        blocker.interceptRequest(third)
        self.assertTrue(third.blocked)

        first = _Info(
            "https://ads.example/t.js",
            first_party="https://ads.example/page",
            resource_type="Script",
        )
        blocker.interceptRequest(first)
        self.assertFalse(first.blocked)

        other_type = _Info(
            "https://ads.example/pixel.png",
            first_party="https://site.example/page",
            resource_type="Image",
        )
        blocker.interceptRequest(other_type)
        self.assertFalse(other_type.blocked)

    def test_qt_enum_style_resource_type_maps(self):
        blocker = _blocker(["||ads.example^$image"])
        info = _Info(
            "https://cdn.ads.example/pixel.png",
            first_party="https://site.example/page",
            resource_type="ResourceType.Image",
        )
        blocker.interceptRequest(info)
        self.assertTrue(info.blocked)

    def test_domain_option_scopes_the_rule(self):
        blocker = _blocker(["||ads.example^$domain=trusted.example"])
        on_site = _Info(
            "https://ads.example/x.js",
            first_party="https://shop.trusted.example/page",
            resource_type="Script",
        )
        blocker.interceptRequest(on_site)
        self.assertTrue(on_site.blocked)
        elsewhere = _Info(
            "https://ads.example/x.js",
            first_party="https://other.example/page",
            resource_type="Script",
        )
        blocker.interceptRequest(elsewhere)
        self.assertFalse(elsewhere.blocked)

    def test_exception_wins_over_conditional_block(self):
        blocker = _blocker(
            [
                "||ads.example^$third-party",
                "@@||ads.example^$domain=good.example",
                "@@||ads.example^",
            ]
        )
        info = _Info(
            "https://ads.example/x.js",
            first_party="https://good.example/page",
            resource_type="Script",
        )
        blocker.interceptRequest(info)
        self.assertFalse(info.blocked)

    def test_unknown_resource_type_does_not_satisfy_typed_rules(self):
        blocker = _blocker(["||ads.example^$image"])
        info = _Info(
            "https://ads.example/x.js",
            first_party="https://site.example/page",
            resource_type=None,
        )
        blocker.interceptRequest(info)
        self.assertFalse(info.blocked)

    def test_path_and_wildcard_rules_match_the_request_url(self):
        blocker = _blocker(["||ads.example/track/*.js", "/banner-ad."])
        self.assertTrue(
            blocker._conditional_rule_blocks(
                "https://cdn.ads.example/track/v2/loader.js",
                "cdn.ads.example",
                "https://site.example/",
                "script",
            )
        )
        self.assertFalse(
            blocker._conditional_rule_blocks(
                "https://cdn.ads.example/other/loader.js",
                "cdn.ads.example",
                "https://site.example/",
                "script",
            )
        )
        self.assertTrue(
            blocker._conditional_rule_blocks(
                "https://site.example/img/banner-ad.png",
                "site.example",
                "https://site.example/",
                "image",
            )
        )
        self.assertFalse(
            blocker._conditional_rule_blocks(
                "https://site.example/img/banner.png",
                "site.example",
                "https://site.example/",
                "image",
            )
        )

    def test_generic_path_exception_overrides_generic_path_block(self):
        blocker = _blocker(["/ads/", "@@/ads/allowed.js"])
        self.assertTrue(
            blocker._conditional_rule_blocks(
                "https://site.example/ads/x.js",
                "site.example",
                "https://site.example/",
                "script",
            )
        )
        self.assertFalse(
            blocker._conditional_rule_blocks(
                "https://site.example/ads/allowed.js",
                "site.example",
                "https://site.example/",
                "script",
            )
        )

    def test_plain_domain_rule_still_blocks_every_request(self):
        blocker = _blocker(["||plain.example^"])
        info = _Info(
            "https://sub.plain.example/a.js",
            first_party="https://site.example/page",
            resource_type="Script",
        )
        blocker.interceptRequest(info)
        self.assertTrue(info.blocked)


if __name__ == "__main__":
    unittest.main()
