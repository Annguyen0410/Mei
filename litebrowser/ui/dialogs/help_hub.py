"""Mei Hub — one organized home for every browser feature and help reference.

The app grew a large feature set across menus, topbar shortcuts, workspaces and
dialogs. Start here instead: six numbered sections follow the order people use
a browser (browse → read → protect → sync → extend → settings), every row is a
real action wired to an existing method, and the search box covers both the
actions and the generated reference (features, shortcuts, slash commands).

The reference half is generated from the registries the app actually dispatches
on — ``core/commands.py`` and ``hotkeys.py`` — so the guide cannot advertise a
command that does not exist. F1 opens the hub from anywhere.
"""
import functools
from typing import NamedTuple

from litebrowser.qt import QtCore, QtWidgets

from litebrowser.core.log import get_logger
from litebrowser.ui.dialogs.common import _stylesheet, dialog_footer, ghost_button
from litebrowser.ui.dialogs.hotkeys import HOTKEYS

_log = get_logger("help_hub")

Qt = QtCore.Qt
QDialog = QtWidgets.QDialog
QFrame = QtWidgets.QFrame
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QScrollArea = QtWidgets.QScrollArea
QStackedWidget = QtWidgets.QStackedWidget
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget


# The marquee features, written the way a new user asks for them. Keep one line
# each: this is the part of the guide that is curated rather than generated.
GUIDE_FEATURES = (
    ("Two windows, seven workspaces", "Workspace 1 is browsing, Workspace 2 is your personal side. Ctrl+1..7 jumps between workspaces inside a window."),
    ("Mei Hub", "F1 opens every browser tool in six numbered sections (Browse, Read, Privacy, Sync, Extend, Settings) plus the full searchable reference. Ctrl+Shift+P searches workspaces, pages, commands and your own notes."),
    ("Command palette", "Ctrl+Shift+P opens the global searchable palette over every workspace, Personal page, site, command, quick action, note and task. Ctrl+K still jumps straight to the omnibar."),
    ("Focus mode", "F10 hides the top bar, navigation rail, companion rail, status strip and browser chrome for one clean workspace; F10 or Esc restores exactly what was visible."),
    ("The desk", "Home opens on four blocks: today's plate, what is due, what you left unfinished, and the loop's next step. The launcher grid moved behind ☰ All features."),
    ("Search everything", "The same box reaches your own work: notes, cards, planner rows, courses, tasks, saved pages. Enter opens the item itself, not the workspace."),
    ("Study session ritual", "Home → ☕ Study session: every cup is a pace (15/25/45/50 min), say what you will finish, and the pour starts — the weekly review counts it like any other."),
    ("Weather & time-of-day themes", "Rainy Day / Rainy Night, Sunrise and Autumn Table joined the theme picker (/theme); auto day/night swaps within each pair."),
    ("Omnibar commands", "Type / in the address bar: /task, /note, /focus 25, /brief, /theme matcha, /group-tabs, /help — hints appear as you type."),
    ("Web panels", "The ◫ button docks Telegram, WhatsApp, Discord or Spotify beside the page instead of in another window."),
    ("Zen mode", "Ctrl+Shift+Z hides every bar for reading; Esc brings them back."),
    ("Reading list & Library", "Page menu > Save to reading list keeps long articles; Library collects saved pages, notes and exports."),
    ("Personal Hub", "Notes, tasks, calendar, flashcards and the vault — one window, opened from the rail or /personal."),
    ("AI assistant", "The AI button asks about the current page or your notes; local Ollama and OpenRouter are both supported. “Read my browser” attaches the open page and tabs to every question."),
    ("Study reminders", "Settings → Study reminders: Mei sends a native toast with the loop's next step — quiet at night and never during a pour."),
    ("This Week reflection", "Home's This Week card reads the pour journal, the planner and the deck: minutes, streak, and the rows nothing touched this week."),
    ("Anki decks", "Review's ⋯ button imports an .apkg from Anki and exports this deck back as one; interval and ease travel with the cards."),
    ("Diagnostics", "Settings → Diagnostics exports one zip with the log tail, versions and store shapes — no note text, passwords or history."),
    ("Google account", "Settings → Google account signs in with a device code and keeps a refreshable token; your password never reaches Mei."),
    ("Capture", "Ctrl+S screenshots the visible page, Ctrl+Shift+S saves a PDF, Ctrl+Shift+E extracts the page text."),
    ("Privacy", "VPN hub, per-site permissions, cookie policy, profiles and the password vault all live under Control > Privacy."),
    ("Tab memory control", "Ctrl+Shift+M freezes background tabs (or open tabs) so a heavy session stays responsive."),
    ("Clipboard history", "Ctrl+Shift+V reopens the last 20 things you copied, in the browser window."),
    ("Cross-device sync", "/sync pushes and pulls a snapshot from your own server; nothing is sent anywhere else."),
    ("Folder sync (two-way)", "Settings → Folder sync points at a folder you already sync (OneDrive, Dropbox, a USB stick): Preview shows the plan, Apply merges both sides and takes a backup first. An edit wins over a deletion, and nothing is written when the two sides already agree."),
    ("Plugins (declare, don't run)", "Settings → Plugins lists the manifests in your profile's plugins folder: importers (Todoist, TickTick CSV) and exporters (notes, deck → CSV). A manifest declares fields and a target store — no plugin executes code."),
    ("Send from your browser", "The Mei Bridge extension (Extensions/tab-window-bridge) pairs with the same code as the phone app, then sends the current tab or the text you highlighted straight into Mei — as a note, a flashcard or a saved page, with tags."),
    ("The phone asks what's on the desk", "GET /api/mobile/today answers the bridge with the same four blocks Home opens on, plus cards due and the loop's next step, so MeiRemote can open on today instead of an empty screen."),
    ("Auto theme", "Settings can follow the clock: the shell re-tints itself between day and night palettes."),
)

FEATURE_GROUP = "Feature"
SHORTCUT_GROUP = "Shortcut"
COMMAND_GROUP = "Command"


class GuideEntry(NamedTuple):
    """One searchable row of the guide."""

    group: str
    label: str
    detail: str
    command: str = ""

    def haystack(self) -> str:
        return f"{self.group} {self.label} {self.detail} {self.command}".lower()


class HubAction(NamedTuple):
    """One directly usable action row in the hub.

    ``target`` picks where a method is looked up:
    ``browser`` (the browser page), ``shell`` (AppShell), or ``tab_manager``.
    ``dialog`` names a callable re-exported by ``ui.dialogs``; ``section`` jumps
    to a Settings category inside the shell. Keeping the data declarative lets
    tests verify that every row resolves to a real, callable target.
    """

    key: str
    label: str
    detail: str
    shortcut: str = ""
    target: str = "browser"
    method: str = ""
    args: tuple = ()
    kwargs: tuple = ()
    dialog: str = ""
    needs_app_dir: bool = False
    section: str = ""
    workspace: str = ""


class HubSection(NamedTuple):
    """One numbered shelf of the hub, in the order a user needs them."""

    key: str
    title: str
    summary: str
    actions: tuple


HUB_SECTIONS: tuple[HubSection, ...] = (
    HubSection(
        "browse",
        "1 · Browse & tabs",
        "Start here: open, find, and organize tabs, windows and workspaces.",
        (
            HubAction("new-tab", "New tab", "Open a fresh new-tab page in this window.", "Ctrl+T", method="add_new_tab"),
            HubAction(
                "incognito-tab",
                "New incognito tab",
                "Browse without writing history or cookies to this profile.",
                "Ctrl+Shift+N",
                method="add_new_tab",
                kwargs=(("is_incognito", True),),
            ),
            HubAction(
                "reopen-tab",
                "Reopen closed tab",
                "Bring back the most recently closed tab.",
                "Ctrl+Shift+T",
                method="reopen_closed_tab",
            ),
            HubAction(
                "find-tab",
                "Find a tab",
                "Jump to the tab desk and filter the open tabs.",
                "Ctrl+Shift+F",
                method="focus_tab_filter",
            ),
            HubAction(
                "group-tabs",
                "Group tabs by domain",
                "Label every tab by its site so the tab desk reads as groups.",
                method="group_tabs_action",
            ),
            HubAction(
                "suspend-tabs",
                "Suspend background tabs",
                "Freeze background tabs to free memory; click a tab to wake it.",
                "Ctrl+Shift+M",
                target="tab_manager",
                method="optimize_memory",
            ),
            HubAction(
                "save-tab-set",
                "Save open tabs as a set",
                "Save every tab in this workspace as a named set you can restore.",
                method="save_current_tab_set",
            ),
            HubAction(
                "restore-tab-set",
                "Restore a saved tab set",
                "Open a saved tab set or research workspace.",
                dialog="show_tab_sets_dialog",
            ),
            HubAction(
                "workspaces",
                "Workspaces",
                "Create, rename and switch workspaces inside this window.",
                dialog="show_workspace_dialog",
            ),
            HubAction(
                "profiles",
                "Profiles",
                "Switch or create a browser profile with its own data.",
                dialog="show_profiles_dialog",
                needs_app_dir=True,
            ),
            HubAction(
                "startup",
                "Startup behavior",
                "Choose what opens when Mei starts.",
                dialog="show_startup_dialog",
            ),
        ),
    ),
    HubSection(
        "read",
        "2 · Read & capture",
        "Clean up the page, translate it, listen, or save what matters.",
        (
            HubAction(
                "reader",
                "Reader mode",
                "Hide page chrome and show the article in a calm readable column.",
                method="toggle_reader_mode",
            ),
            HubAction(
                "translate-page",
                "Translate page inline",
                "Translate the visible page text in place (consent asked once).",
                method="toggle_inline_translate",
            ),
            HubAction(
                "translate-selection",
                "Translate selected text",
                "Translate the current selection and show it in a bubble.",
                method="translate_selection_inline",
            ),
            HubAction(
                "restore-translation",
                "Restore original page text",
                "Put translated text back the way the page wrote it.",
                method="restore_inline_translate",
            ),
            HubAction(
                "find-page",
                "Find in page",
                "Search the current page for text.",
                "Ctrl+F",
                method="find_text",
            ),
            HubAction(
                "media-player",
                "Media mini-player",
                "Control the playing tab from a small always-on-top window.",
                method="open_media_mini_player",
            ),
            HubAction(
                "screenshot",
                "Capture screenshot",
                "Save a PNG of the visible page to your pictures.",
                "Ctrl+S",
                method="capture_screenshot",
            ),
            HubAction(
                "extract-text",
                "Extract page text",
                "Copy or export all readable text from the page.",
                "Ctrl+Shift+E",
                method="extract_text",
            ),
            HubAction(
                "save-pdf",
                "Save page as PDF",
                "Export the current page to a PDF file.",
                "Ctrl+Shift+S",
                method="save_page_pdf",
            ),
            HubAction(
                "save-mhtml",
                "Save page as MHTML",
                "Save the full page, including images, in one file.",
                "Ctrl+Alt+S",
                method="save_page_mhtml",
            ),
            HubAction(
                "save-library",
                "Save page to Library",
                "Keep this page in your Library for later.",
                method="save_current_page_to_library",
            ),
            HubAction(
                "save-offline",
                "Save page offline",
                "Save a self-contained HTML snapshot you can open without the network.",
                method="save_current_page_offline",
            ),
            HubAction(
                "reading-list",
                "Save page to reading list",
                "Add this page to the reading list for long articles.",
                method="_add_to_reading_list",
            ),
            HubAction(
                "page-note",
                "Create a note from this page",
                "Start a note with the page title, URL and selection.",
                method="capture_page_as_note",
            ),
            HubAction(
                "print",
                "Print page",
                "Send the current page to the system print dialog.",
                "Ctrl+P",
                method="print_page",
            ),
            HubAction(
                "pdf-external",
                "Open PDF in system viewer",
                "Hand a PDF tab to your desktop PDF application.",
                method="open_current_pdf_external",
            ),
            HubAction(
                "zen",
                "Zen mode",
                "Hide all bars for reading; Esc brings them back.",
                "Ctrl+Shift+Z",
                method="toggle_zen_mode",
            ),
            HubAction(
                "current-incognito",
                "Open this page in incognito",
                "Move the current page into a private tab.",
                method="open_current_in_incognito",
            ),
        ),
    ),
    HubSection(
        "privacy",
        "3 · Privacy & network",
        "Protect what you browse: security, ads, passwords, VPN and performance.",
        (
            HubAction(
                "privacy-center",
                "Privacy center",
                "HTTPS-only, adblock, cookie policy, passwords and more in one dialog.",
                dialog="show_privacy_dialog",
            ),
            HubAction(
                "vpn-presets",
                "VPN / proxy presets",
                "Pick a one-click proxy preset or view connection status.",
                dialog="show_vpn_hub",
            ),
            HubAction(
                "proxy-form",
                "Custom proxy form",
                "Enter an HTTP or SOCKS proxy manually.",
                dialog="show_vpn_dialog",
            ),
            HubAction(
                "permissions",
                "Site permissions",
                "Review camera, microphone, location and notification access per site.",
                dialog="show_permissions_manager",
            ),
            HubAction(
                "save-password",
                "Save password for this page",
                "Store the current login in the encrypted password vault.",
                dialog="show_save_password_dialog",
            ),
            HubAction(
                "fill-login",
                "Fill saved login",
                "Autofill the saved password on this page.",
                "Ctrl+Shift+L",
                method="fill_saved_login",
            ),
            HubAction(
                "hibernate",
                "Tab hibernation timer",
                "Choose how long a background tab waits before sleeping.",
                dialog="show_hibernate_pref_dialog",
            ),
            HubAction(
                "performance",
                "Performance dashboard",
                "See memory, tab and process health at a glance.",
                method="show_performance_dashboard",
            ),
            HubAction(
                "refresh-adblock",
                "Refresh adblock filters",
                "Reload subscribed filter lists and reapply cosmetic rules.",
                method="_refresh_adblock_now",
            ),
            HubAction(
                "clipboard",
                "Clipboard history",
                "Reopen the last 20 things you copied.",
                "Ctrl+Shift+V",
                method="show_clipboard_history",
            ),
        ),
    ),
    HubSection(
        "sync",
        "4 · Data, account & sync",
        "Your history, login, sync and phone/extension bridge in one flow.",
        (
            HubAction(
                "history",
                "History",
                "Search and reopen pages from your activity history.",
                "Ctrl+H",
                dialog="show_history_dialog",
            ),
            HubAction(
                "bookmarks",
                "Bookmarks",
                "Open, organize and edit your bookmarks.",
                dialog="show_bookmarks_dialog",
            ),
            HubAction(
                "downloads",
                "Downloads",
                "Review recent downloads and open their files or folders.",
                "Ctrl+J",
                dialog="show_downloads_dialog",
            ),
            HubAction(
                "library",
                "Library workspace",
                "Open saved pages, notes and collections.",
                workspace="library",
            ),
            HubAction(
                "import-browser",
                "Import from Chrome / Edge",
                "Bring bookmarks, history and passwords from another browser.",
                dialog="show_browser_import_dialog",
            ),
            HubAction(
                "google-signin",
                "Sign in with Google",
                "Connect your Google account with the safe loopback flow.",
                method="start_google_oauth_sign_in",
            ),
            HubAction(
                "google-status",
                "Google account status",
                "Check which account is connected in Mei.",
                method="show_google_account_status",
            ),
            HubAction(
                "sync-snapshot",
                "Push / pull self-hosted snapshot",
                "Sync notes, tasks and profile data with your own server.",
                target="shell",
                method="_run_sync_now",
            ),
            HubAction(
                "folder-sync",
                "Folder sync",
                "Set up two-way sync through a folder you already sync.",
                section="Sync & devices",
            ),
            HubAction(
                "devices",
                "Phone & extension bridge",
                "Pair MeiRemote and the Mei Bridge extension; manage devices.",
                section="Sync & devices",
            ),
        ),
    ),
    HubSection(
        "extend",
        "5 · Extensions & tools",
        "Add features, manage your data, and run the built-in utilities.",
        (
            HubAction(
                "extensions",
                "Extensions & userscripts",
                "Install local extensions or userscripts, toggle them, open popup/options.",
                method="show_extensions_dialog",
            ),
            HubAction(
                "extension-import",
                "Extension import center",
                "Import tabs exported by Mei's Chrome / Opera GX companion extension.",
                method="show_extension_import_center",
            ),
            HubAction(
                "vault",
                "Safe Vault",
                "Open your encrypted notes and secrets vault.",
                method="show_vault",
            ),
            HubAction(
                "quick-capture",
                "Quick capture",
                "Capture a note, task, link or flashcard from anywhere.",
                target="shell",
                method="open_quick_capture",
            ),
            HubAction(
                "routines",
                "Routines",
                "Schedule daily automations and reminders.",
                dialog="show_routines_dialog",
            ),
            HubAction(
                "feeds",
                "RSS feeds",
                "Read your subscriptions in one calm list.",
                dialog="show_feeds_dialog",
            ),
            HubAction(
                "export-notes",
                "Export notes",
                "Export notes as a Markdown zip or an HTML site.",
                dialog="show_export_dialog",
            ),
            HubAction(
                "data-management",
                "Data management",
                "Back up, clear or move browser data.",
                dialog="show_data_management",
                target="shell",
            ),
            HubAction(
                "reading-memory",
                "Reading memory",
                "Search and manage the pages Mei remembers from your reading.",
                target="shell",
                method="open_memory_dialog",
            ),
            HubAction(
                "highlights",
                "Highlights & annotations",
                "Review everything you highlighted while reading.",
                target="shell",
                method="open_highlights_dialog",
            ),
            HubAction(
                "study-builder",
                "Study Builder",
                "Turn the current page into cards, a quiz or an outline.",
                target="shell",
                method="open_study_pack_dialog",
            ),
            HubAction(
                "devtools",
                "Developer tools",
                "Open the Chromium inspector for this tab.",
                "F12",
                method="show_dev_tools",
            ),
            HubAction(
                "plugins",
                "Plugins",
                "Inspect declared importers and exporters in your profile.",
                section="Tools & maintenance",
            ),
            HubAction(
                "diagnostics",
                "Diagnostics & logs",
                "Export a privacy-safe diagnostics bundle for bug reports.",
                section="Tools & maintenance",
            ),
        ),
    ),
    HubSection(
        "settings",
        "6 · Workspaces, settings & help",
        "Jump to any workspace, tune Mei, or open the reference in one click.",
        (
            HubAction(
                "workspace-home",
                "Home dashboard",
                "Your desk: the one thing, today's plate, and what is waiting.",
                workspace="home",
            ),
            HubAction(
                "workspace-personal",
                "Personal Hub",
                "Notes, tasks, planner, review and your vault.",
                workspace="personal",
            ),
            HubAction(
                "workspace-ai",
                "Ask AI workspace",
                "Ask with your workspace, notes and the current page as context.",
                workspace="ai",
            ),
            HubAction(
                "settings-appearance",
                "Appearance",
                "Theme, accent, density, motion and Home extras.",
                section="Appearance",
            ),
            HubAction(
                "settings-privacy",
                "Account & privacy",
                "Profile identity, Google account, passcode lock, watched pages.",
                section="Account & privacy",
            ),
            HubAction(
                "settings-sync",
                "Sync & devices",
                "Self-hosted sync, folder sync, phone bridge and pairing code.",
                section="Sync & devices",
            ),
            HubAction(
                "settings-tools",
                "Tools & maintenance",
                "Study reminders, backup, plugins, updates, diagnostics and logs.",
                section="Tools & maintenance",
            ),
            HubAction(
                "open-settings",
                "Open Settings workspace",
                "Open the full Settings workspace at its last section.",
                workspace="settings",
            ),
            HubAction(
                "hotkeys",
                "Keyboard shortcuts",
                "See every shortcut Mei listens for.",
                dialog="show_hotkeys_hub",
            ),
            HubAction(
                "command-palette",
                "Command palette",
                "Search every workspace, page, command and note.",
                "Ctrl+Shift+P",
                target="shell",
                method="open_command_palette",
            ),
        ),
    ),
)


@functools.lru_cache(maxsize=1)
def guide_entries() -> tuple[GuideEntry, ...]:
    """Every row the guide can show, in reading order.

    Generated from the same tables the app dispatches on, so the guide and the
    app cannot drift apart (the tool cards below are the curated part). Cached
    because every Hub search/keystroke filters the same immutable registry.
    """
    from litebrowser.core import commands as command_registry

    entries: list[GuideEntry] = []
    for title, detail in GUIDE_FEATURES:
        entries.append(GuideEntry(FEATURE_GROUP, title, detail))
    for shortcut, scope, description in HOTKEYS:
        entries.append(GuideEntry(SHORTCUT_GROUP, shortcut, f"{scope} — {description}"))
    for command in command_registry.COMMANDS:
        entries.append(
            GuideEntry(
                COMMAND_GROUP,
                command.completion().strip(),
                command.hint(),
                command=command.completion().strip(),
            )
        )
    return tuple(entries)


def filter_entries(entries, query: str):
    """Rows matching ``query`` (case-insensitive, all words must match)."""
    words = [word for word in (query or "").lower().split() if word]
    if not words:
        return tuple(entries)
    return tuple(entry for entry in entries if all(word in entry.haystack() for word in words))


def run_or_copy_command(parent, command: str, flash=None) -> str:
    """Run ``command`` through the shell when possible, else copy it.

    Returns ``"ran"`` or ``"copied"`` so callers (and tests) know what happened:
    a command needs the shell's dispatcher, and copying is the honest fallback
    when the guide was opened from a surface that has none.
    """
    handler = getattr(parent, "_handle_omnibar_text", None)
    if callable(handler) and command.startswith("/"):
        try:
            handler(command)
            return "ran"
        except Exception as exc:  # noqa: BLE001  a refused command falls back to copy
            # A dispatcher that refuses this command (needs an argument, gate
            # locked) is not a reason to lose it — fall through to the copy path.
            _log.debug("command dispatcher refused %r (%s); copying instead", command, type(exc).__name__)
    QApplication = QtWidgets.QApplication
    QApplication.clipboard().setText(command)
    if callable(flash):
        flash(f"Copied {command} — paste it in the omnibar (Ctrl+K)")
    return "copied"


def _hub_browser(parent):
    """The browser page behind ``parent`` (AppShell hosts one as a workspace)."""
    return getattr(parent, "browser_page", parent)


def _looks_like_shell(obj) -> bool:
    return obj is not None and hasattr(obj, "switch_workspace") and hasattr(obj, "settings_page")


def _hub_shell(parent):
    """Walk up from a browser page to the AppShell that owns workspaces."""
    node = parent
    seen = 0
    while node is not None and seen < 16:
        if _looks_like_shell(node):
            return node
        parent_fn = getattr(node, "parent", None)
        if not callable(parent_fn):
            break
        try:
            node = parent_fn()
        except Exception:  # noqa: BLE001  a non-widget host has no parent
            break
        seen += 1
    return None


def _hub_flash(parent, message: str) -> None:
    for target in (_hub_browser(parent), parent):
        emit = getattr(target, "_flash_status", None)
        if callable(emit):
            try:
                emit(message)
                return
            except Exception:  # noqa: BLE001  status is advisory
                continue


def _resolve_hub_action(parent, action: HubAction) -> bool:
    """Run one hub row against the real app surface; returns True if wired."""
    if action.workspace:
        shell = _hub_shell(parent)
        switch = getattr(shell, "switch_workspace", None) if shell is not None else None
        if callable(switch):
            try:
                return bool(switch(action.workspace))
            except Exception as exc:  # noqa: BLE001  workspace switch failure
                _log.warning("hub workspace action failed: %s", exc)
                _hub_flash(parent, f"Could not switch workspace: {exc}")
                return False
        _hub_flash(parent, "Open Mei Hub from the main window to switch workspaces")
        return False

    if action.section:
        shell = _hub_shell(parent)
        switch = getattr(shell, "switch_workspace", None) if shell is not None else None
        if not callable(switch):
            _hub_flash(parent, "Open Mei Hub from the main window to open Settings")
            return False
        try:
            switch("settings")
        except Exception as exc:  # noqa: BLE001
            _log.warning("hub settings switch failed: %s", exc)
            _hub_flash(parent, f"Could not open Settings: {exc}")
            return False
        page = getattr(shell, "settings_page", None)
        select = getattr(page, "select_section", None)
        if callable(select):
            try:
                return bool(select(action.section))
            except Exception as exc:  # noqa: BLE001
                _log.warning("hub settings section failed: %s", exc)
        return False

    if action.dialog:
        from litebrowser.ui import dialogs as ui_dialogs

        fn = getattr(ui_dialogs, action.dialog, None)
        if not callable(fn):
            _hub_flash(parent, f"This tool is not available: {action.label}")
            return False
        anchor = _hub_browser(parent)
        if action.target == "shell":
            anchor = _hub_shell(parent) or parent
        try:
            if action.needs_app_dir:
                app_dir = (
                    getattr(parent, "app_dir", None)
                    or getattr(anchor, "app_dir", None)
                    or getattr(parent, "base_dir", ".")
                )
                fn(anchor, app_dir)
            else:
                fn(anchor)
            return True
        except Exception as exc:  # noqa: BLE001  a dialog refusal must not kill the hub
            _log.warning("hub dialog %s failed: %s", action.dialog, exc)
            _hub_flash(parent, f"Could not open {action.label}: {exc}")
            return False

    if action.method:
        if action.target == "shell":
            target = _hub_shell(parent) or parent
        elif action.target == "tab_manager":
            browser = _hub_browser(parent)
            target = getattr(browser, "tab_manager", None)
        else:
            target = _hub_browser(parent)
        fn = getattr(target, action.method, None)
        if not callable(fn) and action.target != "shell":
            shell = _hub_shell(parent)
            fn = getattr(shell, action.method, None) if shell is not None else None
        if not callable(fn):
            _hub_flash(parent, f"This tool needs an open browser page: {action.label}")
            return False
        try:
            fn(*action.args, **dict(action.kwargs))
            return True
        except Exception as exc:  # noqa: BLE001  one failed action must not crash the hub
            _log.warning("hub action %s failed: %s", action.method, exc)
            _hub_flash(parent, f"Could not run {action.label}: {exc}")
            return False
    return False


def _action_haystack(section: HubSection, action: HubAction) -> str:
    shortcut = action.shortcut.lower()
    return f"{section.title} {section.summary} {action.key} {action.label} {action.detail} {shortcut}".lower()


def _build_action_row(parent, dialog, action: HubAction, index: int) -> QWidget:
    row = QWidget()
    row.setObjectName("HubActionRow")
    row_layout = QHBoxLayout(row)
    row_layout.setContentsMargins(2, 6, 2, 6)
    row_layout.setSpacing(10)

    number = QLabel(f"{index:02d}")
    number.setObjectName("MutedLabel")
    number.setMinimumWidth(22)
    number.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    row_layout.addWidget(number)

    copy_layout = QVBoxLayout()
    copy_layout.setContentsMargins(0, 0, 0, 0)
    copy_layout.setSpacing(2)
    title_row = QHBoxLayout()
    title_row.setContentsMargins(0, 0, 0, 0)
    title_row.setSpacing(8)
    title = QLabel(action.label)
    title.setStyleSheet("font-size: 13px; font-weight: 600;")
    title.setWordWrap(True)
    title_row.addWidget(title)
    if action.shortcut:
        shortcut = QLabel(action.shortcut)
        shortcut.setObjectName("MutedLabel")
        shortcut.setStyleSheet("font-size: 11px;")
        title_row.addWidget(shortcut, 0, Qt.AlignmentFlag.AlignTop)
    title_row.addStretch(1)
    copy_layout.addLayout(title_row)
    detail = QLabel(action.detail)
    detail.setObjectName("MutedLabel")
    detail.setWordWrap(True)
    copy_layout.addWidget(detail)
    row_layout.addLayout(copy_layout, 1)

    button = ghost_button("Open", f"{action.label} — {action.detail}")
    button.setAccessibleName(f"Open: {action.label}")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setProperty("hubAction", action.key)
    button.clicked.connect(
        lambda _checked=False, act=action: (
            dialog.accept(),
            _resolve_hub_action(parent, act),
        )
    )
    row_layout.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


def _build_section_page(parent, dialog, section: HubSection) -> QWidget:
    scroll = QScrollArea()
    scroll.setObjectName("HubSectionScroll")
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content = QWidget()
    content.setObjectName("HubSectionContent")
    layout = QVBoxLayout(content)
    layout.setContentsMargins(4, 2, 8, 8)
    layout.setSpacing(8)

    title = QLabel(section.title)
    title.setStyleSheet("font-size: 16px; font-weight: 600;")
    layout.addWidget(title)
    summary = QLabel(section.summary)
    summary.setObjectName("MutedLabel")
    summary.setWordWrap(True)
    layout.addWidget(summary)

    card = QFrame()
    card.setObjectName("SectionCard")
    card_layout = QVBoxLayout(card)
    card_layout.setContentsMargins(12, 6, 12, 6)
    card_layout.setSpacing(2)
    for index, action in enumerate(section.actions, start=1):
        if index > 1:
            divider = QFrame()
            divider.setFixedHeight(1)
            divider.setStyleSheet("background-color: rgba(128, 128, 128, 45); border: none;")
            card_layout.addWidget(divider)
        card_layout.addWidget(_build_action_row(parent, dialog, action, index))
    layout.addWidget(card)
    layout.addStretch(1)
    scroll.setWidget(content)
    return scroll


def _build_reference_page(parent, dialog, entries) -> QWidget:
    page = QWidget()
    page.setObjectName("HubReferencePage")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(4, 2, 8, 8)
    layout.setSpacing(8)
    title = QLabel("7 · Reference & search")
    title.setStyleSheet("font-size: 16px; font-weight: 600;")
    layout.addWidget(title)
    summary = QLabel(
        "Every curated feature, keyboard shortcut and slash command Mei really dispatches. "
        "Use the search box above to filter tools and reference together; double-click a command to run it."
    )
    summary.setObjectName("MutedLabel")
    summary.setWordWrap(True)
    layout.addWidget(summary)

    reference = QListWidget()
    reference.setObjectName("HelpReference")
    reference.setAlternatingRowColors(False)
    reference.setWordWrap(True)
    for entry in entries:
        row = QListWidgetItem(
            f"{entry.group}   ·   {entry.label}\n{entry.detail}" if entry.detail else entry.label
        )
        row.setData(Qt.ItemDataRole.UserRole, entry)
        if entry.command:
            row.setToolTip("Double-click to run this command")
        reference.addItem(row)
    layout.addWidget(reference, 1)
    return page


def _build_search_page(parent, dialog) -> QWidget:
    page = QWidget()
    page.setObjectName("HubSearchPage")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(4, 2, 8, 8)
    layout.setSpacing(8)
    title = QLabel("Search results")
    title.setStyleSheet("font-size: 16px; font-weight: 600;")
    layout.addWidget(title)
    hint = QLabel("Double-click an action to open it, or a slash command to run it.")
    hint.setObjectName("MutedLabel")
    hint.setWordWrap(True)
    layout.addWidget(hint)
    results = QListWidget()
    results.setObjectName("HubSearchResults")
    results.setAlternatingRowColors(False)
    results.setWordWrap(True)
    layout.addWidget(results, 1)
    return page


def show_browser_control_center(parent):
    """Open Mei Hub: numbered browser tools on the left, reference on the right."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Mei Hub")
    dialog.resize(960, 680)
    dialog.setMinimumSize(760, 560)
    dialog.setStyleSheet(_stylesheet(parent))
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(18, 16, 18, 14)
    layout.setSpacing(10)

    heading = QHBoxLayout()
    heading.setContentsMargins(0, 0, 0, 0)
    heading.setSpacing(10)
    title = QLabel("Mei Hub")
    title.setStyleSheet("font-size: 20px; font-weight: 600;")
    heading.addWidget(title, 0, Qt.AlignmentFlag.AlignVCenter)
    badge = QLabel("ALL TOOLS · ONE PLACE")
    badge.setObjectName("MutedLabel")
    badge.setStyleSheet("font-size: 10px; letter-spacing: 1px;")
    heading.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
    heading.addStretch(1)
    layout.addLayout(heading)

    subtitle = QLabel(
        "Six numbered sections follow the way you browse. Every row opens a real tool, "
        "and the search box reaches both the tools and the generated help reference."
    )
    subtitle.setObjectName("MutedLabel")
    subtitle.setWordWrap(True)
    layout.addWidget(subtitle)

    search = QLineEdit()
    search.setObjectName("HubSearch")
    search.setPlaceholderText("Search tools, shortcuts and commands  ·  e.g. translate, reader, /task, Ctrl+K")
    search.setClearButtonEnabled(True)
    search.setAccessibleName("Search Mei Hub and help reference")
    layout.addWidget(search)

    body = QHBoxLayout()
    body.setSpacing(12)
    section_list = QListWidget()
    section_list.setObjectName("HubSections")
    section_list.setFixedWidth(210)
    section_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    section_list.setAccessibleName("Mei Hub sections")
    for section in HUB_SECTIONS:
        item = QListWidgetItem(section.title)
        item.setData(Qt.ItemDataRole.UserRole, section.key)
        item.setToolTip(section.summary)
        section_list.addItem(item)
    reference_item = QListWidgetItem("7 · Reference & search")
    reference_item.setData(Qt.ItemDataRole.UserRole, "__reference__")
    reference_item.setToolTip("Every feature, shortcut and slash command")
    section_list.addItem(reference_item)
    body.addWidget(section_list)

    stack = QStackedWidget()
    stack.setObjectName("HubPages")
    # Section pages and the reference list are built on first visit: opening
    # the Hub used to create ~70 action rows and hundreds of reference rows
    # even when the user only wanted one section. Placeholders keep the page
    # indices stable and make F1 feel instant.
    section_containers = []
    for _section in HUB_SECTIONS:
        container = QWidget()
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        container_layout.setSpacing(0)
        stack.addWidget(container)
        section_containers.append(container)
    reference_container = QWidget()
    reference_container_layout = QVBoxLayout(reference_container)
    reference_container_layout.setContentsMargins(0, 0, 0, 0)
    reference_container_layout.setSpacing(0)
    stack.addWidget(reference_container)
    search_page = _build_search_page(parent, dialog)
    stack.addWidget(search_page)
    search_index = stack.count() - 1
    body.addWidget(stack, 1)
    layout.addLayout(body, 1)

    reference = {"widget": None}
    search_results = search_page.findChild(QListWidget, "HubSearchResults")

    def flash(message: str) -> None:
        _hub_flash(parent, message)

    def activate(action: HubAction) -> None:
        dialog.accept()
        _resolve_hub_action(parent, action)

    def on_double_click_guide(item) -> None:
        entry = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(entry, GuideEntry) and entry.command:
            dialog.accept()
            run_or_copy_command(parent, entry.command, flash)

    def on_double_click_result(item) -> None:
        payload = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(payload, tuple) or len(payload) != 2:
            return
        kind, value = payload
        if kind == "action" and isinstance(value, HubAction):
            activate(value)
        elif kind == "guide" and isinstance(value, GuideEntry) and value.command:
            dialog.accept()
            run_or_copy_command(parent, value.command, flash)

    def ensure_section(index: int) -> None:
        container = section_containers[index]
        if container.property("hubBuilt"):
            return
        container.layout().addWidget(_build_section_page(parent, dialog, HUB_SECTIONS[index]))
        container.setProperty("hubBuilt", True)

    def ensure_reference() -> None:
        if reference_container.property("hubBuilt"):
            return
        reference_widget = _build_reference_page(parent, dialog, guide_entries())
        reference_container.layout().addWidget(reference_widget)
        reference_container.setProperty("hubBuilt", True)
        reference_list = reference_widget.findChild(QListWidget, "HelpReference")
        reference["widget"] = reference_list
        reference_list.itemDoubleClicked.connect(on_double_click_guide)

    search_results.itemDoubleClicked.connect(on_double_click_result)

    def show_section() -> None:
        row = section_list.currentRow()
        if row < 0:
            row = 0
            section_list.setCurrentRow(0)
            return
        if row < len(HUB_SECTIONS):
            ensure_section(row)
            stack.setCurrentIndex(row)
        else:
            ensure_reference()
            stack.setCurrentIndex(len(HUB_SECTIONS))

    def on_section_changed(row: int) -> None:
        if row < 0 or search.text().strip():
            return
        if row < len(HUB_SECTIONS):
            ensure_section(row)
            stack.setCurrentIndex(row)
        else:
            ensure_reference()
            stack.setCurrentIndex(len(HUB_SECTIONS))

    def on_search(text: str) -> None:
        query = (text or "").strip()
        if not query:
            search_results.clear()
            section_list.setEnabled(True)
            show_section()
            return
        section_list.setEnabled(False)
        words = [word for word in query.lower().split() if word]
        entries = guide_entries()
        search_results.clear()
        matches = 0
        for section in HUB_SECTIONS:
            for action in section.actions:
                haystack = _action_haystack(section, action)
                if not all(word in haystack for word in words):
                    continue
                shortcut = f"   ·   {action.shortcut}" if action.shortcut else ""
                row = QListWidgetItem(f"{section.title}  ·  {action.label}{shortcut}\n{action.detail}")
                row.setData(Qt.ItemDataRole.UserRole, ("action", action))
                row.setToolTip("Double-click to open this tool")
                search_results.addItem(row)
                matches += 1
        for entry in filter_entries(entries, query):
            row = QListWidgetItem(
                f"{entry.group}   ·   {entry.label}\n{entry.detail}" if entry.detail else entry.label
            )
            row.setData(Qt.ItemDataRole.UserRole, ("guide", entry))
            if entry.command:
                row.setToolTip("Double-click to run this command")
            search_results.addItem(row)
            matches += 1
        if not matches:
            empty = QListWidgetItem("Nothing matches that. Try “translate”, “/task”, “Ctrl+K”, or clear the box.")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            search_results.addItem(empty)
        else:
            search_results.setCurrentRow(0)
        stack.setCurrentIndex(search_index)

    section_list.currentRowChanged.connect(on_section_changed)
    search.textChanged.connect(on_search)

    footer_hint = QLabel("F1 opens Mei Hub   ·   Ctrl+Shift+P command palette   ·   Ctrl+K address bar")
    footer_hint.setObjectName("MutedLabel")
    footer_hint.setWordWrap(True)
    dialog_footer(layout, secondary=[footer_hint], close_label="Close")

    section_list.setCurrentRow(0)
    ensure_section(0)
    stack.setCurrentIndex(0)
    search.setFocus()
    dialog.exec_()
