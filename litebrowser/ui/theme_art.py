"""Painted theme atmospheres, mini previews and the theme picker.

A theme in Mei is a paper with its own light, not a flat colour swap.  Every
palette carries a *mood* (warm paper, lamplight, aurora, ...) that derives a
quiet tonal wash and a restrained motif painted in the palette's own ink.  The
studio grades (Monochrome Pro, High Contrast) stay deliberately flat.

The same painter is used everywhere a theme is shown:

* ``AtmospherePane`` is the canvas behind Home and Settings;
* ``ThemePreviewStage`` and ``ThemeCard`` power the Settings theme studio;
* onboarding's theme cards and the ``/theme`` picker reuse them.

Everything is deterministic: resizing a window never makes the grain or rain
jump to another place, and a preview is painted from the same tokens the shell
uses, so what you pick is what you get.
"""
from __future__ import annotations

import math
import random

from litebrowser.core import theme_data
from litebrowser.qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
QColor = QtGui.QColor
QPainter = QtGui.QPainter
QPen = QtGui.QPen
QBrush = QtGui.QBrush
QRectF = QtCore.QRectF
QPointF = QtCore.QPointF
QLinearGradient = QtGui.QLinearGradient
QRadialGradient = QtGui.QRadialGradient
QPainterPath = QtGui.QPainterPath


# --------------------------------------------------------------------------- #
# colour + geometry helpers
# --------------------------------------------------------------------------- #
def _color(value, fallback: str = "#808080") -> QColor:
    color = QColor(value) if value else QColor(fallback)
    if not color.isValid():
        color = QColor(fallback)
    return color


def _alpha(value, alpha: float, fallback: str = "#808080") -> QColor:
    color = _color(value, fallback)
    color.setAlpha(max(0, min(255, int(round(alpha)))))
    return color


def _blend_tokens(a: dict, b: dict, t: float) -> dict:
    """Blend two token dicts: hex colour strings are mixed, everything else
    comes from ``b`` (the incoming palette). ``t=0`` is ``a``, ``t=1`` is ``b``."""
    t = max(0.0, min(1.0, float(t)))
    result = dict(b)
    for key, value in a.items():
        if not isinstance(value, str) or not value.startswith("#"):
            continue
        other = b.get(key)
        if not isinstance(other, str) or not other.startswith("#"):
            continue
        ca, cb = _color(value), _color(other)
        if len(value) == 9:
            mix = QColor(int(round(ca.red() * (1 - t) + cb.red() * t)), int(round(ca.green() * (1 - t) + cb.green() * t)),
                         int(round(ca.blue() * (1 - t) + cb.blue() * t)), int(round(ca.alpha() * (1 - t) + cb.alpha() * t)))
            result[key] = f"#{mix.red():02x}{mix.green():02x}{mix.blue():02x}{mix.alpha():02x}"
        else:
            mix = QColor(int(round(ca.red() * (1 - t) + cb.red() * t)), int(round(ca.green() * (1 - t) + cb.green() * t)),
                         int(round(ca.blue() * (1 - t) + cb.blue() * t)))
            result[key] = f"#{mix.red():02x}{mix.green():02x}{mix.blue():02x}"
    return result


def _radius_px(tokens: dict, key: str, fallback: float) -> float:
    raw = str(tokens.get(key, "") or "").strip()
    if raw.endswith("px"):
        raw = raw[:-2]
    try:
        return float(raw)
    except ValueError:
        return fallback


def _font(family: str, pixel_size: float, *, bold: bool = False, spacing: float | None = None) -> QtGui.QFont:
    name = str(family or "Segoe UI").split(",", 1)[0].strip().strip('"').strip("'") or "Segoe UI"
    font = QtGui.QFont(name)
    font.setPixelSize(max(5, int(round(pixel_size))))
    font.setWeight(QtGui.QFont.Weight.DemiBold if bold else QtGui.QFont.Weight.Normal)
    if spacing is not None:
        try:
            font.setLetterSpacing(QtGui.QFont.SpacingType.AbsoluteSpacing, spacing)
        except (AttributeError, TypeError):
            pass
    return font


def _mode_seed(mode_id: str) -> int:
    return 17 + sum((index + 1) * ord(char) for index, char in enumerate(str(mode_id or "paper")))


# --------------------------------------------------------------------------- #
# atmosphere painter
# --------------------------------------------------------------------------- #
def paint_atmosphere(
    painter: QPainter,
    rect,
    tokens: dict,
    mode_id: str | None = None,
    *,
    strength: float = 1.0,
    clip_radius: float = 0.0,
) -> None:
    """Paint a palette's quiet atmosphere inside ``rect``.

    The base is always opaque ``MAIN_BG`` so callers can paint onto any widget.
    ``strength`` scales motif opacity (0 disables motifs); ``clip_radius`` clips
    the paint for cards and previews.
    """
    rect = QRectF(rect)
    if rect.width() < 2 or rect.height() < 2:
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    if clip_radius > 0:
        path = QPainterPath()
        path.addRoundedRect(rect, clip_radius, clip_radius)
        painter.setClipPath(path, Qt.ClipOperation.IntersectClip)

    mood = theme_data.theme_mood(mode_id) if mode_id else "paper"
    main_bg = tokens.get("MAIN_BG", "#F7F3EA")
    accent = tokens.get("ACCENT", "#5F6E55")
    clay = tokens.get("CLAY", accent)
    text = tokens.get("TEXT", "#302D27")
    muted = tokens.get("TEXT_MUTED", text)
    light = theme_data._is_light_color(main_bg)
    strength = max(0.0, float(strength))

    painter.fillRect(rect, _color(main_bg))
    if mood == "studio" or strength <= 0:
        painter.restore()
        return

    # A diagonal tonal wash: accent-tinted corner, the true paper in the middle,
    # a clay-tinted opposite corner.  At 44-110% alpha this is light, not paint.
    atmos_a = tokens.get("ATMOS_A", main_bg)
    atmos_b = tokens.get("ATMOS_B", main_bg)
    if str(atmos_a).lower() != str(main_bg).lower() or str(atmos_b).lower() != str(main_bg).lower():
        wash = QLinearGradient(rect.topLeft(), rect.bottomRight())
        wash.setColorAt(0.0, _color(atmos_a))
        wash.setColorAt(0.48, _color(main_bg))
        wash.setColorAt(1.0, _color(atmos_b))
        painter.fillRect(rect, QBrush(wash))

    def tone(value, base_alpha: float) -> QColor:
        return _alpha(value, base_alpha * strength)

    rng = random.Random(_mode_seed(mode_id or mood))
    left, top, width, height = rect.left(), rect.top(), rect.width(), rect.height()
    right, bottom = left + width, top + height
    area = width * height
    min_side = min(width, height)

    if mood == "paper":
        # Laid-paper fibres: short, faint horizontal flecks that catch the wash.
        count = max(4, min(84, int(area / 7000)))
        for _ in range(count):
            fx, fy = rng.random(), rng.random()
            length = width * (0.012 + rng.random() * 0.028)
            x = left + fx * max(1.0, width - length)
            y = top + fy * height
            painter.setPen(QPen(tone(muted if light else text, 11 + rng.random() * 10), 1))
            painter.drawLine(QPointF(x, y), QPointF(x + length, y + rng.uniform(-0.5, 0.5)))

    elif mood == "lamp":
        # One warm pool from the upper-left, like a desk lamp off the frame.
        glow = QRadialGradient(QPointF(left + width * 0.22, top + height * 0.05), max(width, height) * 0.86)
        glow.setColorAt(0.0, tone(clay, 44 if not light else 26))
        glow.setColorAt(0.45, tone(accent, 22))
        glow.setColorAt(1.0, tone(accent, 0))
        painter.fillRect(rect, QBrush(glow))
        if not light:
            vignette = QLinearGradient(QPointF(left, top), QPointF(left, bottom))
            vignette.setColorAt(0.55, _alpha("#000000", 0))
            vignette.setColorAt(1.0, _alpha("#000000", 56 * strength))
            painter.fillRect(rect, QBrush(vignette))

    elif mood == "blossom":
        glow = QRadialGradient(QPointF(left + width * 0.87, top + height * 0.08), max(width, height) * 0.68)
        glow.setColorAt(0.0, tone(accent, 42 if light else 34))
        glow.setColorAt(0.55, tone(clay, 16))
        glow.setColorAt(1.0, tone(clay, 0))
        painter.fillRect(rect, QBrush(glow))
        petals = max(3, min(14, int(area / 11000)))
        painter.setPen(Qt.PenStyle.NoPen)
        for _ in range(petals):
            fx = 0.52 + rng.random() * 0.46
            fy = 0.02 + rng.random() * 0.64
            size = max(1.1, min_side * (0.014 + rng.random() * 0.012))
            painter.save()
            painter.translate(left + fx * width, top + fy * height)
            painter.rotate(rng.uniform(-75, 75))
            painter.setBrush(tone(accent if rng.random() < 0.72 else clay, 34 if light else 28))
            painter.drawEllipse(QRectF(-size * 1.6, -size * 0.62, size * 3.2, size * 1.24))
            painter.restore()

    elif mood == "dawn":
        glow = QLinearGradient(QPointF(left, top), QPointF(left, bottom))
        glow.setColorAt(0.42, tone(accent, 0))
        glow.setColorAt(0.78, tone(accent, 22))
        glow.setColorAt(1.0, tone(clay, 42))
        painter.fillRect(rect, QBrush(glow))
        # A single fine arc of first light peeking in from the top-right corner.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(tone(accent, 34), 1))
        radius = max(width * 0.28, height * 0.42)
        painter.drawEllipse(QPointF(left + width * 0.93, top + height * 0.02), radius, radius)

    elif mood == "botanical":
        glow = QRadialGradient(QPointF(left + width * 0.10, top + height * 0.08), max(width, height) * 0.82)
        glow.setColorAt(0.0, tone(accent, 30 if light else 26))
        glow.setColorAt(1.0, tone(accent, 0))
        painter.fillRect(rect, QBrush(glow))
        stems = 2 if width < 240 else 3
        for index in range(stems):
            if index % 2 == 0:
                start = QPointF(right + 4, top + height * (0.16 + 0.13 * index))
                ctrl = QPointF(left + width * 0.80, top + height * (0.28 + 0.10 * index))
                end = QPointF(left + width * 0.56, top + height * (0.54 + 0.12 * index))
            else:
                start = QPointF(left - 4, top + height * (0.58 + 0.08 * index))
                ctrl = QPointF(left + width * 0.12, top + height * (0.44 + 0.08 * index))
                end = QPointF(left + width * 0.25, top + height * (0.20 + 0.08 * index))
            path = QPainterPath(start)
            path.quadTo(ctrl, end)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(tone(accent, 32 if light else 26), 1.1))
            painter.drawPath(path)
            leaves = 3 if width >= 160 else 2
            for leaf in range(leaves):
                t = 0.26 + leaf * 0.24
                px = (1 - t) ** 2 * start.x() + 2 * (1 - t) * t * ctrl.x() + t * t * end.x()
                py = (1 - t) ** 2 * start.y() + 2 * (1 - t) * t * ctrl.y() + t * t * end.y()
                size = max(1.4, min_side * 0.022)
                painter.save()
                painter.translate(px, py)
                painter.rotate(-34 if (leaf + index) % 2 == 0 else 34)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(tone(accent if leaf % 2 else clay, 28))
                painter.drawEllipse(QRectF(-size * 1.25, -size * 0.48, size * 2.5, size * 0.96))
                painter.restore()

    elif mood == "ocean":
        glow = QRadialGradient(QPointF(left + width * 0.15, top + height * 0.05), max(width, height) * 0.85)
        glow.setColorAt(0.0, tone(accent, 26))
        glow.setColorAt(1.0, tone(accent, 0))
        painter.fillRect(rect, QBrush(glow))
        steps = 18
        for line in range(3):
            base_y = top + height * (0.72 + 0.10 * line)
            amp = height * (0.026 + 0.010 * line)
            phase = 0.4 + line * 1.1
            path = QPainterPath()
            for step in range(steps + 1):
                fx = step / steps
                x = left + fx * width
                y = base_y + math.sin(fx * math.pi * 2.2 + phase) * amp
                if step == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            if line == 0:
                tide = QPainterPath(path)
                tide.lineTo(right, bottom)
                tide.lineTo(left, bottom)
                tide.closeSubpath()
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(tone(accent, 13))
                painter.drawPath(tide)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(tone(accent, 34 - line * 8), 1.1))
            painter.drawPath(path)

    elif mood == "forest":
        shafts = 3 if width >= 200 else 2
        for index in range(shafts):
            x_mid = left + width * (0.24 + 0.28 * index)
            band = width * (0.055 + 0.015 * index)
            poly = QPainterPath()
            poly.moveTo(x_mid - band * 0.6, top)
            poly.lineTo(x_mid + band * 0.9, top)
            poly.lineTo(x_mid + band * 2.0, bottom)
            poly.lineTo(x_mid + band * 0.2, bottom)
            poly.closeSubpath()
            shaft = QLinearGradient(QPointF(x_mid, top), QPointF(x_mid, bottom))
            shaft.setColorAt(0.0, tone(accent, 22))
            shaft.setColorAt(0.55, tone(accent, 10))
            shaft.setColorAt(1.0, tone(accent, 0))
            painter.fillPath(poly, QBrush(shaft))
        count = max(4, min(22, int(area / 15000)))
        painter.setPen(Qt.PenStyle.NoPen)
        for _ in range(count):
            fx, fy = rng.random(), rng.random()
            radius = max(0.8, min_side * (0.006 + rng.random() * 0.007))
            painter.setBrush(tone(accent if rng.random() < 0.6 else clay, 26))
            painter.drawEllipse(QPointF(left + fx * width, top + fy * height), radius, radius)

    elif mood == "ember":
        glow = QRadialGradient(QPointF(left + width * 0.5, top + height * 1.02), max(width * 0.78, height))
        glow.setColorAt(0.0, tone(clay, 54 if not light else 28))
        glow.setColorAt(0.48, tone(accent, 24))
        glow.setColorAt(1.0, tone(accent, 0))
        painter.fillRect(rect, QBrush(glow))
        if not light:
            top_shade = QLinearGradient(QPointF(left, top), QPointF(left, bottom))
            top_shade.setColorAt(0.0, _alpha("#000000", 46 * strength))
            top_shade.setColorAt(0.42, _alpha("#000000", 0))
            painter.fillRect(rect, QBrush(top_shade))
        sparks = max(3, min(11, int(area / 22000)))
        painter.setPen(Qt.PenStyle.NoPen)
        for _ in range(sparks):
            fx = 0.18 + rng.random() * 0.64
            fy = 0.80 + rng.random() * 0.18
            radius = max(0.6, min_side * (0.004 + rng.random() * 0.006))
            painter.setBrush(tone(accent if rng.random() < 0.5 else clay, 68))
            painter.drawEllipse(QPointF(left + fx * width, top + fy * height), radius, radius)

    elif mood == "rain":
        mist = QLinearGradient(QPointF(left, top), QPointF(left, bottom))
        mist.setColorAt(0.52, tone(accent, 0))
        mist.setColorAt(1.0, tone(accent, 20))
        painter.fillRect(rect, QBrush(mist))
        streaks = max(10, min(110, int(area / 2600)))
        for _ in range(streaks):
            fx, fy = rng.random(), rng.random()
            x = left + fx * width
            y = top + fy * height
            length = max(4.0, min(height * 0.055, 16.0))
            painter.setPen(QPen(tone(muted if light else accent, 12 + rng.random() * 12), 1))
            painter.drawLine(QPointF(x, y), QPointF(x - length * 0.22, y + length))

    elif mood == "mist":
        first = QRadialGradient(QPointF(left + width * 0.16, top + height * 0.08), max(width, height) * 0.72)
        first.setColorAt(0.0, tone(accent, 40 if light else 32))
        first.setColorAt(1.0, tone(accent, 0))
        painter.fillRect(rect, QBrush(first))
        second = QRadialGradient(QPointF(left + width * 0.88, top + height * 0.58), max(width, height) * 0.66)
        second.setColorAt(0.0, tone(clay, 28))
        second.setColorAt(1.0, tone(clay, 0))
        painter.fillRect(rect, QBrush(second))

    elif mood == "aurora":
        glow = QRadialGradient(QPointF(left + width * 0.18, top + height * 0.05), max(width, height) * 0.86)
        glow.setColorAt(0.0, tone(accent, 26))
        glow.setColorAt(1.0, tone(accent, 0))
        painter.fillRect(rect, QBrush(glow))
        ribbons = 3
        steps = 12
        thickness = height * 0.060
        for band in range(ribbons):
            base_y = top + height * (0.15 + 0.14 * band)
            amp = height * (0.052 + 0.012 * band)
            phase = 0.35 + band * 1.4
            top_points = []
            for step in range(steps + 1):
                fx = step / steps
                x = left - width * 0.05 + fx * width * 1.10
                y = base_y + math.sin(fx * math.pi * 1.7 + phase) * amp
                top_points.append((x, y))
            path = QPainterPath(QPointF(*top_points[0]))
            for x, y in top_points[1:]:
                path.lineTo(x, y)
            for x, y in reversed(top_points):
                path.lineTo(x, y + thickness * (0.7 + 0.25 * band))
            path.closeSubpath()
            sweep = QLinearGradient(QPointF(left, top), QPointF(right, top))
            first_color = accent if band % 2 == 0 else clay
            second_color = clay if band % 2 == 0 else accent
            sweep.setColorAt(0.0, tone(first_color, 0))
            sweep.setColorAt(0.32, tone(first_color, 34 if not light else 26))
            sweep.setColorAt(0.68, tone(second_color, 28 if not light else 22))
            sweep.setColorAt(1.0, tone(second_color, 0))
            painter.fillPath(path, QBrush(sweep))
        if not light:
            stars = max(4, min(34, int(area / 14000)))
            painter.setPen(Qt.PenStyle.NoPen)
            for _ in range(stars):
                fx, fy = rng.random(), rng.random() * 0.72
                radius = 0.5 + rng.random() * 0.9
                painter.setBrush(tone(text, 36 + rng.random() * 34))
                painter.drawEllipse(QPointF(left + fx * width, top + fy * height), radius, radius)

    elif mood == "neon":
        first = QRadialGradient(QPointF(left + width * 0.05, top + height * 0.06), max(width, height) * 0.72)
        first.setColorAt(0.0, tone(accent, 44))
        first.setColorAt(1.0, tone(accent, 0))
        painter.fillRect(rect, QBrush(first))
        second = QRadialGradient(QPointF(left + width * 0.96, top + height * 0.0), max(width, height) * 0.68)
        second.setColorAt(0.0, tone(clay, 38))
        second.setColorAt(1.0, tone(clay, 0))
        painter.fillRect(rect, QBrush(second))
        horizon = top + height * 0.72
        painter.setPen(QPen(tone(accent, 15), 1))
        spacing = max(8.0, width * 0.055)
        x = left + width * 0.06
        while x < right:
            painter.drawLine(QPointF(x, horizon + 2), QPointF(x, horizon + height * 0.22))
            x += spacing
        line = QLinearGradient(QPointF(left, top), QPointF(right, top))
        line.setColorAt(0.0, tone(accent, 0))
        line.setColorAt(0.42, tone(accent, 126))
        line.setColorAt(0.72, tone(clay, 110))
        line.setColorAt(1.0, tone(clay, 0))
        painter.fillRect(QRectF(left, horizon - 1, width, max(1.5, height * 0.012)), QBrush(line))
        halo = QLinearGradient(QPointF(left, top), QPointF(right, top))
        halo.setColorAt(0.0, tone(accent, 0))
        halo.setColorAt(0.42, tone(accent, 26))
        halo.setColorAt(0.72, tone(clay, 22))
        halo.setColorAt(1.0, tone(clay, 0))
        painter.fillRect(QRectF(left, horizon - 5, width, 10), QBrush(halo))

    elif mood == "midnight":
        # AMOLED canvas stays true black: a cool rim in the corner + sparse stars.
        rim = QRadialGradient(QPointF(right, top), max(width, height) * 0.7)
        rim.setColorAt(0.0, tone(accent, 22))
        rim.setColorAt(1.0, tone(accent, 0))
        painter.fillRect(rect, QBrush(rim))
        stars = max(6, min(46, int(area / 9500)))
        painter.setPen(Qt.PenStyle.NoPen)
        for _ in range(stars):
            fx, fy = rng.random(), rng.random()
            radius = 0.45 + rng.random() * 1.05
            painter.setBrush(tone(text, 34 + rng.random() * 42))
            painter.drawEllipse(QPointF(left + fx * width, top + fy * height), radius, radius)

    elif mood == "terminal":
        glow = QRadialGradient(QPointF(left + width * 0.14, top + height * 0.06), max(width, height) * 0.84)
        glow.setColorAt(0.0, tone(accent, 24))
        glow.setColorAt(1.0, tone(accent, 0))
        painter.fillRect(rect, QBrush(glow))
        spacing = 3 if height < 180 else 4
        y = top
        while y <= bottom:
            painter.setPen(QPen(tone(accent, 10), 1))
            painter.drawLine(QPointF(left, y), QPointF(right, y))
            y += spacing

    elif mood == "sunset":
        glow = QLinearGradient(QPointF(left, top), QPointF(left, bottom))
        glow.setColorAt(0.34, tone(accent, 0))
        glow.setColorAt(0.70, tone(accent, 26))
        glow.setColorAt(1.0, tone(clay, 50))
        painter.fillRect(rect, QBrush(glow))
        for index, fraction in enumerate((0.74, 0.84, 0.93)):
            y = top + height * fraction
            inset = width * (0.08 + 0.05 * index)
            painter.setPen(QPen(tone(accent, 16 - index * 3), 1))
            painter.drawLine(QPointF(left + inset, y), QPointF(right - inset, y))

    painter.restore()


# --------------------------------------------------------------------------- #
# miniature app preview
# --------------------------------------------------------------------------- #
def paint_theme_thumbnail(
    painter: QPainter,
    rect,
    tokens: dict,
    mode_id: str | None = None,
    *,
    detailed: bool | None = None,
    clip_radius: float = 0.0,
) -> None:
    """Paint a miniature Mei window using ``tokens`` and the theme's atmosphere.

    At card sizes this is a clean layout sketch; in the large preview stage
    (``detailed`` auto-enabled at >= 300px wide) it draws real type, a hero card,
    a chart card and list rows so the theme's whole surface hierarchy is visible.
    """
    rect = QRectF(rect)
    if rect.width() < 10 or rect.height() < 8:
        return
    if detailed is None:
        detailed = rect.width() >= 300 and rect.height() >= 116
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    if clip_radius > 0:
        clip = QPainterPath()
        clip.addRoundedRect(rect, clip_radius, clip_radius)
        painter.setClipRect(rect)
        painter.setClipPath(clip, Qt.ClipOperation.IntersectClip)

    paint_atmosphere(painter, rect, tokens, mode_id)
    left, top, width, height = rect.left(), rect.top(), rect.width(), rect.height()
    right, bottom = left + width, top + height
    surface = tokens.get("SURFACE", tokens.get("CARD_BG", "#FCF9F2"))
    main_bg_alt = tokens.get("MAIN_BG_ALT", "#EFE8DB")
    nav_bg = tokens.get("NAV_BG", tokens.get("SIDEBAR_BG", "#F2ECDF"))
    text = tokens.get("TEXT", "#302D27")
    muted = tokens.get("TEXT_MUTED", "#6B6459")
    rule = tokens.get("RULE", tokens.get("BORDER_SOFT", "#E3DACA"))
    accent = tokens.get("ACCENT", "#5F6E55")
    accent_hover = tokens.get("ACCENT_HOVER", accent)
    accent_wash = tokens.get("ACCENT_WASH", main_bg_alt)
    accent_soft = tokens.get("ACCENT_SOFT", accent_wash)
    clay = tokens.get("CLAY", accent)
    on_accent = tokens.get("TEXT_ON_ACCENT", "#171a1c")
    display_font = tokens.get("FONT_DISPLAY", tokens.get("FONT_FAMILY", "Segoe UI"))
    ui_font = tokens.get("FONT_FAMILY", "Segoe UI")

    top_h = max(10.0, height * (0.11 if not detailed else 0.105))
    rail_w = max(16.0, width * (0.17 if detailed else 0.20))
    radius = max(3.0, min(10.0, min(width, height) * 0.07))

    # --- the top bar spans the whole window (as in the real shell) ---------
    bar_rect = QRectF(left, top, width, top_h)
    bar_grad = QLinearGradient(bar_rect.topLeft(), bar_rect.topRight())
    bar_grad.setColorAt(0.0, _color(tokens.get("ATMOS_TOP_A", surface)))
    bar_grad.setColorAt(0.52, _color(surface))
    bar_grad.setColorAt(1.0, _color(tokens.get("ATMOS_TOP_B", surface)))
    painter.fillRect(bar_rect, QBrush(bar_grad))
    painter.setPen(QPen(_color(rule), 1))
    painter.drawLine(QPointF(left, top + top_h), QPointF(right, top + top_h))
    glyph = max(4.0, top_h * 0.42)
    glyph_rect = QRectF(left + rail_w * 0.34, top + (top_h - glyph) / 2, glyph, glyph)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_color(surface))
    painter.drawRoundedRect(glyph_rect.adjusted(-1, -1, 1, 1), 2.5, 2.5)
    painter.setPen(QPen(_color(rule), 1))
    painter.drawRoundedRect(glyph_rect.adjusted(-1, -1, 1, 1), 2.5, 2.5)
    if detailed:
        painter.setFont(_font(ui_font, max(8, top_h * 0.32), bold=True))
        painter.setPen(_color(clay))
        painter.drawText(
            QRectF(glyph_rect.right() + 5, top, rail_w, top_h),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            "Mei",
        )
    else:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_alpha(clay, 150))
        painter.drawRoundedRect(
            QRectF(glyph_rect.right() + 4, top + top_h * 0.38, rail_w * 0.55, max(1.8, top_h * 0.14)), 1.5, 1.5
        )
    bar_inner = QRectF(left + width * 0.24, top + top_h * 0.22, width * 0.48, top_h * 0.56)
    painter.setPen(QPen(_color(rule), 1))
    painter.setBrush(_color(main_bg_alt))
    painter.drawRoundedRect(bar_inner, top_h * 0.24, top_h * 0.24)
    if detailed:
        painter.setFont(_font(ui_font, max(7, top_h * 0.27)))
        painter.setPen(_color(muted))
        painter.drawText(
            bar_inner.adjusted(bar_inner.height() * 0.5, 0, -4, 0),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            "Search, or run a command",
        )
        cta_w = max(24.0, width * 0.075)
        cta_rect = QRectF(right - cta_w - width * 0.025, top + top_h * 0.24, cta_w, top_h * 0.52)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_color(accent))
        painter.drawRoundedRect(cta_rect, top_h * 0.22, top_h * 0.22)
    else:
        pill_w = max(5.0, width * 0.05)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_alpha(accent, 210))
        painter.drawRoundedRect(
            QRectF(right - pill_w - width * 0.045, top + top_h * 0.28, pill_w, top_h * 0.44),
            top_h * 0.2,
            top_h * 0.2,
        )

    # --- the wayfinding rail ----------------------------------------------
    body_top = top + top_h
    rail_rect = QRectF(left, body_top, rail_w, bottom - body_top)
    rail_grad = QLinearGradient(rail_rect.topLeft(), rail_rect.bottomLeft())
    rail_grad.setColorAt(0.0, _color(tokens.get("ATMOS_RAIL_A", nav_bg)))
    rail_grad.setColorAt(0.55, _color(nav_bg))
    rail_grad.setColorAt(1.0, _color(tokens.get("ATMOS_RAIL_B", nav_bg)))
    painter.fillRect(rail_rect, QBrush(rail_grad))
    painter.setPen(QPen(_color(rule), 1))
    painter.drawLine(QPointF(left + rail_w, body_top), QPointF(left + rail_w, bottom))

    nav_pad = max(3.0, rail_w * 0.16)
    nav_row_h = max(4.5, min(11.0, height * 0.060))
    nav_gap = max(2.0, nav_row_h * 0.30)
    nav_y = body_top + max(6.0, height * 0.085)
    section_h = max(2.0, nav_row_h * 0.28)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_alpha(muted, 105))
    painter.drawRoundedRect(
        QRectF(left + nav_pad, nav_y, max(8.0, rail_w * 0.36), section_h), 1.2, 1.2
    )
    nav_y += section_h + nav_gap * 1.5
    for index in range(4):
        row = QRectF(left + nav_pad * 0.6, nav_y, rail_w - nav_pad * 1.2, nav_row_h)
        if index == 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_color(accent_wash))
            painter.drawRoundedRect(row, 3, 3)
            painter.setBrush(_color(accent))
            painter.drawRoundedRect(
                QRectF(row.left(), row.top() + 1, max(1.4, nav_row_h * 0.16), row.height() - 2), 1, 1
            )
            bar_color = accent_hover
            bar_alpha = 235
        else:
            bar_color = muted
            bar_alpha = 135
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_alpha(bar_color, bar_alpha))
        bar_w = row.width() * (0.54 if index == 0 else 0.44 - index * 0.03)
        painter.drawRoundedRect(
            QRectF(row.left() + nav_row_h * 0.55, row.center().y() - max(1.0, nav_row_h * 0.16), max(4.0, bar_w), max(2.0, nav_row_h * 0.32)),
            1.2,
            1.2,
        )
        if index == 0:
            painter.setBrush(_alpha(accent, 220))
            dot = max(1.6, nav_row_h * 0.28)
            painter.drawEllipse(QPointF(row.left() + nav_row_h * 0.24, row.center().y()), dot / 2, dot / 2)
        nav_y += nav_row_h + nav_gap

    # --- the page ----------------------------------------------------------
    content_left = left + rail_w + max(8.0, width * 0.050)
    content_right = right - max(8.0, width * 0.050)
    content_width = max(10.0, content_right - content_left)
    y = body_top + max(6.0, height * 0.055)
    eyebrow_h = max(2.0, height * 0.016)
    if detailed:
        painter.setFont(_font(ui_font, max(6.5, height * 0.036), bold=True, spacing=0.8))
        painter.setPen(_color(clay))
        painter.drawText(
            QRectF(content_left, y, content_width * 0.7, max(9.0, height * 0.05)),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            "MONDAY · QUIET TABLE",
        )
        y += max(10.0, height * 0.055)
        painter.setFont(_font(display_font, max(11.0, height * 0.110), bold=True))
        painter.setPen(_color(text))
        painter.drawText(
            QRectF(content_left, y, content_width, max(16.0, height * 0.14)),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            "Good morning.",
        )
        y += max(18.0, height * 0.145)
        painter.setFont(_font(ui_font, max(6.5, height * 0.036)))
        painter.setPen(_color(muted))
        painter.drawText(
            QRectF(content_left, y, content_width, max(10.0, height * 0.05)),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            "A quiet table for reading, thinking, and keeping what matters.",
        )
        y += max(11.0, height * 0.060)
    else:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_alpha(clay, 205))
        painter.drawRoundedRect(QRectF(content_left, y, content_width * 0.18, eyebrow_h), 1.2, 1.2)
        y += eyebrow_h + max(3.0, height * 0.030)
        painter.setBrush(_alpha(text, 220))
        painter.drawRoundedRect(
            QRectF(content_left, y, content_width * 0.44, max(4.0, height * 0.058)), 2.4, 2.4
        )
        y += max(4.0, height * 0.058) + max(3.0, height * 0.026)
        painter.setBrush(_alpha(muted, 150))
        painter.drawRoundedRect(
            QRectF(content_left, y, content_width * 0.64, max(1.8, height * 0.018)), 1.2, 1.2
        )
        y += max(1.8, height * 0.018) + max(5.0, height * 0.045)

    # Hero card: the atmosphere's hero wash in miniature.
    hero_h = max(22.0, min(height * 0.30, (bottom - y) * 0.48))
    if hero_h > 12:
        hero_rect = QRectF(content_left, y, content_width, hero_h)
        hero_grad = QLinearGradient(hero_rect.topLeft(), hero_rect.bottomRight())
        hero_grad.setColorAt(0.0, _color(tokens.get("ATMOS_HERO_A", surface)))
        hero_grad.setColorAt(0.55, _color(surface))
        hero_grad.setColorAt(1.0, _color(tokens.get("ATMOS_HERO_B", surface)))
        painter.setPen(QPen(_color(rule), 1))
        painter.setBrush(QBrush(hero_grad))
        painter.drawRoundedRect(hero_rect, radius, radius)
        inner_pad = max(5.0, hero_h * 0.18)
        if detailed:
            painter.setFont(_font(ui_font, max(6.2, height * 0.033), bold=True, spacing=0.8))
            painter.setPen(_color(clay))
            painter.drawText(
                QRectF(hero_rect.left() + inner_pad, hero_rect.top() + inner_pad * 0.5, hero_rect.width() * 0.5, hero_h * 0.28),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                "ON THE PLATE",
            )
            painter.setFont(_font(display_font, max(8.5, height * 0.064), bold=True))
            painter.setPen(_color(text))
            painter.drawText(
                QRectF(hero_rect.left() + inner_pad, hero_rect.top() + hero_h * 0.28, hero_rect.width() * 0.62, hero_h * 0.34),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                "One clear next step",
            )
            cta_w = max(34.0, hero_rect.width() * 0.16)
            cta_h = max(10.0, hero_h * 0.25)
            cta_rect = QRectF(hero_rect.left() + inner_pad, hero_rect.bottom() - cta_h - inner_pad * 0.7, cta_w, cta_h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_color(accent))
            painter.drawRoundedRect(cta_rect, cta_h * 0.34, cta_h * 0.34)
            painter.setFont(_font(ui_font, max(6.0, cta_h * 0.48), bold=True))
            painter.setPen(_color(on_accent))
            painter.drawText(cta_rect, int(Qt.AlignmentFlag.AlignCenter), "Continue")
            ghost_rect = QRectF(cta_rect.right() + 6, cta_rect.top(), cta_w * 0.86, cta_h)
            painter.setPen(QPen(_color(rule), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(ghost_rect, cta_h * 0.34, cta_h * 0.34)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_alpha(clay, 200))
            painter.drawRoundedRect(
                QRectF(hero_rect.left() + inner_pad, hero_rect.top() + inner_pad * 0.65, hero_rect.width() * 0.17, max(1.6, hero_h * 0.065)),
                1.2,
                1.2,
            )
            painter.setBrush(_alpha(text, 220))
            painter.drawRoundedRect(
                QRectF(hero_rect.left() + inner_pad, hero_rect.top() + hero_h * 0.28, hero_rect.width() * 0.46, max(3.0, hero_h * 0.16)),
                2.0,
                2.0,
            )
            painter.setBrush(_alpha(muted, 140))
            painter.drawRoundedRect(
                QRectF(hero_rect.left() + inner_pad, hero_rect.top() + hero_h * 0.56, hero_rect.width() * 0.34, max(1.4, hero_h * 0.055)),
                1.0,
                1.0,
            )
            cta_w = max(12.0, hero_rect.width() * 0.17)
            cta_h = max(5.0, hero_h * 0.23)
            painter.setBrush(_color(accent))
            painter.drawRoundedRect(
                QRectF(hero_rect.left() + inner_pad, hero_rect.bottom() - cta_h - inner_pad * 0.65, cta_w, cta_h),
                cta_h * 0.34,
                cta_h * 0.34,
            )
            painter.setPen(QPen(_color(rule), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(
                QRectF(hero_rect.left() + inner_pad + cta_w + 5, hero_rect.bottom() - cta_h - inner_pad * 0.65, cta_w * 0.8, cta_h),
                cta_h * 0.34,
                cta_h * 0.34,
            )
        y += hero_h + max(6.0, height * 0.048)

    # Two paper cards below: a chart and a short list.
    cards_h = bottom - y - max(5.0, height * 0.045)
    if cards_h > 14:
        gap = max(6.0, width * 0.018)
        card_w = (content_width - gap) / 2
        for column in range(2):
            card_rect = QRectF(content_left + column * (card_w + gap), y, card_w, cards_h)
            painter.setPen(QPen(_color(rule), 1))
            painter.setBrush(_color(surface))
            painter.drawRoundedRect(card_rect, radius, radius)
            pad = max(4.5, cards_h * 0.14)
            if detailed:
                painter.setFont(_font(ui_font, max(6.0, height * 0.031), bold=True))
                painter.setPen(_color(text))
                painter.drawText(
                    QRectF(card_rect.left() + pad, card_rect.top() + pad * 0.4, card_w - pad * 2, cards_h * 0.26),
                    int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                    "Your week" if column == 0 else "On the desk",
                )
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(_alpha(text, 200))
                painter.drawRoundedRect(
                    QRectF(card_rect.left() + pad, card_rect.top() + pad * 0.7, card_w * 0.36, max(2.0, cards_h * 0.10)),
                    1.2,
                    1.2,
                )
            if column == 0:
                # Mini weekly bars: accent column is the strongest.
                chart_top = card_rect.top() + cards_h * 0.36
                chart_bottom = card_rect.bottom() - pad * 0.8
                chart_left = card_rect.left() + pad
                chart_w = card_w - pad * 2
                bar_count = 7
                slot = chart_w / bar_count
                bar_w = max(2.0, slot * 0.52)
                heights = (0.42, 0.62, 0.34, 0.78, 0.50, 0.92, 0.28)
                for index, ratio in enumerate(heights):
                    bar_h = max(2.0, (chart_bottom - chart_top) * ratio)
                    x = chart_left + index * slot + (slot - bar_w) / 2
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(_color(accent_hover if index == 5 else accent_soft))
                    if index == 5:
                        painter.setBrush(_color(accent))
                    painter.drawRoundedRect(
                        QRectF(x, chart_bottom - bar_h, bar_w, bar_h), min(2.5, bar_w / 2), min(2.5, bar_w / 2)
                    )
            else:
                row_top = card_rect.top() + cards_h * 0.34
                row_step = max(5.0, (cards_h * 0.54) / 3)
                for index in range(3):
                    ry = row_top + index * row_step
                    painter.setPen(Qt.PenStyle.NoPen)
                    dot = max(1.8, row_step * 0.26)
                    painter.setBrush(_color(accent if index == 0 else muted))
                    if index != 0:
                        painter.setBrush(_alpha(muted, 140))
                    painter.drawEllipse(QPointF(card_rect.left() + pad + dot, ry + row_step * 0.22), dot / 2, dot / 2)
                    painter.setBrush(_alpha(text, 190 if index == 0 else 135))
                    painter.drawRoundedRect(
                        QRectF(
                            card_rect.left() + pad + dot * 2.4,
                            ry + row_step * 0.22 - max(1.2, row_step * 0.10),
                            max(6.0, (card_w - pad * 2 - dot * 2.4) * (0.66 - 0.10 * index)),
                            max(2.4, row_step * 0.20),
                        ),
                        1.0,
                        1.0,
                    )

    painter.restore()


# --------------------------------------------------------------------------- #
# canvas pane (Home / Settings background)
# --------------------------------------------------------------------------- #
class AtmospherePane(QtWidgets.QWidget):
    """A scroll-content pane that paints the active theme's atmosphere.

    It resolves the theme through ``theme.resolved_mode`` so automatic day/night
    and the profile accent are respected, just like the shell QSS.
    """

    def __init__(self, base_dir: str | None = None, parent=None, *, strength: float = 1.0):
        super().__init__(parent)
        self._base_dir = base_dir
        self._strength = float(strength)
        self._tokens: dict = {}
        self._mode_id: str | None = None
        self.refresh_theme()

    def set_base_dir(self, base_dir: str | None) -> None:
        self._base_dir = base_dir
        self.refresh_theme()

    def refresh_theme(self) -> None:
        from litebrowser.core import prefs
        from litebrowser.ui import theme

        base = self._base_dir or prefs.DEFAULT_BASE_DIR
        self._mode_id = theme.resolved_mode(base)
        self._tokens = theme.palette(mode=self._mode_id, base_dir=base)
        self.update()

    def paintEvent(self, _event):
        if not self._tokens:
            self.refresh_theme()
        painter = QPainter(self)
        painter.setClipRect(self.rect())
        paint_atmosphere(painter, self.rect(), self._tokens, self._mode_id, strength=self._strength)
        painter.end()


# --------------------------------------------------------------------------- #
# theme card, gallery, preview stage, picker
# --------------------------------------------------------------------------- #
CARD_WIDTH = 148
CARD_HEIGHT = 124
CARD_GAP = 10


def _combination_swatches(tokens: dict) -> list[tuple[str, str]]:
    """The four inks a Wada-style colour study is built from.

    Every theme card and the large preview stage show this same strip so the
    paper, its accent, its warm counterpoint and its text ink can be read at a
    glance, the way a dictionary combination entry shows its chips.
    """
    return [
        ("Paper", tokens.get("MAIN_BG", "#F7F3EA")),
        ("Accent", tokens.get("ACCENT", "#5F6E55")),
        ("Clay", tokens.get("CLAY", tokens.get("ACCENT", "#A9603F"))),
        ("Ink", tokens.get("TEXT", "#302D27")),
    ]


def _paint_combo_strip(painter: QPainter, rect: QRectF, tokens: dict, *, gap: float = 3.0) -> None:
    """Paint a small row of rounded colour chips (the card's combination bar)."""
    swatches = _combination_swatches(tokens)
    rect = QRectF(rect)
    if rect.width() <= 0 or rect.height() <= 0:
        return
    segment = (rect.width() - gap * (len(swatches) - 1)) / len(swatches)
    if segment <= 0:
        return
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    for index, (_label, value) in enumerate(swatches):
        x = rect.left() + index * (segment + gap)
        chip = QRectF(x, rect.top(), segment, rect.height())
        painter.setBrush(_color(value))
        painter.drawRoundedRect(chip, rect.height() / 2.0, rect.height() / 2.0)
    painter.restore()


def _paint_info_chip(
    painter: QPainter,
    x: float,
    y: float,
    text: str,
    *,
    fg: QColor,
    bg: QColor,
    border: QColor | None = None,
    font: QtGui.QFont | None = None,
) -> float:
    """Paint one pill chip and return its right edge."""
    if font is not None:
        painter.setFont(font)
    metrics = painter.fontMetrics()
    width = metrics.horizontalAdvance(text) + 16.0
    height = max(18.0, metrics.height() + 5.0)
    rect = QRectF(x, y, width, height)
    painter.save()
    painter.setPen(QPen(border, 1.0) if border is not None else Qt.PenStyle.NoPen)
    painter.setBrush(bg)
    painter.drawRoundedRect(rect, height / 2.0, height / 2.0)
    painter.setPen(fg)
    painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)
    painter.restore()
    return rect.right()


class ThemeCard(QtWidgets.QWidget):
    """One theme in the gallery: a painted window preview, name and tagline."""

    def __init__(
        self,
        mode_id: str,
        accent_id: str | None = None,
        *,
        on_pick=None,
        on_hover=None,
        parent=None,
        base_dir: str | None = None,
    ):
        super().__init__(parent)
        self.mode_id = mode_id
        self._accent_id = accent_id
        self._base_dir = base_dir
        self._on_pick = on_pick
        self._on_hover = on_hover
        self._selected = False
        self._hovered = False
        # Painted motion state: hover lifts the preview a hair, selection pops
        # the card briefly. No QGraphicsOpacityEffect is ever attached.
        self._hover_t = 0.0
        self._hover_anim = None
        self._motion_scale = 1.0
        self.setFixedSize(CARD_WIDTH, CARD_HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._refresh_text()
        self.setAccessibleDescription(theme_data.theme_tagline(mode_id))

    def _refresh_text(self):
        full = theme_data.theme_display_name(self.mode_id)
        tokens = theme_data._palette(self.mode_id, self._accent_id)
        combo = " · ".join(value for _label, value in _combination_swatches(tokens))
        self.setToolTip(f"{full}\n{combo}")
        self.setAccessibleName(theme_data.theme_title(self.mode_id))

    def set_accent(self, accent_id: str | None) -> None:
        if accent_id == self._accent_id:
            return
        self._accent_id = accent_id
        self._refresh_text()
        self.update()

    def set_selected(self, selected: bool) -> None:
        selected = bool(selected)
        if selected == self._selected:
            return
        self._selected = selected
        self.update()

    def _animate_hover(self, target: float) -> None:
        from litebrowser.ui import motion

        # Cancel any old hover flight first: even if motion is now Reduced the
        # previous animation must not keep painting intermediate values.
        if self._hover_anim is not None:
            try:
                self._hover_anim.stop()
                self._hover_anim.deleteLater()
            except RuntimeError:
                pass
            self._hover_anim = None
        span = motion.duration(getattr(self, "_base_dir", None), "standard")
        if span <= 0 or not motion.allowed(getattr(self, "_base_dir", None)):
            self._hover_t = float(target)
            self.update()
            return
        anim = QtCore.QVariantAnimation(self)
        anim.setDuration(span)
        anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        anim.setStartValue(float(self._hover_t))
        anim.setEndValue(float(target))

        def _tick(value):
            self._hover_t = float(value)
            self.update()

        def _finished():
            if self._hover_anim is anim:
                self._hover_anim = None

        anim.valueChanged.connect(_tick)
        anim.finished.connect(_finished)
        anim.finished.connect(anim.deleteLater)
        self._hover_anim = anim
        anim.start()

    def enterEvent(self, event):
        self._hovered = True
        self._animate_hover(1.0)
        if self._on_hover:
            self._on_hover(self.mode_id)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._animate_hover(0.0)
        if self._on_hover:
            self._on_hover(None)
        super().leaveEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pick()
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._pick()
            event.accept()
            return
        super().keyPressEvent(event)

    def _pick(self):
        if self._on_pick:
            self._on_pick(self.mode_id)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = theme_data._palette(self.mode_id, self._accent_id)
        surface = _color(tokens["SURFACE"])
        rule = _color(tokens["RULE"])
        accent = _color(tokens["ACCENT"])
        outer = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)
        radius = 12.0
        # Painted motion: hover lifts the preview a hair (and lets the card
        # breathe by widening its travelling colour), selection pops the whole
        # card for a frame via _motion_scale set by motion.pop().
        hover_t = max(0.0, min(1.0, float(getattr(self, "_hover_t", 0.0))))
        scale = float(getattr(self, "_motion_scale", 1.0) or 1.0)
        if abs(scale - 1.0) > 1e-3:
            center = outer.center()
            outer = QRectF(
                center.x() - outer.width() * scale / 2.0,
                center.y() - outer.height() * scale / 2.0,
                outer.width() * scale,
                outer.height() * scale,
            )
        if self._selected:
            painter.setPen(QPen(accent, 2.0))
        elif self.hasFocus():
            painter.setPen(QPen(accent, 1.6))
        elif self._hovered:
            lifted = _color(tokens["RULE_STRONG"])
            lifted.setAlpha(int(150 + 105 * hover_t))
            painter.setPen(QPen(lifted, 1.2 + 0.4 * hover_t))
        else:
            painter.setPen(QPen(rule, 1.0))
        painter.setBrush(surface)
        painter.drawRoundedRect(outer, radius, radius)

        preview = QRectF(outer.left() + 7, outer.top() + 7 - 1.5 * hover_t, outer.width() - 14, 65 + 1.5 * hover_t)
        clip = QPainterPath()
        clip.addRoundedRect(preview, 8, 8)
        painter.save()
        painter.setClipPath(clip, Qt.ClipOperation.IntersectClip)
        paint_theme_thumbnail(painter, preview, tokens, self.mode_id)
        painter.restore()
        painter.setPen(QPen(accent if (self._selected or self.hasFocus()) else rule, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(preview, 8, 8)

        if self._selected:
            badge = 13.0
            badge_rect = QRectF(preview.right() - badge - 4, preview.top() + 4, badge, badge)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent)
            painter.drawEllipse(badge_rect)
            painter.setPen(QPen(_color(tokens["TEXT_ON_ACCENT"]), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawLine(
                QPointF(badge_rect.left() + badge * 0.28, badge_rect.center().y()),
                QPointF(badge_rect.left() + badge * 0.45, badge_rect.center().y() + badge * 0.18),
            )
            painter.drawLine(
                QPointF(badge_rect.left() + badge * 0.45, badge_rect.center().y() + badge * 0.18),
                QPointF(badge_rect.right() - badge * 0.26, badge_rect.center().y() - badge * 0.16),
            )

        family_display = tokens.get("FONT_DISPLAY", "Segoe UI")
        family_ui = tokens.get("FONT_FAMILY", "Segoe UI")
        title_rect = QRectF(outer.left() + 10, preview.bottom() + 3, outer.width() - 20, 15)
        painter.setFont(_font(family_display, 11, bold=True))
        painter.setPen(_color(tokens["TEXT"]))
        title = painter.fontMetrics().elidedText(
            theme_data.theme_title(self.mode_id), Qt.TextElideMode.ElideRight, int(title_rect.width())
        )
        painter.drawText(title_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), title)
        tagline_rect = QRectF(title_rect.left(), title_rect.bottom(), title_rect.width(), 12)
        painter.setFont(_font(family_ui, 8))
        painter.setPen(_color(tokens["TEXT_MUTED"]))
        tagline = painter.fontMetrics().elidedText(
            theme_data.theme_tagline(self.mode_id), Qt.TextElideMode.ElideRight, int(tagline_rect.width())
        )
        painter.drawText(tagline_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), tagline)
        # A dictionary-style combination strip along the bottom edge of the card.
        combo_rect = QRectF(outer.left() + 10, outer.bottom() - 11, outer.width() - 20, 4)
        _paint_combo_strip(painter, combo_rect, tokens, gap=2.0)
        painter.end()


class ThemeGallery(QtWidgets.QWidget):
    """Filterable, responsive grid of :class:`ThemeCard` widgets."""

    def __init__(
        self,
        accent_id: str | None = None,
        *,
        on_select=None,
        on_hover=None,
        parent=None,
        base_dir: str | None = None,
    ):
        super().__init__(parent)
        self._accent_id = accent_id
        self._base_dir = base_dir
        self._on_select = on_select
        self._on_hover = on_hover
        self._selected: str | None = None
        self._hovered: str | None = None
        self._filter = "all"
        self._columns = 0
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        self._cards: dict[str, ThemeCard] = {}
        self._ordered_modes: list[str] = []
        for group_id, _title, _subtitle in theme_data.THEME_GROUPS:
            for mode_id in theme_data.THEME_LABELS:
                if mode_id in theme_data.PALETTES and theme_data.theme_group(mode_id) == group_id:
                    self._ordered_modes.append(mode_id)
        for mode_id in theme_data.PALETTES:
            if mode_id not in self._ordered_modes:
                self._ordered_modes.append(mode_id)

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)
        # The grid's width is a function of the column count, so the layouts
        # must never turn their current minimum into a hard minimumSize on the
        # gallery (that would stop the Settings scroll content from shrinking).
        outer.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetNoConstraint)
        filter_row = QtWidgets.QHBoxLayout()
        filter_row.setContentsMargins(0, 0, 0, 0)
        filter_row.setSpacing(6)
        self._filter_buttons: dict[str, QtWidgets.QPushButton] = {}
        choices = [("all", "All")] + [(group_id, title) for group_id, title, _sub in theme_data.THEME_GROUPS]
        subtitles = {gid: sub for gid, _title, sub in theme_data.THEME_GROUPS}
        counts = {
            gid: sum(1 for mode in theme_data.PALETTES if theme_data.theme_group(mode) == gid)
            for gid in subtitles
        }
        for group_id, title in choices:
            # Qt treats a single ``&`` as a mnemonic marker; double it so the
            # visible chip label (e.g. "Café & weather") keeps its ampersand.
            button = QtWidgets.QPushButton(title.replace("&", "&&"))
            button.setObjectName("Chip")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(f"Theme filter: {title}")
            if group_id == "all":
                button.setToolTip(f"All {len(theme_data.PALETTES)} papers on every shelf")
            else:
                button.setToolTip(f"{counts.get(group_id, 0)} papers · {subtitles.get(group_id, title)}")
            button.clicked.connect(lambda checked=False, gid=group_id: self.set_filter(gid))
            filter_row.addWidget(button)
            self._filter_buttons[group_id] = button
        filter_row.addStretch(1)
        self._count_label = QtWidgets.QLabel("")
        self._count_label.setObjectName("MutedLabel")
        filter_row.addWidget(self._count_label)
        outer.addLayout(filter_row)

        self._shelf_note = QtWidgets.QLabel("")
        self._shelf_note.setObjectName("MutedLabel")
        self._shelf_note.setWordWrap(True)
        outer.addWidget(self._shelf_note)

        self._grid_host = QtWidgets.QWidget()
        self._grid = QtWidgets.QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(CARD_GAP)
        self._grid.setVerticalSpacing(CARD_GAP)
        self._grid.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetNoConstraint)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        outer.addWidget(self._grid_host)

        for mode_id in self._ordered_modes:
            card = ThemeCard(
                mode_id,
                self._accent_id,
                on_pick=self._pick,
                on_hover=self._hover,
                base_dir=self._base_dir,
            )
            self._cards[mode_id] = card
        self._selected = theme_data.DEFAULT_THEME
        self._cards[self._selected].set_selected(True)
        self._sync_filter_buttons()
        self._reflow(force=True)

    def _visible_modes(self) -> list[str]:
        if self._filter == "all":
            return list(self._ordered_modes)
        return [mode_id for mode_id in self._ordered_modes if theme_data.theme_group(mode_id) == self._filter]

    def _sync_filter_buttons(self) -> None:
        for group_id, button in self._filter_buttons.items():
            button.setChecked(group_id == self._filter)

    def set_filter(self, group_id: str, *, notify: bool = False) -> None:
        if group_id not in self._filter_buttons:
            group_id = "all"
        self._filter = group_id
        self._sync_filter_buttons()
        self._reflow(force=True)
        if notify and self._on_select and self._selected:
            self._on_select(self._selected)

    def current_filter(self) -> str:
        return self._filter

    def selected_id(self) -> str:
        return self._selected or theme_data.DEFAULT_THEME

    def select(self, mode_id: str, *, notify: bool = False) -> None:
        if mode_id not in self._cards:
            mode_id = theme_data.DEFAULT_THEME
        if self._filter != "all" and mode_id not in self._visible_modes():
            self._filter = "all"
            self._sync_filter_buttons()
            self._reflow(force=True)
        changed = mode_id != self._selected
        self._selected = mode_id
        for card_id, card in self._cards.items():
            card.set_selected(card_id == mode_id)
        if notify and changed and self._on_select:
            self._on_select(mode_id)

    def set_accent(self, accent_id: str | None) -> None:
        self._accent_id = accent_id
        for card in self._cards.values():
            card.set_accent(accent_id)

    def _pick(self, mode_id: str) -> None:
        self.select(mode_id, notify=True)

    def _hover(self, mode_id: str | None) -> None:
        if mode_id is None:
            # Leave can arrive after the next card's enter; keep the stage on
            # whichever card the pointer is actually over.
            mode_id = next((mid for mid, card in self._cards.items() if card.underMouse()), None)
        self._hovered = mode_id
        if self._on_hover:
            self._on_hover(mode_id)

    def minimumSizeHint(self):
        # The grid itself is as wide as its current column count, which would
        # otherwise stop a resizable scroll content from shrinking and make the
        # whole Settings page overflow when a window is resized down.  Report a
        # single-card minimum and let resizeEvent reflow the columns instead.
        hint = super().minimumSizeHint()
        return QtCore.QSize(min(CARD_WIDTH + 12, 180), hint.height())

    def sizeHint(self):
        hint = super().sizeHint()
        return QtCore.QSize(min(hint.width(), CARD_WIDTH * 2 + CARD_GAP), hint.height())

    def _column_count(self) -> int:
        width = max(self.width(), CARD_WIDTH)
        return max(1, min(6, (width + CARD_GAP) // (CARD_WIDTH + CARD_GAP)))

    def _reflow(self, *, force: bool = False) -> None:
        visible = self._visible_modes()
        columns = self._column_count()
        if not force and columns == self._columns and getattr(self, "_reflowed_filter", None) == self._filter:
            return
        self._columns = columns
        self._reflowed_filter = self._filter
        while self._grid.count():
            self._grid.takeAt(0)
        visible_set = set(visible)
        for mode_id, card in self._cards.items():
            if mode_id in visible_set:
                card.setVisible(True)
                card.setParent(self._grid_host)
            else:
                card.hide()
        for index, mode_id in enumerate(visible):
            self._grid.addWidget(self._cards[mode_id], index // columns, index % columns)
        count = len(visible)
        self._count_label.setText(f"{count} theme" + ("" if count == 1 else "s"))
        if self._filter == "all":
            shelf = "three shelves" if len(theme_data.THEME_GROUPS) == 3 else f"{len(theme_data.THEME_GROUPS)} shelves"
            note = (
                f"{len(self._ordered_modes)} papers across {shelf} — hover to preview, click to keep. "
                "The Wada shelf brews Sanzo Wada's colour combinations into café papers."
            )
        else:
            note = next(
                (sub for gid, _title, sub in theme_data.THEME_GROUPS if gid == self._filter),
                "",
            )
        self._shelf_note.setText(note)
        self._grid.invalidate()
        self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow()


class ThemePreviewStage(QtWidgets.QWidget):
    """A large, live preview of one theme with its title, mood and ink."""

    def __init__(
        self,
        mode_id: str | None = None,
        accent_id: str | None = None,
        parent=None,
        *,
        base_dir: str | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("ThemePreviewStage")
        self._base_dir = base_dir
        self._mode_id = mode_id if mode_id in theme_data.PALETTES else theme_data.DEFAULT_THEME
        self._accent_id = accent_id
        self._from_tokens: dict | None = None
        self._from_mode: str | None = None
        self._to_tokens: dict | None = None
        self._blend = 1.0
        self._blend_anim = None
        self.setFixedHeight(236)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Theme preview")
        self._refresh_text()

    def _refresh_text(self) -> None:
        title = theme_data.theme_title(self._mode_id)
        tagline = theme_data.theme_tagline(self._mode_id)
        self.setToolTip(f"{title} — {tagline}" if tagline else title)
        self.setAccessibleDescription(f"{title}. {tagline}")

    @property
    def mode_id(self) -> str:
        return self._mode_id

    def set_theme(self, mode_id: str, accent_id: str | None = None) -> None:
        if mode_id not in theme_data.PALETTES:
            mode_id = theme_data.DEFAULT_THEME
        if mode_id == self._mode_id and accent_id == self._accent_id:
            return
        previous_tokens = None
        previous_mode = None
        if mode_id != self._mode_id:
            previous_tokens = self._display_tokens()
            previous_mode = self._from_mode if self._blend < 1.0 and self._from_mode else self._mode_id
        self._mode_id = mode_id
        if accent_id is not None or self._accent_id is None:
            self._accent_id = accent_id
        self._refresh_text()
        if previous_tokens is not None:
            self._crossfade_from(previous_tokens, previous_mode)
        else:
            self.update()

    def _display_tokens(self) -> dict:
        """Tokens currently painted: the blended pair while a crossfade runs."""
        if (
            self._from_tokens is not None
            and self._to_tokens is not None
            and getattr(self, "_blend", 1.0) < 1.0
        ):
            return _blend_tokens(self._from_tokens, self._to_tokens, float(self._blend))
        return theme_data._palette(self._mode_id, self._accent_id)

    def _crossfade_from(self, previous_tokens: dict, previous_mode: str | None = None) -> None:
        from litebrowser.ui import motion

        if self._blend_anim is not None:
            try:
                self._blend_anim.stop()
            except RuntimeError:
                pass
            self._blend_anim = None
        span = motion.duration(getattr(self, "_base_dir", None), "standard")
        target_tokens = theme_data._palette(self._mode_id, self._accent_id)
        if span <= 0:
            self._from_tokens = None
            self._from_mode = None
            self._to_tokens = None
            self._blend = 1.0
            self.update()
            return
        self._from_tokens = dict(previous_tokens)
        self._from_mode = previous_mode or self._mode_id
        self._to_tokens = dict(target_tokens)
        self._blend = 0.0
        anim = QtCore.QVariantAnimation(self)
        anim.setDuration(span)
        anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)

        def _tick(value):
            self._blend = float(value)
            self.update()

        def _done():
            self._from_tokens = None
            self._from_mode = None
            self._to_tokens = None
            self._blend = 1.0
            self.update()

        anim.valueChanged.connect(_tick)
        anim.finished.connect(_done)
        anim.finished.connect(anim.deleteLater)
        self._blend_anim = anim
        self.update()
        anim.start()

    def set_accent(self, accent_id: str | None) -> None:
        if accent_id == self._accent_id:
            return
        self._accent_id = accent_id
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = self._display_tokens()
        outer = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        frame_radius = 16.0
        # The stage itself is painted with the chosen paper's hero wash so the
        # caption never looks like a grey UI panel pasted onto the theme.
        card_grad = QLinearGradient(outer.topLeft(), outer.bottomRight())
        card_grad.setColorAt(0.0, _color(tokens.get("ATMOS_HERO_A", tokens["SURFACE"])))
        card_grad.setColorAt(0.55, _color(tokens["SURFACE"]))
        card_grad.setColorAt(1.0, _color(tokens.get("ATMOS_HERO_B", tokens["SURFACE"])))
        painter.setPen(QPen(_color(tokens["RULE"]), 1.0))
        painter.setBrush(QBrush(card_grad))
        painter.drawRoundedRect(outer, frame_radius, frame_radius)

        margin = 10.0
        inner = QRectF(
            outer.left() + margin,
            outer.top() + margin,
            outer.width() - margin * 2,
            outer.height() - margin * 2,
        )
        wide = inner.width() >= 520.0
        if wide:
            preview = QRectF(inner.left(), inner.top(), inner.width() * 0.56, inner.height())
            info = QRectF(
                preview.right() + 14.0,
                inner.top(),
                inner.right() - preview.right() - 14.0,
                inner.height(),
            )
        else:
            preview_h = max(72.0, inner.height() * 0.55)
            preview = QRectF(inner.left(), inner.top(), inner.width(), preview_h)
            info = QRectF(
                inner.left(),
                preview.bottom() + 8.0,
                inner.width(),
                inner.bottom() - preview.bottom() - 8.0,
            )
        preview_radius = max(6.0, min(12.0, preview.height() * 0.06))
        clip = QPainterPath()
        clip.addRoundedRect(preview, preview_radius, preview_radius)
        blending = self._from_tokens is not None and 0.0 < self._blend < 1.0
        if blending:
            # Crossfade while the new theme settles: the outgoing light fades
            # out over the incoming one (blend 0.5 is exactly the midpoint).
            painter.save()
            painter.setClipPath(clip, Qt.ClipOperation.IntersectClip)
            paint_theme_thumbnail(painter, preview, tokens, self._mode_id)
            painter.setOpacity(max(0.0, min(1.0, (1.0 - self._blend) * 2.0)))
            paint_theme_thumbnail(painter, preview, self._from_tokens, self._from_mode or self._mode_id)
            painter.setOpacity(1.0)
            painter.restore()
        else:
            painter.save()
            painter.setClipPath(clip, Qt.ClipOperation.IntersectClip)
            paint_theme_thumbnail(painter, preview, tokens, self._mode_id)
            painter.restore()
        painter.setPen(QPen(_color(tokens["RULE"]), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(preview, preview_radius, preview_radius)
        self._paint_stage_info(painter, info, tokens, wide=wide)
        painter.end()

    def _paint_stage_info(self, painter: QPainter, info: QRectF, tokens: dict, *, wide: bool) -> None:
        """Paint the paper's title, mood chips and Wada-style combination strip."""
        if info.width() <= 20 or info.height() <= 16:
            return
        display_font = tokens.get("FONT_DISPLAY", "Segoe UI")
        ui_font = tokens.get("FONT_FAMILY", "Segoe UI")
        title = theme_data.theme_title(self._mode_id)
        tagline = theme_data.theme_tagline(self._mode_id)
        mood = theme_data.theme_mood(self._mode_id)
        light_dark = "Night" if theme_data.is_night_theme(self._mode_id) else "Day"
        mood_label = theme_data.THEME_MOOD_LABELS.get(mood, mood.title())
        group_id = theme_data.theme_group(self._mode_id)
        group_title = next((title for gid, title, _sub in theme_data.THEME_GROUPS if gid == group_id), group_id)
        swatches = [
            ("Paper", tokens.get("MAIN_BG", "#F7F3EA")),
            ("Accent", tokens.get("ACCENT", "#5F6E55")),
            ("Clay", tokens.get("CLAY", tokens.get("ACCENT", "#A9603F"))),
            ("Muted", tokens.get("TEXT_MUTED", "#6B6459")),
            ("Ink", tokens.get("TEXT", "#302D27")),
        ]
        elide = Qt.TextElideMode.ElideRight
        left_align = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        right_align = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        if wide:
            x, y, w = info.left(), info.top(), info.width()
            painter.setFont(_font(ui_font, 8, bold=True, spacing=0.8))
            painter.setPen(_color(tokens["CLAY"]))
            painter.drawText(
                QRectF(x, y, w, 12),
                left_align,
                painter.fontMetrics().elidedText(group_title.upper(), elide, int(w)),
            )
            y += 14
            painter.setFont(_font(display_font, 17, bold=True))
            painter.setPen(_color(tokens["TEXT"]))
            painter.drawText(
                QRectF(x, y, w, 26),
                left_align,
                painter.fontMetrics().elidedText(title, elide, int(w)),
            )
            y += 27
            painter.setFont(_font(ui_font, 9))
            painter.setPen(_color(tokens["TEXT_MUTED"]))
            painter.drawText(
                QRectF(x, y, w, 14),
                left_align,
                painter.fontMetrics().elidedText(tagline, elide, int(w)),
            )
            y += 20

            chip_font = _font(ui_font, 8, bold=True)
            chip_right = _paint_info_chip(
                painter,
                x,
                y,
                light_dark,
                fg=_color(tokens["TEXT_ON_ACCENT"]),
                bg=_color(tokens["ACCENT"]),
                font=chip_font,
            )
            if chip_right + 42 < info.right():
                _paint_info_chip(
                    painter,
                    chip_right + 5,
                    y,
                    mood_label,
                    fg=_color(tokens["TEXT"]),
                    bg=_color(tokens["MAIN_BG_ALT"]),
                    border=_color(tokens["RULE"]),
                    font=chip_font,
                )
            y += 26

            painter.setPen(QPen(_color(tokens["RULE"]), 1.0))
            painter.drawLine(QPointF(info.left(), y), QPointF(info.right(), y))
            y += 8

            painter.setFont(_font(ui_font, 7.5, bold=True, spacing=0.7))
            painter.setPen(_color(tokens["TEXT_MUTED"]))
            combo_label = "SANZO WADA COMBINATION" if group_id == "wada" else "COLOUR COMBINATION"
            painter.drawText(
                QRectF(info.left(), y, info.width() * 0.60, 11),
                left_align,
                combo_label,
            )
            ratio = theme_data.contrast_ratio(tokens["TEXT"], tokens["MAIN_BG"])
            painter.setPen(_color(tokens["CLAY"]))
            painter.drawText(
                QRectF(info.left() + info.width() * 0.56, y, info.width() * 0.44, 11),
                right_align,
                f"Text contrast {ratio:.1f} : 1",
            )
            y += 16
            gap = 6.0
            sw = (info.width() - gap * (len(swatches) - 1)) / len(swatches)
            tile_h = min(34.0, max(22.0, info.height() * 0.19))
            for index, (_label, value) in enumerate(swatches):
                sx = info.left() + index * (sw + gap)
                tile = QRectF(sx, y, sw, tile_h)
                painter.setPen(QPen(_color(tokens["RULE_STRONG"]), 1.0))
                painter.setBrush(_color(value))
                painter.drawRoundedRect(tile, 6.0, 6.0)
                painter.setFont(_font(ui_font, 7.5))
                painter.setPen(_color(tokens["TEXT_MUTED"]))
                painter.drawText(
                    QRectF(sx, tile.bottom() + 2, sw, 11),
                    left_align,
                    painter.fontMetrics().elidedText(str(value).upper(), elide, int(sw)),
                )
            y += tile_h + 15
            if info.bottom() - y >= 12:
                painter.setFont(_font(ui_font, 8))
                painter.setPen(_color(tokens["TEXT_MUTED"]))
                footer = f"{group_title} shelf · {light_dark.lower()} light · {mood_label.lower()}"
                painter.drawText(
                    QRectF(info.left(), y, info.width(), info.bottom() - y),
                    left_align,
                    painter.fontMetrics().elidedText(footer, elide, int(info.width())),
                )
            return

        # Compact stacked layout (small dialog / narrow column).
        x, y, w = info.left(), info.top(), info.width()
        title_h = 18.0
        meta = f"{light_dark} · {mood_label}"
        painter.setFont(_font(ui_font, 8.5, bold=True))
        meta_w = min(w * 0.48, painter.fontMetrics().horizontalAdvance(meta) + 4.0)
        painter.setPen(_color(tokens["CLAY"]))
        painter.drawText(
            QRectF(x + w - meta_w, y, meta_w, title_h),
            right_align,
            painter.fontMetrics().elidedText(meta, elide, int(meta_w)),
        )
        painter.setFont(_font(display_font, 12, bold=True))
        painter.setPen(_color(tokens["TEXT"]))
        title_w = max(40.0, w - meta_w - 8.0)
        painter.drawText(
            QRectF(x, y, title_w, title_h),
            left_align,
            painter.fontMetrics().elidedText(title, elide, int(title_w)),
        )
        y += title_h
        if info.bottom() - y >= 34:
            painter.setFont(_font(ui_font, 8))
            painter.setPen(_color(tokens["TEXT_MUTED"]))
            painter.drawText(
                QRectF(x, y, w, 12),
                left_align,
                painter.fontMetrics().elidedText(tagline, elide, int(w)),
            )
            y += 14
        remaining = info.bottom() - y
        if remaining >= 28:
            tile_h = min(20.0, remaining - 12.0)
            gap = 4.0
            sw_w = (w - gap * (len(swatches) - 1)) / len(swatches)
            for index, (_label, value) in enumerate(swatches):
                sx = x + index * (sw_w + gap)
                tile = QRectF(sx, y, sw_w, tile_h)
                painter.setPen(QPen(_color(tokens["RULE_STRONG"]), 1.0))
                painter.setBrush(_color(value))
                painter.drawRoundedRect(tile, 4.0, 4.0)
                painter.setFont(_font(ui_font, 7))
                painter.setPen(_color(tokens["TEXT_MUTED"]))
                painter.drawText(
                    QRectF(sx, tile.bottom() + 1, sw_w, 10),
                    left_align,
                    painter.fontMetrics().elidedText(str(value).upper(), elide, int(sw_w)),
                )
        elif remaining >= 12:
            _paint_combo_strip(
                painter,
                QRectF(x, y, w, min(6.0, remaining)),
                tokens,
                gap=3.0,
            )


class ThemePickerDialog(QtWidgets.QDialog):
    """Quick theme chooser for the ``/theme`` command."""

    def __init__(self, parent=None, *, base_dir: str | None = None, mode_id: str | None = None, accent_id: str | None = None):
        super().__init__(parent)
        from litebrowser.core import prefs
        from litebrowser.ui.dialogs.common import _stylesheet, ghost_button, primary_button

        self._base_dir = base_dir
        current = mode_id if mode_id in theme_data.PALETTES else (
            prefs.get_shell_theme(base_dir) if base_dir else theme_data.DEFAULT_THEME
        )
        if current not in theme_data.PALETTES:
            current = theme_data.DEFAULT_THEME
        if accent_id is None:
            accent_id = prefs.get_accent(base_dir) if base_dir else None
        self._chosen: str | None = None
        self._accent_id = accent_id

        self.setObjectName("ThemePickerDialog")
        self.setWindowTitle("Choose a theme")
        self.resize(840, 700)
        self.setMinimumSize(640, 560)
        try:
            self.setStyleSheet(_stylesheet(parent))
        except Exception:
            pass

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        title = QtWidgets.QLabel("Theme studio")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        hint = QtWidgets.QLabel(
            f"Pick a paper by its light, not just its swatch — {len(theme_data.PALETTES)} papers across "
            "café, Wada colour studies and art shelves. The preview updates live."
        )
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.preview = ThemePreviewStage(current, accent_id, self, base_dir=base_dir)
        self.preview.setFixedHeight(244)
        layout.addWidget(self.preview)
        self.gallery = ThemeGallery(
            accent_id,
            on_select=self._on_select,
            on_hover=self._on_hover,
            parent=self,
            base_dir=base_dir,
        )
        self.gallery.select(current)
        layout.addWidget(self.gallery, 1)

        buttons = QtWidgets.QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        cancel = ghost_button("Cancel")
        cancel.clicked.connect(self.reject)
        apply_button = primary_button("Apply theme")
        apply_button.setDefault(True)
        apply_button.clicked.connect(self._accept)
        buttons.addWidget(cancel)
        buttons.addWidget(apply_button)
        layout.addLayout(buttons)
        self._gallery_selected = current

    def _on_select(self, mode_id: str) -> None:
        self._gallery_selected = mode_id
        self.preview.set_theme(mode_id, self._accent_id)

    def _on_hover(self, mode_id: str | None) -> None:
        self.preview.set_theme(mode_id or self._gallery_selected, self._accent_id)

    def _accept(self) -> None:
        self._chosen = self.gallery.selected_id()
        self.accept()

    def chosen_theme(self) -> str | None:
        return self._chosen


def pick_theme(parent=None, base_dir: str | None = None) -> str | None:
    """Run the :class:`ThemePickerDialog` modally; return the chosen theme id."""
    dialog = ThemePickerDialog(parent, base_dir=base_dir)
    if dialog.exec_() == QtWidgets.QDialog.DialogCode.Accepted:
        return dialog.chosen_theme()
    return None


__all__ = [
    "AtmospherePane",
    "CARD_GAP",
    "CARD_HEIGHT",
    "CARD_WIDTH",
    "ThemeCard",
    "ThemeGallery",
    "ThemePickerDialog",
    "ThemePreviewStage",
    "paint_atmosphere",
    "paint_theme_thumbnail",
    "pick_theme",
]
