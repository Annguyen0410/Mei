"""Reusable UI building blocks shared by every Mei window.

The design language is "the quiet table": warm paper, espresso ink, hairline
rules, one serif voice for display type and a plain humanist sans for the
working interface.  These helpers compose plain Qt widgets + object names, so
all painting stays in ``theme.py`` and a page cannot invent a second design.

Two generations of helpers live here on purpose:

* ``masthead`` / ``eyebrow`` / ``rule`` / ``desk_panel`` — the editorial
  primitives used by the redesigned shell, Home, Personal Hub and AI workspace.
* ``page_header`` / ``section_header`` / ``stat_tile`` / ``empty_state`` — the
  older helpers, re-skinned in place because dozens of pages and tests call
  them with these exact signatures.
"""
from PyQt5.QtCore import QPointF, QRect, QRectF, Qt, QSize, QVariantAnimation, QEasingCurve
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from litebrowser.core.log import get_logger

_log = get_logger("components")
from PyQt5.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)


def _font(size: int, weight: int, family: str | None = None, tracking: float | None = None) -> QFont:
    font = QFont()
    font.setPixelSize(size)
    font.setWeight(
        QFont.Weight.DemiBold if int(weight) >= 60 else QFont.Weight.Normal
    )
    if family:
        font.setFamily(family)
    if tracking is not None:
        # QSS has no letter-spacing, so display type carries its tracking on the
        # font itself.  Guarded: very old Qt builds lack the scoped enum.
        try:
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, tracking)
        except (AttributeError, TypeError):
            try:
                font.setLetterSpacing(QFont.AbsoluteSpacing, tracking)
            except (AttributeError, TypeError) as exc:
                # Neither enum spelling exists on this binding; tracking is dropped.
                _log.debug("letter-spacing enums unavailable; using default tracking: %s", exc)
    return font


# Qt5 weight enums are the scoped ``QFont::Weight``; the un-scoped names aren't
# available as attributes on ``QFont`` in every PyQt build, so use the ints.
WEIGHT_NORMAL = 50
WEIGHT_DEMI = 63
WEIGHT_BOLD = 75

# Locally installed families only.  Kept next to the helpers that use them so a
# display label does not have to reach into theme.DEFAULTS at call sites.
DISPLAY_FAMILY = "Segoe UI"
UI_FAMILY = "Segoe UI"


class ResponsiveGrid(QWidget):
    """Reflow existing widgets without recreating their state or connections.

    ``single_column_below`` forces one column while the host window is narrower
    than that many pixels — the desktop cards read as a column of full-width
    cards there instead of squeezed half-width boxes.  Crossing a column
    boundary animates the cards to their new positions over 160ms (the
    "standard" motion token), so a resize feels like a reflow rather than a
    snap; reduced motion goes straight to the end state.
    """

    def __init__(
        self,
        widgets,
        *,
        minimum_width=240,
        maximum_columns=4,
        single_column_below=0,
        base_dir=None,
        parent=None,
    ):
        super().__init__(parent)
        self._widgets = list(widgets)
        self._minimum_width = minimum_width
        self._maximum_columns = maximum_columns
        self._single_column_below = int(single_column_below or 0)
        self._base_dir = base_dir
        self._columns = 0
        self._reflow_animations = []
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(12)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._reflow()

    def _column_count(self, width=None):
        width = self.width() if width is None else max(0, int(width))
        columns = max(1, min(self._maximum_columns, len(self._widgets) or 1,
                            (width + 12) // (self._minimum_width + 12)))
        below = self._single_column_below
        if below:
            window = self.window()
            window_width = window.width() if window is not None else 0
            if 0 < window_width < below:
                columns = 1
        return columns

    def _reflow(self):
        columns = self._column_count()
        if columns == self._columns:
            return
        had_columns = self._columns > 0
        old_geometries = {widget: widget.geometry() for widget in self._widgets}
        while self._grid.count():
            self._grid.takeAt(0)
        for col in range(self._maximum_columns):
            self._grid.setColumnStretch(col, 1 if col < columns else 0)
        for index, widget in enumerate(self._widgets):
            self._grid.addWidget(widget, index // columns, index % columns)
        self._columns = columns
        self.updateGeometry()
        # The grid lays out on the next event-loop pass; settle it now so the
        # animation can run from the old geometry to the real new one.
        self._grid.activate()
        # The first layout is not a reflow: nothing slid to get here.
        if had_columns:
            self._animate_reflow(old_geometries)

    def _reflow_duration(self):
        try:
            from litebrowser.core import prefs

            if prefs.reduced_motion_enabled(self._base_dir):
                return 0
            return int(prefs.motion_duration_ms(self._base_dir, "standard"))
        except Exception:
            return 0

    def _stop_reflow_animations(self):
        for animation in self._reflow_animations:
            animation.stop()
        self._reflow_animations = []

    def _animate_reflow(self, old_geometries):
        self._stop_reflow_animations()
        duration = self._reflow_duration()
        if duration <= 0:
            return
        for widget in self._widgets:
            start = old_geometries.get(widget)
            end = widget.geometry()
            if start is None or start == end or not widget.isVisible():
                continue
            animation = QVariantAnimation(widget)
            animation.setDuration(duration)
            animation.setEasingCurve(QEasingCurve.InOutQuad)
            animation.setStartValue(QRect(start))
            animation.setEndValue(QRect(end))

            def _tick(value, target=widget):
                try:
                    target.setGeometry(value)
                except RuntimeError:
                    # The card was deleted mid-flight (page swap): a dead
                    # widget in a slot must never abort the whole app.
                    pass

            animation.valueChanged.connect(_tick)
            animation.finished.connect(animation.deleteLater)
            animation.start()
            self._reflow_animations.append(animation)

    def minimumSizeHint(self):
        # Multi-column minimum hints must not prevent the resize that would
        # trigger single-column reflow inside a QScrollArea.
        hint = super().minimumSizeHint()
        return QSize(min(hint.width(), self._minimum_width), hint.height())

    def required_height(self, width: int) -> int:
        """Height this grid needs at ``width``, from its own row metrics.

        A caller that decides whether a chip row fits can ask the grid instead
        of guessing what its wrapping will do: ``sizeHint`` describes one row,
        while a narrow pane may reflow the same chips onto three.
        """
        if not self._widgets:
            return 0
        columns = self._column_count(width)
        rows = (len(self._widgets) + columns - 1) // columns
        row_height = max(widget.sizeHint().height() for widget in self._widgets)
        spacing = self._grid.spacing()
        return rows * row_height + (rows - 1) * spacing

    def resizeEvent(self, event):
        # A resize re-owns every card's geometry: stop any reflow flight first,
        # or the animation keeps writing the pre-resize positions over the
        # fresh layout and the grid settles with crushed columns.
        self._stop_reflow_animations()
        super().resizeEvent(event)
        self._reflow()


def rule(strong: bool = False) -> QFrame:
    """A hairline separator. Rules — not boxes — divide this interface."""
    line = QFrame()
    line.setObjectName("MastheadRule" if strong else "QuietRule")
    line.setFixedHeight(1)
    line.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return line


def eyebrow(text: str) -> QLabel:
    """The small clay mark above a title (a section, a date, a category)."""
    label = QLabel(str(text).upper())
    label.setObjectName("Eyebrow")
    label.setFont(_font(9, WEIGHT_BOLD, UI_FAMILY, 1.1))
    label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
    return label


def display_title(text: str, size: int = 31) -> QLabel:
    """The page's serif voice. Used once per surface, not on every heading."""
    label = QLabel(text)
    label.setObjectName("DisplayTitle")
    label.setWordWrap(True)
    label.setFont(_font(size, WEIGHT_DEMI, DISPLAY_FAMILY))
    return label


def masthead(kicker: str, title: str, deck: str = "", trailing: QWidget | None = None) -> QWidget:
    """The editorial opening of a page: mark, serif title, deck, hairline rule.

    Deliberately asymmetric and unboxed — it is the page speaking, not a card
    pretending to be a title bar.
    """
    head = QWidget()
    head.setObjectName("Masthead")
    head.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    outer = QVBoxLayout(head)
    outer.setContentsMargins(2, 2, 2, 0)
    outer.setSpacing(8)

    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(16)
    text_col = QVBoxLayout()
    text_col.setContentsMargins(0, 0, 0, 0)
    text_col.setSpacing(5)
    if kicker:
        mark = eyebrow(kicker)
        text_col.addWidget(mark)
    title_lbl = display_title(title)
    text_col.addWidget(title_lbl)
    deck_lbl = None
    if deck:
        deck_lbl = QLabel(deck)
        deck_lbl.setObjectName("DisplayDeck")
        deck_lbl.setWordWrap(True)
        deck_lbl.setFont(_font(12, WEIGHT_NORMAL))
        text_col.addWidget(deck_lbl)
    row.addLayout(text_col, 1)
    if trailing is not None:
        row.addWidget(trailing, 0, Qt.AlignTop)
    outer.addLayout(row)

    divider = QFrame()
    divider.setObjectName("MastheadRule")
    divider.setFixedHeight(1)
    outer.addWidget(divider)
    head._masthead_title = title_lbl
    head._masthead_deck = deck_lbl
    head._masthead_rule = divider
    return head


def page_header(
    title: str = "",
    subtitle: str = "",
    kicker: str = "",
    trailing: QWidget | None = None,
) -> QWidget:
    """The editorial opening of every workspace page.

    One clay kicker, one serif title, one quiet deck, and a hairline rule.
    Deliberately unboxed and without a decorative glyph: the page speaks for
    itself instead of wearing a badge on every header.
    """
    header = QWidget()
    header.setObjectName("PageHeader")
    header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    layout = QVBoxLayout(header)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)

    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(16)

    text_col = QVBoxLayout()
    text_col.setContentsMargins(0, 0, 0, 0)
    text_col.setSpacing(4)
    if kicker:
        text_col.addWidget(eyebrow(kicker))
    lbl_title = QLabel(title)
    lbl_title.setObjectName("PageTitle")
    lbl_title.setWordWrap(True)
    lbl_title.setFont(_font(26, WEIGHT_DEMI, DISPLAY_FAMILY))
    text_col.addWidget(lbl_title)
    lbl_sub = None
    if subtitle:
        lbl_sub = QLabel(subtitle)
        lbl_sub.setObjectName("PageSubtitle")
        lbl_sub.setWordWrap(True)
        lbl_sub.setFont(_font(12, WEIGHT_NORMAL))
        text_col.addWidget(lbl_sub)
    row.addLayout(text_col, 1)
    if trailing is not None:
        row.addWidget(trailing, 0, Qt.AlignBottom)
    layout.addLayout(row)

    divider = rule(strong=False)
    divider.setObjectName("PageRule")
    layout.addWidget(divider)
    header._cafe_page_title = lbl_title
    header._cafe_page_subtitle = lbl_sub
    header._cafe_page_glyph = None
    header._masthead_title = lbl_title
    header._masthead_deck = lbl_sub
    header._masthead_rule = divider
    return header


def stat_tile(value: str = "0", label: str = "") -> QFrame:
    """One fact in an inline strip: a numeral followed by its quiet caption.

    The strip is a single hairline-ruled line of facts, not four cards of
    oversized numbers (the dashboard habit the quiet table avoids).
    """
    card = QFrame()
    card.setObjectName("StatTile")
    card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
    layout = QHBoxLayout(card)
    layout.setContentsMargins(0, 5, 0, 5)
    layout.setSpacing(6)
    layout.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

    value_lbl = QLabel(value)
    value_lbl.setObjectName("StatValue")
    value_lbl.setFont(_font(18, WEIGHT_DEMI, DISPLAY_FAMILY))
    value_lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    layout.addWidget(value_lbl)

    label_lbl = QLabel(label)
    label_lbl.setObjectName("StatLabel")
    label_lbl.setFont(_font(11, WEIGHT_NORMAL))
    label_lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    layout.addWidget(label_lbl)

    card._value = value_lbl
    card._label = label_lbl
    return card


def stat_row(tiles) -> QWidget:
    """A single inline strip of stats (tiles: list of QFrame from stat_tile)."""
    wrap = QWidget()
    wrap.setObjectName("StatRow")
    row = QHBoxLayout(wrap)
    row.setContentsMargins(0, 2, 0, 2)
    row.setSpacing(26)
    for tile in tiles:
        row.addWidget(tile, 0, Qt.AlignLeft | Qt.AlignVCenter)
    row.addStretch(1)
    return wrap


def section_header(title: str, subtitle: str = "", action: QPushButton | None = None, kicker: str = "") -> QWidget:
    """A section title row with an optional trailing action.

    A section is a heading on the paper, not a mini card header: no background,
    no outline, one tight baseline.
    """
    row = QWidget()
    row.setObjectName("SectionHeaderRow")
    row.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(2, 4, 2, 2)
    layout.setSpacing(8)

    text_col = QVBoxLayout()
    text_col.setContentsMargins(0, 0, 0, 0)
    text_col.setSpacing(1)
    if kicker:
        text_col.addWidget(eyebrow(kicker))
    lbl = QLabel(title)
    lbl.setObjectName("SectionTitle")
    lbl.setWordWrap(True)
    lbl.setFont(_font(12, WEIGHT_DEMI))
    text_col.addWidget(lbl)
    sub = None
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("MutedLabel")
        # Wrap instead of forcing the row to a full-text minimum width: in
        # narrow columns an un-wrapped subtitle made whole cards (and the
        # dashboards around them) overflow their viewport.
        sub.setWordWrap(True)
        text_col.addWidget(sub)
    layout.addLayout(text_col, 1)
    row._subtitle = sub
    if action is not None:
        layout.addWidget(action, 0, Qt.AlignVCenter)
    return row


def illustration(kind: str = "page", width: int = 64) -> QPixmap:
    """A small line drawing for an empty surface, painted from theme tokens.

    Empty panels used to be a lone muted sentence floating in a large tinted
    rectangle.  A quiet mark gives the surface intent without shipping an asset
    or inventing a second visual language: every stroke comes from the active
    palette, so it follows theme and accent like the rest of the chrome.
    Static on purpose — motion belongs to state changes, not decoration.
    """
    from litebrowser.ui import theme

    palette = theme.palette()
    width = max(24, int(width))
    height = max(20, int(width * 0.72))
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    w, h = float(width), float(height)
    stroke = max(1.4, width / 46.0)
    line = QPen(QColor(palette["RULE_STRONG"]), stroke)
    line.setCapStyle(Qt.RoundCap)
    line.setJoinStyle(Qt.RoundJoin)
    mark = QPen(QColor(palette["ACCENT"]), stroke)
    mark.setCapStyle(Qt.RoundCap)
    faint = QPen(QColor(palette["BORDER_SOFT"]), max(1.2, width / 54.0))
    faint.setCapStyle(Qt.RoundCap)
    kind = (kind or "page").lower()

    if kind == "cup":
        painter.setPen(line)
        cup = QPainterPath()
        cup.moveTo(w * 0.26, h * 0.36)
        cup.lineTo(w * 0.72, h * 0.36)
        cup.lineTo(w * 0.66, h * 0.66)
        cup.quadTo(w * 0.49, h * 0.74, w * 0.32, h * 0.66)
        cup.closeSubpath()
        painter.drawPath(cup)
        painter.drawArc(QRectF(w * 0.68, h * 0.42, w * 0.18, h * 0.16), -70 * 16, 230 * 16)
        painter.setPen(faint)
        painter.drawEllipse(QRectF(w * 0.24, h * 0.74, w * 0.52, h * 0.07))
        painter.setPen(mark)
        for x in (0.40, 0.56):
            steam = QPainterPath()
            steam.moveTo(w * x, h * 0.30)
            steam.cubicTo(w * (x + 0.05), h * 0.24, w * (x - 0.05), h * 0.17, w * x, h * 0.11)
            painter.drawPath(steam)
    elif kind == "shelf":
        painter.setPen(faint)
        painter.drawLine(QPointF(w * 0.14, h * 0.64), QPointF(w * 0.86, h * 0.64))
        painter.drawLine(QPointF(w * 0.14, h * 0.80), QPointF(w * 0.86, h * 0.80))
        for left, top, book_w in ((0.22, 0.34, 0.10), (0.35, 0.26, 0.085), (0.47, 0.30, 0.075)):
            painter.setPen(line)
            painter.drawRoundedRect(QRectF(w * left, h * top, w * book_w, h * 0.64 - h * top), 2, 2)
        painter.setPen(mark)
        painter.drawRoundedRect(QRectF(w * 0.58, h * 0.40, w * 0.075, h * 0.24), 2, 2)
    elif kind == "folder":
        painter.setPen(line)
        folder = QPainterPath()
        folder.moveTo(w * 0.18, h * 0.32)
        folder.lineTo(w * 0.42, h * 0.32)
        folder.lineTo(w * 0.47, h * 0.40)
        folder.lineTo(w * 0.82, h * 0.40)
        folder.lineTo(w * 0.82, h * 0.80)
        folder.lineTo(w * 0.18, h * 0.80)
        folder.closeSubpath()
        painter.drawPath(folder)
        painter.setPen(faint)
        painter.drawLine(QPointF(w * 0.27, h * 0.57), QPointF(w * 0.73, h * 0.57))
    elif kind == "clock":
        painter.setPen(line)
        painter.drawEllipse(QRectF(w * 0.22, h * 0.10, w * 0.56, w * 0.56))
        painter.setPen(mark)
        painter.drawLine(QPointF(w * 0.50, h * 0.38), QPointF(w * 0.50, h * 0.24))
        painter.drawLine(QPointF(w * 0.50, h * 0.38), QPointF(w * 0.62, h * 0.45))
    elif kind == "spark":
        painter.setPen(mark)
        painter.drawLine(QPointF(w * 0.50, h * 0.12), QPointF(w * 0.50, h * 0.40))
        painter.drawLine(QPointF(w * 0.50, h * 0.52), QPointF(w * 0.50, h * 0.80))
        painter.drawLine(QPointF(w * 0.30, h * 0.46), QPointF(w * 0.70, h * 0.46))
    elif kind == "task":
        painter.setPen(line)
        painter.drawEllipse(QRectF(w * 0.24, h * 0.22, w * 0.28, w * 0.28))
        painter.setPen(mark)
        tick = QPainterPath()
        tick.moveTo(w * 0.31, h * 0.37)
        tick.lineTo(w * 0.36, h * 0.43)
        tick.lineTo(w * 0.46, h * 0.31)
        painter.drawPath(tick)
        painter.setPen(faint)
        painter.drawLine(QPointF(w * 0.58, h * 0.34), QPointF(w * 0.82, h * 0.34))
        painter.drawLine(QPointF(w * 0.58, h * 0.48), QPointF(w * 0.74, h * 0.48))
        painter.setPen(line)
        painter.drawEllipse(QRectF(w * 0.24, h * 0.62, w * 0.28, w * 0.28))
        painter.setPen(faint)
        painter.drawLine(QPointF(w * 0.58, h * 0.72), QPointF(w * 0.80, h * 0.72))
    elif kind == "cards":
        painter.setPen(faint)
        painter.drawRoundedRect(QRectF(w * 0.28, h * 0.18, w * 0.46, h * 0.58), 4, 4)
        painter.setPen(line)
        painter.drawRoundedRect(QRectF(w * 0.22, h * 0.26, w * 0.46, h * 0.58), 4, 4)
        painter.setPen(mark)
        painter.drawLine(QPointF(w * 0.31, h * 0.44), QPointF(w * 0.55, h * 0.44))
        painter.setPen(faint)
        painter.drawLine(QPointF(w * 0.31, h * 0.56), QPointF(w * 0.48, h * 0.56))
    elif kind == "window":
        painter.setPen(line)
        painter.drawRoundedRect(QRectF(w * 0.14, h * 0.18, w * 0.72, h * 0.60), 4, 4)
        painter.setPen(faint)
        painter.drawLine(QPointF(w * 0.14, h * 0.36), QPointF(w * 0.86, h * 0.36))
        painter.setPen(mark)
        for x in (0.22, 0.28, 0.34):
            painter.drawEllipse(QRectF(w * x, h * 0.25, w * 0.035, w * 0.035))
        painter.setPen(faint)
        painter.drawLine(QPointF(w * 0.24, h * 0.50), QPointF(w * 0.50, h * 0.50))
        painter.drawLine(QPointF(w * 0.24, h * 0.62), QPointF(w * 0.66, h * 0.62))
    elif kind == "search":
        painter.setPen(line)
        painter.drawEllipse(QRectF(w * 0.22, h * 0.16, w * 0.40, w * 0.40))
        painter.setPen(mark)
        painter.drawLine(QPointF(w * 0.56, h * 0.50), QPointF(w * 0.76, h * 0.70))
    else:  # a sheet of paper, the default mark
        painter.setPen(line)
        sheet = QPainterPath()
        sheet.moveTo(w * 0.26, h * 0.12)
        sheet.lineTo(w * 0.62, h * 0.12)
        sheet.lineTo(w * 0.74, h * 0.27)
        sheet.lineTo(w * 0.74, h * 0.88)
        sheet.lineTo(w * 0.26, h * 0.88)
        sheet.closeSubpath()
        painter.drawPath(sheet)
        painter.setPen(mark)
        painter.drawLine(QPointF(w * 0.62, h * 0.12), QPointF(w * 0.62, h * 0.27))
        painter.drawLine(QPointF(w * 0.62, h * 0.27), QPointF(w * 0.74, h * 0.27))
        painter.setPen(faint)
        for y in (0.46, 0.58, 0.70):
            painter.drawLine(QPointF(w * 0.34, h * y), QPointF(w * 0.66, h * y))
    painter.end()
    return pixmap


def empty_state(
    text: str,
    hint: str = "",
    action=None,
    kind: str = "page",
    compact: bool = False,
) -> QFrame:
    """A designed empty surface: a quiet mark, one sentence, one optional verb.

    ``action`` is a ready-made button (the caller owns its behaviour), so this
    helper never invents a route.  The historical two-argument calls keep
    working, and ``_empty_title`` / ``_empty_hint`` stay available because pages
    rewrite them in place when the empty state's reason changes.
    """
    card = QFrame()
    card.setObjectName("EmptyState")
    if compact:
        card.setProperty("compact", True)

    art = QLabel()
    art.setObjectName("EmptyArt")
    art.setPixmap(illustration(kind, 38 if compact else 66))
    art.setAlignment(Qt.AlignCenter)

    title = QLabel(text)
    title.setObjectName("EmptyTitle")
    title.setWordWrap(True)

    sub = QLabel(hint) if hint else None
    if sub is not None:
        sub.setObjectName("EmptyHint")
        sub.setWordWrap(True)

    if compact:
        layout = QHBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(10)
        layout.addWidget(art, 0, Qt.AlignVCenter)
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        # Without the stretches the column's spare height is split between the
        # two labels (a rail grew a gap between icon and sentence), and with one
        # only the pair hugged the top while the mark stayed centred.
        text_col.addStretch(1)
        text_col.addWidget(title)
        if sub is not None:
            text_col.addWidget(sub)
        text_col.addStretch(1)
        layout.addLayout(text_col, 1)
        if action is not None:
            layout.addWidget(action, 0, Qt.AlignVCenter)
        title.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        if sub is not None:
            sub.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    else:
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(7)
        # No AlignCenter on the layout itself: it pins the labels to their
        # one-line sizeHint width, where wrapped titles clip inside the card.
        # The labels expand to the card and centre their own text instead.
        layout.addWidget(art, 0, Qt.AlignHCenter)
        layout.addWidget(title)
        if sub is not None:
            layout.addWidget(sub)
        if action is not None:
            layout.addWidget(action, 0, Qt.AlignHCenter)
        title.setAlignment(Qt.AlignHCenter)
        if sub is not None:
            sub.setAlignment(Qt.AlignHCenter)

    card._empty_title = title
    card._empty_hint = sub
    card._empty_art = art
    return card


def hint_list_item(text: str, glyph: str = "") -> object:
    """A non-interactive placeholder row for empty lists, tinted with the
    active theme's muted color (plain addItem rows ignored the theme)."""
    from litebrowser.ui import theme

    item = QListWidgetItem(f"{glyph}  {text}" if glyph else text)
    item.setFlags(Qt.NoItemFlags)
    item.setData(LEDGER_SUBTLE_ROLE, True)
    try:
        p = theme.palette()
        item.setForeground(QColor(p["TEXT_MUTED"]))
        font = item.font()
        font.setItalic(True)
        item.setFont(font)
    except Exception as exc:  # noqa: BLE001  styling a hint row is cosmetic
        _log.debug("could not style the hint list item: %s", exc)
    return item


def nav_button(label: str, glyph: str = "◆", tooltip: str = "") -> QPushButton:
    """A wayfinding button for the navigation spine.

    The glyph sits in a fixed column so every label starts on one vertical line
    — the difference between a bookshelf and a pile of buttons.
    """
    button = QPushButton(f"{glyph}   {label}")
    button.setObjectName("NavButton")
    button.setCheckable(True)
    button.setToolTip(tooltip or label)
    button.setAccessibleName(label)
    button.setProperty("navGlyph", glyph)
    button.setProperty("navLabel", label)
    button.setCursor(Qt.PointingHandCursor)
    return button


def action_tile(glyph: str, label: str, hint: str = "") -> QPushButton:
    """A compact launcher entry: name on the left, a quiet hint underneath.

    The old glyph-above-label tile read as a feature-menu icon grid; an empty
    ``glyph`` drops the mark instead of leaving a blank line above the name.
    """
    button = QPushButton()
    button.setObjectName("ActionTile")
    button.setAccessibleName(label)
    button.setAccessibleDescription(hint)
    button.setToolTip(hint or label)
    layout = QVBoxLayout(button)
    layout.setContentsMargins(12, 8, 12, 8)
    layout.setSpacing(1)
    layout.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    head = QHBoxLayout()
    head.setContentsMargins(0, 0, 0, 0)
    head.setSpacing(6)
    if glyph:
        g = QLabel(glyph)
        g.setObjectName("ActionGlyph")
        g.setAlignment(Qt.AlignCenter)
        head.addWidget(g, 0, Qt.AlignVCenter)
    lbl = QLabel(label)
    lbl.setObjectName("ActionLabel")
    lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    head.addWidget(lbl, 1)
    layout.addLayout(head)
    if hint:
        h = QLabel(hint)
        h.setObjectName("ActionHint")
        h.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        h.setWordWrap(True)
        layout.addWidget(h)
    for child in button.findChildren(QLabel):
        child.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        child.setProperty("decorative", True)
    button._label = lbl
    return button


def chip(text: str, checkable: bool = True, checked: bool | None = None) -> QPushButton:
    """A small pill/chip button, optionally checkable, used as filter toggles."""
    button = QPushButton(text)
    button.setObjectName("Chip")
    if checkable:
        button.setCheckable(True)
        if checked is not None:
            button.setChecked(checked)
    return button


def badge(text: str, kind: str = "plain") -> QLabel:
    """A small status badge with an accent variant."""
    lbl = QLabel(text)
    lbl.setObjectName("BadgeAccent" if kind == "accent" else "Badge")
    return lbl


# Roles read by LedgerRowDelegate (Library, History, and any section ledger
# that wants the same quiet table row).
LEDGER_KIND_ROLE = Qt.UserRole + 1
LEDGER_TITLE_ROLE = Qt.UserRole + 2
LEDGER_DETAIL_ROLE = Qt.UserRole + 3
LEDGER_META_ROLE = Qt.UserRole + 4
LEDGER_HEADER_ROLE = Qt.UserRole + 5
LEDGER_SUBTLE_ROLE = Qt.UserRole + 6


def _ledger_selected(option, index) -> bool:
    """Read selection through the view model (see personal_widgets note:
    Qt flag arithmetic on option.state crashed this Qt build)."""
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


class LedgerRowDelegate(QStyledItemDelegate):
    """A row in a section ledger: kind mark, title, quiet detail, right meta.

    The columns are painted so rows read like a printed index rather than a
    toolbar of raw typed strings. Kind labels and day/section headers are set
    in small clay capitals; titles use the working sans; details and meta stay
    muted. No card, no zebra slab — just a hairline of rhythm.
    """

    ROW_HEIGHT = 42
    ROW_HEIGHT_DETAIL = 50
    HEADER_HEIGHT = 36
    KIND_WIDTH = 94

    def __init__(self, parent=None, base_dir=None):
        super().__init__(parent)
        self._base_dir = base_dir

    def sizeHint(self, option, index):
        if index.data(LEDGER_HEADER_ROLE):
            return QSize(0, self.HEADER_HEIGHT)
        if index.data(LEDGER_SUBTLE_ROLE):
            return QSize(0, 34)
        hint = index.data(Qt.SizeHintRole)
        if isinstance(hint, QSize) and hint.height() > 0:
            return QSize(0, hint.height())
        detail = str(index.data(LEDGER_DETAIL_ROLE) or "")
        return QSize(0, self.ROW_HEIGHT_DETAIL if detail else self.ROW_HEIGHT)

    def paint(self, painter, option, index):
        from litebrowser.ui import theme

        try:
            p = theme.palette(base_dir=self._base_dir)
        except (AttributeError, KeyError, RuntimeError, TypeError):
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRect(option.rect)

        if index.data(LEDGER_HEADER_ROLE):
            text = str(index.data(Qt.DisplayRole) or "").upper()
            font = _font(9, WEIGHT_BOLD, UI_FAMILY, 1.2)
            painter.setFont(font)
            metrics = QFontMetrics(font)
            painter.setPen(QColor(p["CLAY"]))
            label = metrics.elidedText(text, Qt.ElideRight, max(40, rect.width() - 48))
            used = metrics.horizontalAdvance(label)
            y = rect.top() + max(0, (rect.height() - metrics.height()) // 2)
            painter.drawText(QRect(rect.left() + 10, y, used + 2, metrics.height()), Qt.AlignLeft | Qt.AlignVCenter, label)
            line_y = y + metrics.height() // 2
            painter.setPen(QPen(QColor(p["RULE"]), 1))
            painter.drawLine(rect.left() + 10 + used + 12, line_y, rect.right() - 8, line_y)
            painter.restore()
            return

        if index.data(LEDGER_SUBTLE_ROLE):
            text = str(index.data(Qt.DisplayRole) or "")
            font = _font(11, WEIGHT_NORMAL)
            font.setItalic(True)
            painter.setFont(font)
            metrics = QFontMetrics(font)
            painter.setPen(QColor(p["TEXT_MUTED"]))
            painter.drawText(
                rect.adjusted(12, 0, -12, 0),
                Qt.AlignLeft | Qt.AlignVCenter,
                metrics.elidedText(text, Qt.ElideRight, max(20, rect.width() - 24)),
            )
            painter.restore()
            return

        inner = rect.adjusted(8, 2, -8, -2)
        selected = _ledger_selected(option, index)
        if selected:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(p["ACCENT_WASH"]))
            painter.drawRoundedRect(inner, 6, 6)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(p["ACCENT"]))
            painter.drawRoundedRect(QRect(inner.left(), inner.top() + 6, 2, max(0, inner.height() - 12)), 1, 1)

        kind = str(index.data(LEDGER_KIND_ROLE) or "").upper()
        title = str(index.data(LEDGER_TITLE_ROLE) or index.data(Qt.DisplayRole) or "")
        detail = str(index.data(LEDGER_DETAIL_ROLE) or "")
        meta = str(index.data(LEDGER_META_ROLE) or "")

        left = inner.left() + 7
        kind_font = _font(9, WEIGHT_BOLD, UI_FAMILY, 1.1)
        kind_metrics = QFontMetrics(kind_font)
        title_font = _font(13, WEIGHT_DEMI)
        title_metrics = QFontMetrics(title_font)
        detail_font = _font(11, WEIGHT_NORMAL)
        detail_metrics = QFontMetrics(detail_font)
        meta_font = _font(10, WEIGHT_NORMAL)
        meta_metrics = QFontMetrics(meta_font)

        title_x = left
        if kind:
            painter.setFont(kind_font)
            painter.setPen(QColor(p["CLAY"]))
            painter.drawText(
                QRect(left, inner.top(), self.KIND_WIDTH - 8, inner.height()),
                Qt.AlignLeft | Qt.AlignVCenter,
                kind_metrics.elidedText(kind, Qt.ElideRight, self.KIND_WIDTH - 12),
            )
            title_x = left + self.KIND_WIDTH

        meta_w = 0
        if meta:
            meta_text = meta_metrics.elidedText(meta, Qt.ElideRight, 120)
            meta_w = meta_metrics.horizontalAdvance(meta_text) + 10
            painter.setFont(meta_font)
            painter.setPen(QColor(p["TEXT_MUTED"]))
            painter.drawText(
                QRect(inner.right() - meta_w, inner.top(), meta_w, inner.height()),
                Qt.AlignRight | Qt.AlignVCenter,
                meta_text,
            )

        title_w = max(24, inner.right() - meta_w - title_x - 4)
        if detail:
            block = title_metrics.height() + 1 + detail_metrics.height()
            top = inner.top() + max(0, (inner.height() - block) // 2)
            title_rect = QRect(title_x, top, title_w, title_metrics.height())
            detail_top = top + title_metrics.height() + 1
            detail_rect = QRect(title_x, detail_top, title_w, detail_metrics.height())
            painter.setFont(title_font)
            painter.setPen(QColor(p["TEXT"]))
            painter.drawText(
                title_rect,
                Qt.AlignLeft | Qt.AlignVCenter,
                title_metrics.elidedText(title, Qt.ElideRight, title_w),
            )
            painter.setFont(detail_font)
            painter.setPen(QColor(p["TEXT_MUTED"]))
            painter.drawText(
                detail_rect,
                Qt.AlignLeft | Qt.AlignVCenter,
                detail_metrics.elidedText(detail, Qt.ElideRight, title_w),
            )
        else:
            painter.setFont(title_font)
            painter.setPen(QColor(p["TEXT"]))
            painter.drawText(
                QRect(title_x, inner.top(), title_w, inner.height()),
                Qt.AlignLeft | Qt.AlignVCenter,
                title_metrics.elidedText(title, Qt.ElideRight, title_w),
            )
        painter.restore()


class StorageHealthBanner(QFrame):
    """One reusable warning for stores that are unavailable, not empty.

    A page must not make a corrupt task or note store look like a deliberately
    empty collection.  The banner names the affected stores, states that the
    original bytes were preserved, and routes the user to the recovery surface.
    Healthy profiles hide it entirely.
    """

    def __init__(self, shell, parent=None):
        super().__init__(parent)
        self.shell = shell
        self.setObjectName("StorageHealthBanner")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)
        self.label = QLabel("")
        self.label.setWordWrap(True)
        self.label.setObjectName("StorageHealthBannerText")
        layout.addWidget(self.label, 1)
        self.button = QPushButton("Open Data Management…")
        self.button.setObjectName("QuietButton")
        self.button.setToolTip("Review unavailable stores, quarantine copies and restore options")
        self.button.clicked.connect(self._open_recovery)
        layout.addWidget(self.button, 0)
        self.hide()
        self.refresh()

    def refresh(self):
        base_dir = str(getattr(self.shell, "profile_dir", "") or "")
        if not base_dir:
            self.hide()
            return
        try:
            from litebrowser.core import storage_health

            summary = storage_health.health_summary(base_dir)
        except Exception:
            self.hide()
            return
        unavailable = list(summary.get("unavailable") or [])
        if not unavailable:
            self.hide()
            return
        names = ", ".join(str(row.get("name") or "store") for row in unavailable[:4])
        if len(unavailable) > 4:
            names += f" and {len(unavailable) - 4} more"
        self.label.setText(
            f"Some saved data is unavailable ({names}). Mei has preserved the original "
            "files instead of showing them as empty; open Data Management to inspect "
            "the quarantine copies or restore a verified backup."
        )
        self.show()

    def _open_recovery(self):
        from litebrowser.ui import dialogs

        try:
            dialogs.show_data_management(self.shell)
        finally:
            self.refresh()


class PageStoreNotice(QFrame):
    """Page-local warning for stores whose empty state would otherwise mislead.

    The shell banner is global; this compact notice keeps the distinction
    visible inside the affected page, including when the page is embedded in a
    layout where the shell banner is outside the user's current scroll area.
    """

    def __init__(self, shell, stores, parent=None, paths=()):
        super().__init__(parent)
        self.shell = shell
        self._stores = frozenset(stores)
        self._paths = tuple(str(path) for path in paths)
        self._rows: list[dict] = []
        self.setObjectName("StorageHealthBanner")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 7, 12, 7)
        layout.setSpacing(10)
        self.label = QLabel("")
        self.label.setWordWrap(True)
        self.label.setObjectName("StorageHealthBannerText")
        layout.addWidget(self.label, 1)
        button = QPushButton("Recovery")
        button.setObjectName("QuietButton")
        button.clicked.connect(self._open_recovery)
        layout.addWidget(button, 0)
        self.hide()
        self.refresh()

    def refresh(self):
        base_dir = str(getattr(self.shell, "profile_dir", "") or "")
        if not base_dir:
            self._rows = []
            self.hide()
            return
        try:
            from litebrowser.core import storage_health

            rows = [
                row
                for row in storage_health.store_health(base_dir)
                if not row.get("available") and row.get("name") in self._stores
            ]
            import os

            for relative in self._paths:
                checked = storage_health.read_json_checked(
                    os.path.join(base_dir, relative), (dict, list)
                )
                if not checked.ok and checked.status != "missing":
                    rows.append(
                        {
                            "name": relative,
                            "status": checked.status,
                            "detail": checked.detail,
                        }
                    )
        except Exception:
            self._rows = []
            self.hide()
            return
        self._rows = rows
        if not rows:
            self.hide()
            return
        names = ", ".join(str(row.get("name") or "store") for row in rows[:4])
        if len(rows) > 4:
            names += f" and {len(rows) - 4} more"
        self.label.setText(
            f"This page cannot display {names}. The original files are preserved; "
            "an empty list here is not a real empty result."
        )
        self.show()

    def has_unavailable(self) -> bool:
        """True when this page must not present an empty collection as real."""
        return bool(self._rows)

    def _open_recovery(self):
        from litebrowser.ui import dialogs

        try:
            dialogs.show_data_management(self.shell)
        finally:
            self.refresh()
