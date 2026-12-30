# ADR-0019 — Adblock network-rule subset (P1-12 partial)

- Status: Accepted
- Date: 2026-12-30

## Context

The interceptor originally understood only `||domain^` / bare domain blocks and
`@@` domain exceptions. EasyList subscriptions also contain path/wildcard rules
and `$` options, so those rules were all skipped. Full EasyList/uBlock grammar
(regex, cosmetic filters, scriptlets, procedural filters) is not safe or
practical to emulate in a request interceptor.

## Decision

1. `_parse_filter_rule` accepts:
   - plain domain rules (fast suffix sets, unchanged hot path);
   - `@@` exceptions (still win over every blocking rule);
   - path/wildcard URL patterns with `*`, `^`, leading `|` and trailing `|`;
   - `$third-party`/`$first-party`/`$domain=a|~b`, resource-type options
     (`script`, `image`, `stylesheet`, `xmlhttprequest`, `subdocument`, `media`,
     `font`, `document`, `object`, `ping`, `websocket`, `other`), `$match-case`
     and `$important`.
2. Strictly bounded parser: max 512 pattern chars, max 8 wildcards, file/line/
   rule caps unchanged. Regex rules (`/…/` with regex metacharacters), cosmetic
   filters (`##`, `#@#`, `#?#`, `#$#`, `#%#`), raw HTML/whitespace lines and any
   unsupported option are skipped rather than guessed at.
3. Conditional/path rules are bucketed by host suffix (domain-anchored) or use
   a literal-token prefilter before a bounded, escaped regex. Resource types are
   mapped from Qt's `QWebEngineUrlRequestInfo.resourceType()`; unknown types do
   not satisfy typed rules.
4. UI copy continues to state that cosmetic filters, regex rules and unsupported
   `$` options are not applied.

## Verification

- `tests/test_adblock_grammar.py` — parser accept/reject cases, bounds,
  domain/path/wildcard interception, third-party/domain/type options, exception
  precedence, unknown resource type and plain-domain hot path.
- `tests/test_adblock.py`, `tests/test_adblock_subscriptions.py`,
  `tests/test_adblock_ui_honesty.py` — existing hot-path performance, cache
  safety and honest UI copy.
