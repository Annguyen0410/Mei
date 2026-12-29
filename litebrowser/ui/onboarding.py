"""First-run onboarding: three quick steps, shown once, always skippable.

Step 1 is the visual one — "Welcome to your quiet table":

* the paper: three small cards, each with a mini preview of the Home screen;
* the accent: a row of round dots, each naming itself on hover;
* the pace: four cups — Espresso 15, Flat white 25, Milk coffee 45, Long pour
  50 — the same ritual the Study session button on Home offers (every cup is a
  pace; the wizard stores the ritual's pour id that matches those minutes).

Changing the paper repaints the wizard's own background live: the palette
values are interpolated per frame behind a ``QVariantAnimation`` (240ms,
workspace duration — not a stylesheet trick), and the step content slides 24px
as steps change. Reduced/System motion removes both slides and the cup's
one-shot steam puff.

2. Bring your stuff: tabs from Chrome/Edge (the bridge extension) and an Anki
   ``.apkg`` if you already keep cards somewhere else.
3. Pair the Android bridge (QR) — optional.

Completion is recorded in prefs ('onboarding_done'), so it never nags again.
"""
from __future__ import annotations

from litebrowser.core import app_version, prefs
from litebrowser.qt import QtCore, QtGui, QtWidgets
from litebrowser.services import anki_service, starter_packs, study_ritual
from litebrowser.ui import theme, theme_art
from litebrowser.ui.dialogs.common import (
    _stylesheet,
    ghost_button,
    primary_button,
    quiet_button,
)

STEPS = ("Welcome to your quiet table", "Bring your stuff", "Pair your phone (optional)")

# Tests and callers patch this symbol (the dialog class is part of the seam).
QDialog = QtWidgets.QDialog

# The four paces of the study ritual (help hub: "every cup is a pace —
# 15/25/45/50 min"), mapped to the ritual's pour ids by minutes: the drinks
# keep their own names on the Study menu, and the minutes are the point.
_CUPS = (
    ("Espresso", 15, "nuoc-cam"),
    ("Flat white", 25, "ca-phe-den"),
    ("Milk coffee", 45, "ca-phe-sua"),
    ("Long pour", 50, "bac-xiu"),
)

# Three papers to choose between on day one. Every theme waits in Settings.
_THEMES = ("minimal", "latte", "cafe-night")


def _mix_palette(start: dict, end: dict, t: float) -> dict:
    """Interpolate two palettes value-by-value (QColor maths, per frame)."""
    mixed = {}
    for key, end_value in end.items():
        start_value = start.get(key)
        if (
            isinstance(start_value, str)
            and isinstance(end_value, str)
            and start_value.startswith("#")
            and end_value.startswith("#")
            and len(start_value) == 7
            and len(end_value) == 7
        ):
            begin = QtGui.QColor(start_value)
            finish = QtGui.QColor(end_value)
            mixed[key] = QtGui.QColor(
                round(begin.red() + (finish.red() - begin.red()) * t),
                round(begin.green() + (finish.green() - begin.green()) * t),
                round(begin.blue() + (finish.blue() - begin.blue()) * t),
            ).name()
        else:
            mixed[key] = end_value
    return mixed


def _wizard_qss(colors: dict) -> str:
    """The wizard's own surface, painted from animated palette values.

    Buttons keep their role styling (the brass primary is brass in every
    theme); this only repaints the surface and the plain text around them.
    """
    text = colors.get("TEXT", "#302D27")
    return (
        "QDialog#WizardDialog { background-color: %s; }"
        "QDialog#WizardDialog QLabel { color: %s; background: transparent; border: none; }"
        "QDialog#WizardDialog QLabel#MutedLabel { color: %s; font-size: 11px; }"
        "QDialog#WizardDialog QCheckBox, QDialog#WizardDialog QRadioButton { color: %s; }"
        "QDialog#WizardDialog QPushButton#GhostButton,"
        " QDialog#WizardDialog QPushButton#QuietButton { color: %s; }"
        % (
            colors.get("MAIN_BG", "#F7F3EA"),
            text,
            colors.get("TEXT_MUTED", "#6B6459"),
            text,
            text,
        )
    )


class _ThemeCard(QtWidgets.QWidget):
    """A small paper card with a mini preview of the Home screen."""

    def __init__(self, mode_id: str, get_colors, on_click, base_dir, parent=None):
        super().__init__(parent)
        self.mode_id = mode_id
        self._get_colors = get_colors
        self._on_click = on_click
        self._base_dir = base_dir
        self._selected = False
        self._hovered = False
        self.setFixedSize(168, 118)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setToolTip(theme.theme_display_name(mode_id))
        self.setAccessibleName(theme.theme_display_name(mode_id))

    def set_selected(self, selected: bool):
        self._selected = selected
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._on_click(self.mode_id)
        super().mousePressEvent(event)

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        colors = self._get_colors()
        accent_id = colors.get("_accent_id", None)
        preview = theme._palette(self.mode_id, accent_id)

        frame = QtCore.QRectF(1, 1, self.width() - 2, self.height() - 22)
        if self._selected:
            painter.setPen(QtGui.QPen(QtGui.QColor(preview["ACCENT"]), 2))
        elif self._hovered:
            painter.setPen(QtGui.QPen(QtGui.QColor(colors.get("BORDER_SOFT", "#E3DACA")), 1.5))
        else:
            painter.setPen(QtGui.QPen(QtGui.QColor(colors.get("BORDER_SOFT", "#E3DACA")), 1))
        painter.setBrush(QtGui.QColor(colors.get("CARD_BG", "#FCF9F2")))
        painter.drawRoundedRect(frame, 10, 10)

        inner = frame.adjusted(8, 8, -8, -8)
        clip = QtGui.QPainterPath()
        clip.addRoundedRect(inner, 6, 6)
        painter.save()
        painter.setClipPath(clip, QtCore.Qt.ClipOperation.IntersectClip)
        # The same painted window the Settings theme studio shows: wash,
        # topbar, rail, hero and cards, all from the palette's real tokens.
        theme_art.paint_theme_thumbnail(painter, inner, preview, self.mode_id)
        painter.restore()
        painter.setPen(QtGui.QPen(QtGui.QColor(preview["BORDER_SOFT"]), 1))
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(inner, 6, 6)

        painter.setPen(QtGui.QColor(colors.get("TEXT", "#302D27")))
        font = QtGui.QFont(colors.get("FONT_FAMILY", "Segoe UI"))
        font.setPixelSize(11)
        font.setWeight(QtGui.QFont.Weight.DemiBold)
        painter.setFont(font)
        name = painter.fontMetrics().elidedText(
            theme.theme_title(self.mode_id),
            QtCore.Qt.TextElideMode.ElideRight,
            self.width() - 12,
        )
        painter.drawText(
            QtCore.QRect(6, self.height() - 20, self.width() - 12, 16),
            int(QtCore.Qt.AlignmentFlag.AlignCenter),
            name,
        )


class _AccentDot(QtWidgets.QWidget):
    """One round color dot; hover names it."""

    def __init__(self, accent_id: str, get_colors, on_click, parent=None):
        super().__init__(parent)
        self.accent_id = accent_id
        self._get_colors = get_colors
        self._on_click = on_click
        self._selected = False
        self._hovered = False
        self.setFixedSize(28, 28)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        name = theme.accent_display_name(accent_id)
        self.setToolTip(name)
        self.setAccessibleName(name)

    def set_selected(self, selected: bool):
        self._selected = selected
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._on_click(self.accent_id)
        super().mousePressEvent(event)

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        colors = self._get_colors()
        fill = theme.ACCENTS.get(self.accent_id, theme.ACCENTS["brass"])[0]
        center = QtCore.QPointF(self.width() / 2, self.height() / 2)
        if self._selected:
            painter.setPen(QtGui.QPen(QtGui.QColor(colors.get("TEXT", "#302D27")), 1.5))
        elif self._hovered:
            painter.setPen(QtGui.QPen(QtGui.QColor(colors.get("TEXT_MUTED", "#6B6459")), 1))
        else:
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(fill))
        painter.drawEllipse(center, 9, 9)


class _CupWidget(QtWidgets.QWidget):
    """One cup is one pace. Selecting it puffs a small one-shot steam."""

    def __init__(self, name: str, minutes: int, get_colors, on_click, base_dir, parent=None):
        super().__init__(parent)
        self.name = name
        self.minutes = minutes
        self._get_colors = get_colors
        self._on_click = on_click
        self._base_dir = base_dir
        self._selected = False
        self._hovered = False
        self._steam = 0.0
        self._steam_animation = None
        self.setFixedSize(132, 122)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{name} · {minutes} min")
        self.setAccessibleName(f"{name}, {minutes} minutes")

    def set_selected(self, selected: bool):
        self._selected = selected
        if selected:
            self._puff_steam()
        else:
            self._steam = 0.0
        self.update()

    def _puff_steam(self):
        # One puff, gone in under a second — and none at all under
        # Reduced/System motion. Nothing loops while the wizard sits idle.
        if prefs.reduced_motion_enabled(self._base_dir):
            return
        if self._steam_animation is not None:
            self._steam_animation.stop()
            self._steam_animation.deleteLater()
        anim = QtCore.QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(900)
        anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(self._set_steam)
        anim.finished.connect(anim.deleteLater)
        self._steam_animation = anim
        anim.start()

    def _set_steam(self, value):
        self._steam = float(value)
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._on_click(self.minutes)
        super().mousePressEvent(event)

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        colors = self._get_colors()
        brass = theme.ACCENTS["brass"]
        ink = QtGui.QColor(colors.get("TEXT", "#302D27"))
        muted = QtGui.QColor(colors.get("TEXT_MUTED", "#6B6459"))

        # Cup height grows with the pace: the shape is the schedule.
        cup_height = 20 + self.minutes * 0.42
        cup_width = cup_height * 1.16
        cx = self.width() / 2
        top = 14 + (52 - cup_height)
        body = QtCore.QRectF(cx - cup_width / 2, top, cup_width, cup_height)

        if self._selected:
            painter.setPen(QtGui.QPen(QtGui.QColor(brass[0]), 2))
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QtCore.QRectF(2, 2, self.width() - 4, 76), 10, 10)
        elif self._hovered:
            painter.setPen(QtGui.QPen(QtGui.QColor(colors.get("BORDER_SOFT", "#E3DACA")), 1.5))
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QtCore.QRectF(2, 2, self.width() - 4, 76), 10, 10)

        painter.setPen(QtGui.QPen(muted, 1.4))
        painter.setBrush(QtGui.QColor(colors.get("CARD_BG", "#FCF9F2")))
        painter.drawRoundedRect(body, 5, 5)
        handle = QtCore.QRectF(body.right() - 2, body.top() + cup_height * 0.18, cup_height * 0.42, cup_height * 0.42)
        painter.drawArc(handle, -70 * 16, 250 * 16)
        painter.drawEllipse(
            QtCore.QPointF(cx, body.bottom() + 4), cup_width * 0.62, 4
        )

        # One-shot steam: three wisps rising, fading as they go.
        if self._steam > 0.0 and self._steam < 1.0:
            t = self._steam
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            for index in range(3):
                alpha = QtGui.QColor(colors.get("TEXT_MUTED", "#6B6459"))
                alpha.setAlphaF(0.42 * (1.0 - t))
                painter.setBrush(alpha)
                x = cx + (index - 1) * cup_width * 0.22
                y = body.top() - 4 - 18 * t - index * 2
                painter.drawEllipse(QtCore.QPointF(x + (1 if index % 2 else -1) * 2 * t, y), 2.4, 2.4)

        painter.setPen(ink)
        font = QtGui.QFont(colors.get("FONT_FAMILY", "Segoe UI"))
        font.setPointSize(10)
        font.setWeight(QtGui.QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.drawText(
            QtCore.QRect(4, 84, self.width() - 8, 16),
            int(QtCore.Qt.AlignmentFlag.AlignCenter),
            self.name,
        )
        painter.setPen(muted)
        small = QtGui.QFont(colors.get("FONT_FAMILY", "Segoe UI"))
        small.setPointSize(9)
        painter.setFont(small)
        painter.drawText(
            QtCore.QRect(4, 100, self.width() - 8, 14),
            int(QtCore.Qt.AlignmentFlag.AlignCenter),
            f"{self.minutes} min",
        )


class _ProgressDots(QtWidgets.QWidget):
    """Three dots say where you are; the step line says what it is called."""

    def __init__(self, total: int, get_colors, parent=None):
        super().__init__(parent)
        self._total = total
        self._step = 1
        self._get_colors = get_colors
        self.setFixedSize(total * 16 + 8, 14)

    def set_step(self, step: int):
        self._step = step
        self.update()

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        colors = self._get_colors()
        brass = theme.ACCENTS["brass"]
        for index in range(1, self._total + 1):
            center = QtCore.QPointF(8 + (index - 1) * 16, self.height() / 2)
            if index < self._step:
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(QtGui.QColor(colors.get("TEXT_MUTED", "#6B6459")))
                painter.drawEllipse(center, 3.2, 3.2)
            elif index == self._step:
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.setBrush(QtGui.QColor(brass[0]))
                painter.drawEllipse(center, 4.6, 4.6)
            else:
                painter.setPen(QtGui.QPen(QtGui.QColor(colors.get("TEXT_MUTED", "#6B6459")), 1))
                painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
                painter.drawEllipse(center, 3.2, 3.2)


def show_onboarding(shell) -> None:
    if prefs.get_pref(shell.profile_dir, "onboarding_done", False):
        return
    base = shell.profile_dir

    dlg = QtWidgets.QDialog(shell)
    dlg.setObjectName("WizardDialog")
    dlg.setWindowTitle(f"Welcome to {app_version.APP_NAME} — setup")
    dlg.resize(720, 600)
    dlg.setStyleSheet(_stylesheet(shell))
    dlg.setMinimumSize(640, 520)

    start_mode = prefs.get_shell_theme(shell.profile_dir) or theme.DEFAULT_THEME
    start_accent = prefs.get_accent(shell.profile_dir) or "brass"
    # ``shown`` is the palette the wizard is painting with *right now* — it
    # interpolates live when the theme card changes.
    shown = dict(theme._palette(start_mode, start_accent))
    shown["_accent_id"] = start_accent

    def get_colors():
        return shown

    painted: list[QtWidgets.QWidget] = []
    state = {"step": 1, "mode": start_mode, "accent": start_accent}

    def _apply_colors():
        dlg.setStyleSheet(_stylesheet(shell) + _wizard_qss(shown))
        for widget in painted:
            widget.update()

    def _animate_palette(mode_id: str, accent_id: str):
        end = dict(theme._palette(mode_id, accent_id))
        end["_accent_id"] = accent_id
        state["mode"], state["accent"] = mode_id, accent_id
        start = dict(shown)
        duration = prefs.motion_duration_ms(base, "workspace")
        if duration <= 0:
            shown.clear()
            shown.update(end)
            _apply_colors()
            return
        anim = QtCore.QVariantAnimation(dlg)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(duration)
        anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)

        def _tick(value):
            mixed = _mix_palette(start, end, float(value))
            mixed["_accent_id"] = accent_id
            shown.clear()
            shown.update(mixed)
            _apply_colors()

        anim.valueChanged.connect(_tick)
        anim.finished.connect(lambda: (_animations.discard(anim), anim.deleteLater()))
        _animations.add(anim)
        anim.start()

    _animations: set = set()

    # ---- header: title, step line, progress dots --------------------------
    layout = QtWidgets.QVBoxLayout(dlg)
    layout.setContentsMargins(24, 22, 24, 18)
    layout.setSpacing(10)

    header = QtWidgets.QHBoxLayout()
    head_lines = QtWidgets.QVBoxLayout()
    title = QtWidgets.QLabel(STEPS[0])
    title.setObjectName("DialogTitle")
    step_lbl = QtWidgets.QLabel("Step 1 of 3")
    step_lbl.setObjectName("DialogEyebrow")
    head_lines.addWidget(title)
    head_lines.addWidget(step_lbl)
    header.addLayout(head_lines)
    header.addStretch(1)
    dots = _ProgressDots(3, get_colors)
    header.addWidget(dots, 0, QtCore.Qt.AlignmentFlag.AlignTop)
    layout.addLayout(header)

    body = QtWidgets.QWidget()
    body_layout = QtWidgets.QVBoxLayout(body)
    body_layout.setContentsMargins(0, 0, 0, 0)
    body_layout.setSpacing(10)
    layout.addWidget(body, 1)

    # ---- step 1: the visual one -------------------------------------------
    theme_page = QtWidgets.QWidget()
    tp_layout = QtWidgets.QVBoxLayout(theme_page)
    tp_layout.setContentsMargins(0, 0, 0, 0)
    tp_layout.setSpacing(8)

    tp_layout.addWidget(QtWidgets.QLabel("Pick the paper you like working on — change it any time."))
    theme_row = QtWidgets.QHBoxLayout()
    theme_row.setSpacing(12)
    theme_cards: dict[str, _ThemeCard] = {}

    def _pick_theme(mode_id: str):
        for key, card in theme_cards.items():
            card.set_selected(key == mode_id)
        _animate_palette(mode_id, state["accent"])

    for mode_id in _THEMES:
        card = _ThemeCard(mode_id, get_colors, _pick_theme, base)
        theme_cards[mode_id] = card
        theme_row.addWidget(card)
    theme_row.addStretch(1)
    tp_layout.addLayout(theme_row)

    tp_layout.addWidget(QtWidgets.QLabel("One warm color for what matters."))
    accent_row = QtWidgets.QHBoxLayout()
    accent_row.setSpacing(6)
    accent_dots: dict[str, _AccentDot] = {}

    def _pick_accent(accent_id: str):
        for key, dot in accent_dots.items():
            dot.set_selected(key == accent_id)
        _animate_palette(state["mode"], accent_id)

    for accent_id in sorted(theme.ACCENTS.keys()):
        dot = _AccentDot(accent_id, get_colors, _pick_accent)
        accent_dots[accent_id] = dot
        accent_row.addWidget(dot)
    accent_row.addStretch(1)
    tp_layout.addLayout(accent_row)

    chk_auto = QtWidgets.QCheckBox("Auto day / night — day palette by day, evening palette after 18:00.")
    chk_auto.setChecked(prefs.get_auto_theme(shell.profile_dir))
    tp_layout.addWidget(chk_auto)

    tp_layout.addWidget(QtWidgets.QLabel("How long do you usually sit down for?"))
    cup_row = QtWidgets.QHBoxLayout()
    cup_row.setSpacing(12)
    cups: dict[int, _CupWidget] = {}
    pour_state = {"minutes": 45}

    def _pick_cup(minutes: int):
        pour_state["minutes"] = minutes
        for key, cup in cups.items():
            cup.set_selected(key == minutes)

    for name, minutes, pour_id in _CUPS:
        cup = _CupWidget(name, minutes, get_colors, _pick_cup, base)
        cups[minutes] = cup
        cup_row.addWidget(cup)
    cup_row.addStretch(1)
    tp_layout.addLayout(cup_row)

    hint = QtWidgets.QLabel("Every theme waits in Settings → Appearance.")
    hint.setObjectName("MutedLabel")
    tp_layout.addWidget(hint)
    tp_layout.addStretch(1)
    body_layout.addWidget(theme_page)

    # ---- step 2: bring your stuff -----------------------------------------
    import_page = QtWidgets.QWidget()
    imp_layout = QtWidgets.QVBoxLayout(import_page)
    imp_layout.setContentsMargins(0, 0, 0, 0)
    imp_layout.setSpacing(8)
    imp_layout.addWidget(QtWidgets.QLabel(
        "Mei can pull tabs from Chrome, Opera GX or Edge through the bridge extension."
    ))
    chk_skip_import = QtWidgets.QCheckBox("Skip for now")
    chk_skip_import.setChecked(True)
    imp_layout.addWidget(chk_skip_import)
    imp_layout.addWidget(QtWidgets.QLabel("Already keep flashcards in Anki? Import the deck now:"))
    btn_anki = ghost_button(
        "Import an Anki deck (.apkg)…",
        "Cards, tags, interval and ease are read out of the package",
    )
    imp_layout.addWidget(btn_anki, 0, QtCore.Qt.AlignmentFlag.AlignLeft)

    def _import_anki():
        path, _filter = QtWidgets.QFileDialog.getOpenFileName(
            dlg, "Import an Anki deck", "", "Anki packages (*.apkg)"
        )
        if not path:
            return
        try:
            report = anki_service.import_package(shell.profile_dir, path)
        except anki_service.AnkiFormatError as error:
            QtWidgets.QMessageBox.warning(dlg, "Import failed", str(error))
            return
        QtWidgets.QMessageBox.information(
            dlg,
            "Deck imported",
            f"Imported {report.get('imported', 0)} card{'s' if report.get('imported', 0) != 1 else ''} "
            f"from “{report.get('deck', 'Anki')}”"
            + (f" — {report.get('skipped', 0)} skipped" if report.get("skipped") else ""),
        )

    btn_anki.clicked.connect(_import_anki)
    imp_layout.addWidget(QtWidgets.QLabel("Or start quickly with a Starter Pack (optional):"))
    pack_row = QtWidgets.QHBoxLayout()
    pack_row.setSpacing(8)
    for pack in starter_packs.list_starter_packs():
        pack_button = ghost_button(pack["name"], pack.get("description", ""))
        pack_button.setProperty("starterPackId", pack["id"])

        def _apply_pack(_checked=False, pack_id=pack["id"]):
            try:
                result = starter_packs.apply_starter_pack(shell.profile_dir, pack_id)
            except (OSError, ValueError, RuntimeError) as exc:
                QtWidgets.QMessageBox.warning(dlg, "Starter pack", f"Could not add this pack:\n{exc}")
                return
            if result.get("already_applied"):
                QtWidgets.QMessageBox.information(dlg, "Starter pack", f"The {result.get('name', pack_id)} pack is already in this profile.")
                return
            QtWidgets.QMessageBox.information(
                dlg,
                "Starter pack added",
                f"{result.get('name', pack_id)} pack is ready: {result.get('notes', 0)} notes, "
                f"{result.get('cards', 0)} flashcards, {result.get('tasks', 0)} tasks, and a sample desk.",
            )
            shell.refresh_shell()

        pack_button.clicked.connect(_apply_pack)
        pack_row.addWidget(pack_button)
    pack_row.addStretch(1)
    imp_layout.addLayout(pack_row)
    imp_layout.addStretch(1)
    body_layout.addWidget(import_page)

    # ---- step 3: the phone -------------------------------------------------
    phone_page = QtWidgets.QWidget()
    phone_layout = QtWidgets.QVBoxLayout(phone_page)
    phone_layout.setContentsMargins(0, 0, 0, 0)
    phone_layout.setSpacing(8)
    phone_layout.addWidget(QtWidgets.QLabel(
        "The Android bridge lets your phone push links, files and notes into Mei over Wi-Fi."
    ))
    chk_bridge = QtWidgets.QCheckBox("Enable the Android bridge for local testing (localhost only)")
    phone_layout.addWidget(chk_bridge)
    warn = QtWidgets.QLabel(
        "Pairing needs a reachable Wi-Fi address — it is never enabled automatically."
    )
    warn.setObjectName("MutedLabel")
    phone_layout.addWidget(warn)
    phone_layout.addStretch(1)
    body_layout.addWidget(phone_page)

    # ---- navigation --------------------------------------------------------
    nav_row = QtWidgets.QHBoxLayout()
    nav_row.setSpacing(8)
    btn_skip = quiet_button("Skip setup", "Close setup and keep everything as it is")
    btn_back = ghost_button("Back", "Return to the previous step")
    btn_next = primary_button("Next", "Save these choices and continue")
    nav_row.addWidget(btn_skip)
    nav_row.addStretch(1)
    nav_row.addWidget(btn_back)
    nav_row.addWidget(btn_next)
    layout.addLayout(nav_row)

    pages = {1: theme_page, 2: import_page, 3: phone_page}
    for page in pages.values():
        painted.append(page)

    # Seed the selection marks from the profile before the dialog shows.
    if start_mode in theme_cards:
        theme_cards[start_mode].set_selected(True)
    if start_accent in accent_dots:
        accent_dots[start_accent].set_selected(True)
    saved_pour = study_ritual.last_pour(shell.profile_dir) or study_ritual.DEFAULT_POUR
    saved_minutes = next(
        (minutes for name, minutes, pour_id in _CUPS if pour_id == saved_pour), 45
    )
    pour_state["minutes"] = saved_minutes
    cups[saved_minutes].set_selected(True)

    def _show_step(n: int, direction: int = 0):
        state["step"] = n
        for key, page in pages.items():
            page.setVisible(key == n)
        step_lbl.setText(f"Step {n} of 3 — {STEPS[n - 1]}")
        dots.set_step(n)
        # Back is a real secondary on steps 2 and 3 — and simply not there on 1.
        btn_back.setVisible(n > 1)
        btn_next.setText("Finish" if n == 3 else "Next")
        duration = prefs.motion_duration_ms(base, "workspace")
        if duration <= 0 or direction == 0:
            return
        start_offset = 24 * direction
        anim = QtCore.QVariantAnimation(dlg)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(duration)
        anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        home = body.pos()

        def _tick(value):
            t = float(value)
            body.move(home + QtCore.QPoint(round(start_offset * (1.0 - t)), 0))

        anim.valueChanged.connect(_tick)
        anim.finished.connect(lambda: (body.move(home), _animations.discard(anim), anim.deleteLater()))
        _animations.add(anim)
        anim.start()

    def _on_next():
        step = state["step"]
        if step == 1:
            theme_id, accent_id = state["mode"], state["accent"]
            prefs.set_shell_theme(shell.profile_dir, theme_id)
            prefs.set_accent(shell.profile_dir, accent_id)
            prefs.set_auto_theme(shell.profile_dir, chk_auto.isChecked())
            pour = next(
                (pour_id for _name, minutes, pour_id in _CUPS if minutes == pour_state["minutes"]),
                study_ritual.DEFAULT_POUR,
            )
            prefs.save_pref(shell.profile_dir, study_ritual.POUR_PREF_KEY, pour)
            shell._qss_key = None
            shell.refresh_shell()
            _show_step(2, direction=1)
            return
        if step == 2:
            if not chk_skip_import.isChecked():
                from litebrowser.ui.dialogs import sessions as _sessions

                _sessions.show_extensions_dialog(shell.browser_page)
            _show_step(3, direction=1)
            return
        if chk_bridge.isChecked():
            prefs.set_mobile_bridge_enabled(shell.profile_dir, True)
        prefs.save_pref(shell.profile_dir, "onboarding_done", True)
        dlg.accept()

    def _on_back():
        _show_step(max(1, state["step"] - 1), direction=-1)

    def _skip_setup():
        prefs.save_pref(shell.profile_dir, "onboarding_done", True)
        dlg.accept()

    btn_next.clicked.connect(_on_next)
    btn_back.clicked.connect(_on_back)
    btn_skip.clicked.connect(_skip_setup)

    for label in dlg.findChildren(QtWidgets.QLabel):
        label.setWordWrap(True)
    _apply_colors()
    _show_step(1)
    dlg.exec_()
