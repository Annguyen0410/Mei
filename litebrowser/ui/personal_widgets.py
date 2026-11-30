"""Personal-window helper widgets (R4 extraction from ``personal_window``).

Moved verbatim; every name is re-exported through ``personal_window`` so the
old module surface is unchanged.
"""
import hashlib
import math
import random
import re

from litebrowser.qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
QPointF = QtCore.QPointF
QRect = QtCore.QRect
QSize = QtCore.QSize
QTimer = QtCore.QTimer
Qt = QtCore.Qt
QBrush = QtGui.QBrush
QColor = QtGui.QColor
QFontMetrics = QtGui.QFontMetrics
QPainter = QtGui.QPainter
QPainterPath = QtGui.QPainterPath
QPen = QtGui.QPen
QSyntaxHighlighter = QtGui.QSyntaxHighlighter
QTextCharFormat = QtGui.QTextCharFormat
QDate = QtCore.QDate
QColorDialog = QtWidgets.QColorDialog
QComboBox = QtWidgets.QComboBox
QDialog = QtWidgets.QDialog
QGraphicsPathItem = QtWidgets.QGraphicsPathItem
QGraphicsRectItem = QtWidgets.QGraphicsRectItem
QGraphicsTextItem = QtWidgets.QGraphicsTextItem
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QPushButton = QtWidgets.QPushButton
QSpinBox = QtWidgets.QSpinBox
QStyleOptionViewItem = QtWidgets.QStyleOptionViewItem
QStyledItemDelegate = QtWidgets.QStyledItemDelegate
QApplication = QtWidgets.QApplication
QCalendarWidget = QtWidgets.QCalendarWidget
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.core import app_version
from litebrowser.ui import components, theme


class _MinuteTimeSpin(QSpinBox):
    """Keep the plan's integer minutes API, present a familiar 24-hour time."""
    def textFromValue(self, value):
        return f"{value // 60:02d}:{value % 60:02d}"

    def valueFromText(self, text):
        try:
            hour, minute = [int(part) for part in text.split(":")]
            return hour * 60 + minute
        except ValueError:
            return self.value()

    def validate(self, text, pos):
        state = QtGui.QValidator.State.Intermediate
        if re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", text):
            state = QtGui.QValidator.State.Acceptable
        elif len(text) > 5 or re.search(r"[^0-9:]", text):
            state = QtGui.QValidator.State.Invalid
        return state, text, pos

def _is_dark_palette(p: dict) -> bool:
    """Heuristic: MAIN_BG brightness decides whether canvas art should go dark."""
    try:
        value = str(p.get("MAIN_BG", "#000000")).lstrip("#")
        r, g, b = (int(value[i:i + 2], 16) for i in (0, 2, 4))
        return (r * 299 + g * 587 + b * 114) / 1000 < 150
    except (TypeError, ValueError):
        return False

class NeuralGraphWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(150)
        self.setMaximumHeight(180)
        self._tick = 0.0
        self._nodes: list[dict] = []
        self._edges: list[tuple[int, int]] = []
        self._total_note_count = 0
        self._subtitle = "No notes yet"
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._visible = False
        self._cached_pixmap = None
        self._dirty = True

    def set_animation_running(self, run: bool):
        if run:
            if not self._timer.isActive():
                self._timer.start(50)
        else:
            self._timer.stop()
        self._visible = run

    def set_notes(self, notes: list, *, total_note_count: int | None = None):
        raw = notes or []
        self._total_note_count = int(total_note_count) if total_note_count is not None else len(raw)
        self._nodes = []
        title_index = {}
        for note in raw:
            nid = str(note.get("id") or "")
            title = (note.get("title") or "").strip()
            title_index[title.lower()] = len(self._nodes)
            # Deterministic layout: builtin hash() is salted per process, which
            # reshuffled the graph on every launch (v6.4 bug).
            digest = hashlib.md5(nid.encode("utf-8") or b"mei").hexdigest()
            h = int(digest[:8], 16)
            h2 = int(digest[8:16], 16)
            self._nodes.append(
                {
                    "phase": (h % 628) / 100.0,
                    "speed": 0.012 + (h % 17) / 500.0,
                    "layer": ((h >> 8) % 200) / 100.0 - 1.0,
                    "orbit": 0.25 + ((h >> 16) % 75) / 100.0,
                    "title": title[:28],
                    "hue": (h2 % 40) - 20,
                }
            )
        # Real edges from [[wiki-links]]: a link between two known notes draws
        # as a highlighted connection (v6.6 turns the decorative graph into an
        # actual note map).
        self._edges = []
        for note in raw:
            src = title_index.get((note.get("title") or "").strip().lower())
            if src is None:
                continue
            for match in WIKILINK_RE.finditer(note.get("content") or ""):
                dst = title_index.get(match.group(1).strip().lower())
                if dst is not None and dst != src:
                    edge = (min(src, dst), max(src, dst))
                    if edge not in self._edges:
                        self._edges.append(edge)
        if self._total_note_count == 0:
            self._subtitle = "No notes yet"
        elif self._edges:
            self._subtitle = f"{self._total_note_count} notes · {len(self._edges)} links"
        else:
            self._subtitle = f"{self._total_note_count} notes · type [[ to link"
        if not self._nodes:
            for _idx in range(10):
                self._nodes.append(
                    {
                        "phase": random.uniform(0.0, math.pi * 2.0),
                        "speed": random.uniform(0.012, 0.03),
                        "layer": random.uniform(-0.8, 0.8),
                        "orbit": random.uniform(0.35, 0.9),
                        "title": "",
                        "hue": 0,
                    }
                )
            self._subtitle = "Add notes to populate this graph"
        self._dirty = True
        self.update()

    def _advance(self):
        self._tick += 1.0
        self._dirty = True
        self.update()

    def paintEvent(self, event):
        if not self._visible:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        # Follow the active theme instead of hardcoded cream colors that glared
        # in every dark theme (v6.4 bug).
        p = theme.palette()
        dark = _is_dark_palette(p)
        painter.fillRect(self.rect(), QColor(p["MAIN_BG_ALT"]) if dark else QColor(p["CARD_BG"]))

        w = max(1, self.width())
        h = max(1, self.height())
        cx = w * 0.5
        cy = h * 0.52
        points = []
        for index, node in enumerate(self._nodes):
            angle = node["phase"] + self._tick * node["speed"]
            depth = math.sin(angle * 0.7 + index * 0.4 + node["layer"]) * 0.5 + 0.5
            radius_x = w * (0.14 + 0.26 * node["orbit"])
            radius_y = h * (0.10 + 0.18 * node["orbit"])
            x = cx + math.cos(angle) * radius_x * (0.65 + depth * 0.6)
            y = cy + math.sin(angle * 1.35) * radius_y + (node["layer"] * 18.0)
            size = 2.5 + depth * 6.5
            points.append((x, y, size, depth, node))

        base_rgb = (140, 170, 210) if dark else (155, 109, 60)
        accent = QColor(p["ACCENT"])
        # Real wiki-link edges first (under the dots): thick accent lines.
        for src, dst in self._edges:
            if src >= len(points) or dst >= len(points):
                continue
            x1, y1, _s1, _d1, _n1 = points[src]
            x2, y2, _s2, _d2, _n2 = points[dst]
            painter.setPen(QPen(accent, 2))
            painter.drawLine(int(x1), int(y1), int(x2), int(y2))
        # Decorative proximity lines only between unlinked pairs.
        linked = {e for e in self._edges}
        for idx, (x1, y1, _s1, d1, _n1) in enumerate(points):
            limit = min(idx + 4, len(points))
            for jdx in range(idx + 1, limit):
                if (min(idx, jdx), max(idx, jdx)) in linked:
                    continue
                x2, y2, _s2, d2, _n2 = points[jdx]
                alpha = int(30 + 70 * ((d1 + d2) * 0.5))
                painter.setPen(QPen(QColor(*base_rgb, alpha), 1))
                painter.drawLine(int(x1), int(y1), int(x2), int(y2))

        for x, y, size, depth, node in points:
            dh = int(node.get("hue") or 0)
            glow = QColor(
                max(0, min(255, accent.red() + dh)),
                max(0, min(255, accent.green() + dh // 2)),
                max(0, min(255, accent.blue())),
                int(90 + depth * 120),
            )
            painter.setPen(Qt.NoPen)
            painter.setBrush(glow)
            painter.drawEllipse(int(x - size), int(y - size), int(size * 2), int(size * 2))

        painter.setPen(QColor(p["TEXT_MUTED"]))
        painter.drawText(12, 20, "Neural Notes Graph")
        painter.drawText(12, 36, self._subtitle)
        painter.end()

class StickyCardItem(QGraphicsRectItem):
    def __init__(self, node: dict):
        super().__init__(0, 0, 220, 120)
        self.node = node
        self._edges = []
        self.setFlags(
            QGraphicsRectItem.ItemIsMovable
            | QGraphicsRectItem.ItemIsSelectable
            | QGraphicsRectItem.ItemSendsGeometryChanges
        )
        p = theme.palette()
        fill = QColor(node.get("color") or p["CARD_BG"])
        self.setBrush(QBrush(fill))
        self.setPen(QPen(QColor(p["BORDER_SOFT"]), 2))
        self.setPos(float(node.get("x", 40)), float(node.get("y", 40)))
        # Text contrast follows the fill: light cards get ink, dark cards get
        # the theme text color (v6.4 always painted near-black text).
        lum = (fill.red() * 299 + fill.green() * 587 + fill.blue() * 114) / 1000
        text_color = QColor(p["TEXT"]) if lum < 150 else QColor("#1b140f")
        text = QGraphicsTextItem(node.get("title", "Card"), self)
        text.setDefaultTextColor(text_color)
        text.setTextWidth(190)
        text.setPos(14, 12)
        body = node.get("payload", "").strip()
        if body:
            body_item = QGraphicsTextItem(body[:180], self)
            body_item.setDefaultTextColor(text_color)
            body_item.setTextWidth(190)
            body_item.setPos(14, 42)

    def itemChange(self, change, value):
        if change == QGraphicsRectItem.ItemPositionHasChanged:
            for edge in self._edges:
                edge.update_path()
        return super().itemChange(change, value)

class EdgeItem(QGraphicsPathItem):
    """A dashed connector between two sticky cards that follows them as they move."""

    def __init__(self, edge: dict, from_item: StickyCardItem, to_item: StickyCardItem):
        super().__init__()
        self.edge = dict(edge or {})
        self.from_item = from_item
        self.to_item = to_item
        self.setZValue(-15)  # below cards, above ink strokes
        self.setAcceptedMouseButtons(Qt.NoButton)
        color = self.edge.get("color") or "#a36a3c"
        self.setPen(QPen(QColor(color), 2, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
        from_item._edges.append(self)
        to_item._edges.append(self)
        self.update_path()

    def update_path(self):
        start = self.from_item.mapToScene(self.from_item.rect().center())
        end = self.to_item.mapToScene(self.to_item.rect().center())
        path = QPainterPath(QPointF(start.x(), start.y()))
        path.lineTo(QPointF(end.x(), end.y()))
        self.setPath(path)

class MeiNotesList(QListWidget):
    """Notes list with drag-to-reorder. Records the dragged note ids on the
    owner so the categories panel can move them without decoding Qt's internal
    drag mime format."""

    def __init__(self, owner, parent=None):
        super().__init__(parent)
        self._owner = owner
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(self.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(self.SelectionMode.SingleSelection)

    def startDrag(self, supported_actions):
        self._owner._drag_note_ids = [it.data(Qt.UserRole) for it in self.selectedItems()]
        try:
            super().startDrag(supported_actions)
        finally:
            self._owner._drag_note_ids = []

    def dropEvent(self, event):
        super().dropEvent(event)
        # InternalMove just reordered the rows — persist the new arrangement.
        self._owner._persist_note_order()

class CategoryDropList(QListWidget):
    """Drop target listing note categories. Dropping a note onto a category
    moves the note's file into that category folder."""

    def __init__(self, owner, parent=None):
        super().__init__(parent)
        self._owner = owner
        self.setAcceptDrops(True)
        self.setDragDropMode(self.DragDropMode.DropOnly)
        self.setDefaultDropAction(Qt.MoveAction)

    def dropEvent(self, event):
        target_item = self.itemAt(event.pos())
        category = target_item.data(Qt.UserRole) if target_item else ""
        note_ids = list(getattr(self._owner, "_drag_note_ids", []) or [])
        if category and note_ids:
            self._owner._move_notes_to_category(note_ids, category)
            event.accept()
        else:
            # No category target or no dragged note: ignore instead of
            # accepting a silent no-op (v6.4 swallowed every drop).
            event.ignore()

WIKILINK_RE = re.compile(r"\[\[([^\[\]]+)\]\]")

NOTE_ROW_ROLE = Qt.UserRole + 1

BOARD_ROW_ROLE = Qt.UserRole + 1
# Qt::AccessibleText (11). Named access differs per binding: PyQt5 spells it
# Qt.AccessibleText, PyQt6 scopes it under ItemDataRole and the shim's Qt does
# not transpose this one. The numeric value is the same everywhere.
ITEM_ACCESSIBLE_TEXT = getattr(Qt, "AccessibleText", 11)

def _option_is_selected(option, index) -> bool:
    """Whether the row is selected — read without Qt flag arithmetic.

    The documented ``option.state & QStyle.State_Selected`` test crashed the
    whole process inside the list's paint pass on the Qt/PyQt build this app
    ships with (STATUS_STACK_BUFFER_OVERRUN, no traceback), so the selection is
    asked of the view's own selection model instead. A synthetic option with no
    widget — a test painting a row by hand — simply reports unselected.
    """
    widget = getattr(option, "widget", None)
    if widget is None or index is None:
        return False
    try:
        if not index.isValid():
            return False
        selection = widget.selectionModel()
        return bool(selection.isSelected(index)) if selection is not None else False
    except (AttributeError, TypeError, RuntimeError):
        return False

def _text_width(metrics: QFontMetrics, text: str) -> int:
    """QFontMetrics.width() is gone in Qt6; horizontalAdvance() is Qt5.11+."""
    advance = getattr(metrics, "horizontalAdvance", None)
    if advance is not None:
        return int(advance(text))
    return int(metrics.width(text))

class FlowLayout(QtWidgets.QLayout):
    """Left-to-right layout that wraps its cells instead of clipping them.

    The board tool settings live in one flow: on a wide window they sit on one
    line, and as the canvas narrows the fields move to a new line rather than
    disappearing behind a horizontal scrollbar or being cut off at the edge.
    """

    def __init__(self, parent=None, margin: int = 0, hspacing: int = 8, vspacing: int = 5):
        super().__init__(parent)
        self._items = []
        self._hspace = hspacing
        self._vspace = vspacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _do_layout(self, rect, test_only):
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x, y, line_height = area.x(), area.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + self._hspace
            if next_x - self._hspace > area.right() + 1 and line_height > 0:
                x = area.x()
                y += line_height + self._vspace
                next_x = x + hint.width() + self._hspace
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(x, y, hint.width(), hint.height()))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()

class NoteRowDelegate(QStyledItemDelegate):
    """A note row: an elided title over a quiet category · age · length line.

    Painted rather than plain-labelled so a long title elides at the column edge
    instead of being clipped mid-word, and so the shelf carries a little
    metadata without turning every row into a box. The theme still paints the
    row itself (hover, selected wash, focus), so this only draws text on top.
    Rows without a payload — the empty-list hint — keep the default painting.
    """

    ROW_HEIGHT = 50
    LINE_GAP = 2
    # Subclasses point this at their own payload role (boards reuse the paint).
    PAYLOAD_ROLE = NOTE_ROW_ROLE

    def sizeHint(self, option, index):
        if index.data(self.PAYLOAD_ROLE):
            return QSize(0, self.ROW_HEIGHT)
        return super().sizeHint(option, index)

    def paint(self, painter, option, index):
        payload = index.data(self.PAYLOAD_ROLE)
        if not payload:
            super().paint(painter, option, index)
            return
        base = QStyleOptionViewItem(option)
        self.initStyleOption(base, index)
        base.text = ""
        # NOTE: the row items are created with an empty DisplayRole (the title
        # lives in the payload + AccessibleText) because this super() call
        # re-reads the DisplayRole text into its own option copy — an item that
        # carried the title painted a SECOND copy under ours. Painting through
        # QStyle.drawControl instead was tried and re-awoke a known crash on
        # this Qt build (STATUS_STACK_BUFFER_OVERRUN in the paint pass).
        super().paint(painter, base, index)

        inner = option.rect.adjusted(11, 6, -8, -5)
        if inner.width() < 24 or inner.height() < 18:
            return
        try:
            p = theme.palette()
        except (AttributeError, KeyError, RuntimeError, TypeError):
            # A paint pass must never be the thing that crashes the window.
            return
        title_font = components._font(13, components.WEIGHT_DEMI)
        meta_font = components._font(10, components.WEIGHT_NORMAL)
        title_metrics = QFontMetrics(title_font)
        meta_metrics = QFontMetrics(meta_font)
        block = title_metrics.height() + self.LINE_GAP + meta_metrics.height()
        top = inner.top() + max(0, (inner.height() - block) // 2)

        painter.save()
        painter.setFont(title_font)
        # The wash + left rule come from the theme; the title picks up the accent
        # ink so the open note is unmistakable at a glance.
        painter.setPen(QColor(p["ACCENT_HOVER"] if _option_is_selected(option, index) else p["TEXT"]))
        painter.drawText(
            QRect(inner.left(), top, inner.width(), title_metrics.height()),
            Qt.AlignLeft | Qt.AlignVCenter,
            title_metrics.elidedText(str(payload.get("title") or ""), Qt.ElideRight, inner.width()),
        )

        meta_top = top + title_metrics.height() + self.LINE_GAP
        meta_rect = QRect(inner.left(), meta_top, inner.width(), meta_metrics.height())
        painter.setFont(meta_font)
        category = str(payload.get("category") or "")
        if category:
            painter.setPen(QColor(p["CLAY"]))
            chip = meta_metrics.elidedText(category, Qt.ElideRight, max(0, inner.width() - 20))
            painter.drawText(meta_rect, Qt.AlignLeft | Qt.AlignVCenter, chip)
            used = _text_width(meta_metrics, chip) + _text_width(meta_metrics, "  ·  ")
            rest = QRect(
                meta_rect.left() + used,
                meta_rect.top(),
                max(0, meta_rect.width() - used),
                meta_rect.height(),
            )
            if rest.width() > 12:
                painter.setPen(QColor(p["TEXT_MUTED"]))
                painter.drawText(
                    rest,
                    Qt.AlignLeft | Qt.AlignVCenter,
                    meta_metrics.elidedText(str(payload.get("meta") or ""), Qt.ElideRight, rest.width()),
                )
        else:
            painter.setPen(QColor(p["TEXT_MUTED"]))
            painter.drawText(
                meta_rect,
                Qt.AlignLeft | Qt.AlignVCenter,
                meta_metrics.elidedText(str(payload.get("meta") or ""), Qt.ElideRight, meta_rect.width()),
            )
        painter.restore()

class BoardRowDelegate(NoteRowDelegate):
    """A board row in the same vocabulary: elided title over its own counts."""

    ROW_HEIGHT = 48
    PAYLOAD_ROLE = BOARD_ROW_ROLE

class WikiLinkHighlighter(QSyntaxHighlighter):
    """Paints [[wiki-links]] in the accent color and underlines them, so the
    Obsidian-style linking is visible while writing. Pure regex over the block
    text; no per-char cost beyond the matched spans."""

    def __init__(self, document, palette_getter):
        super().__init__(document)
        self._palette_getter = palette_getter

    def highlightBlock(self, text):
        pal = self._palette_getter() or {}
        accent = QColor(pal.get("ACCENT", "#A66A2E"))
        fmt = QTextCharFormat()
        fmt.setForeground(accent)
        fmt.setFontUnderline(True)
        for match in WIKILINK_RE.finditer(text):
            self.setFormat(match.start(), match.end() - match.start(), fmt)

class PlannerDayList(QListWidget):
    """A read-only day column that supports dragging items to another day."""

    def __init__(self, owner, day_key: str, parent=None):
        super().__init__(parent)
        self._owner = owner
        self.day_key = day_key
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        # DragDrop (rather than DragOnly) is required for Qt to deliver drops
        # to another day column; dropEvent performs the persisted reschedule.
        self.setDragDropMode(self.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(self.SelectionMode.SingleSelection)

    def startDrag(self, supported_actions):
        item = self.currentItem()
        item_id = item.data(Qt.UserRole) if item is not None else ""
        if not item_id:
            return
        self._owner._planner_drag_item_id = str(item_id)
        self._owner._planner_drag_source_day = self.day_key
        try:
            super().startDrag(supported_actions)
        finally:
            self._owner._planner_drag_item_id = ""
            self._owner._planner_drag_source_day = ""

    def dragEnterEvent(self, event):
        if getattr(self._owner, "_planner_drag_item_id", ""):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if getattr(self._owner, "_planner_drag_item_id", ""):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        item_id = str(getattr(self._owner, "_planner_drag_item_id", "") or "")
        if not item_id:
            event.ignore()
            return
        if self._owner._planner_drop_item(item_id, self.day_key):
            event.acceptProposedAction()
        else:
            event.ignore()

class _CourseDialog(QDialog):
    """Create/edit form for a planner course (name, code, color, schedule, credits)."""

    def __init__(self, parent=None, course: dict | None = None):
        super().__init__(parent)
        course = course or {}
        self.setWindowTitle(f"Course - {app_version.APP_NAME}")
        layout = QVBoxLayout(self)
        layout.setSpacing(6)

        self.ed_name = QLineEdit(course.get("name", ""))
        self.ed_name.setPlaceholderText("Course name")
        self.ed_code = QLineEdit(course.get("code", ""))
        self.ed_code.setPlaceholderText("e.g. MA101")
        self.ed_schedule = QLineEdit(course.get("schedule", ""))
        self.ed_schedule.setPlaceholderText("e.g. Tue 09:00 · Room B2")
        self.ed_credits = QLineEdit(course.get("credits", ""))
        self.ed_credits.setPlaceholderText("e.g. 3")
        self.ed_color = QLineEdit(course.get("color", "#c39d63"))
        self.btn_color = QPushButton("Pick…")
        self.btn_color.clicked.connect(self._pick_color)
        color_row = QHBoxLayout()
        color_row.addWidget(self.ed_color, 1)
        color_row.addWidget(self.btn_color)
        color_holder = QWidget()
        color_holder.setLayout(color_row)

        for label_text, widget in (
            ("Name", self.ed_name),
            ("Code", self.ed_code),
            ("Schedule", self.ed_schedule),
            ("Credits", self.ed_credits),
            ("Color", color_holder),
        ):
            row = QHBoxLayout()
            label = QLabel(label_text)
            label.setMinimumWidth(70)
            row.addWidget(label)
            row.addWidget(widget, 1)
            layout.addLayout(row)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("Save")
        btn_save.clicked.connect(self.accept)
        buttons.addWidget(btn_cancel)
        buttons.addWidget(btn_save)
        layout.addLayout(buttons)

    def _pick_color(self):
        chosen = QColorDialog.getColor(
            QColor(self.ed_color.text().strip() or "#c39d63"), self, "Course color"
        )
        if chosen.isValid():
            self.ed_color.setText(chosen.name())

    def values(self) -> dict:
        return {
            "name": self.ed_name.text().strip(),
            "code": self.ed_code.text().strip(),
            "schedule": self.ed_schedule.text().strip(),
            "credits": self.ed_credits.text().strip(),
            "color": self.ed_color.text().strip() or "#c39d63",
        }

class _BlockDialog(QDialog):
    """Edit a planner time block: title, start, duration, optional course."""

    def __init__(self, parent=None, block: dict | None = None, courses: list | None = None):
        super().__init__(parent)
        block = block or {}
        courses = courses or []
        self.setWindowTitle(f"Time block - {app_version.APP_NAME}")
        layout = QVBoxLayout(self)
        layout.setSpacing(6)

        self.ed_title = QLineEdit(block.get("title", ""))
        self.ed_title.setPlaceholderText("Study block title")
        self.spin_start = QSpinBox()
        self.spin_start.setRange(0, 1439)
        self.spin_start.setValue(int(block.get("start_minutes", 540) or 0))
        self.spin_start.setSuffix(" start min")
        self.spin_duration = QSpinBox()
        self.spin_duration.setRange(5, 1440)
        self.spin_duration.setValue(int(block.get("duration_minutes", 50) or 50))
        self.spin_duration.setSuffix(" min")
        self.cmb_course = QComboBox()
        self.cmb_course.addItem("— No course —", "")
        for course in courses:
            self.cmb_course.addItem(course.get("name", ""), course.get("id", ""))
        index = self.cmb_course.findData(block.get("course_id", "") or "")
        self.cmb_course.setCurrentIndex(max(0, index))

        for label_text, widget in (
            ("Title", self.ed_title),
            ("Start", self.spin_start),
            ("Duration", self.spin_duration),
            ("Course", self.cmb_course),
        ):
            row = QHBoxLayout()
            label = QLabel(label_text)
            label.setMinimumWidth(70)
            row.addWidget(label)
            row.addWidget(widget, 1)
            layout.addLayout(row)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("Save")
        btn_save.clicked.connect(self.accept)
        buttons.addWidget(btn_cancel)
        buttons.addWidget(btn_save)
        layout.addLayout(buttons)

    def values(self) -> dict:
        return {
            "title": self.ed_title.text().strip(),
            "start_minutes": self.spin_start.value(),
            "duration_minutes": self.spin_duration.value(),
            "course_id": self.cmb_course.currentData() or "",
        }


class MeiCalendar(QCalendarWidget):
    """Calendar popup that keeps its whole grid inside its frame.

    A QDateEdit sizes its popup from sizeHint() at popup time, and the stock
    hint is measured from the widget's own metrics: under a themed stylesheet
    the grid needed more room than the frame got and the last week rendered
    half-cut. The hint below is derived from the grid's real font instead.
    """

    def sizeHint(self):
        return self._needed_size()

    def minimumSizeHint(self):
        return self._needed_size()

    def _needed_size(self):
        # NOTE: no super() calls in here. QWidget's size-hint path can re-enter
        # minimumSizeHint() through a virtual call, so minimumSizeHint ->
        # sizeHint -> super().sizeHint() was infinite recursion (a
        # RecursionError deep enough to lose stderr, and the whole app went
        # down with it). The formula below is self-contained instead.
        try:
            fm = self.fontMetrics()
        except RuntimeError:
            return QSize(260, 220)
        col_w = max(34, fm.horizontalAdvance("888") + 18)
        row_h = max(22, fm.height() + 10)
        need_w = col_w * 7 + 26  # seven day columns + frame
        need_h = row_h * 7 + 58  # weekday row + six week rows + nav bar
        return QSize(need_w, need_h)


def install_mei_calendar(date_edit, base_dir=None):
    """Give a QDateEdit the quiet calendar: Monday-first grid, weekend ink
    instead of the stock red, a bold accent today, and no cropped weeks."""
    cal = MeiCalendar()
    cal.setFirstDayOfWeek(Qt.Monday)
    cal.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
    cal.setGridVisible(False)
    try:
        # The picker is a Qt::Popup and the app-wide sheet does not reliably
        # reach it — style the calendar itself.
        cal.setStyleSheet(theme.calendar_qss(base_dir=base_dir or None))
    except Exception:
        pass
    try:
        p = theme.palette(base_dir=base_dir or None)
        weekend = QTextCharFormat()
        weekend.setForeground(QColor(p["TEXT_MUTED"]))
        today_fmt = QTextCharFormat()
        today_fmt.setForeground(QColor(p["ACCENT_HOVER"]))
        today_fmt.setFontWeight(QtGui.QFont.Weight.DemiBold)
        # Weekends: weekday text formats are the mechanism that reaches the
        # painted cells. PyQt6 dropped the QDate->format map overload of
        # setDateTextFormat, and per-date entries alone leave the stock red
        # weekend paint in place.
        cal.setWeekdayTextFormat(Qt.Saturday, weekend)
        cal.setWeekdayTextFormat(Qt.Sunday, weekend)
        cal.setDateTextFormat(QDate.currentDate(), today_fmt)
    except Exception:
        # A paint nicety must never stop the date picker from opening.
        pass
    date_edit.setCalendarWidget(cal)
