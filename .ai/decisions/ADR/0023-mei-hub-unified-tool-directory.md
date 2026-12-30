# ADR-0023 — Mei Hub unified tool directory and Settings grouping

- Status: Accepted
- Date: 2026-12-29

## Context

Mei accumulated a full browser feature set (tabs/sessions, capture/read tools,
privacy/network, sync/devices, local extensions, utilities, study workspaces and
Settings cards), but the entry points were spread across the browser topbar,
Page menu, Control menu, Home launcher, Settings tabs and the F1 Help & Guide.
Users could not tell where a feature lived, and the old Help & Guide was a flat
reference list with four mixed tool cards. A few Settings cards were also under
the wrong category (Study reminders under Appearance, Watched pages and Folder
sync under Tools & maintenance).

## Decision

1. **One front door — Mei Hub** (`ui/dialogs/help_hub.py`,
   `show_browser_control_center`, window title “Mei Hub”):
   - Opened from `F1`, the browser topbar **Hub** chip, the shell **☰ Hub**
     button (`AppShell.open_mei_hub`), the Control menu, the Home launcher tile
     and the palette quick action `help` (`/guide`, `/help`).
   - Six numbered sections in daily-use order — **1 · Browse & tabs**,
     **2 · Read & capture**, **3 · Privacy & network**, **4 · Data, account &
     sync**, **5 · Extensions & tools**, **6 · Workspaces, settings & help** —
     plus **7 · Reference & search** (curated features, `HOTKEYS`, slash
     commands generated from the registries).
   - Every row is a `HubAction` with a declarative target:
     `SearchWindow` / `AppShell` / `TabManager` method, a function re-exported
     by `ui.dialogs`, a Settings category, or a workspace key. The dialog never
     closes over missing host methods at build time; `_resolve_hub_action`
     resolves lazily, flashes an honest status if a browser page is unavailable,
     and is covered by tests that verify every target exists on the real class
     and every row calls its target.
   - The top search box searches actions and reference together; double-click
     runs an action or slash command. No fabricated features: every guide entry
     still comes from the real registries.
2. **Settings categories cleaned** (`ui/shell/settings_page.py`):
   - `SETTINGS_SECTIONS` = Appearance; Account & privacy; Sync & devices;
     Tools & maintenance. `Appearance` owns UI/extras; `Account & privacy` owns
     account, Google, passcode and watched pages; `Sync & devices` owns
     self-hosted sync, mobile bridge and folder sync; `Tools & maintenance` owns
     study reminders, backup, plugins, updates, diagnostics and the Hub help
     card.
   - Public `SettingsPage.select_section(name)` returns `False` for an unknown
     category and otherwise shows it; Hub Settings rows call it.
3. **Menus follow the same order**: Control groups are labeled Tabs &
   sessions, Read & capture, Privacy & network, Data, sync & extensions,
   Settings & help; capture/reader/translate/media tools are reachable without
   diving into the Page menu; Extension Import Center still appears once.

## Consequences

- The Hub is a directory, not a new owner of feature state: actions call the
  same methods/dialogs as before, so behavior is unchanged and code stays in one
  place. A row that cannot work from the current window says so instead of
  silently failing.
- The generated reference and feature tests keep every row honest; adding a
  feature to the Hub means adding its real target (and a test checks the target
  exists on `SearchWindow`/`AppShell`/`TabManager`/`ui.dialogs`).
- Old Help & Guide window title and Settings help button label changed to
  “Mei Hub”; tests and docs updated accordingly. `help_hub.py` migrated to the
  `litebrowser.qt` facade and left the PyQt5 allowlist.
