"""Personal-space extraction (was 2900+ lines).

FocusHeatmap paints a 12-week daily streak ribbon with a month date-axis;
ReviewMixin owns the flashcard review page (queue, flip, SM-2 grading,
keyboard shortcuts). They only touch attributes PersonalWindow already owns
(base_dir, nav_buttons, _flash).
"""

from PyQt5.QtCore import QRectF, QSize, Qt, QTimer
from PyQt5.QtGui import QColor, QFontMetrics, QPainter, QPen
from PyQt5.QtWidgets import QToolTip, QWidget

from litebrowser.services import focus_service
from litebrowser.ui import theme

_DAYS = 12 * 7  # twelve weeks, one cell per day, oldest → today
_DAY_GAP = 3  # px between neighbouring days
_WEEK_GAP = 9  # extra px between week blocks (a readable weekly rhythm)
_CELL_MIN = 6
_CELL_MAX = 16
_MARGIN = 18  # horizontal padding around the strip
_TITLE_BASE = 17  # baseline of the streak headline
_AXIS_BASE = 44  # baseline of the month date-axis labels
_STRIP_TOP = 54  # top of the row of day cells
_BOTTOM_BASE_PAD = 8  # gap between the strip and the bottom row
_BOTTOM_BASE = 16  # height of the caption/legend row
_SWATCH = 8  # legend swatch size
_RADIUS = 3  # cell corner radius


class FocusHeatmap(QWidget):
    """Horizontal daily-activity ribbon from focus_sessions.json.

    One rounded cell per calendar day (oldest on the left, today on the
    right), laid out as a quiet twelve-week ribbon: week blocks separated so
    the rhythm reads at a glance. A month date-axis sits above the strip,
    "today" is drawn with a thin accent outline, and the bottom row carries
    the date on the left and the less/more legend on the right — nothing
    overlaps anything. Intensity follows minutes focused; the math lives in
    focus_service.compute_daily_minutes / compute_streaks so this view and
    the dashboard can never disagree.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._minutes = {}  # day-key -> minutes
        self._streak = 0
        self._longest = 0
        self._base_dir = ""
        self._tokens = None
        # Gentle arrival: cells rise in left-to-right and the "today" ring
        # breathes once on refresh. Runs for ~0.9 s, then the timer stops so
        # the widget costs nothing while idle; Reduced motion skips it.
        self._reveal_t = 1.0
        self._pulse_t = 1.0
        self._anim_timer = None
        self._anim_started = 0.0
        self.setToolTip("Focus minutes per day — keep the chain alive")
        self.setMinimumHeight(self._content_height(_CELL_MIN))

    def _resolve_palette(self, base_dir: str) -> dict:
        """Theme tokens for the profile hosting this widget.

        The dashboard re-polishes with the profile's *effective* theme (auto
        day/night included) and accent, so painting must follow the same
        resolution. ``theme.palette`` now does exactly that for the profile the
        caller names — this used to re-derive it here because palette() only
        read the stored default profile, and a light panel ended up inside a
        dark dashboard.
        """
        try:
            return theme.palette(base_dir=base_dir or None)
        except Exception:
            return theme.palette()

    def refresh(self, base_dir: str):
        self._base_dir = base_dir or ""
        self._tokens = self._resolve_palette(self._base_dir)
        sessions = focus_service.focus_journal(self._base_dir, limit=200)
        self._minutes = focus_service.compute_daily_minutes(sessions)
        self._streak, self._longest = focus_service.compute_streaks(self._minutes)
        self._start_entrance()
        self.update()

    def _start_entrance(self):
        import time

        from litebrowser.ui import motion

        self._reveal_t = 1.0
        self._pulse_t = 1.0
        if self._anim_timer is not None:
            self._anim_timer.stop()
        if not motion.allowed(self._base_dir) or not self.isVisible():
            return
        self._reveal_t = 0.0
        self._pulse_t = 0.0
        self._anim_started = time.monotonic()
        if self._anim_timer is None:
            self._anim_timer = QTimer(self)
            self._anim_timer.setInterval(16)
            self._anim_timer.timeout.connect(self._tick_entrance)
        self._anim_timer.start()

    def _tick_entrance(self):
        import time

        elapsed = time.monotonic() - getattr(self, "_anim_started", time.monotonic())
        # Ribbon sweep 0.55 s, ring breath 0.95 s.
        self._reveal_t = min(1.0, elapsed / 0.55)
        self._pulse_t = min(1.0, elapsed / 0.95)
        if self._reveal_t >= 1.0 and self._pulse_t >= 1.0:
            if self._anim_timer is not None:
                self._anim_timer.stop()
        self.update()

    # -- sizing --------------------------------------------------------
    def _cell_size(self, width: int) -> int:
        separators = (_DAYS // 7 - 1) * _WEEK_GAP
        available = max(1, int(width) - 2 * _MARGIN - (_DAYS - 1) * _DAY_GAP - separators)
        return max(_CELL_MIN, min(_CELL_MAX, available // _DAYS))

    def _content_height(self, cell: int) -> int:
        return _STRIP_TOP + cell + _BOTTOM_BASE_PAD + _BOTTOM_BASE + 8

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width: int):
        return self._content_height(self._cell_size(width))

    def sizeHint(self):
        return QSize(560, self._content_height(_CELL_MAX))

    # -- painting ------------------------------------------------------
    def paintEvent(self, _event):
        import datetime as _dt

        painter = QPainter(self)
        p = self._tokens if isinstance(self._tokens, dict) else theme.palette()
        painter.fillRect(self.rect(), QColor(p["CARD_BG"]))

        cell = self._cell_size(self.width())
        today = _dt.date.today()

        # Column x positions; week blocks separated so the ribbon reads as a
        # rhythm of weeks rather than one dense line of dust.
        x = _MARGIN
        cols = []
        for col in range(_DAYS):
            if col > 0 and col % 7 == 0:
                x += _WEEK_GAP
            cols.append((col, x))
            x += cell + _DAY_GAP

        # ---- the streak sentence: the one line that says how it is going
        title_font = painter.font()
        title_font.setWeight(600)
        painter.setFont(title_font)
        painter.setPen(QColor(p["TEXT"]))
        if self._streak:
            day_word = "day" if self._streak == 1 else "days"
            streak_line = f"{self._streak}-{day_word} focus streak · longest {self._longest}"
        else:
            streak_line = "No focus logged yet — one block starts the rhythm."
        painter.drawText(_MARGIN, _TITLE_BASE, streak_line)

        # ---- month date-axis: a quiet label at each month start, with the
        # year on the first label and on every January.
        axis_font = painter.font()
        axis_font.setWeight(400)
        if axis_font.pointSize() > 7:
            axis_font.setPointSize(axis_font.pointSize() - 1)
        painter.setFont(axis_font)
        fm = QFontMetrics(axis_font)
        prev_right = _MARGIN - 1
        shown_year = None
        for col, day_x in cols:
            days_back = _DAYS - 1 - col
            day = today - _dt.timedelta(days=days_back)
            is_month_start = day.day == 1
            if not is_month_start and col != 0:
                continue
            if is_month_start and shown_year is not None and day.year == shown_year:
                text = day.strftime("%b")
            else:
                text = day.strftime("%b %Y")
            shown_year = day.year
            text_w = fm.horizontalAdvance(text)
            if day_x < prev_right + 4:  # would collide with the previous label
                continue
            if day_x + text_w > self.width() - _MARGIN:  # would pass the padding
                break
            painter.setPen(QColor(p["TEXT_MUTED"]))
            painter.drawText(day_x, _AXIS_BASE, text)
            prev_right = day_x + text_w

        # ---- day cells: one rounded square per calendar day
        max_minutes = max([1] + list(self._minutes.values()))
        reveal = max(0.0, min(1.0, float(getattr(self, "_reveal_t", 1.0))))
        for col, day_x in cols:
            days_back = _DAYS - 1 - col
            day = today - _dt.timedelta(days=days_back)
            minutes = self._minutes.get(day.isoformat(), 0)
            if minutes <= 0:
                # Empty days are plain paper-alt squares: quiet, not gold.
                color = QColor(p["MAIN_BG_ALT"])
            else:
                t = min(1.0, minutes / max_minutes)
                color = self._intensity_color(p, t)
            # Staggered rise: each week starts a touch after the last; once
            # settled (reveal == 1) every cell sits exactly where it always has.
            week = col // 7
            local = max(0.0, min(1.0, (reveal - week * 0.08) / 0.6)) if reveal < 1.0 else 1.0
            if local < 1.0:
                eased = 1.0 - (1.0 - local) ** 3
                alpha = int(round(255 * eased))
                color.setAlpha(alpha)
                offset_y = (1.0 - eased) * 6.0
            else:
                offset_y = 0.0
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(int(round(day_x)), int(round(_STRIP_TOP + offset_y)), cell, cell, _RADIUS, _RADIUS)
            if col == _DAYS - 1:
                # "Today": a thin accent outline on the last cell — the ring
                # is the cell's own size, not a box floating around it. On
                # refresh it breathes outward once and settles on its edge.
                pulse = max(0.0, min(1.0, float(getattr(self, "_pulse_t", 1.0))))
                ring_color = QColor(p["ACCENT"])
                ring_alpha = 255
                spread = 0.0
                if pulse < 1.0:
                    wave = 1.0 - (1.0 - pulse) ** 2
                    spread = (1.0 - wave) * 2.0
                    ring_alpha = int(90 + 165 * wave)
                ring_color.setAlpha(ring_alpha)
                painter.setPen(QPen(ring_color, 1.5))
                painter.setBrush(Qt.NoBrush)
                ring_rect = QRectF(
                    day_x + 0.75 - spread, _STRIP_TOP + 0.75 - spread,
                    cell - 1 + spread * 2, cell - 1 + spread * 2
                )
                painter.drawRoundedRect(ring_rect, float(_RADIUS), float(_RADIUS))

        # ---- bottom row: today's date on the left, the legend on the right
        baseline = _STRIP_TOP + cell + _BOTTOM_BASE_PAD + _BOTTOM_BASE - 4
        painter.setFont(axis_font)
        painter.setPen(QColor(p["TEXT_MUTED"]))
        painter.drawText(_MARGIN, baseline, f"Today · {today.strftime('%d %b %Y')}")

        legend_text_w = fm.horizontalAdvance("less") + fm.horizontalAdvance("more")
        swatches_w = 5 * _SWATCH + 4 * 3
        x = self.width() - _MARGIN - legend_text_w - swatches_w - 12
        painter.drawText(x, baseline, "less")
        x += fm.horizontalAdvance("less") + 6
        for level in (0, 1, 2, 3, 4):
            painter.setPen(Qt.NoPen)
            painter.setBrush(self._intensity_color(p, level / 4))
            painter.drawRoundedRect(x, baseline - _SWATCH + 1, _SWATCH, _SWATCH, 2, 2)
            x += _SWATCH + 3
        x += 3
        painter.setPen(QColor(p["TEXT_MUTED"]))
        painter.drawText(x, baseline, "more")
        painter.end()

    @staticmethod
    def _intensity_color(p: dict, t: float) -> QColor:
        base = QColor(p["ACCENT"])
        soft = QColor(p["MAIN_BG_ALT"])
        return QColor(
            int(soft.red() + (base.red() - soft.red()) * t),
            int(soft.green() + (base.green() - soft.green()) * t),
            int(soft.blue() + (base.blue() - soft.blue()) * t),
        )

    def mouseMoveEvent(self, event):
        """Per-day tooltip under the cursor: the date and what was poured."""
        import datetime as _dt

        if not isinstance(self._tokens, dict):
            return
        cell = self._cell_size(self.width())
        pos = event.position().toPoint()
        x = _MARGIN
        for col in range(_DAYS):
            if col > 0 and col % 7 == 0:
                x += _WEEK_GAP
            if x <= pos.x() <= x + cell and _STRIP_TOP <= pos.y() <= _STRIP_TOP + cell:
                day = _dt.date.today() - _dt.timedelta(days=_DAYS - 1 - col)
                minutes = self._minutes.get(day.isoformat(), 0)
                text = f"{day.strftime('%a %b %d')} — " + (
                    f"{minutes} min poured" if minutes else "no pour"
                )
                QToolTip.showText(event.globalPosition().toPoint(), text, self)
                return
            x += cell + _DAY_GAP
