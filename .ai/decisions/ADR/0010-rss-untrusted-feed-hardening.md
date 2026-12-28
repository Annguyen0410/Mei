# ADR-0010 — RSS feeds are untrusted XML and http(s)-only network input

- Status: Accepted (2026-12-20)

## Context

`rss_service` fetches a user-subscribed feed URL and parses the response with
`xml.etree.ElementTree`. A fetched feed is remote, attacker-influenced data: a DTD in the
document enables entity expansion / XML bombs, and the fetch helper did not restrict the
URL scheme (a stored `file://` feed URL would read local files).

## Options

1. Add `defusedxml` as a dependency — extra runtime dependency the project does not ship.
2. Rely on ElementTree defaults — unsafe against declared entities.
3. Refuse DTD/entity markup before parsing and restrict fetch to `http`/`https`.

## Decision

Option 3.

- `_parse_entries` returns `[]` when the bytes contain a `<!DOCTYPE`, `<!ENTITY`,
  `<!ELEMENT`, `<!ATTLIST` or `<!NOTATION` declaration (case-insensitive), so the parser
  never sees an entity declaration.
- `_fetch` rejects any URL whose scheme is not `http` or `https` and caps the read at
  1 MiB. `refresh_feed` already catches `ValueError`, returning it as the feed error.

## Consequences

- Legitimate RSS/Atom feeds never declare a DTD, so supported feeds keep working.
- A feed that misuses a DTD is rejected (empty item list / fetch error) instead of expanded.
- No new dependency.

## Verification

`tests/test_matrix_services_extra.py` — `test_feeds_with_a_doctype_or_entity_are_refused`
(parametrized) and `test_fetch_refuses_non_http_schemes`.
