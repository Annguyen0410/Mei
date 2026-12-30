# ADR-0016 — Import bookmarks, history and passwords from Chrome/Edge

- Status: Accepted
- Date: 2026-12-30

## Context

Mei is meant to be a daily-driver browser, so switching from Chrome or Edge
must not require manual re-entry of bookmarks, history or saved passwords.

## Decision

1. `services/browser_import.py` reads Chromium profile data:
   - `Bookmarks` JSON → `core/prefs.py` bookmark list (deduped by URL, folders
     flattened with a carried folder label).
   - `History` SQLite → copied to a temp file before opening (Chrome locks the
     original), then `history_service.import_visits` appends bounded,
     URL-deduped `browser-visit` events.
   - Saved passwords CSV → `password_manager` encrypted vault; values are never
     logged, shown in the dialog or written to history.
2. Import is manual and user-initiated from the Data menu and Settings backup
   card (`ui/dialogs/browser_import_dialog.py`); the source profile directory is
   chosen explicitly. Imported data merges additively and never deletes local
   entries.
3. Private browsing is unaffected; the import is a profile-level operation.

## Verification

- `tests/test_browser_import.py` — bookmark/history/password parsing, dedupe,
  case-insensitive history handling, bounded rows, malformed source refusal and
  no password leakage.
- `tests/test_history_service.py` / `tests/test_store_migrations.py` — visit
  import keeps the single `activity_history.json` writer and bounded store.
