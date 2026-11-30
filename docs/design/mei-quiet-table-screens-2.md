# Mei screens, round 2 — AI Reading nook · Activity History · Library · Idea Boards · Calendar

Companion to `mei-quiet-table-redesign.md` (tokens, global motion system and
accessibility rules live there; both documents share them). Status at the end
of each screen: **landed** (code, tests green) vs **spec** (next tranche).

Global reminders: brass CTA `#D9A94F` (hover `#F0C168`, on-brass `#43301A`);
sage `ACCENT #5F6E55`; one primary per screen; zeros become words; no emoji;
durations micro 100 / standard 160 / workspace 240 / dialog 180, easing
ease-out for entrances and ease-in-out for swaps; everything scales through
`prefs.motion_duration_ms()` so System/Reduced motion means 0ms; no
QGraphicsOpacityEffect on native widgets — fades are painter alpha.

---

## 7. AI — "Reading nook"

### 7.1 Wireframe (1600px window; reading measure 720px)

```
+-----------------------------------------------------------------------+
| AI · READING NOOK                                        [⋯ overflow] |  eyebrow 11
| A companion at the table                                   serif 23   |
| One muted line: "Ask about what you are reading."                     |
+-----------------------------------------------------------------------+
| +-------------------------------------------------------------+       |
| | composer (textarea 56–96px, INPUT_BG, radius 10)    [Send]  |  brass |
| +-------------------------------------------------------------+       |
| Reading: this page · 3 notes          [Provider: RAG · local index]   |
|                                   [Local only]  sage badge            |
+-----------------------------------------------------------------------+
| thread, 720px measure, centered          | evidence sheet 320px       |
|                                          | (slides in when a source    |
| question bubble (right, ACCENT_SOFT)     |  exists; collapsed = 0px)   |
| answer sentences stream in ...           | Sources                     |
|                                          |  · page — 2 chunks          |
| [Save] [Task] [⋯]  ← only after 1st ans. |  · Krebs cycle (note)       |
+-----------------------------------------------------------------------+
```

### 7.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Composer | `INPUT_BG`, radius 10, min-h 56, max-h 96 | one field; Enter sends, Shift+Enter newline |
| Send | brass, 36px, radius 10 | the only primary until an answer exists |
| Context row | 12px `TEXT_MUTED`; icon 14px | replaces the three checkboxes: "Reading: this page · 3 notes" — names exactly what will be read |
| Provider chip | pill `ACCENT_SOFT`, 11px | "Provider: RAG · local index" |
| Trust badge | pill sage outline, 11px `ACCENT` | "Local index only: nothing leaves this device" — a badge, not grey hint text |
| Overflow `⋯` | quiet icon button | appears only after the first answer; holds Save to note / Create task / Save session / Export / Clear thread |
| Question bubble | `ACCENT_SOFT`, radius 10 10 2 10 | max 3 text levels total on screen |
| Answer text | 13px `TEXT`, measure 720px | painted sentences, fade-in per sentence |
| Evidence sheet | 320px, `SIDEBAR_BG`, left hairline | collapsible; opens automatically when a source lands |
| Starter chips | chips, wrapped `ResponsiveGrid` | no horizontal scrollbar anywhere |
| Empty glyph | `components.illustration("cup")` 66px | "breathing" pulse (below) |

### 7.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Answer sentence reveal | 160ms fade-in | ease-out | painter alpha via `QVariantAnimation` (0→1) on the thread's painted text; never QGraphicsOpacityEffect |
| Sources arrive | 160ms slide, 12px from right | ease-out | `maximumWidth` 0→320 + `QPropertyAnimation(pos)` 12px travel |
| Composer focus | 100ms border → `INPUT_FOCUS` | linear | repaint |
| Empty glyph idle | 2.4s opacity pulse 0.55→1→0.55 | ease-in-out | painter alpha in `paintEvent` on a 25fps QTimer; stops on any input, on unfocus, and when the thread fills |
| Overflow reveal | 180ms height | ease-in-out | `maximumHeight` on the action row |
| Stagger (starter chips) | 20ms steps, 160ms total | ease-out | `pos` offset |

### 7.4 States

- Empty: breathing glyph + one line "Ask about what you are reading." + wrapped starter chips. No checkboxes, no action buttons, no Sources panel.
- Asking: composer greys its placeholder to "Thinking with RAG…"; status replaces the context row text; no spinner.
- Answer streaming: sentences fade in one by one; the overflow and the evidence sheet appear only when their content exists.
- No sources: the sheet stays closed; the answer ends with nothing dangling.

### 7.5 Removed

| Removed | Why |
|---|---|
| Three checkboxes (Read my browser / Use research desk / Show sources) | A legend for trust. Replaced by the "Reading: …" context row, which names the actual contents instead of toggles. |
| "Provider: …" + "Provider setup" + grey hint as three separate items | One chip + one sage trust badge + the setup entry moves into `⋯`. |
| Five always-visible action buttons | They appear after the first answer, inside one overflow. |
| Evidence column's starter-prompt card with horizontal scrollbar | The starters live in the empty thread as wrapped chips. |
| Fixed three-column body | One reading column; evidence is a side sheet that earns its width only with sources. |

**Status:** spec. Implementation touches `ai_window.py` (~composer region,
`_build_thread_empty`, `_build_evidence_empty`) and keeps `btn_export_thread`
etc. renamed as menu actions.

---

## 8. Activity History

### 8.1 Wireframe (1600px; identical structure at 900px)

```
+-----------------------------------------------------------------------+
| ACTIVITY HISTORY                                      [ALL ACTIVITY]  |
| Every saved action, kept readable                  serif 23           |
| [ all ▾ ] [ Search URLs, notes, tasks, ...                    ]       |  header = search + filter
+-----------------------------------------------------------------------+
| 2 visits · 1 download · 1 note                    ← one context line   |
+-----------------------------------------------------------------------+
| Your activity                     [Refresh][Backup ▾][Clear all]      |
| Saturday 28 November                          ← serif day header      |
|  20:43  [VISIT]  Quiet design, warm light                             |
|         https://example.com/reading/qui…on=2026&lang=en               |
|         (hover: Open · Remove, right-aligned, quiet)                  |
| Wednesday 25 November                                                 |
|  20:43  [VISIT]  Google          https://google.com                   |
+-----------------------------------------------------------------------+
```

### 8.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Context line | 12px `TEXT_MUTED`, inline numbers serif 15 | "2 visits · 1 download · 1 note" — non-zero segments only, counted from the same query as the list |
| Day header | serif 13px `TEXT`, 40px row, inert | "Saturday 28 November" |
| Entry row | 44px; time 11px `TEXT_MUTED` tabular; kind badge h 18 pill `ACCENT_SOFT`; title 13px; URL 11px middle-truncated | one row per entry |
| Row actions | quiet text buttons 11px, right side | "Open" and "Remove" reveal on hover only |
| Backup `▾` | quiet button + `QMenu` | Export backup… / Import backup… / ✓ Include browser state (labelled toggle, tooltip explains) |
| Timeline rail | 2px `ACCENT` at card's left | grows top-to-bottom on load |
| Refresh | brass | the one primary |
| Clear all | `DANGER` text | quiet-danger, no filled red |

### 8.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| New rows appear | 6px rise + fade, 30ms stagger | ease-out | `QPropertyAnimation(pos)` per row widget |
| List load | rail grows top→bottom 240ms | ease-out | painted rail height via `QVariantAnimation` |
| Hover actions | 100ms | linear | widget visibility swap, no opacity effect |
| Day header switch | no animation | — | headers are static ink |

### 8.4 States

- Empty: one line "Nothing recorded yet — browse a page or add a note."
- Filtered: context line counts the filtered set; the summary "Showing 3 of 12 records" appears only when a filter is active.
- Locked (passcode): rows restricted to page/browser/tab/download kinds; Export/Import disabled.
- Unavailable store: one line, actions disabled.

### 8.5 Removed

| Removed | Why |
|---|---|
| Three stat tiles ("activity records / browser visits / workspace updates") | Big zeros. One context line counts the same query as the list. |
| Export backup / Import backup as header buttons | One "Backup" popover; the header is search + filter. |
| Always-visible per-row buttons | Hover reveals Open / Remove. |
| Triple rows for one visit (URL, host, real title) | One navigation is one visit: same address within the minute folds to one row with the best title; URL-ish titles normalize to the host. |

**Status — landed:** triplicate folding + title normalization
(`history_service.group_visit_rows`, `log_event` merge), context line
replacing the tiles, Backup popover with the browser-state toggle, serif day
headers, middle-truncated URLs, actions moved onto the timeline card.
Verified at 1600px and 900px. **Spec:** single-row entry layout (time | badge
| title | url), hover Open/Remove, row stagger and rail growth.

---

## 9. Library ("A calm shelf")

### 9.1 Wireframe

```
+-----------------------------------------------------------------------+
| LIBRARY                                               [PRIVATE SHELF] |
| A calm shelf for pages, notes, tasks, and ideas        serif 23        |
| [ Search your saved pages, notes, ...                  ] [Refresh]    |
| Everything · Pages · Notes · Tasks · Events · Boards · Plan · Cards    |
|         ← segmented row, active = 2px brass underline (animated)      |
+-----------------------------------------------------------------------+
| Browse your shelf                                                     |
| ▌Quiet design, warm light          ← book-spine row: 4px spine by kind |
|   example.com/quiet · saved page        title serif, meta 11px muted   |
| ▌Krebs cycle                                                       |
|   note · citrate synthase feeds the loop                               |
+-----------------------------------------------------------------------+
```

### 9.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Segmented filter | 36px row, no fill boxes | active segment: 2px brass underline; inactive: `TEXT_MUTED` |
| Spine | 4px vertical bar per row | pages `ACCENT` sage, notes clay `#A9603F`, tasks brass `#D9A94F`, boards slate `#94A1B2` |
| Row | 44px; title serif 15; meta 11px `TEXT_MUTED` | hover: 1px lift + inset top highlight; selection: `ITEM_SELECTED` + 2px `ITEM_SELECTED_BORDER` rail |
| Stats row | serif 15 numbers, 11px labels | hidden when the whole shelf is empty; labels must fit 1600px and 900px (confirmed) |
| Empty state | `components.illustration("shelf")` 66px | "Your shelf is empty" + "Save a page from the Browser or add a note to start it." |

### 9.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Filter change | underline slides + width animates 160ms | ease-out | `QPropertyAnimation(geometry)` on the brass underline |
| List refills | cross-fade via painted alpha 160ms | ease-in-out | `QVariantAnimation` alpha on the list viewport's paint; instant swap under reduced motion |
| Row hover | 100ms | linear | repaint (`ITEM_HOVER`) + 1px `pos` lift |

### 9.4 States

- Whole shelf empty: one illustrated state; the filter row and stats hide.
- Filtered-empty: one line "Nothing on this shelf matches — try Everything." with the filter row still visible.
- Populated: summary "3 ready to reopen" (scope word follows the active segment).

### 9.5 Removed

| Removed | Why |
|---|---|
| The empty message shown twice (summary line + card line) | One message, in one place. |
| Eight chips wrapping onto two uneven rows | One segmented row with a brass underline. |
| Filter row + four stat tiles above an empty shelf | Noise. The empty state speaks alone. |
| Filled-box active chip | Brass underline is quieter and matches the sub-nav pattern. |

**Status — landed:** one-message rule, whole-shelf empty state with the shelf
illustration, filter/stats hiding, 1600px + 900px width confirmation, and
the shared `empty_state` clipping fix. **Spec:** segmented control with
animated underline, book-spine rows, painted cross-fade.

---

## 10. Idea Boards (Personal → Boards)

### 10.1 Wireframe (board open)

```
+-----------------------------------------------------------------------+
| Boards  ·  Weekend reading map                    [+ New]             |
| (left rail 220px: board list)                     [zoom: − 100% + Fit]|  bottom-right, vertical
|                                                                        |
|                     canvas: paper `MAIN_BG`, soft dot grid             |
|                     sticky notes: sage / clay / brass / cream          |
|                                                                        |
|        (floating pill, bottom center, radius 999)                      |
|        [select][pen][sticky][link]  [undo|redo]   [Style ▾]            |
+-----------------------------------------------------------------------+
```

With no board open the canvas shows only the empty state ("No boards yet" +
one line + brass "New board"); the toolbar does not exist yet.

### 10.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Floating pill | `CARD_BG`, radius 999, h 52, subtle border | icon buttons 36px; active tool = brass fill (`#D9A94F`, on-brass icon) |
| Tool icons | line icons 16px, 1.5 stroke | select/pan, pen, sticky, link; tooltips name them |
| Undo/redo | grouped pair with a hairline separator | |
| Style popover | 240px card, radius 10 | ink, size, opacity, color…, paper…, and the grid toggle live here |
| Zoom cluster | vertical, bottom-right, `CARD_BG` pill | −, %, +, Fit |
| Dot grid | painted dots `BORDER_SOFT`, 24px pitch | toggled from Style |
| Sticky note | palette fills: sage `#5F6E55`-soft, clay `#A9603F`, brass `#E5B763`, cream `#FCF9F2` | radius 6, no shadow |

### 10.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Sticky placed | scale 0.96→1.0 + 2px lift | ease-out | `QVariantAnimation` painting the note's rect (no QGraphicsOpacityEffect) |
| Style popover open | 6px rise + painted-alpha fade 180ms | ease-out | `pos` + painter alpha |
| Pen stroke tail | fades over 120ms | linear | stroke item repaint with decreasing alpha |
| Tool switch | 100ms brass fill | linear | repaint |

### 10.4 States

- No board open: empty state only — no toolbar, no zoom.
- Board open: pill toolbar + zoom; Style closed by default.
- Empty canvas: soft dot grid + quiet centred line "Nothing on this board yet."

### 10.5 Removed

| Removed | Why |
|---|---|
| Two-row toolbar with ~12 controls before a board is open | One floating pill, shown only with a board open. |
| Text modes "Pan / Draw / Link" | Icon buttons with tooltips and a brass active state. |
| Ink/size/opacity/color/paper/grid as six loose controls | One "Style" popover. |
| Grey canvas | Paper `MAIN_BG` with a soft dot grid. |
| Grid checkbox in the toolbar | Lives in Style. |

**Status:** spec. Implementation centers on `personal_boards.py` (toolbar
block `_build_boards_page`) and `board_canvas.py` (`BoardView` background +
grid paint).

---

## 11. Calendar (Personal → Calendar)

### 11.1 Wireframe (fits 900px height without scrolling)

```
+-----------------------------------------------------------------------+
| Calendar · November 2026                    [Add event] [Today] [⋯ ▾] |  serif 27 month line
| Events and your day view                          ‹ month nav ›       |
| +------------------------------------------+ +----------------------+ |
| | Mo Tu We Th Fr Sa Su       (clay weekends)| | Saturday 28 November | |
| |  fixed 44px rows, fluid columns           | | +------------------+ | |
| |   .   .   .   .   .   28 ← brass ring     | | | events on the day| | |
| |  events: 3px colored bar in cell          | | +------------------+ | |
| |                                           | | Upcoming    [v]     | |  collapsed section
| +------------------------------------------+ +----------------------+ |
+-----------------------------------------------------------------------+
```

### 11.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Month line | serif 27 (page-title size), "November 2026" one line | replaces the bold sans next to arrows |
| Day header | 11px uppercase; Sa/Su in clay `#A9603F` | not saturated red |
| Day cell | fixed 44px rows, fluid columns | fits 900px without scrolling |
| Selected day | brass ring 2px (`#D9A94F`) or filled sage circle | unmistakable |
| Event dot/bar | 3px colored bar at cell bottom | never a filled block |
| Day panel | one card "Saturday 28 November" + its events | "Upcoming" becomes a collapsed section below |
| Overflow `⋯ ▾` | Import .ics / Export .ics / Delete event | quiet menu; "Add event" brass is the only primary |

### 11.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Selected day moves | brass ring travels 160ms | ease-in-out | `QPropertyAnimation(geometry)` on a ring overlay widget |
| Month change | grid slides 16px in travel direction | ease-out | `pos` animation on the grid widget; no slide under reduced motion |
| Upcoming section expand | 180ms height | ease-in-out | `maximumHeight` |

### 11.4 States

- Empty day: the Day panel says "No events on this day yet." + the brass "Add event" repeated as a text link; the footer line under the grid is removed (it repeats the panel).
- Populated day: 3px bars in the grid, day panel lists rows (time + title).
- No events at all: Upcoming stays collapsed.

### 11.5 Removed

| Removed | Why |
|---|---|
| Import / Export / More as peer buttons of Add event | Overflow menu; Add event keeps the brass. |
| Two right-hand cards saying the same thing | One "Day" panel; Upcoming is a collapsed section. |
| Footer line under the grid | It restated the Day panel. |
| Red weekend headers | Clay. |
| Tall empty cells + scroll at 900px | Fixed 44px rows, fluid columns. |

**Status:** spec. Implementation centers on `personal_calendar.py`
(`_build_calendar_page`, `_refresh_calendar`); the selected-day ring can reuse
the `QTextCharFormat` accent already applied by `setDateTextFormat`.

---

## Cross-screen implementation notes

- Row widgets for hover actions (History) and book-spine rows (Library) share
  one pattern: a `QWidget` row in a `QListWidget` via `setItemWidget`, with
  `enterEvent`/`leaveEvent` swapping the action row's visibility — no opacity
  effects.
- The animated brass underline (Library segments, Personal sub-nav) is one
  small `QWidget` moved with `QPropertyAnimation(geometry)`, 160ms.
- All staggered entrances take their total budget from
  `prefs.motion_duration_ms(base_dir, "enter")`; per-step delay = budget/rows.
- Test expectation: object names pinned by tests change only together with
  their tests (`chk_zip_include_browser_data` → `act_zip_include_browser_data`
  is already reflected in the suite).
