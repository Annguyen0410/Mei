# ADR-0026 — Integration hardening: complete data coverage, unified search, links and provenance

- Status: Accepted
- Date: 2026-12-30
- Scope: data ownership/backups, search indexing, cross-feature integration,
  sync, UI refresh after bridge writes, translation/media notes

## Context

The senior-engineer integration audit found four P0 gaps and several P1/P2
gaps:

1. `highlights.json`, `reading_memory.json` + `reading_memory/*.txt`,
   `snapshots.json` + `snapshots/*`, and `review_history.json` were written by
   production features but absent from `core/storage_catalog.STORES`, so
   backup, restore and integrity silently skipped user data.
2. Library search and the palette/AI index did not agree: reading artifacts
   were visible only in Library search, and the AI index TTL cache could serve
   stale results after writes.
3. `entity_links.json` had only three callers; highlight→note/card, snapshot→
   saved page, Study Builder, digest and workspace references created no graph
   edges.
4. Provenance was lost in several flows (digest page URL, Quick Capture
   sources, highlight desk IDs, Study Builder source note IDs) and each service
   canonicalized URLs differently.

## Decision

- **Catalog + sidecars:** add four `StoreDescriptor` entries and a
  `SidecarStore` table (`SIDECAR_STORES`) for per-page files. Backup collects
  sidecars into the archive under `<directory>/<name>`; restore validates their
  group/path and UTF-8 content; integrity skips the id check only for the
  explicitly id-less `review_history.json` descriptor.
- **One canonical page key:** `core/page_url.py` canonicalizes http(s) URLs
  (lowercase scheme/host, default ports, fragment, known tracking query keys)
  without touching credential URLs or non-http schemes. Reading memory,
  highlights, snapshots, saved pages and research references compare through
  this key.
- **Unified search:** `shell_palette.content_entries` merges life/notes,
  reading artifacts (memory/highlights/snapshots), and research workspaces with
  round-robin interleaving. `ai_service.collect_docs` adds bounded docs for
  highlights, memory pages, snapshots, research workspaces and entity links;
  the index signature stats all new stores and sidecar files and no longer uses
  a stale TTL cache.
- **Graph + provenance:** highlight conversions and deletion maintain edges;
  snapshots attach to a canonical saved page and link; Study Builder records
  `source_note_id` and creates card/outline/plan linkage; Quick Capture and
  digest notes keep source title/URL and link saved pages; translation and
  media notes save through the same provenance path; workspace references
  accept highlights and planner items; the Related panel can link/open every
  valid link entity type.
- **Sync/Study Pack:** Study Pack adds `entity_links` (import last, merge-safe);
  folder sync adds `highlights` and `tab_sets`; self-hosted sync adds `tab_sets`;
  private/secret data remains out of scope.
- **Bridge UI refresh:** successful HTTP bridge ingests/syncs append
  content-free events to `pending_ui_events.json`; the existing QTimer drain
  calls `refresh_shell()`. No content or credentials enter the event queue.

## Consequences

- Backups and restores now preserve all reading/study artifacts; older backups
  without the new stores remain restorable (additive, optional stores).
- Search/AI answers reflect reading artifacts immediately after writes.
- Existing links and notes remain valid; sidecar restore groups are additive.
- Reading memory text files and snapshots are now included in backup archives,
  which stays bounded by existing file/total byte limits.
- Sync conflicts for new stores use the same 3-way/baseline safety machinery;
  highlights and workspaces are user data and sync between machines, while
  reading memory and snapshots remain per-device/local as before.

## Tests

`tests/test_integration_hardening.py` covers catalog/sidecar backup+restore,
integrity id-less history, palette/AI coverage, highlight/snapshot links,
Study Builder provenance, workspace references, Study Pack/sync additions,
bridge events, and translation-to-note capture. Existing backup, integrity,
search, study builder/pack, sync, bridge, translation, media and UI suites are
re-run as regression gates.
