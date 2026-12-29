"""Small, shared motion primitives for Mei's "modern but quiet" feel.

The application-wide animation budget lives in ``core.prefs``:
``reduced_motion_enabled(base_dir)`` turns everything off and
``motion_duration_ms(base_dir, transition)`` returns zero when it does, so
every helper here settles synchronously and leaves no timers behind under
Reduced motion or an unreadable profile.

Design rules learned the hard way on this Qt build:

* Never wrap native controls in a ``QGraphicsOpacityEffect``: removing the
  effect from its own ``finished`` callback can delete the emitting C++ object
  mid-signal and take the window down. Fades are done by painting or by a
  timed show/hide instead.
* ``QVariantAnimation`` driven flights (geometry, scroll, value, text reveal)
  are safe. Each one is parented to its target widget, tracked on it so a
  second animation replaces the first, and guarded against a widget deleted
  mid-flight.
* Every helper takes the profile ``base_dir`` so the Settings "Reduce motion"
  choice is honoured per profile, not just per process.
"""
from __future__ import annotations

from litebrowser.core import prefs
from litebrowser.qt import QtCore, QtGui

QEasingCurve = QtCore.QEasingCurve
QPoint = QtCore.QPoint
QTimer = QtCore.QTimer
QVariantAnimation = QtCore.QVariantAnimation

# Transition roles accepted by ``prefs.motion_duration_ms``.
MICRO = "micro"
FAST = "fast"
STANDARD = "standard"
WORKSPACE = "workspace"
DIALOG = "dialog"
SLOW = "slow"

# Standard modern easings: entering things decelerate into place, moving
# things glide in and out, small feedback snaps.
EASE_OUT = QEasingCurve.Type.OutCubic
EASE_OUT_SOFT = QEasingCurve.Type.OutQuad
EASE_IN = QEasingCurve.Type.InCubic
EASE_IN_OUT = QEasingCurve.Type.InOutQuad


def _pref_base(base_dir):
    """Resolve an explicit base dir or the process default without importing
    the whole shell; an unreadable profile means "no motion" rather than a
    crash in a paint path."""
    return base_dir if base_dir is not None else prefs.DEFAULT_BASE_DIR


def duration(base_dir=None, transition: str = STANDARD) -> int:
    """Animation length in milliseconds; ``0`` means settle immediately."""
    try:
        return max(0, int(prefs.motion_duration_ms(_pref_base(base_dir), transition)))
    except Exception:
        return 0


def allowed(base_dir=None) -> bool:
    """Whether non-essential motion is permitted for this profile."""
    try:
        return not prefs.reduced_motion_enabled(_pref_base(base_dir))
    except Exception:
        return False


def _safe_call(fn, *args):
    try:
        fn(*args)
    except RuntimeError:
        # The target was deleted mid-flight (page swap): a dead widget in a
        # slot must never abort the whole app.
        pass


def _cancel_tracked(owner) -> None:
    """Stop a still-running animation previously tracked on ``owner``."""
    previous = getattr(owner, "_motion_animation", None)
    if previous is None:
        return
    try:
        previous.stop()
    except RuntimeError:
        pass


def _track(owner, animation) -> None:
    """Remember ``animation`` on ``owner`` and stop any previous one."""
    previous = getattr(owner, "_motion_animation", None)
    if previous is not None and previous is not animation:
        try:
            previous.stop()
        except RuntimeError:
            pass
    try:
        owner._motion_animation = animation
    except (AttributeError, RuntimeError):
        pass


def flight(owner, start, end, on_value, *, transition: str = STANDARD, base_dir=None,
           easing=None, on_finished=None, parent=None):
    """Animate a value from ``start`` to ``end``, calling ``on_value(value)``.

    Returns the running ``QVariantAnimation`` (also stored as
    ``owner._motion_animation``) or ``None`` when motion is disabled or the
    values are equal. Under Reduced motion ``on_value(end)`` runs once and
    ``on_finished()`` runs immediately, so callers never branch.
    """
    span = duration(base_dir, transition)
    if span <= 0 or start == end:
        if span <= 0:
            _cancel_tracked(owner)
        _safe_call(on_value, end)
        if on_finished is not None:
            _safe_call(on_finished)
        return None
    animation = QVariantAnimation(parent if parent is not None else owner)
    animation.setDuration(span)
    animation.setEasingCurve(easing if easing is not None else EASE_OUT)
    animation.setStartValue(start)
    animation.setEndValue(end)

    def _tick(value):
        _safe_call(on_value, value)

    def _done():
        if on_finished is not None:
            _safe_call(on_finished)

    animation.valueChanged.connect(_tick)
    animation.finished.connect(_done)
    animation.finished.connect(animation.deleteLater)
    _track(owner, animation)
    animation.start()
    return animation


def scroll_to(bar, target: int, *, transition: str = WORKSPACE, base_dir=None, duration_ms=None):
    """Glide a scroll bar to ``target`` (clamped to its range)."""
    if bar is None:
        return None
    try:
        low, high = int(bar.minimum()), int(bar.maximum())
    except RuntimeError:
        return None
    target = max(low, min(high, int(target)))
    start = int(bar.value())
    if start == target:
        return None
    span = duration(base_dir, transition) if duration_ms is None else max(0, int(duration_ms))
    if span <= 0:
        _cancel_tracked(bar)
        bar.setValue(target)
        return None
    animation = QVariantAnimation(bar)
    animation.setDuration(span)
    animation.setEasingCurve(EASE_OUT)
    animation.setStartValue(float(start))
    animation.setEndValue(float(target))

    def _tick(value):
        _safe_call(bar.setValue, int(round(float(value))))

    animation.valueChanged.connect(_tick)
    animation.finished.connect(animation.deleteLater)
    _track(bar, animation)
    animation.start()
    return animation


def pulse_property(widget, name: str = "pulse", *, transition: str = MICRO, base_dir=None):
    """Flash a boolean Qt property to trigger a QSS ``[pulse="true"]`` rule.

    QSS has no transitions, so the flash is one frame of the stylesheet's
    transient state: the property turns true, the widget is re-polished so
    the rule paints, then a single-shot timer clears it after ``transition``.
    Returns the flash length in ms.
    """
    if widget is None:
        return 0
    span = duration(base_dir, transition)

    def _apply(value):
        try:
            widget.setProperty(name, value)
            style = widget.style()
            if style is not None:
                style.unpolish(widget)
                style.polish(widget)
            widget.update()
        except RuntimeError:
            pass

    if span <= 0:
        # Reduced motion: settle synchronously, clear any previous flash, and
        # leave no timer (or transient QSS property) behind.
        timer = getattr(widget, "_pulse_timer", None)
        if timer is not None:
            try:
                timer.stop()
            except RuntimeError:
                pass
        _apply(False)
        return 0
    span = max(60, span)
    _apply(True)
    timer = getattr(widget, "_pulse_timer", None)
    if timer is None:
        timer = QTimer(widget)
        timer.setSingleShot(True)
        try:
            widget._pulse_timer = timer
        except (AttributeError, RuntimeError):
            pass
        # A QObject receiver parented to the widget keeps the Python callback
        # alive as long as the widget; a C++-owned lambda can outlive its
        # Python frame and crash the interpreter when the timer fires.
        try:
            receiver = _PulseReceiver(widget)
            widget._pulse_receiver = receiver
            timer.timeout.connect(receiver.clear)
        except (AttributeError, RuntimeError, TypeError):
            pass
    try:
        # The timer is reused across calls; its receiver must clear whichever
        # property the latest call pulsed.
        widget._pulse_name = name
    except (AttributeError, RuntimeError):
        pass
    timer.start(span)
    return span


class _PulseReceiver(QtCore.QObject):
    """Timer target that clears the widget's pulsed property."""

    def __init__(self, widget):
        super().__init__(widget)
        self._widget = widget

    def clear(self) -> None:
        try:
            name = getattr(self._widget, "_pulse_name", "pulse")
        except RuntimeError:
            return
        _pulse_timeout(self._widget, name)


def _pulse_timeout(widget, name: str) -> None:
    """Clear a pulsed property after its micro transition."""
    try:
        widget.setProperty(name, False)
        style = widget.style()
        if style is not None:
            style.unpolish(widget)
            style.polish(widget)
        widget.update()
    except RuntimeError:
        pass


def fade_in_widget(widget, *, transition: str = STANDARD, base_dir=None):
    """A paint-only opacity ramp for a freshly shown page or card.

    Never uses ``QGraphicsOpacityEffect`` (see the module docstring). Instead
    the widget is grabbed once to a pixmap and an event filter overlays that
    snapshot through ``QPainter.setOpacity`` while a progress value climbs
    from 0 to 1; the filter removes itself at the end. The widget's own
    ``paintEvent`` never changes, so native controls and stylesheets are
    untouched. Under Reduced motion this is a no-op.
    """
    if widget is None:
        return None
    span = duration(base_dir, transition)
    if span <= 0:
        _cancel_tracked(widget)
        previous_overlay = getattr(widget, "_motion_fade", None)
        if previous_overlay is not None:
            try:
                previous_overlay.finish()
            except RuntimeError:
                pass
            try:
                widget._motion_fade = None
            except (AttributeError, RuntimeError):
                pass
        return None
    try:
        snapshot = widget.grab()
    except RuntimeError:
        return None
    if snapshot.isNull():
        return None
    state = {"progress": 0.0}
    animation = QVariantAnimation(widget)
    animation.setDuration(span)
    animation.setEasingCurve(EASE_OUT)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    filter_obj = _FadeOverlay(widget, snapshot, state, animation)
    animation.valueChanged.connect(filter_obj.step)
    animation.finished.connect(filter_obj.finish)
    animation.finished.connect(animation.deleteLater)
    _track(widget, animation)
    widget._motion_fade = filter_obj
    try:
        widget.installEventFilter(filter_obj)
    except RuntimeError:
        return None
    animation.start()
    return animation


class _FadeOverlay(QtCore.QObject):
    """Event filter that paints a snapshot over its widget while fading."""

    def __init__(self, widget, snapshot, state, animation):
        super().__init__(widget)
        self._widget = widget
        self._snapshot = snapshot
        self._state = state
        self._animation = animation
        self._active = True

    def step(self, value):
        self._state["progress"] = float(value)
        try:
            self._widget.update()
        except RuntimeError:
            pass

    def finish(self):
        self._active = False
        try:
            self._widget.removeEventFilter(self)
            if getattr(self._widget, "_motion_fade", None) is self:
                self._widget._motion_fade = None
            self._widget.update()
        except RuntimeError:
            pass
        self.deleteLater()

    def eventFilter(self, obj, event):
        if not self._active or obj is not self._widget:
            return False
        if event.type() == QtCore.QEvent.Type.Paint:
            progress = self._state.get("progress", 1.0)
            if progress >= 1.0:
                return False
            painter = QtGui.QPainter(self._widget)
            # out = new content (1 - progress); old snapshot fades away.
            painter.setOpacity(max(0.0, 1.0 - progress))
            painter.drawPixmap(0, 0, self._snapshot)
            painter.end()
        return False


def pop(widget, amount: float = 1.06, *, transition: str = MICRO, base_dir=None):
    """A tiny press feedback: scale a painted widget up and back down.

    Works on widgets that read ``_motion_scale`` while painting (theme cards,
    month cells). The value always ends at exactly ``1.0``; under Reduced
    motion it is set there immediately.
    """
    if widget is None:
        return None

    def _set(scale):
        try:
            widget._motion_scale = float(scale)
            widget.update()
        except RuntimeError:
            pass

    anim = flight(
        widget,
        1.0,
        float(amount),
        _set,
        transition=transition,
        base_dir=base_dir,
        easing=EASE_OUT,
        on_finished=None,
    )
    if anim is None:
        # Reduced motion (or equal start/end): flight already settled its
        # callback at ``amount``; the final resting state must be 1.0.
        _set(1.0)
        return None
    anim.finished.connect(lambda: _settle_scale(widget, base_dir))
    return anim


def _settle_scale(widget, base_dir=None):
    """Pop down: second, shorter leg back to 1.0."""
    try:
        currently = float(getattr(widget, "_motion_scale", 1.0))
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None
    if abs(currently - 1.0) < 1e-6:
        return None
    span = duration(base_dir, MICRO)

    def _set(scale):
        try:
            widget._motion_scale = float(scale)
            widget.update()
        except RuntimeError:
            pass

    if span <= 0:
        _set(1.0)
        return None
    span = max(80, span)
    animation = QVariantAnimation(widget)
    animation.setDuration(span)
    animation.setEasingCurve(EASE_OUT_SOFT)
    animation.setStartValue(currently)
    animation.setEndValue(1.0)
    animation.valueChanged.connect(_set)
    animation.finished.connect(animation.deleteLater)
    _track(widget, animation)
    animation.start()
    return animation


def reveal_step(message: str, elapsed_ms: float, *, transition: str = STANDARD,
                base_dir=None, min_chars: int = 1) -> str:
    """The visible prefix of ``message`` after ``elapsed_ms`` of revealing."""
    if not message:
        return ""
    span = duration(base_dir, transition)
    if span <= 0:
        return message
    progress = max(0.0, min(1.0, float(elapsed_ms) / float(span)))
    # Ease-out so the line lands softly rather than ticking like a teletype.
    eased = 1.0 - (1.0 - progress) ** 2.6
    count = max(min_chars, int(round(len(message) * eased)))
    return message[: min(len(message), count)]


def fade_window(widget, *, start: float = 0.0, end: float = 1.0,
                transition: str = STANDARD, base_dir=None, easing=None,
                on_finished=None):
    """Fade a top-level window/dialog through its native ``windowOpacity``.

    Unlike ``QGraphicsOpacityEffect``, window opacity is composited by the
    window manager and never wraps child widgets, so native controls and
    popup hit-testing stay intact. Under Reduced motion the final opacity is
    applied synchronously with no animation or timer.
    """
    if widget is None:
        return None
    try:
        widget.setWindowOpacity(float(start))
    except (AttributeError, RuntimeError, TypeError):
        return None

    def _set(value):
        _safe_call(widget.setWindowOpacity, max(0.0, min(1.0, float(value))))

    return flight(
        widget,
        float(start),
        float(end),
        _set,
        transition=transition,
        base_dir=base_dir,
        easing=easing if easing is not None else EASE_OUT,
        on_finished=on_finished,
    )


def rise(widget, offset: int = 8, *, transition: str = DIALOG, base_dir=None):
    """Slide a freshly shown popup/card into place over ``transition``.

    The widget must already be at its final position when this is called: the
    flight moves it from ``offset`` px below to where it is. Under Reduced
    motion it stays put.
    """
    if widget is None:
        return None
    span = duration(base_dir, transition)
    if span <= 0:
        _cancel_tracked(widget)
        target = getattr(widget, "_motion_rise_target", None)
        if target is not None:
            _safe_call(widget.move, target)
        return None
    try:
        target = widget.pos()
    except RuntimeError:
        return None
    try:
        widget._motion_rise_target = QPoint(target)
    except (AttributeError, RuntimeError):
        pass
    start = QPoint(target.x(), target.y() + int(offset))
    animation = QVariantAnimation(widget)
    animation.setDuration(span)
    animation.setEasingCurve(EASE_OUT)
    animation.setStartValue(start)
    animation.setEndValue(target)

    def _tick(value):
        _safe_call(widget.move, value)

    animation.valueChanged.connect(_tick)
    animation.finished.connect(animation.deleteLater)
    _track(widget, animation)
    widget.move(start)
    animation.start()
    return animation


__all__ = [
    "DIALOG",
    "EASE_IN",
    "EASE_IN_OUT",
    "EASE_OUT",
    "EASE_OUT_SOFT",
    "FAST",
    "MICRO",
    "SLOW",
    "STANDARD",
    "WORKSPACE",
    "allowed",
    "duration",
    "flight",
    "fade_in_widget",
    "fade_window",
    "pop",
    "pulse_property",
    "reveal_step",
    "rise",
    "scroll_to",
]
