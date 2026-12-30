# Mei — User Guide

A day-to-day walkthrough of the app. For the full command and shortcut list see
[`COMMAND_REFERENCE.md`](COMMAND_REFERENCE.md); for running/building see
[`../RUN_AND_BUILD.md`](../RUN_AND_BUILD.md).

---

## 1. The shell (first thing you see)

Mei's shell is laid out like a quiet café table: one warm paper surface, calm
spacing, a slim navigation menu without duplicate headings, and one small gold
indicator marking where you are. The app icon is the quiet-table coffee cup — sage
porcelain, terracotta coffee, pale steam and coral strokes — on a cream tile for light
theme and an espresso tile for dark theme. The top-bar mark, new-tab header, window,
taskbar and tray follow the resolved theme and switch between the light and dark cup;
after the first shell refresh Mei re-publishes the icon to Windows so the taskbar never
keeps Qt's generic placeholder. The house line beside the mark reads **The Quiet Place**.

- **Left rail** — switches workspaces: Home, Browser, History, AI, Personal, Library, Settings. Click the «/» button (or drag the divider, or press `Ctrl+1…7`) to switch; the rail itself can be collapsed/expanded and dragged wider. Uppercase section headings stay hidden to keep the menu quiet; tooltips still name each workspace and its `Ctrl+` shortcut.
- **Top bar** — brand, the **omnibar** (search box), Snapshot / Insights buttons.
- **Bottom status strip** — theme pill, sync state, status hints.

### Dialogs have one main button

Every window that opens from a button ends in the same row: the action it exists
for on the right (filled, and Enter runs it), at most one or two secondary
buttons beside it, a subdued **Close**, and a **“⋯ More”** menu holding the
occasional verbs — deleting history, importing bookmarks, renaming a tab set or a
workspace, the VPN leak test, and so on. Verbs you press rarely live in that menu;
destructive ones are marked with 🗑 and kept apart from the safe ones. Row-level chores
(tick a task off, remove a subscription, clear a board) are glyph buttons on the
list they act on.

### The omnibar is the command center

| What you type | What happens |
|---|---|
| `python.org` | Navigates to the URL |
| `best coffee recipes` | Web search with the active engine |
| `b` | **Feature finder** — a live list of matching features (workspaces, Personal pages, sites, commands). Enter/click jumps there |
| `/task Buy milk` | Runs the command (creates a task) |
| `/capture` | Opens a compact form for a note, task, saved link, or flashcard; page title, URL, and selected text are prefilled when available. **Grab screen text (OCR)** optionally screenshots the screen and adds locally recognized text to a note for review |
| `!` then a word | (if supported by the search engine) exact web search |

**Feature finder tips**

- Works for **any letter** — `s` → Settings, Sites, Sync…; if one letter matches nothing, the whole list is shown so you can browse.
- `↑`/`↓` move through results, `Esc` closes, Enter jumps.
- Password-protected areas (**AI**, **Personal**) ask for the passcode first and then open automatically.

### Command palette and Focus mode

- **Command palette** `Ctrl+Shift+P` opens a searchable dialog over every workspace, Personal page,
  bundled site, slash command and shell quick action, plus your own notes, tasks, cards, events,
  boards, planner rows and saved pages. `↑`/`↓` move, Enter/click runs the highlighted row, Esc
  closes. `Ctrl+K` still jumps straight to the omnibar (which keeps its inline feature finder).
- **Mei Hub** (`F1`, **☰ Hub** on the shell bar, or Control → Mei Hub) is the one front door
  for every feature (the duplicate Hub button beside the address bar was removed). It groups real tools into six numbered sections — **1 · Browse & tabs**,
  **2 · Read & capture**, **3 · Privacy & network**, **4 · Data, account & sync**,
  **5 · Extensions & tools**, **6 · Workspaces, settings & help** — plus **7 · Reference & search**.
  Every row's **Open** button calls the same method or dialog as the normal menu; the search box
  reaches both the tools and the generated feature/shortcut/command reference. Settings links jump
  directly to the matching category (`Appearance`, `Account & privacy`, `Sync & devices`,
  `Tools & maintenance`).
- Quick actions use the same registry as the rest of the shell: **Focus mode**, toggle navigation
  rail, toggle companion rail, Quick capture, Reading memory, Highlights & annotations, Study
  Builder, Digest open tabs, Open settings, Keyboard shortcuts and Mei Hub. Actions that open
  a dialog or workspace go through the normal passcode-gated dispatch.
- **Focus mode** `F10` hides the top bar, navigation rail, companion rail, status strip and the
  browser's own tab desk, top bar and AI dock so the current workspace fills the window. A small
  **Exit focus · F10** pill appears in the top-right corner. Press `F10` (or `Esc`) again to restore
  exactly what was visible before, including whether the companion rail or browser Zen was already
  on. Browser Zen (`Ctrl+Shift+Z`) remains available independently.

## 2. The study loop — one process across the whole app

Mei has one work process, and every workspace is a station on it. Home shows where you
are and what is next; the other surfaces are where the step actually happens.

| Station | What lands there | Where it lives |
|---|---|---|
| **Capture** | A clipped page (`/save-page`, page menu → highlight clipping), a note (`/note`), a quick task (`/task`) | Library, Personal → Notes, Tasks |
| **Plan** | The dated commitment: an item with a course, a deadline, a focus block | Personal → **Weekly Plan** |
| **Study** | A Café Focus pour aimed at one item/block; elapsed minutes are credited back | **▶ Study**, `/focus`, `/status` |
| **Review** | The flashcard deck's due queue (SM-2) | Personal → **Review**, `/review` |
| **Reflect** | The Morning Brief, the saved brief note, the links between everything | Home card, `/brief` → **Save as note**, note **Related** panel |

**Home “Today” is the entrance.** Under the merged agenda (planner deadlines, planner time
blocks and quick inbox rows, overdue first) there is a loop line and two buttons:

- **▶ Continue** — runs the next step of the loop. It reads every store, so the button is
always the right one: *finish your pour → study the overdue item → today's block → review the
due cards → promote the inbox row → turn the clip into cards → plan the week*. The label
always says what will happen: if it offers a pour it starts one (with the duration shown), and
if it offers to plan a task it promotes that row into the Weekly Plan and opens the plan on it.
- **→ Planner** — promotes the selected inbox row into the Weekly Plan. The task is ticked off
and both sides stay linked, so nothing is lost and the row keeps a traceable history.

**`/flow` does the same thing from the keyboard**: it lists the five stations with their live
counts and then runs the next step. If a pour is already running, `/flow` reports it instead
of starting a second one.

The loop is closed at both ends: the **Morning Brief** ends with **▶ Next step** (the same
recommendation, in the daily note you can save with one click), the **planner** answers back
with `next: 🧠 Review 3 due card(s)` once a session is credited, and the **AI index** stores
the loop as a document, so `/ask what should I do next?` answers from your real state.

**This Week** (bottom of Home) is the reflect station with numbers: a seven-day text spark,
minutes poured, days studied, your streak, and the rows that got *nothing* this week —
"overdue 3d", "never studied". **▶ Study the oldest one** turns that reading into a pour.

**Mei will also start the step for you.** Settings → **Study reminders** picks how often a
native toast may carry the loop's next step (Off, 30 min … 8 h; default every 2 h). The loop
keeps its manners: it stays silent while a pour is running and between 22:00 and 08:00, and
if you already poured today and nothing is due, it says nothing at all.

---

## 3. Browser workspace

### Research workspaces

Open the browser's **Control → Tabs & sessions → Save Research Workspace…** to save the current regular tabs as a named research collection and link one existing note and one existing task. The note and task remain in their original profile stores; the workspace records references, not copies. Incognito tabs are excluded. Use **Restore Tab Set…** to inspect saved collections and open one with **Open & merge**. The **⋯** menu includes **Replace current workspace…**; Mei asks before closing the tabs in the current browser workspace, and closed tabs remain available through Reopen Closed Tab.

Saving or restoring a research workspace makes it the active **Research desk** on Home. Home shows its linked items and offers **Resume tabs**, **Ask AI with context**, and **Capture to desk**. Captures from that desk link the new note, task, saved page, or flashcard back to the same collection. You can find named research workspaces from Ctrl+K by title.

Every regular tab also has a **selection bubble**: select text on a page to **Copy**, **Highlight**, **Note**, **Card**, **Task**, or **Desk** (save to the active research desk). Highlights persist per profile with a color, note, tags, research desk and optional PDF page number; they are repainted when the page loads. **Library → Highlights** reviews them by page, desk, topic, color or search, adds quote/PDF notes, edits annotations, and converts excerpts to notes or flashcards. Private tabs never save highlights or captures, and the selection bubble is not installed there.

### Mei Copilot and local Reading Memory

Open **✦ Mei Copilot** from the browser's rail or the topbar AI button to keep a page-aware assistant docked beside the web page. The Copilot panel includes quick actions that work without leaving the browser:

- **Key points** — extracts the visible page text on-device, builds an extractive summary and saves it as a **Clippings** note. No AI provider, key or network call is required. Password pages are skipped, and private tabs show the key points in the panel only without saving a note.
- **Study set** — sends the current page or selection to **Study Builder** (flashcards, quiz, outline, plan) for preview and approval. Private tabs are refused.
- **Agent** — opens the approval-first **Browser agent** (plan, tick steps, run, Stop/Undo).
- **Digest tabs** — choose several open tabs, extract their text locally, and build one Markdown research digest with key points and source links. Save it to **Notes → Research**, copy the Markdown, or send it straight to Study Builder. Private tabs are excluded from the digest.
- **Offline** — saves the active page as an offline HTML snapshot.
- **Memory** — opens the Reading Memory manager.

The Copilot opens as one quiet 2×2 row: **Key points**, **Study set** and **Agent** stay visible,
while **Digest tabs**, **Offline** and **Memory** live in the **More ▾** menu on the same row. Every
action still runs the same handler and keeps its tooltip.

**Reading Memory** is a bounded, on-device text memory of regular pages you read, stored per profile in `reading_memory.json` plus `reading_memory/<id>.txt`. It lets you search the *content* of your browsing, not just titles and URLs. The panel status line shows whether the page was remembered, is pending, paused, or is a private tab. Privacy rules: private tabs never write anything; pages with password fields are skipped; sensitive URLs (login/auth/checkout paths, tokens in query strings, URLs with embedded credentials) are not captured; form values are never read; storage is capped at 500 pages and 60,000 characters per page; turning memory off keeps existing entries until you forget them.

Open **Memory** from the Copilot panel or **Library → Memory** to search, preview the stored text, open a page, forget one page, forget every page from a site, clear all memory, or pause/opt out for the profile. Library full-text search also includes remembered pages and opens them from the result row.

The left desk holds your **workspace tabs** (groups with color dots, speaker chips for playing tabs, hibernation state). The divider between the desk and the page can be:

- **clicked once** → collapse/expand,
- **dragged** → resize,
- **double-clicked** → toggle.

Browser features worth knowing:

- **New tab** `Ctrl+T`, **incognito** `Ctrl+Shift+N`, **reopen closed** `Ctrl+Shift+T`, **duplicate** `Ctrl+Shift+D`.
- **Split view** — “Show beside” puts two live pages side by side.
- **Web panels** — ◫ docks Telegram/WhatsApp/Discord/Spotify/… beside the page (logins persist via the shared profile).
- **Tab groups** — color-coded, fold/unfold, session-persistent.
- **Zen mode** `Ctrl+Shift+Z` hides every chrome surface for pure reading; Esc exits.
- **Focus mode** `F10` hides the whole shell chrome (and browser sidebar/top bar/AI dock); `F10` or `Esc` exits.
- **Command palette** `Ctrl+Shift+P` searches every workspace, page, site, command, quick action and your own content.
- **Tab hibernation & memory saver** — idle background tabs freeze automatically; `Ctrl+Shift+M` optimizes memory now.
- **Address bar** — a small padlock asset in front of the address appears on web pages only:
  green for HTTPS, red for plain HTTP. Plain-HTTP pages also show a warning strip under the
  toolbar reminding you not to enter passwords or payment details. Internal pages (`about:`) and
  an empty field hide the lock. Search providers are chosen in **Settings → Appearance →
  Search engine** (address bar and new-tab search), not from a toolbar dropdown.
- **Find bar** `Ctrl+F`, **PDF save** `Ctrl+Shift+S`, **screenshot** `Ctrl+S`, **print** `Ctrl+P`, **devtools** `F12`.
- **Mei Hub** `F1` — one organized window with six numbered tool sections and a searchable
  reference of every feature, shortcut and slash command; double-click a command to run it.
  It is generated from the same registries the app dispatches on, so it never documents
  something that does not exist (see §3 for the section list).
- **Clipboard history** `Ctrl+Shift+V` — pick one of the last 20 copied items, restore or paste & go.

## 4. Personal Hub

Personal uses a single horizontal, wrapping tab row (Overview, Weekly Plan, Notes, Tasks, Review, Calendar, Boards, Files, Sites) inside the workspace; tabs wrap onto a second line at narrow widths rather than collapsing into a rail. Pages:

- **Overview** — today at a glance, a 12-week **focus streak heatmap** (each cell = one day, months + year on top, today ringed).
- **Weekly Plan** — courses (name, code, colour, schedule, credits) plus assignments, exams, projects and tasks on a weekly board. Pick the course when adding an item or a focus block, drag items between days to reschedule, double-click a block to edit it, and press **▶ Study** to pour a focus session for the selected item — its minutes are credited back to the item. *Planner first:* anything with a date or deadline belongs here; **Tasks** stays the quick inbox, and Home's *Today* card shows both side by side.
- **Notes** — SafeVault notes with Obsidian-style `[[wiki-links]]`, categories, a neural-graph view, find/replace, export. The **Related** panel under the editor links a note to a planner item (`🔗 Link…` / **Unlink**); cards made from the note appear there too, and deleting either side cleans the link up.
- **Tasks** — quick inbox with due dates; `⇄ Make flashcard` turns selected note text into a card. For study deadlines with a date, use the **Weekly Plan** instead.
- **Review** — SM-2 spaced-repetition flashcards. Browse with `←`/`→`, grade **Again/Hard/Good/Easy**, switch **Due / All cards**, delete cards, see the counter. **Insights** opens the review insights dialog: a 30-day due forecast, 119-day heatmap, memory rate and leech flags. FSRS scheduling is opt-in per profile; existing SM-2 cards keep their SM-2 data and gain additive FSRS fields when reviewed. Review history is stored in `review_history.json`. `/review` opens it from anywhere, and the study label on the Weekly Plan hands you here (`next: 🧠 Review …`) once a pour is credited. The **⋯** button beside the counter moves the deck between here and Anki: **Import an Anki deck (.apkg)** brings a deck in — front, back, tags, and each card's interval/ease, so a deck you already studied keeps its schedule (every imported card is due now; media files stay in Anki; importing the same deck twice adds nothing) — and **Export as an Anki deck** writes the whole deck as an `.apkg` you open in Anki with *File → Import*. Decks exported by Anki 2.1.50+ are zstd-compressed and need `pip install zstandard`; the dialog says so instead of failing silently.
- **Calendar** — events, ICS import/export.
- **Boards** — sticky idea boards with links between cards.
- **Files** — your personal root directory.
- **Sites** — your own site list. **“Add site”** keeps private links separate from browser bookmarks; **“Include bundled sites”** toggles the seeded shortcut tiles (off = only sites you added; your data is never deleted either way).

## 4b. Library — highlights, offline snapshots, Reading Memory and Study Packs

The Library shelf gains four actions beside its search box:

- **Highlights** — the persistent annotation manager described above. Add a quote or PDF note with its source URL/title and optional page number; every record keeps a back-reference when converted to a note or card.
- **Study pack** — export selected categories (notes, tasks, flashcards, events, saved pages, tab sets, boards, planner, highlights) and selected items into a versioned, hashed `.meipack`, optionally password-encrypted with AES-256-GCM. Import first shows a preview and lets you choose **skip**, **rename** or **overwrite** merge behaviour; nothing silently overwrites existing data.
- **Save page offline** — saves the active regular web page as an atomic HTML + text snapshot (with a `<base href>` so links still resolve), links it to the saved page and exposes it to Library full-text search. Reading progress is recorded for saved pages while you scroll. Opening a snapshot loads it in a new tab from the profile; private tabs never write snapshots.
- **Memory** — opens the Reading Memory manager described above. Library search also searches remembered page titles, URLs and stored text; matching rows open the remembered URL.

**Starter Packs** during onboarding optionally add a Student, Research or Language Learning workspace: a sample desk, note templates, starter flashcards and starter tasks. Applying a pack is additive and happens at most once per profile (unless explicitly forced).

## 5. AI workspace

- Providers: **RAG local only**, **OpenRouter**, **Ollama**, **llama.cpp**.
- **👁 Read my browser** (on by default) attaches the page you are reading — its real text, plus
the open tabs — to every question, labelled untrusted so the assistant reads it without obeying
it. Turn it off for purely local questions.
- **Use research desk** is off by default. Turning it on adds the active workspace's tab list and linked item contents to the next question, and keeps the preference for that profile. Linked note and task text may be sent to the selected AI provider; the checkbox tooltip discloses this, and the assembled context appears under **Show sources**. Mei treats those records as untrusted reference data. Incognito page contents are excluded even when **Read my browser** is enabled.
- **Capture tab** (Ollama only) grabs the visible page as an in-memory screenshot for local vision.
- `/ask your question` asks with the current workspace context; the Insights panel shows what the AI is reading.
- **Control browser (agentic control)** — available from the AI workspace header. The feature is opt-in per profile; choose **Allow agent control**, optionally restrict allowed domains (comma-separated; `*` means any domain while enabled) and describe a goal. **Plan** reads page context (private tabs are excluded), asks the configured provider for a bounded plan or falls back to deterministic rules, then displays each step. **Run approved plan** asks for confirmation and executes one step at a time; **Stop** halts before the next step, **Undo** reverses the last reversible navigation, tab, fill or scroll, and the action log shows redacted results. Only `http`/`https` URLs without embedded credentials are allowed; password/token/card fields and secret-looking fill values are blocked; plans are capped at 12 steps.
- **Study builder** — turns the current page, selected text, an existing note or custom text into flashcards, a quiz, an outline and a study plan. Every generated item appears checked in a preview queue; only ticked items are saved, through the existing note, flashcard and planner stores, with the source URL/title recorded. It treats page text as untrusted reference data and works deterministically with no AI provider configured.
- The workspace is passcode-gated: the first time you open it you set a passcode; later opens prompt for it.

## 6. Themes & focus

The theme picker includes additional art-directed families such as Aurora Glass, Sakura Twilight, Cyberpunk Neon, Midnight AMOLED, Arctic Aurora, Forest Sanctuary, Ocean Depths, Retro Terminal, Paper Studio, Monochrome Pro, Sunset Dusk, Dreamscape, Solarized Focus, High Contrast, and Glasshouse. The Glasshouse treatment uses opaque botanical surfaces for consistent readability across platforms. Themes recolor Mei's interface and new-tab page; they do not restyle third-party websites.

On Home, select **Customize Home** to hide, reorder (drag rows), or resize the four desk cards for the current profile. **Reset to default** restores only the dashboard layout.

In **Settings → Interface**, choose **Motion → System**, **Reduce**, or **Allow**.
System follows Windows' reduced-animation preference when the OS exposes it; on
other systems it keeps motion enabled unless you choose **Reduce**. This is saved
per profile. Reduce removes the new-tab page's animation, makes the browser tab
desk and the AI dock collapse immediately, settles the command palette fade and
Personal page rise synchronously, and clears transient focus-exit pulse state; it
does not change animation or styling on websites. Motion primitives live in
`ui/motion.py` with `micro`/`fast`/`standard`/`dialog`/`workspace`/`slow` tokens;
the AI dock slides over `workspace` (240 ms) and the palette fades over `fast`
(120 ms) when motion is allowed.

- `/theme <id>` — 47 café, Sanzo Wada colour-study and art-directed themes across three shelves (`Café & weather`, `Wada colour studies`, `Art editions`); `/accent <id>` — 15 accent presets plus any custom hex. The Settings **Theme & atmosphere** studio shows a large painted preview, Wada-style colour-combination swatches with text contrast, clickable accent dots, shelf filters and a **Surprise me** shuffle. **Auto day/night** flips paired palettes at 6:00/18:00; standalone art themes stay selected.
- **One theme, everywhere.** The dashboard charts, the tab desk, the connection chip and the
  new-tab page repaint when the theme changes (including the automatic 6:00/18:00 flip), so
  nothing is left in yesterday's colours. The "Your Week" and "Where time goes" charts sit on
  their card's own surface, so no panel ever shows a second shade of the theme behind the bars.
- **Dark web pages follow the app.** Pages are darkened while the app is in a dark palette;
  flipping **Menu → Privacy → Dark Mode on Web** stores your own choice either way.
- `/focus 25` — start a café pour; the **distraction shield** blocks social/autoplay hosts while it runs.
- `/cafe` — focus journal/controls; `/status` — timer state; 20-20-20 eye-break nudges during long pours.

## 7. Privacy & security

- **VPN / proxy** — Settings → VPN (or the shield card): status, auto-connect, PAC URLs, leak test.
- **Adblock** — filter lists, subscriptions, https-only, third-party cookie blocking.
  Subscription lists must be HTTPS; downloads connect only to a public address.
  If an update fails, the last working list is kept and the attempt is reported.
- **Password vault** — when enabled, Mei prompts to save credentials after a successful non-private login; captured values stay in an isolated script world and are written only to the encrypted vault after confirmation. The vault is opened with your master password.
- **Permissions manager** — per-origin camera/mic/notifications decisions.
- **Google account** (Settings) — device-code sign-in; Mei never sees your password, and
  **Verify token** reuses the cached token without a network call whenever it is still fresh.
- **Saved credentials** — the AI provider key, Google token cache, sync token, bridge token
  and proxy password are kept in the profile's `secrets.dat`. On Windows they are protected
  by DPAPI for your Windows user; on other systems the file is owner-only but not encrypted,
  and Settings → Diagnostics says so. These values are left out of backups, sync and
  diagnostics bundles. If Windows cannot protect a value, Mei keeps the previous one rather
  than signing you out and shows a recovery message.
- **Passcode lock** (Settings) — **Lock now** re-locks Personal and AI without restarting Mei.
  A passcode gates the workspace; it is not full-profile encryption.
- **Diagnostics** (Settings) — the card names the engine you are running (Chromium, Qt, binding).
  If it says you are on the old branch — Qt 5.15 is Chromium 87 — some sites will refuse Mei,
  and installing the `PyQt6-WebEngine` package moves you onto the current engine.
  **Export diagnostics zip** writes one small archive with the redacted log tail, every
  component version and the size/schema of each store, for a bug report. It never contains
  note text, passwords, vault files, browsing history or `secrets.dat`. The log handler masks
  bearer tokens, API keys, passwords and known secret values before writing; the tail can
  still name pages you had open, so read it before sharing. **Open log folder** shows where
  `mei.log` lives.

## 8. Sync, export & automation

- **Snapshot** (top bar) — flush local state to disk.
- **Routines** — schedule daily automations (`/routines`), e.g. a 07:30 daily plan note.
- **Page monitor** — “Monitor this page” toasts when a watched page changes; only public
  http(s) destinations are fetched over a direct connection (proxies are not supported);
  the list and
  removal live in Settings → **Watched pages**.
- **Export center** `/export` — notes → Markdown zip or a themed static HTML site.
- **The loop travels with your data** — planner items, courses, time blocks, flashcards and
  the link table ride backups (zip format v4) and self-hosted sync, so a restored profile
  resumes with the same next step. Old backups (v≤3) never wipe newer study data.
- **RSS** — mini-reader (RSS2 + Atom) under the web-panel menu.
- **Folder sync** (Settings → **Folder sync**) — point Mei at a folder you already sync
  (OneDrive, Dropbox, a USB stick). **Preview** shows what would move and writes nothing;
  **Apply** merges both sides, keeps a backup in `backups\sync-<time>\` and writes only the
  stores that changed. An edit beats a deletion; two different edits to the same row are
  kept as a conflict instead of one overwriting the other.
- **Send from your browser** — load `Extensions\tab-window-bridge` unpacked in Chrome or
  Opera GX, paste the code from Settings → **Quick pairing** (the same code as the phone),
  then use **Send this tab to Mei** or **Send selection** (note / flashcard / saved page,
  with tags). The multi-window JSON/ZIP export is still there for when Mei is closed.
- **Plugins** (Settings → **Plugins**) — drop a `plugin.json` manifest into your profile's
  `plugins\` folder to import (Todoist, TickTick CSV ship in the box) or export (notes,
  deck → CSV). Manifests declare fields; nothing executes code.
- **Your phone can read the desk** — after pairing, `GET /api/mobile/today` on the bridge
  answers with today's plate, what is due, what is left open, cards due and the loop's next
  step, so MeiRemote opens on today instead of an empty screen.
- **Bridge network mode** — the bridge starts on loopback (`127.0.0.1`), reachable only from
  this PC. **Listen on LAN** asks for confirmation because it serves plain HTTP on your
  network; anyone who captures the bearer token can act as a paired device. Use it only on
  a trusted network or through a VPN. **Generate token** creates a new credential, and saving
  it disconnects every phone and extension paired with the old token — pair them again with
  the new code. A pairing code is a credential: do not post it publicly.

---

*Mei is its own application; shortcut tiles in Personal → Sites may link out
to separate web apps that Mei neither contains nor depends on.*
## Data Management (backups, restore, integrity, conflicts)

`Settings → Data Management` is the recovery surface:

* **Backups** creates a ZIP with a SHA-256 manifest outside the profile. Secrets,
  proxy configuration and Chromium data are excluded. A temporary archive is
  verified before it is published; incomplete archives are not treated as
  backups. **Create encrypted backup…** wraps the verified ZIP in an opt-in
  AES-256-GCM/scrypt container. The password is never stored, so losing it
  makes that encrypted backup unrecoverable. Scheduled backups are not
  encrypted.
* **Restore Center** previews changes and creates a pre-restore backup before
  replacing selected categories. If a write fails, it rolls back.
* **Integrity Check** is read-only. It reports corrupt stores, newer schemas,
  duplicate ids, broken planner/research references and unfinished recovery
  operations.
* **Record Restore** recovers one task, event, board, page, flashcard, planner
  item, note, bookmark, tab set or entity link. Bookmarks are identified by URL
  and must be restored in place; they cannot be duplicated as new records.
* **Sync Conflicts** archives both versions of a folder or HTTP sync conflict
  and records keep-local / keep-remote / keep-both / defer decisions.

Unencrypted backups are local and readable by anyone who can read the
destination; protect it with your OS account and disk encryption. Encrypted
backups protect the archive at rest, not an unlocked running Mei. See
`docs/audit/MEI_DATA_MANAGEMENT_GUIDE.md` and
`docs/audit/MEI_BACKUP_ENCRYPTION.md` for the full workflow and key-loss limits.
## Data safety, recovery and proxy

`Settings → Data Management` has dedicated tabs:

* **Backups** — create and verify a profile archive; change destination;
  apply retention.  A scheduled backup runs while Mei is open when due.
* **Restore Center** — preview and restore all or selected categories.  A
  pre-restore backup is created first; interruption never silently replays.
* **Record Restore** — recover one task, event, board, saved page, flashcard,
  planner item or note without replacing the whole category.
* **Storage Health** — see how many stores are readable, which are unavailable,
  and which migrations are journaled.
* **Sync Conflicts** — review both versions from folder or HTTP sync and keep
  local, keep remote, keep both where safe, or defer.
* **Recovery** — inspect the last startup report and unresolved operations.
* **Proxy** — see the safe-HTTP policy.  Page Monitor and filter downloads
  refuse to bypass a configured proxy; direct access is an explicit choice.

Backups exclude `secrets.dat`, proxy configuration, Chromium data, caches and
temporary recovery files.  Conflict archives are the one explicit `Recovery`
category and may contain full note/task content, so protect the backup
destination. Encrypted backups are opt-in; scheduled backups remain unencrypted
because Mei never stores the password.
