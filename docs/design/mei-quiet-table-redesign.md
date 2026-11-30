# Mei UI rework — screen-by-screen design spec (v2)

Calm, cozy, coffee-shop. Fewer words, fewer cards, more air. One clear next
action per screen. This supersedes the earlier draft of this file.

Ground truth: `Mei-screenshots.zip` captures (`before/`, `after1/`, `after2/`,
`page-*.png`, `personal-*.png`, `home-narrow-900.png`, `home-rail-collapsed.png`,
`dialog-*.png`) and `docs/reports/ui-audit/`.

---

## 0. Global design system

Tokens are read from the active palette in `litebrowser/core/theme_data.py`
("Quiet Table" = palette `minimal`, default). Token names below are the exact
keys the UI uses.

### 0.1 Surfaces and ink (Quiet Table)

| Token | Value | Use |
|---|---|---|
| `MAIN_BG` | `#F7F3EA` | window paper |
| `MAIN_BG_ALT` | `#EFE8DB` | alt paper: gutters, empty heatmap cells, web-view frame |
| `SIDEBAR_BG` | `#F2ECDF` | rail and left panels |
| `SIDEBAR_BORDER` | `#DED3C0` | rail edge |
| `CARD_BG` | `#FCF9F2` | cards |
| `INPUT_BG` | `#FFFDF8` | fields, address pill |
| `INPUT_BORDER` | `#D9CEBC` | field border |
| `INPUT_FOCUS` | `#5F6E55` | focus ring color |
| `TEXT` | `#302D27` | body ink |
| `TEXT_MUTED` | `#6B6459` | meta, hints |
| `ACCENT` | `#5F6E55` | sage: links, progress fill, focus ring |
| `ACCENT_HOVER` | `#47543D` | sage hover |
| `ACCENT_SOFT` | `#E7EADF` | sage tint: active tab fill, heatmap low end |
| `ITEM_HOVER` | `#F1EBDF` | list row hover |
| `ITEM_SELECTED` | `#E4E8DB` | list row selection |
| `ITEM_SELECTED_BORDER` | `#5F6E55` | 2px left rail on selection |
| `BUTTON_BG` / `BUTTON_HOVER` | `#F4EFE4` / `#EBE3D3` | quiet buttons |
| `BORDER_SOFT` | `#E3DACA` | card hairlines |
| `DANGER` | `#A8492F` | errors only |
| `SUCCESS` | `#4E6B45` | confirmations only |

### 0.2 Primary CTA — brass

Brass is the accent set `ACCENTS["brass"]` in `theme_data.py`
(`DEFAULT_ACCENT = "brass"`):

| Role | Value |
|---|---|
| brass fill | `#D9A94F` |
| brass hover | `#F0C168` |
| brass soft (rails, glow) | `#E5B763` |
| text on brass | `#43301A` |

One brass button per screen, maximum. Everything else is quiet
(`BUTTON_BG`) or text-only.

### 0.3 Type

- Display: Georgia-style serif — greeting 31px, section title 23px.
- UI: Segoe UI — eyebrow 10–11px uppercase tracked 0.08em, body 13px,
  meta 11px. Never below 11px (the old 9px Personal stat labels are removed).
- Max two text levels per card: title + one line. No third subtitle line.

### 0.4 Shape and space

- Radius: cards 14px, controls 10px, pills 999px, web view inner 10px.
- Spacing grid: 8px (12px gutters between grid columns; 16px card padding).
- Dividers: 1px `BORDER_SOFT`. No drop shadows; hover depth is a 1px lift
  plus a top-border highlight.

### 0.5 Night theme

Cafe Night mirrors the same structure with inverted tokens
(`MAIN_BG` deep espresso, `CARD_BG` lighter espresso, `TEXT` warm cream,
`ACCENT` sage-light, brass unchanged). Layout, spacing and motion are
identical; only token values change.

### 0.6 Global content rules

- Max one eyebrow per section. Redundant subtitles are removed outright.
- Empty states: one line + one small line illustration (lucide-style, 16px,
  1.5px stroke) + one action. Never more than 2 empty states on a screen;
  the rest collapse into one "All clear" strip.
- Zeros never render as "0". A zero becomes a sentence:
  "Nothing open yet. Start with one 25-minute block."
- No emoji anywhere (the Study session brew glyph is removed; icons come
  from the app's line icon set).
- Copy tone: warm, short, lowercase-friendly, never guilt-inducing.

### 0.7 Global motion system

| Token | Duration | Used for |
|---|---|---|
| micro | 100ms | focus rings, hover tints, tooltips |
| standard | 160ms | entrances, tab rows, switches, sweeps |
| workspace | 240ms | section swaps, count-ups, palette crossfade |
| dialog | 180ms | dialogs, toasts, accordions |

- Easing: ease-out (OutCubic) for entrances; ease-in-out (InOutCubic) for
  swaps. Never bounce.
- Motion setting: "System" and "Reduced" force every duration to 0
  (`prefs.reduced_motion_enabled()`, `prefs.motion_duration_ms()` in
  `litebrowser/core/prefs.py` are the single source of truth).
- Forbidden: QGraphicsOpacityEffect on native widgets; looping animation
  while the window is idle or unfocused; anything over a 60fps budget on a
  mid-range laptop.
- Allowed: 40ms card stagger; count-up on non-zero numbers; 12px slide on
  section switches; height animation on accordions; painted steam on the
  greeting only after 3s idle.

### 0.8 Accessibility (all screens)

- Contrast 4.5:1 body text, 3:1 for large text and icons.
- Every icon-only control: tooltip + accessible name.
- Keyboard focus ring: 2px `ACCENT` outline, 2px gap, on every focusable
  control (respect `INPUT_FOCUS`).

---

## 1. Home

### 1.1 Wireframe — 1600 x 981 window, sidebar 145px

```
+--145px--+---------------------------------------------------------------+
| rail    | SATURDAY · 28 NOVEMBER                       19:39  v1.0.3.0 |  <- date eyebrow 11px; right cluster 11px muted
|         | Good afternoon.                                               |  <- serif 31px
|         | A quiet table for what matters today.                         |  <- one muted 13px line
|         +---------------------------------------------------------------+
|         |                                    (12px gutter)              |
|         | NEXT STEP (hero, 60%)              | LOOSE ENDS (40%)          |
|         | +-------------------------------+  | +-----------------------+ |
|         | | Nothing is due this week.     |  | | [Due 2|Unfinished 1|  | |  <- segmented, counts as pills
|         | |                               |  | |  Waiting 0]           | |
|         | | [ Plan your week ]  brass     |  | |                       | |
|         | | Study session      (text btn) |  | | one row per item,     | |
|         | +-------------------------------+  | | max 4, then "open     | |
|         |                                    | | planner" text link    | |
|         | TODAY (merged agenda + tasks)      | +-----------------------+ |
|         | +-------------------------------+  |                           |
|         | | 09:00  Deep work block        |  | THIS WEEK               |
|         | | 14:00  Review notes           |  | 42 of 150 min poured    |
|         | | ···    (max 5 rows)           |  | [===========----] 6px   |  <- sage fill on filled track
|         | +-------------------------------+  | 2 days poured · 1 skip  |
|         |                                    |                           |
|         | No research desk. Save a tab set from Browser to link one.    |  <- single 36px row when empty
|         +---------------------------------------------------------------+
|         | Customize home (text button)                                  |
+---------+---------------------------------------------------------------+
| Workspace: home                                        Offline-ready   |  <- status bar unchanged
```

### 1.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Date eyebrow | 11px uppercase tracked, `ACCENT` | one per screen |
| Greeting | serif 31px, `TEXT` | "Good afternoon." |
| Lede | 13px, `TEXT_MUTED` | one line, generated or fixed |
| Right cluster | 11px, `TEXT_MUTED` | time + version only |
| Hero card | `CARD_BG`, radius 14, 24px padding | the one card that gets air |
| Primary button | brass `#D9A94F`, text `#43301A`, h 44, radius 10 | "Plan your week" |
| Secondary | text button, `TEXT`, underline on hover | "Study session", no icon |
| Today rows | 40px, `TEXT` 13px + `TEXT_MUTED` 11px meta right | merged agenda + tasks |
| Segmented control | h 32, `MAIN_BG_ALT` track, `CARD_BG` thumb | Due / Unfinished / Waiting |
| Count pills | h 18, radius 999, `ACCENT_SOFT` fill | hide when 0 |
| Progress track | h 6, radius 999, `MAIN_BG_ALT` track, `ACCENT` fill | real filled bar |
| Research row | h 36, `MAIN_BG_ALT`, one sentence | expands to card when active |
| Customize | text button 12px `TEXT_MUTED` | the only bottom control |

### 1.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Window opens | header 160ms rise 6px | ease-out | `QPropertyAnimation(pos)` |
| Cards settle | 240ms total, 40ms stagger | ease-out | `QPropertyAnimation(pos)`, 12px offset |
| Count-up (non-zero numbers only) | 240ms | ease-out | `QVariantAnimation` on int, repaint label |
| Card hover | 100ms | linear | 1px `pos` lift + paint event draws top border highlight |
| Primary button hover | 160ms sweep L→R | ease-out | paint-based fill clip via `QVariantAnimation` (no opacity effect) |
| Greeting idle 3s | steam: 3–4 particles, 6s loop | linear | custom `paintEvent` + 30fps QTimer; stops on any input or unfocus |
| Empty illustration idle | scale 1.00→1.02→1.00, 4s loop | ease-in-out | repaint transform; stops when non-empty |
| Loose-ends segment swap | 160ms | ease-in-out | row list swaps in place; underline `geometry` slide |
| Research row → card | 180ms height | ease-in-out | `maximumHeight` animation |

### 1.4 States

| State | Rendering |
|---|---|
| Empty day | Hero: "Nothing is due this week." + primary button. Today shows one italic line + illustration. Loose ends shows "All clear." |
| One task | Today lists it; hero names it with one quiet action ("Open task"). |
| Overdue task | Single amber left rail (brass `#D9A94F`, 3px) on the row. No banner, no red. |
| Focus running | Hero card becomes the live timer: pour ring (painted arc, `ACCENT`), minutes remaining in serif 31px, one quiet "End pour" text button. No other card animates. |
| Loading | No skeletons. Cards render empty copy and fill on the next tick (≤200ms). |

### 1.5 Removed from current Home (and why)

| Removed | Why |
|---|---|
| "START HERE" command line + Go button | Second search bar. The shell omnibar is the single entry point. (Implemented in `home_page.py`.) |
| NUMBERS strip (5 zero tiles) | Five "0"s read as a broken page. Numbers move to Personal. |
| 4× eyebrow + title + subtitle stacks | Max one eyebrow per section; subtitles collapse into the title line. |
| 7 "Nothing…" empty states | Grouped into "All clear" strip or one italic line. |
| "Week · recent activity" button | Folds into the This week card. |
| Study session brew glyph (emoji-like) | Off-palette. Becomes a text button. |
| "Nothing on the plate · nothing waiting" line | Restated the cards below it. |
| Duplicate "Continue / Planner" links | One link: "open planner". |

---

## 2. Browser

### 2.1 Wireframe — 1600 x 981

```
+-----------------------------------------------------------------------+
| [search / command···]                        Snapshot  Insights   v  |  <- app bar: omnibar is THE search
+-----------------------------------------------------------------------+
| <-  ->  ↻   | https://www.google.com/ (host bold, path muted)  | 🔒  |  <- browser toolbar, 44px
|             | [address pill, 36px, full content width]          | VPN |  <- right: VPN badge, reader, AI, ⋯
+-----------------------------------------------------------------------+
| [G] Google        [G] Night reading  🌙        [+]                  |  <- tab strip, 36px; close on hover
+-----------------------------------------------------------------------+
| Live | Saved | History | Downloads     <- segmented, labeled (220px) |
| Find a tab…                                                      [‹] |  <- panel collapsible to 56px rail
| LIVE                                                                 |
|  . Google                                          (active, 700 wt) |
| SLEEPING                                                             |
|  . Night reading                            🌙                       |
|                                                                      |
| [ + New tab ]  full width, brass when panel empty else quiet         |
| ⋯ Control (menu)                                                     |
|                     +--------------------------------------------+   |
|                     | web view · 10px inner radius · 1px border  |   |  <- paper gutter MAIN_BG_ALT around it
|                     |                                            |   |
|                     +--------------------------------------------+   |
+-----------------------------------------------------------------------+
```

Chrome budget: two bars above content (app bar + browser toolbar) plus the
tab strip. The old five-bar stack (app bar, toolbar, tabs panel header,
title row, web view) is gone.

### 2.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| App bar omnibar | `INPUT_BG`, h 36, radius 999 | single search: web, commands, features |
| Browser toolbar | h 44, `CARD_BG`, bottom hairline `BORDER_SOFT` | nav cluster 32px icon buttons |
| Address pill | h 36, radius 999, `INPUT_BG`, focus `INPUT_FOCUS` | lock icon + **host** bold + path muted; no stray × (clear × only on hover/focus, `close_icon()`) |
| VPN badge | pill h 24, `ACCENT_SOFT` | shown only when VPN on |
| Tab strip | h 36, `SIDEBAR_BG` | favicon 16px + title 12px; close × on hover |
| Sleeping tab | title 60% ink (`TEXT_MUTED`) + moon glyph 12px | never an emoji |
| Left panel | 220px, `SIDEBAR_BG`, collapsible to 56px | segmented Live / Saved / History / Downloads, labeled |
| Tab rows | 40px, hover `ITEM_HOVER`, active `ITEM_SELECTED` + 2px `ITEM_SELECTED_BORDER` rail | grouped headers LIVE / SLEEPING / SAVED |
| New tab | full width h 40; brass when zero tabs, quiet otherwise | one primary only in empty state |
| Control | `⋯` menu button, not a label | hibernation, sessions, print |
| Web view frame | 1px `SIDEBAR_BORDER`, inner radius 10, `MAIN_BG_ALT` gutter | dark content is fine; the paper frame stops the "pasted in" look |

### 2.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| New tab row | height 0→36, 160ms | ease-out | `maximumHeight` animation |
| New tab title | 12ms/char reveal, cap 300ms | linear | `QTimer` substring typing; stops at cap |
| Tab close | row collapse 120ms; neighbors slide up 160ms | ease-in | `maximumHeight` + list `scroll` compensation |
| Waking a sleeping tab | favicon pulse 1.0→1.12→1.0, 240ms | ease-in-out | repaint scale on the favicon label |
| Tab hover preview | 180ms delay, then 200x120 thumbnail, 8px radius | — | `QTimer` 180ms → frameless `QWidget` with last captured frame; no video |
| Address focus | border → `INPUT_FOCUS`, 100ms | linear | repaint border color |
| Suggestions drop | 160ms total, 20ms stagger | ease-out | row `pos` offset animation |
| Panel ↔ 56px rail | 180ms | ease-in-out | `maximumWidth` animation |
| Page loading | thin sage line under tab strip | linear | `loadProgress` → `QProgressBar` 2px, no spinner |

### 2.4 States

| State | Rendering |
|---|---|
| No tabs | Centered line "Nothing open. Open a tab to start reading." + one brass "New tab". Counter reads "No tabs open". |
| Loading | 2px sage progress line under the strip. No spinner, no skeletons. |
| Populated | Active row weight 700 + left rail. Counter "1 live" / "2 live · 1 sleeping" (zero-sleeping wording already fixed in `window.py`). |
| Blocked local file | In-app banner under the toolbar (brass rail, one line, one action), never a modal. |

### 2.5 Removed from current Browser (and why)

| Removed | Why |
|---|---|
| "0 live · 0 sleeping" | Zero is not news. Fixed: "1 live" / "No tabs open". |
| Title "Google" floating in the toolbar | Titles live in the tab strip only. |
| Stray × inside the address field | Clear × appears only on hover/focus (keeps the uncommitted `close_icon()` work). |
| Five unlabeled icon buttons in the panel | Replaced by a labeled segmented control: Live / Saved / History / Downloads. |
| Separate panel header bar | Header folds into the panel top row ("Find a tab…"). |
| "Control" label button | Becomes a `⋯` menu. |
| Triple chrome | Two bars + strip total. |

---

## 3. Personal

### 3.1 Wireframe — 1600 x 981

```
+--145px--+---------------------------------------------------------------+
| rail    | YOUR DAY                                       [⋯ overflow]    |
|         | Your day, at a glance.                                        |  <- serif 31px
|         | Nothing open. 25 minutes would be a fine start.               |  <- generated from data, 13px muted
|         | Overview · Notes · Plan · Tasks · Review · Calendar · Boards  |  <- one nav level, h 40
|         | · Files · Sites · [More ▾]        <- 2px brass underline slides|
|         +---------------------------------------------------------------+
|         | 12 open · 3 today · 2 waiting · 45 min poured · 4 saved      |  <- one summary line, inline numbers
|         +---------------------------------------------------------------+
|         | FOCUS HISTORY (12 weeks)          | FOCUS STREAK              |
|         | [heatmap, rounded 10px cells]     | Focus streak: 0 days —    |
|         |  less ▪▪▪▪▪▪▪ more               | pour one block to begin.  |
|         |                                   |                           |
|         +----------------------------------+---------------------------+
|         | TASKS (max h 220, inner scroll)   | CALENDAR (max h 220)      |
|         | +------------------------------+  | +-----------------------+ |
|         | | rows 40px                    |  | | day rows              | |
|         | +------------------------------+  | +-----------------------+ |
|         +---------------------------------------------------------------+
+---------+---------------------------------------------------------------+
| Workspace: personal                                    Offline-ready   |
```

### 3.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Sub-nav row | h 40, text 13px; active 2px brass underline | one nav level; overflow → "More" menu |
| Summary line | 13px, numbers serif 15px `TEXT` | replaces the 5-tile zero stats |
| Heatmap | 12 weeks x 7 cells, 10px rounded squares, 3px gap | sage intensity via `ACCENT_SOFT`→`ACCENT`; empty weeks `MAIN_BG_ALT` |
| Heatmap legend | "less ▪▪▪▪ more", 11px `TEXT_MUTED` | |
| Focus streak | one sentence, 13px | no emoji, no flame glyph |
| Task / Calendar cards | max height 220px, inner scroll (`QScrollArea`) | empty = illustration + one sentence |
| Header overflow `⋯` | menu: Save session, Set root…, Import/Export | utilities leave the nav footer |

### 3.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Sub-nav indicator slide | 160ms | ease-out | `QPropertyAnimation(geometry)` on the brass underline |
| Heatmap first show | 15ms per column stagger (12 cols ≈ 180ms) | ease-out | `QVariantAnimation` progress index, repaint |
| Summary count-up | 240ms, non-zero only | ease-out | `QVariantAnimation` int |
| Heatmap tooltip | 100ms delay, follows cursor | — | `QToolTip` / frameless widget |
| Card hover | 100ms | linear | `ITEM_HOVER` tint |

### 3.4 States

| State | Rendering |
|---|---|
| First run | One welcome card: "Your day, at a glance." + 3 actions (Plan week, Add task, Open notes). No heatmap. |
| No data | Heatmap all `MAIN_BG_ALT`; streak line reads "Focus streak: 0 days — pour one block to begin."; summary line reads "Nothing open. 25 minutes would be a fine start." |
| Busy day | Task list groups (Overdue / Today / Later) that collapse to headers; max height with inner scroll. |
| Populated | Summary numbers count up once; heatmap fills column by column. |

### 3.5 Removed from current Personal (and why)

| Removed | Why |
|---|---|
| Second sidebar with 9 items | One nav level: horizontal tabs under the title. |
| Five stat tiles with 9px labels | Below minimum readable size; replaced by one summary line. |
| Empty focus chart with floating axis labels ("Nov", "Nov 28, 2026 · today") | Replaced by the 12-week heatmap with a plain legend. |
| Two empty columns with long brass rails | Empty = one illustration + one sentence, max 2 empty states. |
| Sub-sidebar footer ("Save session", "Set root…") | Utility, not navigation → header overflow menu. |
| Home NUMBERS strip | Moves here, reformatted as the inline summary line. |

---

## 4. Settings

### 4.1 Wireframe — 1600 x 981

```
+--145px--+---------------------------------------------------------------+
| rail    | SETTINGS                                                      |
|         | Tune the table, once.                                         |
|         +------------+--------------------------------------------------+
|         | rail 180px | LOOK                                   [v]     |  <- accordion header, serif 23px
|         | Appearance |  ┌──────────┐ ┌──────────┐ ┌──────────┐        |
|         | Privacy    |  │Quiet Table│ │Cafe Night│ │Morning Pap│       |  <- 3 swatch cards, 120x84
|         | Sync       |  └──────────┘ └──────────┘ └──────────┘        |
|         | Maintenance|  Accent:  (o)(o)(o)(o)(o)(o)   6 round swatches |
|         |            |  Day/night schedule          [ switch ]         |
|         |            +--------------------------------------------------+
|         |            | MOTION                                 [v]     |
|         |            |  [ Full | Calm | Off ]   +-------------------+  |
|         |            |                          | live 3s preview   |  |
|         |            |                          | card (paints one  |  |
|         |            |                          | entrance)         |  |
|         |            +--------------------------------------------------+
|         |            | EXTRAS                                 [v]     |
|         |            |  [switch] Show week chart on Home               |
|         |            |  one-line description under each row            |
|         |            +--------------------------------------------------+
|         |            | STUDY REMINDERS                        [v]     |
|         |            |  "A gentle nudge at 14:00 on weekdays." [Edit]  |
|         |            +--------------------------------------------------+
+---------+---------------------------------------------------------------+
```

### 4.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Section rail | 180px, `SIDEBAR_BG`; active row `ITEM_SELECTED` + 2px left rail | Appearance, Privacy, Sync, Maintenance |
| Accordion header | serif 23px + chevron; row h 56 | one open by default (Look) |
| Palette swatch cards | 120x84, radius 10, real token preview, name 11px below | Quiet Table (`minimal`), Cafe Night (night mirror), Morning Paper (`latte`) |
| Accent swatches | 22px circles, selected ring 2px brass | 6 accents incl. brass |
| Motion segmented | Full / Calm / Off, h 32 | maps to `prefs` motion modes |
| Motion preview card | 160x110, `CARD_BG` | plays one entrance at the chosen speed, 3s, then rests |
| Switch rows | h 44, switch 40x22, one-line description 11px `TEXT_MUTED` | Interface extras |
| Reminder row | sentence summary + quiet "Edit" | replaces a 6-field card |
| Undo toast | `CARD_BG`, radius 10, brass "Undo" | bottom-right, auto-dismiss 5s |

### 4.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Accordion expand/collapse | 180ms | ease-in-out | `maximumHeight` animation |
| Palette swap | 240ms crossfade | ease-in-out | paint-based color lerp via `QVariantAnimation` (never QGraphicsOpacityEffect) |
| Accent ring select | ring 0→2px, 120ms | ease-out | repaint ring width |
| Switch knob | 160ms slide + track color lerp | ease-in-out | `QPropertyAnimation(pos)` on knob label + color interpolation |
| Motion preview | plays at the selected duration | ease-out | one card entrance, 3s, then idle |
| Undo toast | slide up 8px, 180ms; dismiss 5s | ease-out | `QPropertyAnimation(pos)` + `QTimer` |

### 4.4 States

| State | Rendering |
|---|---|
| Default | Look open; live preview active; no Apply button anywhere. |
| Changed | Preview updates instantly; commit after 1.5s idle without action; undo toast "Theme updated. Undo". |
| Reduced motion | Every duration 0; preview card shows the end frame instead of animating. |
| No sync account | Sync section shows one line + one action, not a form. |

### 4.5 Removed from current Settings (and why)

| Removed | Why |
|---|---|
| "Apply UI preferences" button | Changes preview live and commit themselves; the button implied a save step that does not exist. |
| 6-field Appearance card | Split into Look / Motion / Extras groups. |
| Plain checkbox list (Interface extras) | Switch rows with one-line descriptions. |
| Spinner-style Motion combo | Segmented Full / Calm / Off with a live preview that shows what it changes. |
| Dark dialog title bars | Themed frameless title bar matching `CARD_BG`, same radius as cards. |
| Duplicate theme preview cards | One swatch card per palette; accent is a separate row. |

---

## 5. Generic screens

(AI, History, Library, Boards, Calendar, Files, Notes, Plan, Review, Sites,
Tasks — plus narrow 900px, collapsed rail, welcome setup, passcode dialog.)

Shared header pattern for every screen:

```
EYEBROW (11px, tracked, ACCENT)                [ one primary action, brass ]
Title (serif 23-31px)
one sentence (13px, TEXT_MUTED)
---- 1px BORDER_SOFT ----
content (lists or grids)
```

- Lists: 40px rows; hover `ITEM_HOVER`; selection `ITEM_SELECTED` + 2px
  `ITEM_SELECTED_BORDER` left rail. Meta right-aligned 11px. No zebra.
- Grids: max 3 columns, 12px gutters.
- Empty: one line + one illustration + one action. Max two per screen; the
  rest is one "All clear" strip.
- Loading: no skeletons; empty copy fills in on the next tick.

### 5.1 Narrow (900px)

- Sidebar → 56px icon rail with tooltips (same as collapsed rail).
- Two-column grids → one column. No horizontal scroll, ever.
- Browser: tab panel becomes a 220px slide-over (180ms `maximumWidth`);
  filter segments switch to labeled text.

### 5.2 Collapsed rail

- 56px wide, 20px icons centered, labels as tooltips only.
- Active item: 2px brass left bar + `ACCENT` icon.
- Expand/collapse 180ms ease-in-out on `maximumWidth`.

### 5.3 Dialogs

- Slide down 8px + appear, 180ms ease-out (no opacity effect).
- Scrim: 12% ink (`#302D27` at 12% painted under the dialog).
- Frameless themed title bar: `CARD_BG`, radius = card radius.

### 5.4 Passcode dialog

- 360px card: serif title, four dots that fill on input (dot 12px,
  unfilled 1px `INPUT_BORDER`, filled `ACCENT`), one brass "Unlock", one
  quiet "Cancel". Wrong code: dots shake 100ms x 2 (`pos` ±4px), message
  11px `DANGER`. No looping.

### 5.5 Welcome setup

- One step per screen, progress as dots (filled `ACCENT`), one brass
  primary button, "Skip" as a text link. Steps: profile → accent → motion →
  done. 180ms slide between steps (12px, ease-in-out).

---

## 6. Implementation map

| Area | File(s) |
|---|---|
| Home | `litebrowser/ui/shell/home_page.py` |
| Browser chrome | `litebrowser/ui/main_window/window_topbar.py`, `window.py`, `window_tabs_mixins.py`, `window_sidebar_mixins.py` |
| Browser page / new tab | `litebrowser/browser/browser_page.py`, `new_tab_page.py` |
| Personal | `litebrowser/ui/personal_overview.py` |
| Settings | `litebrowser/ui/shell/settings_page.py` |
| Shared components | `litebrowser/ui/components.py`, `litebrowser/ui/icons.py` |
| Motion prefs | `litebrowser/core/prefs.py` (`motion_duration_ms`, `reduced_motion_enabled`) |
| Tokens | `litebrowser/core/theme_data.py` |

Constraints that survive the rework (from `AGENTS.md`): `core/` and
`services/` never import `ui/`; private browsing writes nothing;
`activity_history.json` is the sole history store; object names used by the
UI tests (`HomeScroll`, `lbl_tab_count`, `btn_customize_home`, …) change only
together with their tests.

Already landed in code (verified in `after5/` captures, 224 UI tests green):

1. Home "START HERE" command row removed — the omnibar is the single entry.
2. Tab counter zero-aware: "1 live", "No tabs open", "2 live · 1 sleeping".
3. Home NUMBERS strip removed; numbers live on Personal's one summary line,
   where an all-zero week reads "All clear." instead of five "0" tiles.
4. The desk headline line is gone, and the off-palette glyphs (▶, ☕, →, ⚙)
   left the Home buttons.
5. "Week & recent activity" folded into the Reflection card; the bottom row
   is one quiet "Customize home" button.
6. The reflection bar is a real 6px painted bar with a "42 of 150 min poured"
   caption (`study_flow.WEEK_MINUTES_TARGET = 150`); the text sparkline and
   the 🔥 streak suffix are gone.
7. Personal: generated header sentence + summary line; heatmap empty cells are
   plain `MAIN_BG_ALT`, the streak line has no emoji, the floating date caption
   is replaced by a "less · more" legend, and each cell tooltips its day.
