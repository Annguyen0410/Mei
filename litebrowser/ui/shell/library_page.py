"""Library page (R4 extraction from ``shell.pages``).

Moved verbatim; its public surface is re-exported through ``shell.pages``.
"""
import re

from litebrowser.qt import QtCore, QtWidgets

Qt = QtCore.Qt
QFrame = QtWidgets.QFrame
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QPushButton = QtWidgets.QPushButton
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.services import life_service, personal_service, retriever
from litebrowser.ui import components
from litebrowser.ui.personal_widgets import FlowLayout
from litebrowser.ui.shell._page_support import (
    _activity_item,
    _dedupe_library_items,
    _format_ts,
    _panel,
)

def _clean_title(kind: str, title: str) -> str:
    text = " ".join((title or "").split())
    if (kind or "").lower() in ("note", "vault_note"):
        text = re.sub(r"^#+\s*", "", text).strip()
    return text or "Untitled"


def _clean_detail(kind: str, title: str, subtitle: str) -> str:
    raw = (subtitle or "").strip()
    if not raw:
        return ""
    lowered_kind = (kind or "").lower()
    if lowered_kind in ("note", "vault_note", "flashcard"):
        lines = raw.splitlines()
        # A note preview that opens with its own markdown heading repeats the
        # row's title; drop that first line and show the prose after it.
        if lines and re.match(r"^\s*#{1,6}\s+", lines[0]):
            lines = lines[1:]
        text = " ".join(" ".join(lines).split())
        text = re.sub(r"(^|\s)#+\s*", " ", text).strip()
        text = re.sub(r"(^|\s)[-*]\s+\[[ xX]\]\s*", " ", text).strip()
        text = re.sub(r"(^|\s)[-*]\s+", " ", text).strip()
        if title:
            lowered = text.lower()
            prefix = title.lower()
            if lowered.startswith(prefix):
                text = text[len(title):].lstrip(" —-·:")
        text = re.sub(r"\s+", " ", text).strip()
    else:
        # Keep the user's original casing/acronyms (a task detail such as
        # "Call mum about API" must not become "Call Mum About Api").
        text = " ".join(raw.split())
    return text


class LibraryPage(QWidget):
    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.setObjectName("LibraryWorkspace")
        self._last_results = []
        self._library_filter = "all"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 22)
        layout.setSpacing(12)

        self.lbl_library_scope = components.badge("PRIVATE SHELF", "accent")
        page = components.page_header(
            "Library",
            "A calm shelf for pages, notes, tasks, and ideas.",
            kicker="Shelf",
            trailing=self.lbl_library_scope,
        )
        layout.addWidget(page)

        toolbar = QWidget()
        toolbar.setObjectName("LibraryToolbar")
        toolbar_layout = QVBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(0, 0, 0, 0)
        toolbar_layout.setSpacing(8)
        search_row = QHBoxLayout()
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.setSpacing(4)
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("Search saved pages, notes, tasks, boards…")
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.setMinimumWidth(0)
        self.ed_search.setAccessibleName("Search the library")
        search_row.addWidget(self.ed_search, 1)
        self.btn_refresh = QPushButton("Refresh")
        self.btn_refresh.setObjectName("QuietButton")
        self.btn_refresh.setToolTip("Reload the library shelf")
        search_row.addWidget(self.btn_refresh)
        toolbar_layout.addLayout(search_row)

        actions_row = QHBoxLayout()
        actions_row.setContentsMargins(0, 0, 0, 0)
        actions_row.setSpacing(6)
        self.btn_highlights = QPushButton("Highlights")
        self.btn_highlights.setObjectName("QuietButton")
        self.btn_highlights.setToolTip("Review persistent web highlights, annotations, and PDF/quote notes")
        self.btn_highlights.clicked.connect(self._open_highlights)
        self.btn_study_pack = QPushButton("Study pack")
        self.btn_study_pack.setObjectName("QuietButton")
        self.btn_study_pack.setToolTip("Export or import a selective .meipack study pack")
        self.btn_study_pack.clicked.connect(self._open_study_pack)
        self.btn_offline_page = QPushButton("Save page offline")
        self.btn_offline_page.setObjectName("QuietButton")
        self.btn_offline_page.setToolTip("Save an offline HTML snapshot of the active browser page")
        self.btn_offline_page.clicked.connect(self._save_page_offline)
        self.btn_memory = QPushButton("Memory")
        self.btn_memory.setObjectName("QuietButton")
        self.btn_memory.setToolTip("Search, preview, and forget pages Mei remembers locally")
        self.btn_memory.clicked.connect(self._open_memory)
        for _button in (self.btn_highlights, self.btn_study_pack, self.btn_offline_page, self.btn_memory):
            actions_row.addWidget(_button)
        actions_row.addStretch(1)
        toolbar_layout.addLayout(actions_row)

        filter_label = QLabel("Show")
        filter_label.setObjectName("MutedLabel")
        self.library_filter_label = filter_label
        toolbar_layout.addWidget(filter_label)
        self.library_filter_buttons = {}
        for key, label in (
            ("all", "Everything"),
            ("pages", "Pages"),
            ("notes", "Notes"),
            ("tasks", "Tasks"),
            ("events", "Events"),
            ("boards", "Boards"),
            ("planner", "Planner"),
            ("cards", "Cards"),
        ):
            button = components.chip(label, checked=key == "all")
            button.clicked.connect(lambda checked=False, value=key: self._set_library_filter(value))
            self.library_filter_buttons[key] = button
        # Chips are short; a fixed 4+4 grid stranded half the row when there was
        # room for all eight. A flow keeps their own width and wraps when narrow.
        chip_row = QWidget()
        chip_row.setObjectName("LibraryFilterRow")
        self.library_filter_row = chip_row
        chip_flow = FlowLayout(chip_row, margin=0, hspacing=6, vspacing=6)
        for button in self.library_filter_buttons.values():
            chip_flow.addWidget(button)
        toolbar_layout.addWidget(chip_row)
        layout.addWidget(toolbar)
        self.page_store_notice = components.PageStoreNotice(
            self.shell,
            (
                "tasks.json",
                "calendar.json",
                "boards.json",
                "saved_pages.json",
                "personal_plan.json",
                "flashcards.json",
                "bookmarks.json",
                "bookmark_folders.json",
                "entity_links.json",
                "tab_sets.json",
            ),
        )
        layout.addWidget(self.page_store_notice)

        self.library_stats = {
            "results": components.stat_tile("0", "on this shelf"),
            "pages": components.stat_tile("0", "saved pages"),
            "notes": components.stat_tile("0", "notes"),
            "tasks": components.stat_tile("0", "tasks"),
        }
        self.library_stats_row = components.stat_row(list(self.library_stats.values()))
        layout.addWidget(self.library_stats_row)

        shelf_card, shelf_layout = _panel("Browse your shelf", "Open any item to continue where you left off")
        self.lbl_summary = QLabel("Preparing your shelf...")
        self.lbl_summary.setObjectName("MutedLabel")
        shelf_layout.addWidget(self.lbl_summary)
        self.library_empty = components.empty_state(
            "Your shelf is empty",
            "Save a page from the Browser or add a note to start it.",
            kind="shelf",
        )
        self.library_empty.hide()
        shelf_layout.addWidget(self.library_empty)

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("LedgerList")
        self.list_widget.setItemDelegate(
            components.LedgerRowDelegate(self.list_widget, base_dir=getattr(self.shell, "profile_dir", None))
        )
        self.list_widget.setMouseTracking(True)
        self.list_widget.setSpacing(0)
        shelf_layout.addWidget(self.list_widget, 1)
        layout.addWidget(shelf_card, 1)

        self.ed_search.returnPressed.connect(self.refresh)
        self.btn_refresh.clicked.connect(self.refresh)
        self.list_widget.itemDoubleClicked.connect(self._open_item)

    def _open_highlights(self):
        fn = getattr(self.shell, "open_highlights_dialog", None)
        if callable(fn):
            fn()
        else:
            from litebrowser.ui.dialogs.highlights_dialog import HighlightsDialog

            HighlightsDialog(self.shell.profile_dir, self, on_changed=self.refresh).exec_()

    def _open_study_pack(self):
        fn = getattr(self.shell, "open_study_pack_dialog", None)
        if callable(fn):
            fn()
        else:
            from litebrowser.ui.dialogs.study_pack_dialog import StudyPackDialog

            StudyPackDialog(self.shell.profile_dir, self, on_imported=self.refresh).exec_()

    def _open_memory(self):
        fn = getattr(self.shell, "open_memory_dialog", None)
        if callable(fn):
            fn()
        else:
            from litebrowser.ui.dialogs.memory_dialog import MemoryDialog

            MemoryDialog(self.shell.profile_dir, self, on_changed=self.refresh).exec_()

    def _save_page_offline(self):
        browser_page = getattr(self.shell, "browser_page", None)
        save = getattr(browser_page, "save_current_page_offline", None)
        if callable(save):
            save()
        elif hasattr(self.shell, "show_toast"):
            self.shell.show_toast("Open a web page in the Browser workspace first.")

    def _set_library_filter(self, value: str):
        self._library_filter = value
        for key, button in self.library_filter_buttons.items():
            button.blockSignals(True)
            button.setChecked(key == value)
            button.blockSignals(False)
        self.refresh()

    @staticmethod
    def _matches_library_filter(item: dict, value: str) -> bool:
        if value == "all":
            return True
        kind = (item.get("kind") or "").lower()
        mapping = {
            "pages": {"saved-page", "browser-visit", "bookmark", "snapshot", "memory"},
            "notes": {"note", "vault_note", "highlight"},
            "tasks": {"task"},
            "events": {"event", "calendar"},
            "boards": {"board", "board-node"},
            "planner": {"planner-item", "planner-course", "planner-block"},
            "cards": {"flashcard"},
        }
        return kind in mapping.get(value, set())

    def refresh(self, query: str | None = None):
        self.page_store_notice.refresh()
        unavailable = self.page_store_notice.has_unavailable()
        q = query if isinstance(query, str) else self.ed_search.text().strip()
        self.ed_search.setText(q)
        items = []
        if q:
            items.extend(life_service.search_everything(self.shell.profile_dir, q))
            from litebrowser.services import (
                highlight_service,
                offline_snapshot_service,
                reading_memory_service,
            )

            for remembered in reading_memory_service.search_memory(self.shell.profile_dir, q, limit=10):
                items.append(
                    {
                        "kind": "memory",
                        "title": remembered.get("title") or remembered.get("url") or "Remembered page",
                        "id": remembered.get("id", ""),
                        "url": remembered.get("url", ""),
                        "subtitle": remembered.get("snippet") or remembered.get("url", ""),
                    }
                )
            for highlight in highlight_service.list_highlights(self.shell.profile_dir, query=q)[:15]:
                items.append(
                    {
                        "kind": "highlight",
                        "title": highlight.get("title") or highlight.get("url") or "Highlight",
                        "id": highlight.get("id", ""),
                        "subtitle": (highlight.get("note") or highlight.get("text") or "")[:240],
                    }
                )
            for snapshot in offline_snapshot_service.search_snapshots(self.shell.profile_dir, q, limit=10):
                items.append(
                    {
                        "kind": "snapshot",
                        "title": snapshot.get("title") or snapshot.get("url") or "Offline snapshot",
                        "id": snapshot.get("id", ""),
                        "subtitle": snapshot.get("snippet") or snapshot.get("url", ""),
                    }
                )
            for _score, doc in retriever.search(self.shell.profile_dir, q, top_k=10):
                mapped_kind = doc.source
                mapped_id = doc.url
                subtitle = doc.url or doc.snippet
                if doc.source == "vault_note":
                    mapped_kind = "note"
                    mapped_id = doc.meta.get("note_id", "")
                    subtitle = doc.snippet
                elif doc.source == "task":
                    mapped_kind = "task"
                    mapped_id = doc.meta.get("task_id", "")
                elif doc.source == "calendar":
                    mapped_kind = "event"
                    mapped_id = doc.meta.get("event_id", "")
                elif doc.source == "board":
                    mapped_kind = "board"
                    mapped_id = doc.meta.get("board_id", "")
                elif doc.source == "board_note":
                    mapped_kind = "board-node"
                    mapped_id = doc.meta.get("board_id", "")
                elif doc.source == "saved_page":
                    mapped_kind = "saved-page"
                    mapped_id = doc.meta.get("saved_page_id", "")
                elif doc.source == "planner_item":
                    mapped_kind = "planner-item"
                    mapped_id = doc.meta.get("plan_item_id", "")
                    subtitle = doc.snippet
                elif doc.source == "planner_course":
                    mapped_kind = "planner-course"
                    mapped_id = doc.meta.get("course_id", "")
                    subtitle = doc.snippet
                elif doc.source == "planner_block":
                    mapped_kind = "planner-block"
                    mapped_id = doc.meta.get("plan_block_id", "")
                    subtitle = doc.snippet
                elif doc.source == "flashcard":
                    mapped_kind = "flashcard"
                    mapped_id = doc.meta.get("card_id", "")
                    subtitle = doc.snippet
                items.append({"kind": mapped_kind, "title": doc.title or doc.url, "id": mapped_id, "subtitle": subtitle})
            items = _dedupe_library_items(items)
        else:
            for page in life_service.load_saved_pages(self.shell.profile_dir)[:20]:
                items.append({"kind": "saved-page", "title": page.get("title", ""), "id": page.get("id", ""), "subtitle": page.get("url", "")})
            for note in personal_service.list_notes(self.shell.profile_dir)[:20]:
                items.append({"kind": "note", "title": note.get("title", ""), "id": note.get("id", ""), "subtitle": note.get("snippet", "")})
            for task in life_service.load_tasks(self.shell.profile_dir)[:20]:
                items.append({"kind": "task", "title": task.get("title", ""), "id": task.get("id", ""), "subtitle": task.get("bucket", "")})
            for event in life_service.load_events(self.shell.profile_dir)[:20]:
                items.append({"kind": "event", "title": event.get("title", ""), "id": event.get("id", ""), "subtitle": _format_ts(event.get("starts_at", 0))})
            for board in life_service.load_boards(self.shell.profile_dir)[:20]:
                items.append({"kind": "board", "title": board.get("title", ""), "id": board.get("id", ""), "subtitle": "Idea board"})
            from litebrowser.services import flashcard_service, personal_plan
            plan = personal_plan.load_plan(self.shell.profile_dir)
            for collection, kind, title_key in (("items", "planner-item", "title"), ("courses", "planner-course", "name"), ("time_blocks", "planner-block", "title")):
                for row in plan[collection][:20]:
                    items.append({"kind": kind, "id": row["id"], "title": row[title_key], "subtitle": row.get("notes") or row.get("date") or "Weekly plan"})
            for card in flashcard_service.load_cards(self.shell.profile_dir)[:20]:
                items.append({"kind": "flashcard", "id": card.get("id", ""), "title": card.get("front", ""), "subtitle": card.get("back", "")[:160]})
        items = [item for item in items if self._matches_library_filter(item, self._library_filter)]
        self._last_results = items
        self.list_widget.clear()
        for item in items:
            kind = item.get("kind", "")
            title = _clean_title(kind, item.get("title", ""))
            list_item = _activity_item(
                kind,
                title,
                _clean_detail(kind, title, item.get("subtitle", "")),
            )
            list_item.setData(Qt.UserRole, item)
            self.list_widget.addItem(list_item)
        whole_shelf_empty = not items and not q and self._library_filter == "all" and not unavailable
        # An empty shelf gets one quiet state; the filter row and the stats
        # would only make noise above it.
        self.library_filter_label.setVisible(not whole_shelf_empty)
        self.library_filter_row.setVisible(not whole_shelf_empty)
        self.library_stats_row.setVisible(not whole_shelf_empty)
        self.library_empty.setVisible(whole_shelf_empty)
        if self.list_widget.count() == 0:
            # One placeholder line, not a placeholder plus the same sentence in
            # the summary above it.
            self.lbl_summary.setVisible(False)
            if not whole_shelf_empty:
                if unavailable:
                    hint = "Library data is unavailable — the files are preserved."
                elif q or self._library_filter != "all":
                    hint = "Nothing on this shelf matches — try Everything."
                else:
                    hint = "No saved items yet — pages you keep will land here."
                self.list_widget.addItem(components.hint_list_item(hint))
        else:
            scope = self.library_filter_buttons.get(self._library_filter).text().lower()
            if self._library_filter == "all":
                noun = "item" if len(items) == 1 else "items"
            elif len(items) == 1 and scope.endswith("s"):
                noun = scope[:-1]
            else:
                noun = scope
            self.lbl_summary.setVisible(True)
            self.lbl_summary.setText(f"{len(items)} {noun} ready to reopen")
        self.library_stats["results"]._value.setText(str(len(items)))
        self.library_stats["pages"]._value.setText(str(len(life_service.load_saved_pages(self.shell.profile_dir))))
        self.library_stats["notes"]._value.setText(str(len(personal_service.list_notes(self.shell.profile_dir))))
        self.library_stats["tasks"]._value.setText(str(len(life_service.load_tasks(self.shell.profile_dir))))

    def _open_item(self, item: QListWidgetItem):
        data = item.data(Qt.UserRole) or {}
        if data:
            self.shell.open_library_item(data)
