"""Library page (R4 extraction from ``shell.pages``).

Moved verbatim; its public surface is re-exported through ``shell.pages``.
"""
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

class LibraryPage(QWidget):
    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.setObjectName("LibraryWorkspace")
        self._last_results = []
        self._library_filter = "all"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(12)

        hero = QFrame()
        hero.setObjectName("HeroCard")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(16, 14, 16, 14)
        hero_layout.setSpacing(10)
        heading = QHBoxLayout()
        page = components.page_header("Library", "A calm shelf for pages, notes, tasks, and ideas")
        heading.addWidget(page, 1)
        self.lbl_library_scope = components.badge("PRIVATE SHELF", "accent")
        heading.addWidget(self.lbl_library_scope, 0, Qt.AlignTop)
        hero_layout.addLayout(heading)

        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("Search your saved pages, notes, tasks, boards, and calendar...")
        self.ed_search.setMinimumWidth(0)
        self.ed_search.setAccessibleName("Search the library")
        search_row.addWidget(self.ed_search, 1)
        self.btn_refresh = QPushButton("Refresh")
        self.btn_refresh.setObjectName("TopAccentButton")
        search_row.addWidget(self.btn_refresh)
        hero_layout.addLayout(search_row)

        filter_label = QLabel("SHOW")
        filter_label.setObjectName("MutedLabel")
        self.library_filter_label = filter_label
        hero_layout.addWidget(filter_label)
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
        hero_layout.addWidget(chip_row)
        layout.addWidget(hero)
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
        self.list_widget.setObjectName("CafeList")
        self.list_widget.setSpacing(2)
        shelf_layout.addWidget(self.list_widget, 1)
        layout.addWidget(shelf_card, 1)

        self.ed_search.returnPressed.connect(self.refresh)
        self.btn_refresh.clicked.connect(self.refresh)
        self.list_widget.itemDoubleClicked.connect(self._open_item)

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
            "pages": {"saved-page", "browser-visit", "bookmark"},
            "notes": {"note", "vault_note"},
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
            list_item = _activity_item(
                item.get("kind", ""),
                item.get("title", ""),
                item.get("subtitle", ""),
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
            self.lbl_summary.setVisible(True)
            self.lbl_summary.setText(f"{len(items)} {scope} ready to reopen")
        self.library_stats["results"]._value.setText(str(len(items)))
        self.library_stats["pages"]._value.setText(str(len(life_service.load_saved_pages(self.shell.profile_dir))))
        self.library_stats["notes"]._value.setText(str(len(personal_service.list_notes(self.shell.profile_dir))))
        self.library_stats["tasks"]._value.setText(str(len(life_service.load_tasks(self.shell.profile_dir))))

    def _open_item(self, item: QListWidgetItem):
        data = item.data(Qt.UserRole) or {}
        if data:
            self.shell.open_library_item(data)
