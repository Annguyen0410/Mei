"""Flashcard review page for the personal window (R4 extraction).

Moved verbatim; ``PersonalWindow`` mixes this in, so the public API is unchanged.
"""
import os
import time

from litebrowser.services import link_service
from litebrowser.ui.dialogs.common import more_menu
from litebrowser.qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
Qt = QtCore.Qt
QKeySequence = QtGui.QKeySequence
QButtonGroup = QtWidgets.QButtonGroup
QFileDialog = QtWidgets.QFileDialog
QFrame = QtWidgets.QFrame
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QShortcut = QtWidgets.QShortcut
QStackedWidget = QtWidgets.QStackedWidget
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.services import (anki_service, flashcard_service)
from litebrowser.ui import components
from litebrowser.ui.personal_support import (stats_text)


class ReviewPageMixin:
    """The flashcard review page: deck, grading, import/export."""

    def _build_review_page(self):
        """Flashcard review: card flip with Again/Hard/Good/Easy grading."""
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(24, 18, 24, 22)
        l.setSpacing(12)

        self.lbl_review_stats = QLabel("")
        self.lbl_review_stats.setObjectName("MutedLabel")
        l.addWidget(
            components.page_header(
                "Review",
                "A little recall, a little every day.",
                kicker="Spaced repetition",
                trailing=self.lbl_review_stats,
            )
        )

        # Deck toolbar: scope on the left, quiet paging and deck file on the
        # right. One open row, not a card of equal-weight boxes.
        tool_wrap = QWidget()
        tool_wrap.setObjectName("ReviewToolbar")
        tool_row = QHBoxLayout(tool_wrap)
        tool_row.setContentsMargins(0, 0, 0, 0)
        tool_row.setSpacing(6)
        self.btn_mode_due = QPushButton("Due")
        self.btn_mode_all = QPushButton("All cards")
        for _btn in (self.btn_mode_due, self.btn_mode_all):
            _btn.setObjectName("ChipButton")
            _btn.setCheckable(True)
        mode_group = QButtonGroup(self)
        mode_group.setExclusive(True)
        mode_group.addButton(self.btn_mode_due)
        mode_group.addButton(self.btn_mode_all)
        self.btn_mode_due.setChecked(True)
        tool_row.addWidget(self.btn_mode_due)
        tool_row.addWidget(self.btn_mode_all)
        tool_row.addStretch(1)
        self.lbl_review_counter = QLabel("0 / 0")
        self.lbl_review_counter.setObjectName("MutedLabel")
        self.lbl_review_counter.setToolTip("Position in the current practice deck")
        tool_row.addWidget(self.lbl_review_counter)
        tool_row.addSpacing(8)
        self.btn_review_prev = QPushButton("Prev")
        self.btn_review_prev.setObjectName("QuietButton")
        self.btn_review_prev.setToolTip("Previous card (←)")
        self.btn_review_next = QPushButton("Next")
        self.btn_review_next.setObjectName("QuietButton")
        self.btn_review_next.setToolTip("Next card (→)")
        self.btn_card_delete = QPushButton("Delete")
        self.btn_card_delete.setObjectName("QuietButton")
        self.btn_card_delete.setToolTip("Delete the current card")
        self.btn_card_delete.setAccessibleName("Delete the current card")
        # Importing a deck from Anki (and exporting this one back) is what the
        # deck does occasionally, not what this page is for, so the two verbs
        # sit in an overflow menu instead of adding two more look-alike buttons.
        self.btn_deck_file = more_menu(
            [
                ("Import an Anki deck (.apkg)…", self._import_deck),
                ("Export as an Anki deck…", self._export_deck),
            ],
            label="⋯",
            tooltip="Import a deck from Anki, or export this one for Anki",
        )
        self.btn_deck_file.setObjectName("QuietButton")
        self.btn_deck_file.setProperty("compactIcon", True)
        self.btn_deck_file.setFixedSize(34, 34)
        self.btn_review_insights = QPushButton("Insights")
        self.btn_review_insights.setObjectName("QuietButton")
        self.btn_review_insights.setToolTip("Due forecast, memory rate, activity heatmap, leech flags, and optional FSRS")
        self.btn_review_insights.setAccessibleName("Review insights")
        self.btn_review_insights.clicked.connect(self._open_review_insights)
        tool_row.addWidget(self.btn_review_prev)
        tool_row.addWidget(self.btn_review_next)
        tool_row.addWidget(self.btn_card_delete)
        tool_row.addWidget(self.btn_review_insights)
        tool_row.addWidget(self.btn_deck_file)
        l.addWidget(tool_wrap)

        self.review_progress = QtWidgets.QProgressBar()
        self.review_progress.setObjectName("ReviewProgress")
        self.review_progress.setRange(0, 100)
        self.review_progress.setValue(0)
        self.review_progress.setTextVisible(False)
        self.review_progress.setFixedHeight(3)
        l.addWidget(self.review_progress)

        # Card surface: one reading-sized card centered in the open desk.
        self.review_card = QFrame()
        self.review_card.setObjectName("ReviewCard")
        self.review_card.setFixedHeight(300)
        self.review_card.setMaximumWidth(720)
        self.review_card.setMinimumWidth(300)
        card_layout = QVBoxLayout(self.review_card)
        card_layout.setContentsMargins(32, 26, 32, 26)
        card_layout.setSpacing(10)
        card_layout.addStretch(1)
        self.lbl_card_front = QLabel("")
        self.lbl_card_front.setObjectName("HeroTitle")
        self.lbl_card_front.setWordWrap(True)
        self.lbl_card_front.setAlignment(Qt.AlignCenter)
        card_layout.addWidget(self.lbl_card_front)
        self.lbl_card_hint = QLabel("Click to reveal")
        self.lbl_card_hint.setObjectName("MutedLabel")
        self.lbl_card_hint.setAlignment(Qt.AlignCenter)
        card_layout.addWidget(self.lbl_card_hint)
        self.lbl_card_back = QLabel("")
        self.lbl_card_back.setObjectName("HeroSubtitle")
        self.lbl_card_back.setWordWrap(True)
        self.lbl_card_back.setAlignment(Qt.AlignCenter)
        self.lbl_card_back.hide()
        card_layout.addWidget(self.lbl_card_back)
        card_layout.addStretch(1)
        # The labels cover almost the whole card. Without this, a click on the
        # question text lands on a QLabel and never reaches the card's flip
        # handler — the card looks clickable but only its margins work.
        for _label in (self.lbl_card_front, self.lbl_card_hint, self.lbl_card_back):
            _label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.review_card.setFocusPolicy(Qt.StrongFocus)
        self.review_card.setAccessibleName("Flashcard — Space to reveal; 1 to 4 to grade")
        self.review_card.setCursor(Qt.PointingHandCursor)
        self.review_card.mousePressEvent = lambda _ev: self._flip_review_card()

        # The card and the empty state share one surface slot between the
        # header and the grade/add rows.
        self.review_surface = QStackedWidget()
        card_slot = QWidget()
        card_slot_layout = QVBoxLayout(card_slot)
        card_slot_layout.setContentsMargins(0, 0, 0, 0)
        card_slot_layout.addStretch(1)
        card_row = QHBoxLayout()
        card_row.setContentsMargins(0, 0, 0, 0)
        card_row.setSpacing(0)
        card_row.addStretch(1)
        card_row.addWidget(self.review_card, 6)
        card_row.addStretch(1)
        card_slot_layout.addLayout(card_row)
        card_slot_layout.addStretch(1)
        self.review_surface_card_index = self.review_surface.addWidget(card_slot)

        empty_slot = QWidget()
        empty_slot_layout = QVBoxLayout(empty_slot)
        empty_slot_layout.setContentsMargins(24, 12, 24, 12)
        empty_slot_layout.addStretch(1)
        empty = components.empty_state(
            "No cards due",
            "Add a card below, or select text in a note and make one.",
            kind="cards",
        )
        self.review_empty = empty
        empty_slot_layout.addWidget(empty)
        empty_slot_layout.addStretch(1)
        self.review_surface_empty_index = self.review_surface.addWidget(empty_slot)
        l.addWidget(self.review_surface, 1)

        self._grades_widget = QWidget()
        grades_row = QHBoxLayout(self._grades_widget)
        grades_row.setContentsMargins(0, 0, 0, 0)
        grades_row.setSpacing(8)
        grades_row.addStretch(1)
        self.btn_card_again = QPushButton("Again")
        self.btn_card_hard = QPushButton("Hard")
        self.btn_card_good = QPushButton("Good")
        self.btn_card_easy = QPushButton("Easy")
        for key, b in (
            ("1", self.btn_card_again),
            ("2", self.btn_card_hard),
            ("3", self.btn_card_good),
            ("4", self.btn_card_easy),
        ):
            b.setToolTip(f"Grade {b.text().lower()} ({key})")
            b.setEnabled(False)
            grades_row.addWidget(b)
        grades_row.addStretch(1)
        self._grades_widget.setVisible(False)
        l.addWidget(self._grades_widget)

        add_bar = QFrame()
        add_bar.setObjectName("ReviewAddBar")
        add_layout = QVBoxLayout(add_bar)
        add_layout.setContentsMargins(0, 10, 0, 0)
        add_layout.setSpacing(6)
        add_layout.addWidget(components.eyebrow("Add a card"))
        add_row = QHBoxLayout()
        add_row.setContentsMargins(0, 0, 0, 0)
        add_row.setSpacing(8)
        self.ed_card_front = QLineEdit()
        self.ed_card_front.setPlaceholderText("Question")
        self.ed_card_front.setAccessibleName("New card front")
        self.ed_card_back = QLineEdit()
        self.ed_card_back.setPlaceholderText("Answer")
        self.ed_card_back.setAccessibleName("New card back")
        self.btn_card_add = QPushButton("Add card")
        self.btn_card_add.setObjectName("GhostButton")
        add_row.addWidget(self.ed_card_front, 1)
        add_row.addWidget(self.ed_card_back, 1)
        add_row.addWidget(self.btn_card_add)
        add_layout.addLayout(add_row)
        l.addWidget(add_bar)

        self._deck: list[dict] = []
        self._deck_pos = 0
        self._deck_mode = "due"
        self.btn_mode_due.clicked.connect(lambda: self._set_review_mode("due"))
        self.btn_mode_all.clicked.connect(lambda: self._set_review_mode("all"))
        self.btn_review_prev.clicked.connect(lambda: self._nav_review(-1))
        self.btn_review_next.clicked.connect(lambda: self._nav_review(1))
        self.btn_card_delete.clicked.connect(self._delete_current_card)
        self.btn_card_again.clicked.connect(lambda: self._grade_review("again"))
        self.btn_card_hard.clicked.connect(lambda: self._grade_review("hard"))
        self.btn_card_good.clicked.connect(lambda: self._grade_review("good"))
        self.btn_card_easy.clicked.connect(lambda: self._grade_review("easy"))
        self.btn_card_add.clicked.connect(self._add_review_card)
        # Keyboard-first review: Space flips, 1-4 grade (Anki muscle memory).
        grade_shortcuts = (
            (Qt.Key_Space, self._flip_review_card),
            (Qt.Key_1, lambda: self._grade_review("again")),
            (Qt.Key_2, lambda: self._grade_review("hard")),
            (Qt.Key_3, lambda: self._grade_review("good")),
            (Qt.Key_4, lambda: self._grade_review("easy")),
            (Qt.Key_Left, lambda: self._nav_review(-1)),
            (Qt.Key_Right, lambda: self._nav_review(1)),
        )
        for key_code, handler in grade_shortcuts:
            shortcut = QShortcut(QKeySequence(int(key_code)), self.review_card)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(handler)
        return w

    def _refresh_review(self):
        """Called when entering Review / after data changes."""
        self._update_review_stats()
        if not getattr(self, "_deck", None):
            # A fresh visit starts from the due queue — even when the last
            # visit ended in an All-cards session that just drained.
            self._deck_mode = "due"
            if hasattr(self, "btn_mode_due"):
                self.btn_mode_due.setChecked(True)
                self.btn_mode_all.setChecked(False)
            self._reload_deck()
        else:
            # An in-progress session survives a page refresh: graded cards
            # have already left the deck, so just re-render the current one.
            self._show_current_card()

    def _set_review_mode(self, mode: str):
        self._deck_mode = mode
        self.btn_mode_due.setChecked(mode == "due")
        self.btn_mode_all.setChecked(mode == "all")
        self._reload_deck()

    def _reload_deck(self):

        if getattr(self, "_deck_mode", "due") == "all":
            self._deck = flashcard_service.load_cards(self.base_dir)
        else:
            self._deck = flashcard_service.due_cards(self.base_dir)
        self._deck_pos = 0
        self._deck_initial_total = len(self._deck)
        self._show_current_card()

    def _update_review_stats(self):

        stats = flashcard_service.stats(self.base_dir)
        stats_bits = [f"{stats['total']} card{'s' if stats['total'] != 1 else ''}"]
        if stats.get("due"):
            stats_bits.append(f"{stats['due']} due")
        if stats.get("matured"):
            stats_bits.append(f"{stats['matured']} matured")
        if len(stats_bits) == 1 and not stats.get("total"):
            stats_bits = ["No cards yet"]
        self.lbl_review_stats.setText(" · ".join(stats_bits))
        updater = getattr(self, "_refresh_review_nav_badge", None)
        if callable(updater):
            updater(stats)

    def _show_current_card(self):
        deck = getattr(self, "_deck", None)
        if not deck:
            self._show_review_empty()
            return
        pos = min(max(0, getattr(self, "_deck_pos", 0)), len(deck) - 1)
        self._deck_pos = pos
        self.review_surface.setCurrentIndex(self.review_surface_card_index)
        self.review_empty.hide()
        self.review_card.show()
        card = deck[pos]
        self.lbl_card_front.setText(card.get("front", ""))
        self.lbl_card_back.setText(card.get("back", ""))
        self.lbl_card_back.hide()
        self.lbl_card_hint.setText("Click to reveal")
        self._grades_widget.setVisible(False)
        for b in (self.btn_card_again, self.btn_card_hard, self.btn_card_good, self.btn_card_easy):
            b.setVisible(True)
            b.setEnabled(False)
        self.lbl_review_counter.setText(f"{pos + 1} / {len(deck)}")
        self.btn_review_prev.setEnabled(pos > 0)
        self.btn_review_next.setEnabled(pos < len(deck) - 1)
        self.btn_card_delete.setEnabled(True)
        initial = max(1, int(getattr(self, "_deck_initial_total", len(deck)) or len(deck)))
        done = max(0, initial - len(deck))
        self.review_progress.setValue(int(round(100 * done / initial)))
        self.review_progress.setVisible(True)

    def _show_review_empty(self):

        self.review_surface.setCurrentIndex(self.review_surface_empty_index)
        self.review_card.hide()
        self.review_empty.show()
        total = flashcard_service.stats(self.base_dir)["total"]
        if total == 0:
            title, hint = "No cards yet", "Add a card below, or select text in a note and choose “Make flashcard”."
        elif getattr(self, "_deck_mode", "due") == "all":
            title, hint = "Deck complete", "Every card practiced — graded cards are scheduled for their next review."
        else:
            title, hint = "All due cards reviewed", "Nothing left due right now — switch to “All cards” to practice the whole deck."
        if getattr(self.review_empty, "_empty_title", None) is not None:
            self.review_empty._empty_title.setText(title)
        if getattr(self.review_empty, "_empty_hint", None) is not None:
            self.review_empty._empty_hint.setText(hint)
        self._grades_widget.setVisible(False)
        for b in (self.btn_card_again, self.btn_card_hard, self.btn_card_good, self.btn_card_easy):
            b.setVisible(True)
            b.setEnabled(False)
        self.btn_review_prev.setEnabled(False)
        self.btn_review_next.setEnabled(False)
        self.btn_card_delete.setEnabled(False)
        self.lbl_review_counter.setText("0 / 0")
        self.review_progress.setVisible(total > 0)
        if total > 0 and getattr(self, "_deck_initial_total", 0):
            self.review_progress.setValue(100)
        elif total == 0:
            self.review_progress.setValue(0)

    def _nav_review(self, delta: int):
        """Move through the deck without grading (peek ahead / go back)."""
        if not getattr(self, "_deck", None):
            return
        pos = self._deck_pos + delta
        if not (0 <= pos < len(self._deck)):
            return
        self._deck_pos = pos
        self._show_current_card()

    def _flip_review_card(self):
        if not getattr(self, "_deck", None):
            return
        self.review_card.setFocus(Qt.MouseFocusReason)
        if self.lbl_card_back.isHidden():
            self.lbl_card_back.show()
            self.lbl_card_hint.setText("How well did you remember?")
            self._grades_widget.setVisible(True)
            for b in (self.btn_card_again, self.btn_card_hard, self.btn_card_good, self.btn_card_easy):
                b.setVisible(True)
                b.setEnabled(True)
        else:
            self.lbl_card_back.hide()
            self.lbl_card_hint.setText("Click to reveal")
            self._grades_widget.setVisible(False)
            for b in (self.btn_card_again, self.btn_card_hard, self.btn_card_good, self.btn_card_easy):
                b.setEnabled(False)

    def _grade_review(self, grade: str):

        deck = getattr(self, "_deck", None)
        if not deck:
            return
        pos = min(max(0, self._deck_pos), len(deck) - 1)
        card = deck[pos]
        flashcard_service.review_card(self.base_dir, card["id"], grade)
        # The graded card leaves this session's deck (a due review drains,
        # All-cards walks the whole library once).  Keeping the index shows
        # the next card; a last-card grade clamps back onto the previous one.
        self._deck = [c for c in deck if c.get("id") != card["id"]]
        self._deck_pos = min(pos, max(0, len(self._deck) - 1))
        self._update_review_stats()
        self._show_current_card()

    def _delete_current_card(self):
        deck = getattr(self, "_deck", None)
        if not deck:
            return
        pos = min(max(0, self._deck_pos), len(deck) - 1)
        card = deck[pos]
        answer = QMessageBox.question(
            self,
            "Delete card",
            f"Delete this card?\n\n{card.get('front', '')}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        flashcard_service.delete_card(self.base_dir, card["id"])
        self._deck = [c for c in self._deck if c.get("id") != card["id"]]
        self._deck_pos = min(pos, max(0, len(self._deck) - 1))
        self._update_review_stats()
        self._show_current_card()

    def _add_review_card(self):

        front = self.ed_card_front.text().strip()
        back = self.ed_card_back.text().strip()
        if not front or not back:
            QMessageBox.information(self, "Review", "Fill in both sides of the card.")
            return
        flashcard_service.add_card(self.base_dir, front, back)
        self.ed_card_front.clear()
        self.ed_card_back.clear()
        self._reload_deck()

    def _on_review_insights_changed(self):
        self._reload_deck()
        self._update_review_stats()
        self._refresh_review_nav_badge()

    def _open_review_insights(self):
        from litebrowser.ui.dialogs.review_insights_dialog import ReviewInsightsDialog

        dialog = ReviewInsightsDialog(self.base_dir, self, on_changed=self._on_review_insights_changed)
        dialog.exec_()
        self._on_review_insights_changed()

    def _import_deck(self):
        """An .apkg from Anki → cards here, with its interval and ease intact."""

        path, _ = QFileDialog.getOpenFileName(
            self, "Import an Anki deck", "", "Anki deck (*.apkg);;All files (*)"
        )
        if not path:
            return
        try:
            report = anki_service.import_package(self.base_dir, path)
        except Exception as exc:
            QMessageBox.warning(self, "Deck", f"Import failed: {exc}")
            return
        self._reload_deck()
        self._update_review_stats()
        imported = int(report["imported"])
        note = f"Imported {imported} card{'' if imported == 1 else 's'} from “{report['deck']}”."
        if report["duplicates"]:
            note += f"\n{report['duplicates']} were already in the deck."
        if report["skipped"]:
            note += f"\n{report['skipped']} notes had no answer and were skipped."
        if report["media"]:
            note += f"\n{report['media']} media files stayed in Anki — Mei cards are text."
        QMessageBox.information(self, "Deck", note)

    def _export_deck(self):
        """The whole deck as one .apkg Anki can open, scheduling included."""

        default = os.path.join(self.base_dir, "mei-deck-" + time.strftime("%Y%m%d") + ".apkg")
        path, _ = QFileDialog.getSaveFileName(self, "Export the deck", default, "Anki deck (*.apkg)")
        if not path:
            return
        try:
            report = anki_service.export_package(self.base_dir, path)
        except Exception as exc:
            QMessageBox.warning(self, "Deck", f"Export failed: {exc}")
            return
        exported = int(report["cards"])
        QMessageBox.information(
            self,
            "Deck",
            f"Exported {exported} card{'' if exported == 1 else 's'} to:\n{path}\n\nAnki: File → Import.",
        )

    def make_flashcard_from_note(self, front: str, back: str, note_id: str = ""):
        """Entry point for the notes page ('Make flashcard' on selection)."""

        card = flashcard_service.add_card(self.base_dir, front, back, source_note_id=note_id)
        if note_id and card:
            # Make the card's source explicit in the link graph too, so the
            # note's Related panel lists it and deleting either side cascades.
            link_service.add_link(self.base_dir, "flashcard", card["id"], "note", note_id)
        self._flash(f"Card added — {stats_text(flashcard_service.stats(self.base_dir))}")
