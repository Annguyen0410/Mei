"""Caches must speed theme/QSS lookups without changing their contract."""
from __future__ import annotations

import tempfile
from pathlib import Path

import litebrowser  # noqa: F401 - activates the Qt compatibility shim
from litebrowser.core import prefs, theme_data
from litebrowser.ui import theme
from litebrowser.ui.app_shell import _set_stylesheet_if_changed
from PyQt5.QtWidgets import QApplication, QWidget


def test_palette_cache_returns_independent_copies_and_matches_uncached():
    theme_data._palette_cached.cache_clear()
    first = theme_data._palette("minimal", "brass")
    expected = theme_data._palette_uncached("minimal", "brass")
    assert first == expected
    first["MAIN_BG"] = "#000000"
    second = theme_data._palette("minimal", "brass")
    assert second["MAIN_BG"] == expected["MAIN_BG"]
    assert second == expected
    info = theme_data._palette_cached.cache_info()
    assert info.hits >= 1


def test_palette_cache_handles_fallback_and_hex_accents():
    for mode, accent in (
        ("not-a-theme", "brass"),
        ("minimal-night", None),
        ("minimal", "#123456"),
        ("minimal", ""),
        ("minimal", "not-an-accent"),
    ):
        assert theme_data._palette(mode, accent) == theme_data._palette_uncached(mode, accent)


def test_main_qss_is_cached_and_still_resolves_assets():
    theme.main_qss.cache_clear()
    first = theme.main_qss("minimal", "brass")
    second = theme.main_qss("minimal", "brass")
    assert first is second
    assert "%(" not in first
    assert "chevron_up.png" in first


def test_calendar_qss_cache_tracks_profile_accent_changes():
    with tempfile.TemporaryDirectory() as tmp:
        base = str(Path(tmp) / "profile")
        prefs.ensure_profile_layout(base)
        prefs.set_shell_theme(base, "minimal")
        prefs.set_accent(base, "rose")
        rose = theme.calendar_qss(base_dir=base)
        assert theme.calendar_qss(base_dir=base) == rose
        prefs.set_accent(base, "teal")
        teal = theme.calendar_qss(base_dir=base)
        assert teal != rose
        assert theme.calendar_qss(base_dir=base) == teal


def test_shell_stylesheet_helper_skips_identical_reapply():
    app = QApplication.instance() or QApplication(["mei-theme-cache-tests"])
    widget = QWidget()
    try:
        qss = "QWidget { color: #123456; }"
        assert _set_stylesheet_if_changed(widget, qss) is True
        assert widget.styleSheet() == qss
        assert _set_stylesheet_if_changed(widget, qss) is False
        other = "QWidget { color: #654321; }"
        assert _set_stylesheet_if_changed(widget, other) is True
        assert widget.styleSheet() == other
    finally:
        widget.deleteLater()
        app.processEvents()


def test_standalone_embedded_page_keeps_qss_but_shell_hosted_page_skips_it():
    from litebrowser.ui.ai_window import AIWindow

    app = QApplication.instance() or QApplication(["mei-theme-cache-tests"])
    with tempfile.TemporaryDirectory() as tmp:
        base = prefs.ensure_profile_layout(str(Path(tmp) / "profile"))
        standalone = AIWindow(base, embedded=True)
        hosted = AIWindow(base, embedded=True, inherit_shell_qss=True)
        try:
            expected = theme.main_qss(prefs.resolved_auto_theme(base), prefs.get_accent(base))
            assert standalone.styleSheet() == expected
            assert hosted.styleSheet() == ""
        finally:
            for window in (standalone, hosted):
                window._executor.shutdown(wait=False, cancel_futures=True)
                window.deleteLater()
            app.processEvents()
