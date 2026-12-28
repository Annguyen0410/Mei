"""Shared private helpers for the shell page modules (R4 extraction).

Kept module-private (``_``-prefixed) and re-exported through
``litebrowser.ui.shell.pages`` so every existing caller keeps working.
"""
import re

from litebrowser.qt import QtCore, QtWidgets

QFrame = QtWidgets.QFrame
QListWidgetItem = QtWidgets.QListWidgetItem
QPushButton = QtWidgets.QPushButton
QSize = QtCore.QSize
QVBoxLayout = QtWidgets.QVBoxLayout

from litebrowser.core import time_utils as _time_utils
from litebrowser.core.log import get_logger
from litebrowser.ui import components

_log = get_logger("shell_pages")


def _ui_versions() -> dict:
    """The component versions only the running GUI can answer.

    Taken from the façade (``litebrowser.qt``) rather than a binding: which one is
    active is decided by the compatibility shim, and a diagnostics bundle that
    reports the wrong Qt is worse than one that reports none.
    """
    info: dict = {}
    try:
        from litebrowser.qt import QtCore

        info["binding"] = str(getattr(QtCore, "__name__", "")).split(".")[0]
        info["qt"] = getattr(QtCore, "QT_VERSION_STR", "")
        info["pyqt"] = getattr(QtCore, "PYQT_VERSION_STR", "")
    except Exception as exc:  # noqa: BLE001 - diagnostics must never break the page
        _log.debug("could not report the Qt binding version: %s", exc)
    try:
        from litebrowser.qt import QtWebEngineCore

        chromium = getattr(QtWebEngineCore, "qWebEngineChromiumVersion", None)
        if callable(chromium):
            info["chromium"] = chromium()
    except Exception as exc:  # noqa: BLE001
        _log.debug("could not report the Chromium version: %s", exc)
    return info


def _dedupe_library_items(items: list) -> list:
    """First occurrence wins; same kind+id from search_everything vs retriever counts once.

    Imperfect: same entity may appear under different ids (e.g. URL vs saved_page id).
    """
    seen: set[tuple[str, str]] = set()
    out = []
    for item in items:
        key = (str(item.get("kind") or "").strip().lower(), str(item.get("id") or "").strip().lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _format_ts(ts_value: int) -> str:
    """Backward-compatible alias; the canonical helper lives in core.time_utils."""
    return _time_utils.format_ts(ts_value)


def _repolish(widget) -> None:
    """Re-apply the shell stylesheet after a dynamic object name change.

    Qt resolves object-name selectors when a widget is polished, so a badge that
    switches from ``BadgeAccent`` to ``Badge`` (or back) keeps its old paint until
    it is unpolished and polished again.
    """
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


_KIND_LABELS = {
    "saved-page": "Saved page",
    "browser-visit": "Visit",
    "bookmark": "Bookmark",
    "note": "Note",
    "vault_note": "Note",
    "task": "Task",
    "event": "Event",
    "calendar": "Event",
    "board": "Board",
    "board-node": "Board card",
    "planner-item": "Plan item",
    "planner-course": "Course",
    "planner-block": "Plan block",
    "flashcard": "Card",
    "download": "Download",
    "ai-question": "AI question",
    "account": "Account",
    "page": "Page",
    "browser": "Visit",
    "tab": "Tab",
}


def _kind_label(kind: str) -> str:
    key = (kind or "").strip().lower()
    return _KIND_LABELS.get(key, (kind or "item").replace("-", " ").strip().title() or "Item")


def _clean_detail(detail: str) -> str:
    text = (detail or "").strip()
    if re.match(r"^https?://", text, flags=re.IGNORECASE):
        text = re.sub(r"^https?://", "", text, flags=re.IGNORECASE)
    return text


def _panel(title: str, subtitle: str = "", action: QPushButton | None = None) -> tuple[QFrame, QVBoxLayout]:
    """An open ledger section: a heading on the paper, not another card."""
    card = QFrame()
    card.setObjectName("LedgerPanel")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(0, 10, 0, 0)
    layout.setSpacing(8)
    layout.addWidget(components.section_header(title, subtitle, action))
    return card, layout


def _activity_item(kind: str, title: str, detail: str = "", meta: str = "") -> QListWidgetItem:
    """Build a scan-friendly ledger row with both plain text and paint roles.

    The item's DisplayRole keeps the old readable string (screen readers and
    tests), while ``LedgerRowDelegate`` paints the columns: kind mark, title,
    quiet detail, and right-aligned meta.
    """
    from litebrowser.ui.components import (
        LEDGER_DETAIL_ROLE,
        LEDGER_KIND_ROLE,
        LEDGER_META_ROLE,
        LEDGER_TITLE_ROLE,
    )

    kind_label = _kind_label(kind)
    raw_heading = (title or "Untitled").strip()
    clean_detail = _clean_detail(detail)
    if clean_detail.casefold() == raw_heading.casefold():
        clean_detail = ""
    raw_secondary = "  ·  ".join(part for part in (meta.strip(), clean_detail.strip()) if part)
    heading = raw_heading if len(raw_heading) <= 108 else raw_heading[:105].rstrip() + "..."
    secondary = raw_secondary if len(raw_secondary) <= 168 else raw_secondary[:165].rstrip() + "..."
    text = f"{kind_label.upper()}  {heading}"
    if secondary:
        text += f"\n{secondary}"
    row = QListWidgetItem(text)
    row.setData(LEDGER_KIND_ROLE, kind_label)
    row.setData(LEDGER_TITLE_ROLE, raw_heading)
    row.setData(LEDGER_DETAIL_ROLE, clean_detail)
    row.setData(LEDGER_META_ROLE, meta.strip())
    row.setToolTip("\n".join(part for part in (raw_heading, raw_secondary) if part))
    row.setSizeHint(QSize(0, 50 if clean_detail else 42))
    return row





def _chart_tokens(page) -> dict:
    """Palette for the profile hosting a hand-painted chart.

    The dashboard belongs to the *active* profile, which is not always the
    default one, and it has to paint with the accent the shell QSS around it is
    already using — see ``theme.palette`` for why the accent default matters.
    """
    from litebrowser.ui import theme as _theme

    base_dir = getattr(getattr(page, "shell", None), "profile_dir", None)
    return _theme.palette(base_dir=base_dir) if base_dir else _theme.palette()


