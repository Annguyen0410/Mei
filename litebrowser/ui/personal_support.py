"""Shared private helpers for the personal-window modules (R4 extraction).

Moved verbatim; ``personal_window`` re-exports the old names so the module
surface is unchanged.
"""
import re
import time

from litebrowser.qt import QtCore, QtGui

Qt = QtCore.Qt
QBrush = QtGui.QBrush
QColor = QtGui.QColor
QPainter = QtGui.QPainter
QPen = QtGui.QPen
QPixmap = QtGui.QPixmap

from litebrowser.core.log import get_logger

_log = get_logger("personal_window")


MAX_NOTE_WATCH_DIRS = 64

NEURAL_GRAPH_MAX_NOTES = 48

NOTE_FONT_SIZES = (13, 14, 15, 16, 18, 20)

NOTE_FONT_DEFAULT = 15

NOTE_ID_ROLE = Qt.UserRole

NOTE_MEASURE_MAX = 760

def _repolish(widget):
    """Re-apply the stylesheet so a dynamic property takes effect."""
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()

def _friendly_age(epoch: str) -> str:
    """"today" / "3d ago" for a note's mtime — plain language, no invented data."""
    try:
        stamp = int(epoch)
    except (TypeError, ValueError):
        return ""
    if stamp <= 0:
        return ""
    seconds = max(0, int(time.time()) - stamp)
    if seconds < 90:
        return "just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h ago"
    days = hours // 24
    if days == 1:
        return "yesterday"
    if days < 14:
        return f"{days}d ago"
    if days < 60:
        return f"{days // 7}w ago"
    if days < 365:
        return f"{days // 30}mo ago"
    return f"{days // 365}y ago"

def _note_preview(note: dict, limit: int = 160) -> str:
    """The note's own opening lines, minus the heading that repeats the title.

    Built from the stored content only — no guessed titles, no summaries.
    """
    lines = (note.get("content") or "").splitlines()
    if lines and lines[0].lstrip().startswith("#"):
        lines = lines[1:]
    text = " ".join(line.strip() for line in lines if line.strip())
    return re.sub(r"\s+", " ", text).strip()[:limit]

def _note_word_count(note: dict) -> int:
    return sum(1 for _ in re.finditer(r"\S+", note.get("content") or ""))

def _note_row_payload(note: dict) -> dict:
    """Everything the row delegate paints, derived from the note record."""
    category = (note.get("category") or "General").strip() or "General"
    bits = []
    age = _friendly_age(note.get("updated_at", ""))
    if age:
        bits.append(age)
    words = _note_word_count(note)
    if words:
        bits.append(f"{words} words" if words != 1 else "1 word")
    return {"title": note.get("title") or "(untitled)", "category": category, "meta": "  ·  ".join(bits)}

def _count_label(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count == 1 else plural}"

def _board_row_payload(board: dict) -> dict:
    """The board's own counts, straight from its saved nodes/edges/strokes."""
    nodes = board.get("nodes") if isinstance(board.get("nodes"), list) else []
    edges = board.get("edges") if isinstance(board.get("edges"), list) else []
    strokes = board.get("strokes") if isinstance(board.get("strokes"), list) else []
    bits = []
    if nodes:
        bits.append(_count_label(len(nodes), "card", "cards"))
    if edges:
        bits.append(_count_label(len(edges), "link", "links"))
    if strokes:
        bits.append(_count_label(len(strokes), "stroke", "strokes"))
    return {
        "title": board.get("title") or "Untitled board",
        "category": "",
        "meta": "  ·  ".join(bits) if bits else "Empty board",
    }

def _color_dot(color: str, size: int = 14) -> QPixmap:
    """Small round swatch: fills read as ink/paper, white keeps a hairline."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    value = QColor(color)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor(0, 0, 0, 70), 1))
    painter.setBrush(QBrush(value if value.isValid() else QColor("#292d32")))
    painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()
    return pixmap

def _format_ts(ts_value: int) -> str:
    """Backward-compatible alias; the canonical helper lives in core.time_utils.

    This used to be a hand-rolled copy without the int()/exception guards the
    shared helper has, so a malformed timestamp raised instead of showing "-".
    """
    from litebrowser.core.time_utils import format_ts

    return format_ts(ts_value)


def _friendly_when(ts_value: int) -> str:
    """Human date for an upcoming event: Today/Tomorrow, else weekday and time.

    Returns "-" for a malformed or empty timestamp, matching ``_format_ts``.
    """
    try:
        stamp = int(ts_value)
    except (TypeError, ValueError):
        return "-"
    if stamp <= 0:
        return "-"
    import datetime as _dt

    moment = _dt.datetime.fromtimestamp(stamp)
    today = _dt.date.today()
    if moment.date() == today:
        prefix = "Today"
    elif moment.date() == today + _dt.timedelta(days=1):
        prefix = "Tomorrow"
    else:
        prefix = moment.strftime("%a %d %b")
    return f"{prefix} · {moment.strftime('%H:%M')}"

def stats_text(stats: dict) -> str:
    return f"{stats.get('total', 0)} cards, {stats.get('due', 0)} due"
