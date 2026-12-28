"""Review nav tooltip, library task casing and related UI consistency."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import litebrowser  # noqa: E402,F401 - activates the Qt compatibility shim
from PyQt5.QtWidgets import QApplication  # noqa: E402

from litebrowser.core import prefs  # noqa: E402
from litebrowser.services import flashcard_service  # noqa: E402
from litebrowser.ui.personal_window import PersonalWindow  # noqa: E402
from litebrowser.ui.shell.library_page import _clean_detail  # noqa: E402

_app = QApplication.instance() or QApplication(["review-tooltip-tests"])


def test_review_tooltip_tracks_due_cards_and_survives_compact_layout(tmp_path):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    first = flashcard_service.add_card(base, "Question one", "Answer one")
    window = PersonalWindow(base, embedded=True)
    window.resize(1220, 820)
    window.show()
    _app.processEvents()
    try:
        window._refresh_review()
        _app.processEvents()
        button = window.nav_buttons["review"]
        assert button.text() == "Review (1)"
        assert "1 card due" in button.toolTip()
        assert button.toolTip() == button.property("navTooltip")

        # Resizing through the compact layout must not overwrite the dynamic
        # tooltip with the static "Review" tab label.
        window.resize(920, 720)
        window._apply_compact_layout()
        _app.processEvents()
        assert "1 card due" in button.toolTip()
        assert button.toolTip() == button.property("navTooltip")
        window.resize(1100, 760)
        window._apply_compact_layout()
        _app.processEvents()
        assert "1 card due" in button.toolTip()

        second = flashcard_service.add_card(base, "Question two", "Answer two")
        window._last_refresh = 0
        window.refresh_all()
        _app.processEvents()
        assert button.text() == "Review (2)"
        assert "2 cards due" in button.toolTip()
        window._apply_compact_layout()
        _app.processEvents()
        assert "2 cards due" in button.toolTip()

        # Grading/deleting a card updates the same badge and tooltip path.
        assert flashcard_service.delete_card(base, first["id"]) is True
        window._refresh_review()
        _app.processEvents()
        assert button.text() == "Review (1)"
        assert "1 card due" in button.toolTip()
        assert flashcard_service.delete_card(base, second["id"]) is True
        window._refresh_review()
        _app.processEvents()
        assert button.text() == "Review"
        assert button.toolTip() == "Review"
        assert button.property("navTooltip") == "Review"
    finally:
        window.close()
        window.deleteLater()
        _app.processEvents()


def test_library_task_detail_preserves_user_casing_and_acronyms():
    assert _clean_detail("task", "Call mum", "Call mum about API") == "Call mum about API"
    assert _clean_detail("task", "Ship", "  Review   HTTP 2  today ") == "Review HTTP 2 today"
    # Other kinds keep their existing preview cleanup behavior.
    assert _clean_detail("note", "Title", "# Title\nBody text") == "Body text"
    assert _clean_detail("task", "Empty", "") == ""
