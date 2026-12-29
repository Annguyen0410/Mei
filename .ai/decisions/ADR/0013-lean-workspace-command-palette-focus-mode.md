# ADR-0013 — Lean Workspace, global command palette, Focus mode and motion policy

- Status: Accepted (2026-12-31)

## Context

Mei already has a large feature set spread across seven shell workspaces, a
browser workspace with its own tab desk/top bar/AI dock, and a Personal Hub
with nine pages. Users asked for a cleaner shell with fewer boxed sections and
more motion, without losing any existing control, feature, shortcut or data.

At the same time the UI has hard-won Qt constraints: `QGraphicsOpacityEffect`
must never wrap native controls, `QWebEngineView` must not be composited, and
Reduced Motion must settle synchronously without leftover timers or
intermediate properties.

## Decision

1. **One global command palette (`Ctrl+Shift+P`) over the existing registry.**
   - `ui/dialogs/shell_palette.py` remains the single feature registry for the
     omnibar popup and the palette. `_build_entries` keeps its pinned five
     executable kinds (`workspace`, `personal_page`, `site`, `hub`, `command`);
     shell verbs live in a separate `quick_action_entries()` list with
     `kind: "action"`, folded into `search_entries` results.
   - `ui/dialogs/command_palette.py` (`CommandPaletteDialog`) renders filtered
     rows with the shared row widget, supports Up/Down/Enter/Esc, and calls the
     shell dispatcher. `AppShell._run_palette_action` maps quick actions to
     existing shell methods/dialogs; passcode-gated workspaces still go through
     `switch_workspace`.
   - `Ctrl+K` and the inline omnibar finder remain unchanged.

2. **Focus mode (`F10`, Esc exits) is additive visibility state.**
   - `AppShell.toggle_focus_mode` captures the visible state of the top bar,
     navigation rail, companion rail, status strip and browser Zen before hiding
     them, hides the browser's sidebar/top bar/AI dock through the new
     idempotent `SearchWindow.set_zen_mode(enabled, announce=True)`, and restores
     the exact captured state on exit. No persisted preference or store is added.
   - A small `Exit focus · F10` pill gives the mode a mouse escape hatch; the
     app-level event filter handles Esc only when no modal dialog is active.
   - Browser `toggle_zen_mode` now delegates to `set_zen_mode` so `Ctrl+Shift+Z`,
     Esc and shell Focus mode compose without clobbering each other's restores.

3. **Progressive disclosure instead of removal.**
   - The browser Copilot keeps **Key points**, **Study set** and **Agent**
     visible in a compact 2×2 row; **Digest tabs**, **Offline** and **Memory**
     move into a **More ▾** menu on the same row. All six `btn_copilot_*`
     `QPushButton`s remain created with their original handlers and tooltips;
     menu actions trigger those real buttons.
   - No workspace, page, tab, command, shortcut, setting, store or data format
     is removed or renamed.

4. **Motion system extensions stay safe and profile-scoped.**
   - `core/prefs.py` gains `fast` (120 ms) and `slow` (280 ms) duration tokens;
     `ui/motion.py` gains `FAST`, `SLOW`, `EASE_IN` and `fade_window`, which
     animates a top-level window's native `windowOpacity` through `flight`
     instead of wrapping widgets in a graphics effect.
   - `DockingMixin._animate_ai_dock` slides the AI dock width through
     `panel_split` sizes over the `workspace` token; Reduced Motion settles the
     target sizes synchronously and hides/shows immediately.
   - Personal Hub page switches use a 6 px `motion.rise` (never for the Sites
     WebEngine preview). Existing rail, workspace, toast, notice, preview and
     indicator animations remain.
   - Reduced Motion returns duration 0 for every token, synchronously applies the
     final state, and leaves no timers/offsets/transient properties behind.

## Consequences

- The palette adds one modal search surface; content search keeps the existing
  two-character minimum and broken-store guards. It performs no writes of its
  own.
- Focus mode only changes widget visibility and splitter layout; it does not
  touch profile files, browser permission policy, private-tab state or network
  behaviour. If a background refresh re-hides or re-shows a widget, the captured
  restore map still restores the pre-Focus visibility on exit.
- Motion remains optional per profile; no external framework or QSS transition
  is introduced, and the existing Qt build constraints stay intact.
- Documentation (README, CHANGELOG, USER_GUIDE, help hub, hotkeys hub,
  CAPABILITIES, architecture maps) and version `1.3.0.0` are updated together.

## Verification

`tests/test_lean_workspace_motion.py` covers palette filtering/execution,
quick-action registry and dispatch, Focus mode exact restore, browser Zen
idempotence, AI dock sizes and Reduced Motion settling, and the new motion
tokens/`fade_window`; existing `test_textselect_palette_sites.py`,
`test_help_guide.py`, `test_quiet_chrome.py`, `test_appshell_characterization.py`,
`test_searchwindow_characterization.py`, `test_motion_primitives.py`,
`test_reduced_motion.py`, `test_capability_ledger.py`, architecture/Qt facade and
version-consistency gates plus the full suite are run for the release.
