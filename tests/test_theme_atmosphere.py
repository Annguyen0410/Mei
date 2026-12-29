"""Theme atmospheres, painted previews and the theme studio.

Themes are more than flat colour swaps: every palette carries a mood that
shapes a quiet wash and a restraint-first motif, and the picker shows the
painted result.  These tests lock the contracts (palette keys untouched, hex
atmosphere tokens, flat studio grades), the painters (deterministic, working for
every palette) and the Settings/onboarding/new-tab integration.
"""
import inspect
import os
import re
import tempfile
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401 - activates the Qt compatibility shim

from litebrowser.browser import new_tab_page
from litebrowser.core import prefs, theme_data
from litebrowser.qt import QtCore, QtGui, QtWidgets
from litebrowser.ui import onboarding, theme, theme_art
from litebrowser.ui.shell import home_page
from litebrowser.ui.shell.settings_page import SettingsPage

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["theme-atmosphere-tests"])

ATMOS_KEYS = (
    "ATMOS_A",
    "ATMOS_B",
    "ATMOS_C",
    "ATMOS_TOP_A",
    "ATMOS_TOP_B",
    "ATMOS_RAIL_A",
    "ATMOS_RAIL_B",
    "ATMOS_HERO_A",
    "ATMOS_HERO_B",
)
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _image(mode, width=140, height=90, accent="brass"):
    image = QtGui.QImage(width, height, QtGui.QImage.Format.Format_ARGB32)
    image.fill(QtGui.QColor("#ff00ff"))
    painter = QtGui.QPainter(image)
    theme_art.paint_atmosphere(
        painter, QtCore.QRectF(0, 0, width, height), theme_data._palette(mode, accent), mode
    )
    painter.end()
    return image


def _thumbnail(mode, width=320, height=160, accent="brass"):
    image = QtGui.QImage(width, height, QtGui.QImage.Format.Format_ARGB32)
    image.fill(QtGui.QColor("#ff00ff"))
    painter = QtGui.QPainter(image)
    theme_art.paint_theme_thumbnail(
        painter, QtCore.QRectF(0, 0, width, height), theme_data._palette(mode, accent), mode
    )
    painter.end()
    return image


def _pixels(image):
    return [image.pixel(x, y) for x in range(image.width()) for y in range(image.height())]


# --------------------------------------------------------------------------- #
# metadata + tokens
# --------------------------------------------------------------------------- #
def test_every_theme_has_a_shelf_a_mood_and_a_split_label():
    group_ids = {group_id for group_id, _title, _subtitle in theme_data.THEME_GROUPS}
    assert group_ids == {"cafe", "wada", "art"}
    assert set(theme_data.THEME_GROUP_BY_THEME) == set(theme_data.PALETTES)
    assert set(theme_data.THEME_MOODS) == set(theme_data.PALETTES)
    assert set(theme_data.THEME_MOODS.values()) <= set(theme_data.THEME_MOOD_LABELS)
    assert set(theme_data.THEME_GROUP_BY_THEME.values()) <= group_ids
    for mode in theme_data.PALETTES:
        title = theme_data.theme_title(mode)
        tagline = theme_data.theme_tagline(mode)
        assert title and "·" not in title
        assert tagline
        assert theme_data.theme_display_name(mode) == f"{title} · {tagline}"
    # Unknown ids fall back to the documented default theme's direction.
    assert theme_data.theme_group("not-a-theme") == theme_data.theme_group(theme_data.DEFAULT_THEME)
    assert theme_data.theme_mood("not-a-theme") == theme_data.theme_mood(theme_data.DEFAULT_THEME)
    assert theme_data.theme_title("not-a-theme") == "not-a-theme"
    assert theme_data.theme_tagline("not-a-theme") == ""
    assert theme_data.theme_is_flat("monochrome-pro")
    assert theme_data.theme_is_flat("high-contrast")
    assert not theme_data.theme_is_flat("minimal")


def test_atmosphere_tokens_are_hex_and_stay_quiet_on_every_palette():
    for mode in theme_data.PALETTES:
        for accent in (None, "brass", "rose", "#3366cc"):
            tokens = theme_data.palette_tokens(mode, accent)
            for key in ATMOS_KEYS:
                assert HEX.match(tokens[key]), (mode, accent, key, tokens[key])
            assert tokens["ATMOS_C"] == tokens["MAIN_BG"]
            # The canvas wash must never turn into a coloured block behind type.
            assert theme_data.contrast_ratio(tokens["ATMOS_A"], tokens["MAIN_BG"]) < 1.6
            assert theme_data.contrast_ratio(tokens["ATMOS_B"], tokens["MAIN_BG"]) < 1.6
            # Hero/sheen tokens are also tonal, not saturated panels.
            assert theme_data.contrast_ratio(tokens["ATMOS_HERO_A"], tokens["CARD_BG"]) < 1.6
            assert theme_data.contrast_ratio(tokens["ATMOS_HERO_B"], tokens["CARD_BG"]) < 1.6


def test_atmosphere_never_breaks_text_contrast_on_its_surfaces():
    inks_for = {
        "ATMOS_A": ("TEXT", "TEXT_MUTED", "CLAY", "ACCENT_HOVER"),
        "ATMOS_B": ("TEXT", "TEXT_MUTED", "CLAY", "ACCENT_HOVER"),
        "ATMOS_TOP_A": ("TEXT", "TEXT_MUTED", "CLAY", "ACCENT_HOVER"),
        "ATMOS_TOP_B": ("TEXT", "TEXT_MUTED", "CLAY", "ACCENT_HOVER"),
        "ATMOS_RAIL_A": ("TEXT", "TEXT_MUTED", "ACCENT_HOVER"),
        "ATMOS_RAIL_B": ("TEXT", "TEXT_MUTED", "ACCENT_HOVER"),
        "ATMOS_HERO_A": ("TEXT", "TEXT_MUTED", "CLAY", "ACCENT_HOVER"),
        "ATMOS_HERO_B": ("TEXT", "TEXT_MUTED", "CLAY", "ACCENT_HOVER"),
    }
    for mode in theme_data.PALETTES:
        for accent in (None, "brass", "rose", "#3366cc"):
            tokens = theme_data.palette_tokens(mode, accent)
            for surface, inks in inks_for.items():
                for ink in inks:
                    assert theme_data.contrast_ratio(tokens[ink], tokens[surface]) >= 4.5, (
                        mode,
                        accent,
                        ink,
                        surface,
                    )


def test_palette_key_contract_is_untouched_by_the_art_direction():
    reference = set(theme_data.PALETTES[theme_data.DEFAULT_THEME])
    for mode, palette in theme_data.PALETTES.items():
        assert set(palette) == reference, mode
        assert len(palette) == 24


def test_atmosphere_tokens_follow_the_chosen_accent():
    plain = theme_data._palette("minimal", "brass")
    rose = theme_data._palette("minimal", "rose")
    assert plain["ATMOS_A"] != rose["ATMOS_A"]
    assert plain["ATMOS_TOP_A"] != rose["ATMOS_TOP_A"]
    assert plain["ATMOS_HERO_A"] != rose["ATMOS_HERO_A"]


def test_studio_grades_stay_flat_and_amoled_stays_black():
    for mode in ("monochrome-pro", "high-contrast"):
        tokens = theme_data._palette(mode, "brass")
        for key in ("ATMOS_A", "ATMOS_B", "ATMOS_C"):
            assert tokens[key].lower() == tokens["MAIN_BG"].lower(), (mode, key)
        for key in ("ATMOS_TOP_A", "ATMOS_TOP_B", "ATMOS_HERO_A", "ATMOS_HERO_B"):
            assert tokens[key].lower() == tokens["SURFACE"].lower(), (mode, key)
        for key in ("ATMOS_RAIL_A", "ATMOS_RAIL_B"):
            assert tokens[key].lower() == tokens["NAV_BG"].lower(), (mode, key)
    amoled = theme_data._palette("midnight-amoled", "brass")
    assert (
        amoled["ATMOS_A"].lower()
        == amoled["ATMOS_B"].lower()
        == amoled["ATMOS_C"].lower()
        == amoled["MAIN_BG"].lower()
        == "#050607"
    )
    # Chrome still gets a whisper of cool rim on AMOLED, but the canvas stays black.
    assert amoled["ATMOS_HERO_A"] != amoled["CARD_BG"]


# --------------------------------------------------------------------------- #
# QSS atmosphere
# --------------------------------------------------------------------------- #
def test_shell_qss_paints_the_atmosphere_on_chrome_hero_and_toolbar():
    qss = theme.main_qss("minimal", "brass")
    assert "%(" not in qss
    for selector in ("#ShellTopBar", "#LeftRail, #Sidebar", "#HeroCard", "#TopBar {"):
        index = qss.index(selector)
        block = qss[index:index + 520]
        assert "qlineargradient(" in block, selector
    assert qss.count("qlineargradient(") >= 4


def test_studio_qss_gradient_stops_are_all_the_same_colour():
    for mode in ("high-contrast", "monochrome-pro"):
        tokens = theme_data._palette(mode, "brass")
        qss = theme.main_qss(mode, "brass")
        assert f"stop:0 {tokens['ATMOS_TOP_A']}" in qss
        assert tokens["ATMOS_TOP_A"].lower() == tokens["ATMOS_TOP_B"].lower() == tokens["SURFACE"].lower()
        assert tokens["ATMOS_RAIL_A"].lower() == tokens["ATMOS_RAIL_B"].lower() == tokens["NAV_BG"].lower()


# --------------------------------------------------------------------------- #
# painters
# --------------------------------------------------------------------------- #
def test_every_mood_paints_a_deterministic_atmosphere_and_studio_stays_flat():
    representatives = {}
    for mode, mood in theme_data.THEME_MOODS.items():
        representatives.setdefault(mood, mode)
    for mood, mode in representatives.items():
        tokens = theme_data._palette(mode, "brass")
        image = _image(mode)
        flat = QtGui.QImage(image.size(), QtGui.QImage.Format.Format_ARGB32)
        flat.fill(QtGui.QColor(tokens["MAIN_BG"]))
        if mood == "studio":
            assert image == flat, "studio grades must not paint a wash or motif"
        else:
            assert image != flat, f"{mood} ({mode}) painted nothing"
        # Deterministic across repaints (grain / rain / stars do not jitter).
        assert _pixels(image) == _pixels(_image(mode)), mood


def test_every_palette_renders_a_thumbnail_at_card_and_stage_sizes():
    backgrounds = {}
    for mode in theme_data.PALETTES:
        small = _thumbnail(mode, 132, 66)
        large = _thumbnail(mode, 420, 170)
        assert not small.isNull() and not large.isNull()
        assert len(set(_pixels(small))) >= 4, mode
        assert len(set(_pixels(large))) >= 6, mode
        # The preview must not leak the magenta sentinel used to fill the canvas.
        assert all(QtGui.QColor(pixel).name() != "#ff00ff" for pixel in _pixels(small)), mode
        backgrounds[mode] = theme_data._palette(mode)["MAIN_BG"]
    assert len(set(backgrounds.values())) >= 20


def test_atmosphere_pane_resolves_the_profiles_resolved_theme():
    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        prefs.set_auto_theme(base, False)
        prefs.set_shell_theme(base, "cafe-night")
        prefs.set_accent(base, "rose")
        pane = theme_art.AtmospherePane(base)
        try:
            expected = theme_data._palette("cafe-night", "rose")
            assert pane._mode_id == "cafe-night"
            assert pane._tokens["MAIN_BG"] == expected["MAIN_BG"]
            assert pane._tokens["ATMOS_A"] == expected["ATMOS_A"]
            pane.resize(180, 110)
            grabbed = pane.grab().toImage()
            assert not grabbed.isNull()
            assert len(set(_pixels(grabbed))) >= 2
        finally:
            pane.deleteLater()


def test_home_canvas_uses_the_atmosphere_pane():
    source = inspect.getsource(home_page.HomeDashboardPage.__init__)
    assert "theme_art.AtmospherePane" in source
    refresh_source = inspect.getsource(home_page.HomeDashboardPage.refresh)
    assert "refresh_theme()" in refresh_source


# --------------------------------------------------------------------------- #
# theme studio (Settings), onboarding, picker, new tab
# --------------------------------------------------------------------------- #
def test_settings_theme_gallery_drives_the_combo_preview_and_save():
    from test_ui_wiring import _StubShell

    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        prefs.set_auto_theme(base, False)
        prefs.set_shell_theme(base, "matcha-day")
        prefs.set_accent(base, "teal")
        shell = _StubShell(base)
        page = SettingsPage(shell)
        try:
            page.refresh()
            assert isinstance(page.settings_scroll.widget(), theme_art.AtmospherePane)
            assert isinstance(page.theme_preview, theme_art.ThemePreviewStage)
            assert isinstance(page.theme_gallery, theme_art.ThemeGallery)
            assert len(page.theme_gallery._cards) == len(theme.PALETTES)
            assert page.theme_gallery.selected_id() == "matcha-day"
            assert page.theme_preview.mode_id == "matcha-day"
            assert page.theme_preview._accent_id == "teal"
            assert page.theme_gallery._accent_id == "teal"

            # Picking a card updates the hidden combo and the live stage.
            page.theme_gallery._cards["aurora-glass"]._pick()
            assert page.cmb_theme.currentIndex() == page._theme_ids.index("aurora-glass")
            assert page.theme_preview.mode_id == "aurora-glass"

            # The legacy combo path (used by tests and commands) follows back.
            page.cmb_theme.setCurrentIndex(page._theme_ids.index("minimal"))
            assert page.theme_gallery.selected_id() == "minimal"
            assert page.theme_preview.mode_id == "minimal"

            # Choosing another accent repaints cards and stage.
            page.cmb_accent.setCurrentIndex(page.cmb_accent.findData("rose"))
            assert page.theme_gallery._accent_id == "rose"
            assert page.theme_preview._accent_id == "rose"

            with mock.patch.object(QtWidgets.QMessageBox, "information"):
                page.save_ui()
            assert prefs.get_shell_theme(base) == "minimal"
            assert prefs.get_accent(base) == "rose"
            assert page.theme_gallery.selected_id() == "minimal"
        finally:
            page.deleteLater()
            shell.deleteLater()
            _app.processEvents()


def test_theme_gallery_groups_and_reflows_without_forcing_page_width():
    gallery = theme_art.ThemeGallery("brass")
    try:
        gallery.show()
        _app.processEvents()
        counts = {
            group_id: sum(1 for mode in theme.PALETTES if theme.theme_group(mode) == group_id)
            for group_id, _title, _subtitle in theme_data.THEME_GROUPS
        }
        gallery.resize(900, 400)
        _app.processEvents()
        visible = [mode for mode, card in gallery._cards.items() if not card.isHidden()]
        assert len(visible) == len(theme.PALETTES)

        gallery.set_filter("art")
        visible = [mode for mode, card in gallery._cards.items() if not card.isHidden()]
        assert len(visible) == counts["art"]
        assert all(theme.theme_group(mode) == "art" for mode in visible)
        gallery.set_filter("cafe")
        assert len([card for card in gallery._cards.values() if not card.isHidden()]) == counts["cafe"]
        gallery.set_filter("all")

        # Resizing reflows the columns and the width hint does not trap the
        # scrolling page at the old grid width.
        gallery.resize(320, 300)
        _app.processEvents()
        assert gallery._columns == 2
        assert gallery.minimumSizeHint().width() <= 180
        gallery.resize(160, 300)
        _app.processEvents()
        assert gallery._columns == 1
    finally:
        gallery.deleteLater()
        _app.processEvents()


def test_theme_picker_dialog_previews_and_returns_the_chosen_theme():
    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        prefs.set_auto_theme(base, False)
        prefs.set_shell_theme(base, "latte")
        prefs.set_accent(base, "brass")
        dialog = theme_art.ThemePickerDialog(None, base_dir=base)
        try:
            assert dialog.gallery.selected_id() == "latte"
            assert dialog.preview.mode_id == "latte"
            dialog.gallery._cards["cyberpunk-neon"]._pick()
            assert dialog.preview.mode_id == "cyberpunk-neon"
            dialog._accept()
            assert dialog.chosen_theme() == "cyberpunk-neon"
            assert dialog.result() == QtWidgets.QDialog.DialogCode.Accepted
        finally:
            dialog.deleteLater()
            _app.processEvents()


def test_onboarding_theme_card_uses_the_shared_painted_preview():
    assert "theme_art.paint_theme_thumbnail" in inspect.getsource(onboarding._ThemeCard)
    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        colors = dict(theme_data._palette("cafe-night", "brass"))
        colors["_accent_id"] = "brass"
        card = onboarding._ThemeCard("cafe-night", lambda: colors, lambda _mode: None, base)
        try:
            grabbed = card.grab().toImage()
            assert grabbed.width() == card.width() and grabbed.height() == card.height()
            assert len(set(_pixels(grabbed))) >= 5
        finally:
            card.deleteLater()
            _app.processEvents()


def test_new_tab_page_paints_the_same_atmosphere_and_mood():
    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        prefs.set_auto_theme(base, False)
        prefs.set_shell_theme(base, "retro-terminal")
        html = new_tab_page.build_new_tab_html(base)
        tokens = theme_data._palette("retro-terminal", prefs.get_accent(base))
        assert 'class="mood-terminal"' in html
        assert tokens["ATMOS_A"] in html
        assert "linear-gradient(135deg," in html
        assert ".mood-terminal::before" in html
        assert ".mood-studio::before" in html

        prefs.set_shell_theme(base, "high-contrast")
        studio_html = new_tab_page.build_new_tab_html(base)
        studio = theme_data._palette("high-contrast", prefs.get_accent(base))
        assert 'class="mood-studio"' in studio_html
        assert studio["ATMOS_A"].lower() == studio["ATMOS_B"].lower() == studio["MAIN_BG"].lower() == "#ffffff"
