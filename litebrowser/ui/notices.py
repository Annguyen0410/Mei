"""In-window notices that keep quiet interruptions on the paper.

Two surfaces replace what used to be a modal ``QMessageBox``:

* :class:`InlineNotice` — the local-file banner: a 56px paper strip anchored to
  the top of the page content, a 3px clay left bar, one plain explanation, the
  file name only (the full path waits behind a hover), and two labelled verbs
  with the safe one in brass. Slides down 8px and fades in over the dialog
  duration.
* :func:`show_toast` — a 3-second confirmation at the bottom of the window:
  paper surface, one sage left dot. Slides up 8px and fades in over the
  standard duration.

Both are one-shot: nothing loops while the window sits idle, and Reduced/System
motion makes each of them appear instantly (the shared prefs motion helper
returns zero). Fades are painted alpha on the surfaces and interpolated button
colors — never ``QGraphicsOpacityEffect`` over native controls.

Lifetime rule: every signal here connects to a bound method and every timer is
owned and referenced by its widget. A signal wired to a plain closure leaves
that callable to the garbage collector while the connection still holds it;
firing the freed callable took the whole process down with an access violation
in the event loop.
"""
from __future__ import annotations

from litebrowser.core import prefs, theme_data
from litebrowser.qt import QtCore, QtGui, QtWidgets

from litebrowser.ui import theme as theme_ui

# The two brass tokens are the app's CTA pair; the bar and dot come from the
# clay and sage presets so a notice never invents a color.
_BRASS = theme_data.ACCENTS["brass"]
_BRASS_FILL = _BRASS[0]
_BRASS_HOVER = _BRASS[1]
_BRASS_TEXT = _BRASS[2]  # the dark ink written on brass
_CLAY = theme_data.ACCENTS["clay"][0]
_SAGE = theme_data.ACCENTS["sage"][0]


def _alpha_color(color, progress: float) -> QtGui.QColor:
    c = QtGui.QColor(color)
    c.setAlphaF(c.alphaF() * max(0.0, min(1.0, progress)))
    return c


class InlineNotice(QtWidgets.QWidget):
    """The local-file banner: paper, clay bar, one explanation, two verbs."""

    HEIGHT = 56

    def __init__(
        self,
        message: str,
        name: str,
        detail: str,
        primary_text: str,
        secondary_text: str,
        on_primary=None,
        on_secondary=None,
        base_dir=None,
        parent=None,
    ):
        super().__init__(parent)
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding,
            QtWidgets.QSizePolicy.Policy.Fixed,
        )
        self._message = message
        self._name = name
        self._detail = detail
        self._on_primary = on_primary
        self._on_secondary = on_secondary
        self._base_dir = base_dir
        self._progress = 1.0
        self._animation = None
        self._anim_start = QtCore.QPoint()
        self._anim_rise = 8
        self._primary_rect = QtCore.QRect()
        self._secondary_rect = QtCore.QRect()
        if detail or name:
            self.setToolTip(detail or name)

        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(17, 0, 16, 0)
        layout.setSpacing(10)
        layout.addStretch(1)
        self.btn_secondary = QtWidgets.QPushButton(secondary_text)
        self.btn_secondary.setObjectName("GhostButton")
        self.btn_secondary.setAccessibleName(secondary_text)
        self.btn_primary = QtWidgets.QPushButton(primary_text)
        self.btn_primary.setObjectName("PrimaryButton")
        self.btn_primary.setAccessibleName(primary_text)
        for button in (self.btn_secondary, self.btn_primary):
            button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(QtCore.Qt.FocusPolicy.TabFocus)
            layout.addWidget(button)
        self.btn_secondary.clicked.connect(self._run_secondary)
        self.btn_primary.clicked.connect(self._run_primary)
        self._style_buttons(1.0)

    # -- actions ------------------------------------------------------------

    def _run_primary(self):
        callback = self._on_primary
        self.dismiss()
        if callback is not None:
            callback()

    def _run_secondary(self):
        callback = self._on_secondary
        self.dismiss()
        if callback is not None:
            callback()

    def dismiss(self):
        """Close the notice. Esc reaches here through the window's Esc chain."""
        self.hide()
        self.deleteLater()

    # -- motion -------------------------------------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        duration = prefs.motion_duration_ms(self._base_dir, "dialog")
        if duration <= 0:
            self._progress = 1.0
            self._style_buttons(1.0)
            return
        target = self.pos()
        start = target - QtCore.QPoint(0, 8)
        self.move(start)
        anim = QtCore.QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(duration)
        anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self._anim_start = start
        self._anim_rise = 8
        anim.valueChanged.connect(self._on_anim_tick)
        anim.finished.connect(anim.deleteLater)
        self._animation = anim
        anim.start()

    def _on_anim_tick(self, value):
        t = float(value)
        self._progress = t
        self.move(self._anim_start + QtCore.QPoint(0, int(round(self._anim_rise * t))))
        self._style_buttons(t)
        self.update()

    def _style_buttons(self, progress: float):
        """Fade the two verbs with the surface (painted-alpha equivalent)."""
        tokens = theme_ui.palette(base_dir=self._base_dir)
        a = max(0.0, min(1.0, progress))

        def rgba(color):
            c = QtGui.QColor(color)
            return f"rgba({c.red()}, {c.green()}, {c.blue()}, {c.alphaF() * a:.3f})"

        self.btn_primary.setStyleSheet(
            "QPushButton { background-color: %s; color: %s; border: none;"
            " border-radius: 8px; padding: 7px 16px; font-size: 12px;"
            " font-weight: 600; min-height: 22px; }"
            "QPushButton:hover { background-color: %s; }"
            % (rgba(_BRASS_FILL), rgba(_BRASS_TEXT), rgba(_BRASS_HOVER))
        )
        self.btn_secondary.setStyleSheet(
            "QPushButton { background-color: %s; color: %s; border: 1px solid %s;"
            " border-radius: 8px; padding: 7px 14px; font-size: 12px;"
            " font-weight: 600; min-height: 22px; }"
            "QPushButton:hover { background-color: %s; }"
            % (
                rgba(tokens.get("BUTTON_BG", "#F4EFE4")),
                rgba(tokens.get("TEXT", "#302D27")),
                rgba(tokens.get("BORDER_SOFT", "#E3DACA")),
                rgba(tokens.get("BUTTON_HOVER", "#EBE3D3")),
            )
        )

    # -- painting -----------------------------------------------------------

    def paintEvent(self, _event):
        tokens = theme_ui.palette(base_dir=self._base_dir)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        progress = self._progress

        paper = _alpha_color(tokens.get("CARD_BG", "#FCF9F2"), progress)
        edge = _alpha_color(tokens.get("BORDER_SOFT", "#E3DACA"), progress)
        ink = _alpha_color(tokens.get("TEXT", "#302D27"), progress)
        muted = _alpha_color(tokens.get("TEXT_MUTED", "#6B6459"), progress)
        clay = _alpha_color(_CLAY, progress)

        bounds = self.rect().adjusted(0, 0, -1, -1)
        painter.setPen(QtGui.QPen(edge, 1))
        painter.setBrush(paper)
        painter.drawRoundedRect(bounds, 10, 10)

        painter.save()
        painter.setClipRect(0, 0, 14, self.height())
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(clay)
        painter.drawRoundedRect(bounds, 10, 10)
        painter.restore()
        painter.setBrush(clay)
        painter.drawRect(0, 0, 3, self.height())

        buttons_right = 0
        for button in (self.btn_secondary, self.btn_primary):
            buttons_right = max(buttons_right, self.width() - button.x())
        text_width = max(120, self.width() - 17 - buttons_right - 28)

        family = tokens.get("FONT_FAMILY", "Segoe UI")
        message_font = QtGui.QFont(family)
        message_font.setPointSize(10)
        message_font.setWeight(QtGui.QFont.Weight.DemiBold)
        painter.setFont(message_font)
        painter.setPen(ink)
        painter.drawText(
            QtCore.QRect(17, 7, text_width, 33),
            int(QtCore.Qt.TextFlag.TextWordWrap),
            self._message,
        )

        name_font = QtGui.QFont(family)
        name_font.setPointSize(9)
        painter.setFont(name_font)
        painter.setPen(muted)
        name = painter.fontMetrics().elidedText(
            self._name, QtCore.Qt.TextElideMode.ElideMiddle, text_width
        )
        painter.drawText(
            QtCore.QRect(17, 40, text_width, 14),
            int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter),
            name,
        )


class _Toast(QtWidgets.QWidget):
    """A paper pill with one sage dot — the quiet confirmation."""

    HEIGHT = 44

    def __init__(self, message: str, base_dir=None, parent=None):
        super().__init__(parent)
        self._message = message
        self._base_dir = base_dir
        self._progress = 0.0
        self._animation = None
        self._expiry = None
        self._anim_start = QtCore.QPoint()
        self._anim_rise = -8
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        tokens = theme_ui.palette(base_dir=base_dir)
        family = tokens.get("FONT_FAMILY", "Segoe UI")
        font = QtGui.QFont(family)
        font.setPointSize(10)
        self.setFont(font)
        metrics = QtGui.QFontMetrics(font)
        width = metrics.horizontalAdvance(message) + 78
        self.setFixedSize(max(220, width), self.HEIGHT)

    def showEvent(self, event):
        super().showEvent(event)
        self._animate_in()

    def _animate_in(self):
        duration = prefs.motion_duration_ms(self._base_dir, "standard")
        if duration <= 0:
            self._progress = 1.0
            self.update()
            return
        target = self.pos()
        start = target + QtCore.QPoint(0, 8)
        self.move(start)
        anim = QtCore.QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(duration)
        anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self._anim_start = start
        self._anim_rise = -8
        anim.valueChanged.connect(self._on_anim_tick)
        anim.finished.connect(anim.deleteLater)
        self._animation = anim
        anim.start()

    def _on_anim_tick(self, value):
        t = float(value)
        self._progress = t
        self.move(self._anim_start + QtCore.QPoint(0, int(round(self._anim_rise * t))))
        self.update()

    # -- expiry -------------------------------------------------------------

    def start_expiry(self, ms: int = 3000):
        """Dismiss after ``ms``.

        The timer is owned and referenced by the toast and expiry is a bound
        method — see the module docstring for why a closure here crashed the
        process.
        """
        timer = QtCore.QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(self._on_expire)
        self._expiry = timer
        timer.start(ms)

    def _on_expire(self):
        # Glide out and fade over a short beat before disappearing; the
        # animation is parented to the toast and deletes it when done.
        duration = prefs.motion_duration_ms(self._base_dir, "standard")
        if duration <= 0 or not self.isVisible():
            try:
                self.hide()
                self.deleteLater()
            except RuntimeError:
                pass
            return
        start_pos = self.pos()
        anim = QtCore.QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(max(90, int(duration)))
        anim.setEasingCurve(QtCore.QEasingCurve.Type.InOutQuad)

        def _tick(value):
            t = float(value)
            self._progress = max(0.0, 1.0 - t)
            try:
                self.move(start_pos + QtCore.QPoint(0, int(round(6 * t))))
                self.update()
            except RuntimeError:
                pass

        anim.valueChanged.connect(_tick)
        anim.finished.connect(self._finish_expire)
        self._animation = anim
        anim.start()

    def _finish_expire(self):
        try:
            self.hide()
            self.deleteLater()
        except RuntimeError:
            pass

    # -- painting -----------------------------------------------------------

    def paintEvent(self, _event):
        tokens = theme_ui.palette(base_dir=self._base_dir)
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        progress = self._progress

        paper = _alpha_color(tokens.get("CARD_BG", "#FCF9F2"), progress)
        edge = _alpha_color(tokens.get("BORDER_SOFT", "#E3DACA"), progress)
        ink = _alpha_color(tokens.get("TEXT", "#302D27"), progress)
        sage = _alpha_color(_SAGE, progress)

        bounds = self.rect().adjusted(0, 0, -1, -1)
        painter.setPen(QtGui.QPen(edge, 1))
        painter.setBrush(paper)
        painter.drawRoundedRect(bounds, 12, 12)

        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(sage)
        painter.drawEllipse(18, self.height() // 2 - 3, 6, 6)

        painter.setPen(ink)
        painter.setFont(self.font())
        painter.drawText(
            QtCore.QRect(34, 0, self.width() - 44, self.height()),
            int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter),
            self._message,
        )


def show_toast(parent, message: str, base_dir=None):
    """A small confirmation at the bottom of the window; gone after 3 seconds.

    The passcode flow (and anything else quiet) confirms with this instead of a
    modal message box. Returns the toast widget, or ``None`` without a window.
    """
    host = parent.window() if parent is not None else None
    if host is None:
        return None
    if base_dir is None:
        base_dir = getattr(parent, "base_dir", None) or getattr(parent, "profile_dir", None)
    toast = _Toast(message, base_dir=base_dir, parent=host)
    x = max(12, (host.width() - toast.width()) // 2)
    y = max(12, host.height() - toast.height() - 28)
    toast.move(x, y)
    toast.raise_()
    toast.show()
    toast.start_expiry()
    return toast
