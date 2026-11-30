# Mei screens, round 3 — Files · Notes · Weekly Plan · Review · Sites · Tasks

Companion to `mei-quiet-table-redesign.md` (tokens, motion system,
accessibility) and `mei-quiet-table-screens-2.md`. Same format: pixel
wireframe, components with token names, motion table (trigger / duration /
easing / Qt technique), states, removed items, and a landed-vs-spec status.

---

## 12. Files (Personal → Files)

### 12.1 Wireframe (1600px; same structure at 900px)

```
+-----------------------------------------------------------------------+
| Files · Browse files in your personal root              serif 23      |
| [ Search files in personal root…        ] [Refresh] [Set root…]       |
| Documents › writing › drafts            ← serif root name + muted path|
+-----------------------------------------------------------------------+
| (no root)  🗀 (line folder illustration, 66px)                        |
|            Pick a folder on this device to browse here.               |
|            [ Choose folder ]  ← brass, the only primary               |
|                                                                       |
| (root set) ▌name (folder icon)        name | kind | modified | size   |
|            ▌draft.md                  36px rows, tabular numerals     |
+-----------------------------------------------------------------------+
```

### 12.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Breadcrumb | serif 14 root name, 12px `TEXT_MUTED` segments | replaces "Root: (not set)" entirely |
| Choose folder | brass, the one primary | `TopAccentButton`; also reachable as "Set root…" (quiet) in the header row |
| List row | 36px; line icon 16px (folder / file) | hover: sage wash `ACCENT_SOFT` at 40%, no border |
| Columns | name flex · kind 90px · modified 140px tabular · size 90px right | 11px muted headers |
| Search | `INPUT_BG` pill, 120ms debounce | highlights matched characters in `ACCENT` |
| Empty folder / empty search | one italic hint row | "This folder is empty." / "Nothing matches this search." |

### 12.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Open a folder | list slides in 12px from right | ease-out | `QPropertyAnimation(pos)` on the list viewport |
| Refresh | icon rotates exactly once (360°) | ease-in-out | `QVariantAnimation` angle on the button's painted icon — never a spinner loop |
| Search filter | instant rows, highlight fade 120ms | linear | repaint |

### 12.4 States

- No root: illustration + one line + "Choose folder". Nothing else.
- Root set, empty folder / no search match: one hint row each.
- Populated: 36px rows. File contents are never opened automatically — double-click uses the OS handler and asks nothing else.

### 12.5 Removed

| Removed | Why |
|---|---|
| "Root: (not set)" label | It described the absence; the empty state solves it. |
| Root-setting only via the sidebar | "Set root…" is discoverable in the content row. |
| 250ms debounce | 120ms feels live. |

**Status — landed:** empty state with folder illustration + brass "Choose
folder", "Set root…" in the content row, breadcrumb (serif name + muted
path), 120ms debounce, hint rows for empty/no-match. **Spec:** column table
(name/kind/modified/size), line icons, sage hover wash, folder-slide and
refresh-rotation motion, match highlighting.

---

## 13. Notes (SafeVault)

### 13.1 Wireframe

```
+-----------------------------------------------------------------------+
| SAFEVAULT · Notes · A quiet page for reading and writing   serif 23    |
| [ Search notes in SafeVault… ]  [All ▾]  [New note]  ← brass           |
+------------+-------------------+--------------------------------------+
| categories | note list 300px   | editor, generous margins             |
| quiet sans | ▌Krebs cycle      | title display 23                     |
| with counts|   opened 2d ago   | body serif 16 / 1.6 / ≤68 chars      |
| All     12 | ▌Draft recap      |                                      |
| General  4 |   edited yesterday| [[links]] in sage underline          |
| Study    3 |                   | ● Saved          214 words           |
+------------+-------------------+--------------------------------------+
```

### 13.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Category rail | 150px, sans 12px, counts right-aligned muted | replaces the "Drag a note…" hint + bare "General" row |
| Note row | 56px, title serif 14 + one meta line 11px | selected: 2px brass left bar (slides 160ms) |
| Editor body | serif 16px, line-height 1.6, 68ch max line | the paper |
| Title field | display face 23px | |
| Saved dot | 6px `ACCENT` dot + "Saved" 11px | fades out after 1.2s (painted alpha) |
| Word count | one muted 11px line at the editor's foot | "214 words" — never "0 words · 0 characters" |
| Empty editor | lined-paper illustration (`components.illustration("page")` with painted rules) + "Start with a title" + centered brass "New note" | |
| Link / Unlink | quiet buttons under the backlinks line | visible only while a note is open |

### 13.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Selection change | brass bar slides between rows 160ms | ease-in-out | `QPropertyAnimation(geometry)` on the bar widget |
| Autosave dot | fade out over 400ms after 1.2s rest | ease-out | painter alpha |
| Category switch | list cross-fade 160ms | ease-in-out | painted alpha; instant under reduced motion |

### 13.4 States

- Zero notes: list says "No notes yet"; editor shows the lined-paper card.
- Search running, no match: "No notes match — try another search".
- Category filter, no match: "No notes in this category".
- Never: a mid-sentence ellipsis. Short lines reflow; list rows pick copy that fits.

### 13.5 Removed

| Removed | Why |
|---|---|
| "No notes match" with an empty vault | Wrong reason. One short line per reason. |
| "0 words · 0 characters" footer | A zero is not a statistic. |
| Link/Unlink with nothing open | Verbs need a note. |
| 🔗/🗑 emoji glyphs | No emoji; line icons or plain glyphs. |
| "Drag a note to a category to move it" as permanent copy | Tooltip on the category rail. |

**Status — landed:** reason-correct list hints ("No notes yet" / "No notes
match — try another search" only with search text / "No notes in this
category"), Link verbs already hidden without a note (verified), emoji
removed from Link and backlinks. **Spec:** three-pane notebook layout,
serif 16/1.6 editor, brass sliding selection bar, Saved dot, lined-paper
empty card, word count line.

---

## 14. Weekly Plan

### 14.1 Wireframe

```
+-----------------------------------------------------------------------+
| PLANNER · Weekly Plan                          [Semester]   serif 23   |
| ‹ [Today] ›   23 – 29 November 2026                                   |
| [ New assignment or task…  ] [📅 28 Nov ▾] [Add item] [☕ Study]       |  ← inline chip carries date+details
+-----------------------------------------------------------------------+
| Mon 23 | Tue 24 | Wed 25 | …      hairline rules between columns      |
| today: faint sage wash + 3px brass top border                         |
| ▌essay block            ← 3px course-color left edge, radius 8        |
| ▌read ch. 5  ✓60% struck|                                            |
| · Nothing planned        ← one line, never a tall blank slab          |
+-----------------------------------------------------------------------+
```

### 14.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Week range | 13px `TEXT` | "23 – 29 November 2026"; the ISO string is data, not copy |
| Day field | native `QDateEdit` calendar popup, display "d MMM" | inside the input's inline chip |
| Input row | input + inline chip (date/details) + Add item + Study | delete lives in the row's context menu |
| Day column | min 128px, hairline `BORDER_SOFT` separators | today: `ACCENT_SOFT` wash + brass 3px top border |
| Block | radius 8, 3px left edge in course color | completed: strike-through at 60% |
| Guide | tooltip on the columns wrap | not a paragraph under the form |
| Summary | one muted line; all-zero reads "Nothing planned yet." | plurals, never "item(s)" |
| Study | quiet button + painted coffee cup | steam rises once on session start (below) |

### 14.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Drag-to-reschedule | ghost block follows cursor, snaps to 30-min grid | 120ms settle, ease-out | `QDrag` pixmap + `QPropertyAnimation(pos)` on drop |
| Week change | columns slide 16px in travel direction | ease-out | `pos` animation; instant under reduced motion |
| Study steam | 3–4 particles rise once over ~1.2s | ease-out | painted in `paintEvent` on a short QTimer; no steam under reduced motion |
| Complete | strike-through draws left→right 160ms | ease-out | repaint clip |

### 14.4 States

- Empty week: "Nothing planned yet." summary + "Nothing planned" per column.
- Busy week: blocks stack per day, completed struck through.
- Live pour: the Study line names the running block.

### 14.5 Removed

| Removed | Why |
|---|---|
| ISO range "2026-11-23 → 2026-11-29" | "23 – 29 November 2026". |
| ISO "On 2026-11-28" | Native picker, human display. |
| Six controls in one row | Input + inline chip + Add item + Study; delete → context menu. |
| The manual line under the form | Tooltip on the columns. |
| "0 planned item(s) · 0 completed · 0 focus block(s)" | "Nothing planned yet."; proper plurals otherwise. |
| "▶ Study", "⚙ Semester" glyphs | Text; the cup icon earns its place with painted steam. |
| "Empty day" | "Nothing planned". |

**Status — landed:** pretty week range ("23 – 29 November 2026"), zero-aware
summary with real plurals, guide → columns tooltip, "Nothing planned" per
column, glyph-free Study/Semester buttons. **Spec:** inline date/details
chip + context-menu delete, today wash + brass top border, block cards with
course edges, ghost-block drag with 30-min snap, painted steam.

---

## 15. Review (flashcards)

### 15.1 Wireframe

```
+-----------------------------------------------------------------------+
| Review · Spaced repetition — a little every day          12 cards · 3 due |
| [Due] [All cards]                    2 / 12  ‹ ›  ×  ⋯                  |
| +-------------------------------------------------------------------+ |
| |                     ┌─────────────────────┐                       | |
| |                     │  What is the rate-  │  (single card, serif) | |  ← no ratings yet
| |                     │  limiting step?     │                       | |
| |                     └─────────────────────┘                       | |
| |                        [ Show answer ]                            | |
| |   after flip:  [Again]  [Hard]  [Good]  [Easy]                    | |  ← intervals 1d 3d 1w 2w
| |                        keys  1    2    3    4 (small caps)        | |
| +-------------------------------------------------------------------+ |
| ──────────── brass progress bar (real width, 2px) ──────────────────  |
| (empty state: three rotated index cards, painter-drawn)               |
|   Nothing due. Make a card from a note or add one here.               |
|   [ New card front (question)… ] [ Back (answer)… ] [Add card]        |
+-----------------------------------------------------------------------+
```

### 15.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Card | `CARD_BG`, radius 14, 520px wide | question serif 20; answer serif 17 |
| Show answer | quiet, centered under the card | the only verb before the flip |
| Rating row | four equal buttons, only during review | "Again" `DANGER` text; intervals in 11px muted; key hints in small caps |
| Progress bar | 2px brass under the header | width = completed/total; hidden at 0 of 0 |
| Empty state | three index cards painted with slight rotation + faint tint | "Nothing due. Make a card from a note or add one here." + the two inputs side by side **inside** the state |
| Counter | "2 / 12" 11px muted | |

### 15.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Reveal answer | 180° flip, 240ms | ease-in-out | `QVariantAnimation` on horizontal scale (1→0 swap 0→1), painted — instant swap under reduced motion |
| Rating | row appears below the card, 6px rise | ease-out | `pos` |
| Progress fill | width animates 160ms | ease-out | `QPropertyAnimation` on the bar's fixed width |
| Next card | 12px slide in nav direction | ease-out | `pos` |

### 15.4 States

- No cards: the index-card empty state carries the add-card form; no rating buttons anywhere.
- Nothing due but cards exist: "All due cards reviewed" + switch hint.
- Reviewing: card + Show answer; after the flip the rating row with intervals.

### 15.5 Removed

| Removed | Why |
|---|---|
| Rating buttons visible with no card | Grading belongs to a review. |
| The unlabeled "⋯"/"---" button without a name | It is the Anki import/export menu; it now carries a tooltip and label (and no 📥/📤 emoji). |
| Add-card form stranded at the page foot | It moves into the empty state as the main action. |
| The empty underline "progress bar" | A real 2px brass bar with width. |

**Status — landed:** rating row hidden without a card (appears only in
review), emoji removed from delete/Anki menu, delete button named. **Spec:**
index-card empty state with in-state add form, flip animation, interval
labels + key hints, real progress bar.

---

## 16. Sites

### 16.1 Wireframe

```
+-----------------------------------------------------------------------+
| Sites · Quick links and site preview                     serif 23      |
| VIEW  [switch] Include bundled sites   [switch] Live preview          |
| [Add site]  ( Delete site )  ( Open in Browser )  [Ask AI]            |  ← parens = disabled w/o selection
+---------------------+-------------------------------------------------+
| site cards          | [🔒 example.com              ] [Open]  ← chrome |
| ▌Notion  notion.so  | +---------------------------------------------+ |
| ▌ArXiv   arxiv.org  | | preview (or empty window-frame illustration)| |
|                     | | Pick a site to preview it here.             | |
|                     | +---------------------------------------------+ |
+---------------------+-------------------------------------------------+
```

### 16.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| View group | two labelled switches, 44px row above the list | "Include bundled sites" and "Live preview" stop floating apart |
| Site card | 52px; favicon 20px, name serif 14, host 11px muted | hover 1px lift + inset highlight; selection: brass 2px left bar sliding 160ms |
| Preview chrome | `CARD_BG` strip with host in an `INPUT_BG` pill + quiet "Open" | browser-like, not a second toolbar |
| Empty preview | window-frame illustration + "Pick a site to preview it here." | one explanation, one place |
| Status line | "3 personal sites" count only when empty | guidance lives in the placeholder it belongs to |

### 16.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Selection bar | slides between cards 160ms | ease-in-out | `QPropertyAnimation(geometry)` |
| Preview swap | painted alpha cross-fade 160ms | ease-in-out | `QVariantAnimation` alpha on stacked panels; instant under reduced motion |
| Card hover | 100ms | linear | repaint + 1px `pos` |

### 16.4 States

- No sites: one explanation in the preview; count line reads "0 personal sites".
- Site selected, Live preview off: "Preview paused" + how to turn it on (one line).
- Live: chrome strip + rendered page.

### 16.5 Removed

| Removed | Why |
|---|---|
| "Include bundled sites" as a button that toggles | A real switch (checkbox now; styled switch in the polish pass). |
| The explanation printed twice (chrome strip + placeholder) | Once, in the placeholder. |
| Delete/Open enabled with no selection | They wait for a site. |
| Four top buttons + two detached toggles | View group + selection-aware verbs. |

**Status — landed:** real checkbox toggle, single explanation, count-only
status line when empty, Delete/Open disabled without selection. **Spec:**
site-card list with favicons, sliding brass bar, preview chrome strip,
painted cross-fade, window-frame empty illustration.

---

## 17. Tasks

### 17.1 Wireframe

```
+-----------------------------------------------------------------------+
| Tasks · Across personal, work, and study                serif 23       |
| [ New task…            ] (personal)(work)(study)  [Add task]           |
| ○  Outline the proposal                    [work] chip   28 Nov 14:00  |  round checkbox, 36px rows
| ☑  Send the recap                          [personal]    done ✓       |
+-----------------------------------------------------------------------+
```

### 17.2 Components

| Component | Tokens / size | Notes |
|---|---|---|
| Category chips | three small chips (personal `ACCENT`, work clay, study brass) | Tab cycles them; replaces the plain text field |
| Task row | 36px; round checkbox 18px (sage fill when done, painted check stroke) | title sans 13; due 11px muted tabular |
| Row verbs | ✓ / × glyph buttons with tooltips AND accessible names, or row context menu | never unlabeled |
| Empty state | one sage circle outline + "Add your first task above." | one line, nothing more |
| Done section | collapsed group below open tasks | rows move here after completing |

### 17.3 Motion

| Trigger | Duration | Easing | Qt technique |
|---|---|---|---|
| Complete | radial sweep fills the checkbox 160ms | ease-out | painted arc in `paintEvent`; strike-through draws with it |
| Row moves to Done | 600ms delay, then 180ms slide | ease-in-out | `QPropertyAnimation(pos)` |
| New task | 6px rise + painted-alpha fade 160ms | ease-out | `pos` + painter alpha |
| Category chip cycle | 100ms fill swap | linear | repaint |

### 17.4 States

- Empty: the sage circle + one line.
- Populated: open rows; Done collapsed with a count.
- Keyboard: Enter adds, Esc clears, Tab cycles category.

### 17.5 Removed

| Removed | Why |
|---|---|
| Unlabeled ✓ and 🗑 buttons | Tooltips + accessible names (landed); the 🗑 emoji is now "×". |
| Plain "personal" text field | Category chips. |
| "No tasks yet — type a title above and press Add task" | The input already implies it: "Add your first task above." |

**Status — landed:** tooltips + accessible names on row verbs, emoji removed,
one-line empty state. **Spec:** round painted checkboxes with radial sweep,
category chips + Tab cycle, Done section with delayed move, entrance motion.

---

## Cross-screen notes

- The brass sliding bar (Notes selection, Sites cards, Personal sub-nav) is
  one shared pattern: a 2px `#D9A94F` widget moved with
  `QPropertyAnimation(geometry)` at 160ms ease-in-out.
- Every fade in these screens is painter alpha on a custom-painted surface;
  never `QGraphicsOpacityEffect` on native widgets.
- Emoji swept from these six screens: 🔗 🗑 📥 📤 ⚙ ▶. Remaining glyphs
  (✓ ✦ ◌ ▤) are text glyphs, not emoji.
- Test updates this round: `tests/test_personal_plan.py` now pins the guide
  tooltip ("Tick to complete…") instead of the removed manual paragraph.
