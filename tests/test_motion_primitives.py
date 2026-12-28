"""Shared motion primitives (ui/motion.py) and the painted animation state
they drive. Every animation must settle instantly under Reduced motion and
leave the widget in its plain end state (no stuck properties or offsets)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401
from PyQt5.QtCore import QDate
from PyQt5.QtWidgets import QApplication, QLabel, QWidget

from litebrowser.core import prefs
from litebrowser.ui import motion
from litebrowser.ui.theme_art import ThemePreviewStage

_app = QApplication.instance() or QApplication(["mei-motion-tests"])


def _pump(ms):
    """Run the event loop for a real ``ms`` so timers and animations advance."""
    from PyQt5.QtCore import QEventLoop, QTimer
    from PyQt5.QtTest import QTest

    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()
    QTest.qWait(0)


def _profile(tmp_path, mode):
    base = prefs.ensure_profile_layout(os.path.join(str(tmp_path), f"profile-{mode}"))
    prefs.save_pref(base, "onboarding_done", True)
    prefs.save_pref(base, "reduced_motion", mode)
    return base


def test_reduced_motion_makes_every_helper_settle_synchronously(tmp_path):
    base = _profile(tmp_path, "reduce")
    assert motion.duration(base, "standard") == 0
    assert not motion.allowed(base)

    seen = []
    widget = QLabel("status")
    animation = motion.flight(widget, 0.0, 1.0, seen.append, base_dir=base)
    assert animation is None
    assert seen == [1.0]

    label = QLabel("x")
    label.setObjectName("StatusPill")
    motion.pulse_property(label, "pulse", base_dir=base)
    _pump(120)
    assert label.property("pulse") is False

    bar = _ScrollBar(0, 100)
    assert motion.scroll_to(bar, 40, base_dir=base) is None
    assert bar.value() == 40

    assert motion.rise(widget, 8, base_dir=base) is None
    widget._motion_scale = 1.06
    assert motion.pop(widget, 1.05, base_dir=base) is None
    assert widget._motion_scale == 1.0
    assert motion.fade_in_widget(widget, base_dir=base) is None
    assert getattr(widget, "_motion_fade", None) is None


def test_reveal_step_is_monotone_and_complete_at_the_end(tmp_path):
    base = _profile(tmp_path, "allow")
    span = motion.duration(base, "standard")
    assert span > 0
    message = "Saved your snapshot"
    half = motion.reveal_step(message, span / 2, base_dir=base)
    assert message.startswith(half)
    assert 0 < len(half) < len(message)
    assert motion.reveal_step(message, span, base_dir=base) == message
    assert motion.reveal_step(message, span * 2, base_dir=base) == message
    # Reduced motion: the whole line at once.
    reduced = _profile(tmp_path, "reduce")
    assert motion.reveal_step(message, 1, base_dir=reduced) == message


def test_flight_runs_to_the_end_value(tmp_path):
    base = _profile(tmp_path, "allow")
    target = QWidget()
    values = []
    animation = motion.flight(target, 0.0, 1.0, values.append, base_dir=base)
    assert animation is not None
    _pump(400)
    assert values and abs(values[-1] - 1.0) < 1e-6


class _ScrollBar(QWidget):
    def __init__(self, low, high):
        super().__init__()
        self._low, self._high, self._value = low, high, low

    def minimum(self):
        return self._low

    def maximum(self):
        return self._high

    def value(self):
        return self._value

    def setValue(self, value):
        self._value = max(self._low, min(self._high, int(value)))


def test_pulse_property_flashes_and_clears(tmp_path):
    base = _profile(tmp_path, "allow")
    label = QLabel("saved")
    label.setObjectName("StatusPill")
    label.show()
    assert motion.pulse_property(label, "pulse", base_dir=base) >= 60
    assert label.property("pulse") is True
    _pump(300)
    assert label.property("pulse") is False
    label.close()


def test_pulse_property_reduced_settles_without_creating_a_timer(tmp_path):
    base = _profile(tmp_path, "reduce")
    label = QLabel("saved")
    label.setObjectName("StatusPill")
    assert motion.pulse_property(label, "pulse", base_dir=base) == 0
    assert label.property("pulse") is False
    assert getattr(label, "_pulse_timer", None) is None

    # A timer left over from Allow mode is stopped and the transient QSS state
    # is cleared synchronously when Reduced motion takes over.
    allow = _profile(tmp_path, "allow")
    label2 = QLabel("saved")
    label2.setObjectName("StatusPill")
    assert motion.pulse_property(label2, "pulse", base_dir=allow) >= 60
    timer = label2._pulse_timer
    assert timer.isActive()
    assert label2.property("pulse") is True
    prefs.save_pref(allow, "reduced_motion", "reduce")
    assert motion.pulse_property(label2, "pulse", base_dir=allow) == 0
    assert label2.property("pulse") is False
    assert timer.isActive() is False
    label.deleteLater()
    label2.deleteLater()
    _app.processEvents()


def test_pop_settles_at_scale_one_and_cleans_timers_in_both_modes(tmp_path):
    allow = _profile(tmp_path, "allow")
    widget = QWidget()
    animation = motion.pop(widget, 1.05, base_dir=allow)
    assert animation is not None
    _pump(500)
    assert widget._motion_scale == 1.0

    reduce = _profile(tmp_path, "reduce")
    widget._motion_scale = 1.05
    assert motion._settle_scale(widget, reduce) is None
    assert widget._motion_scale == 1.0
    widget.deleteLater()
    _app.processEvents()


def test_reduced_motion_cancels_running_hover_and_crossfade(tmp_path):
    from litebrowser.ui.theme_art import ThemeCard

    base = _profile(tmp_path, "allow")
    card = ThemeCard("minimal", "brass", base_dir=base)
    card._animate_hover(1.0)
    assert card._hover_anim is not None
    prefs.save_pref(base, "reduced_motion", "reduce")
    card._animate_hover(0.0)
    assert card._hover_anim is None
    assert card._hover_t == 0.0
    _pump(120)
    assert card._hover_t == 0.0

    stage = ThemePreviewStage("minimal", "brass", base_dir=base)
    prefs.save_pref(base, "reduced_motion", "allow")
    stage.set_theme("minimal-night", "brass")
    assert stage._blend_anim is not None and stage._from_tokens is not None
    prefs.save_pref(base, "reduced_motion", "reduce")
    stage.set_theme("minimal", "brass")
    assert stage._blend_anim is None
    assert stage._from_tokens is None and stage._to_tokens is None
    assert stage._blend == 1.0
    _pump(120)
    assert stage._from_tokens is None and stage._blend == 1.0
    card.deleteLater()
    stage.deleteLater()
    _app.processEvents()


def test_rise_reduced_settles_to_target_when_cancelling_an_active_flight(tmp_path):
    base = _profile(tmp_path, "allow")
    widget = QWidget()
    widget.move(100, 100)
    assert motion.rise(widget, 8, base_dir=base) is not None
    assert widget.pos().y() != 100
    prefs.save_pref(base, "reduced_motion", "reduce")
    assert motion.rise(widget, 8, base_dir=base) is None
    assert widget.pos().x() == 100 and widget.pos().y() == 100
    _pump(100)
    assert widget.pos().x() == 100 and widget.pos().y() == 100
    widget.deleteLater()
    _app.processEvents()


def test_focus_heatmap_reduced_motion_stops_existing_timer(tmp_path):
    from litebrowser.services import focus_service
    from litebrowser.ui.focus_heatmap import FocusHeatmap

    base = _profile(tmp_path, "allow")
    focus_service.start_focus(base, minutes=25, label="Reading")
    focus_service.stop_focus(base, complete=True)
    heatmap = FocusHeatmap()
    heatmap.resize(560, 120)
    heatmap.show()
    heatmap.refresh(base)
    assert heatmap._anim_timer is not None and heatmap._anim_timer.isActive()
    prefs.save_pref(base, "reduced_motion", "reduce")
    heatmap.refresh(base)
    assert heatmap._anim_timer.isActive() is False
    assert heatmap._reveal_t == 1.0 and heatmap._pulse_t == 1.0
    heatmap.close()
    heatmap.deleteLater()
    _app.processEvents()


def test_theme_preview_crossfade_is_non_destructive(tmp_path):
    assert _profile(tmp_path, "allow")
    stage = ThemePreviewStage("minimal", "brass")
    stage.resize(420, 214)
    stage.show()
    _app.processEvents()
    before = stage.grab().toImage()
    stage.set_theme("midnight-amoled", "brass")
    assert stage.mode_id == "midnight-amoled"
    _pump(400)
    after = stage.grab().toImage()
    assert after != before
    # Once settled, the stage paints the plain palette again (no stale blend).
    assert stage._from_tokens is None and stage._blend == 1.0
    stage.close()


def test_calendar_selection_glides_and_lands(tmp_path):
    from litebrowser.ui.personal_widgets import MeiMonthCalendar

    calendar = MeiMonthCalendar()
    calendar.resize(340, 310)
    calendar.show()
    _app.processEvents()
    calendar.grab()
    calendar.setSelectedDate(QDate(2026, 12, 20))
    _pump(350)
    center = calendar._day_center(QDate(2026, 12, 20))
    assert abs(calendar._sel_center.x() - center.x()) < 0.6
    assert abs(calendar._sel_center.y() - center.y()) < 0.6
    calendar.close()


def test_heatmap_entrance_settles_to_the_plain_ribbon(tmp_path):
    from litebrowser.services import focus_service
    from litebrowser.ui.focus_heatmap import FocusHeatmap

    base = _profile(tmp_path, "allow")
    focus_service.start_focus(base, minutes=25, label="Reading")
    focus_service.stop_focus(base, complete=True)
    heatmap = FocusHeatmap()
    heatmap.resize(560, 120)
    heatmap.show()
    heatmap.refresh(base)
    _pump(1100)
    assert heatmap._reveal_t == 1.0
    assert heatmap._pulse_t == 1.0
    image = heatmap.grab().toImage()
    assert image.width() == heatmap.width()
    heatmap.close()
