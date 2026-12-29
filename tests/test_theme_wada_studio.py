"""Sanzo Wada colour-study shelf and the redesigned Theme & atmosphere studio.

The new shelf translates 12 combinations from Sanzo Wada's ``A Dictionary of
Color Combinations`` into café papers.  These tests pin the data contract
(keys, labels, shelves, day/night siblings, contrast), the painted preview
stage (combination strip, wide and compact layouts) and the Settings studio
wiring (count badge, accent swatches, surprise button, shelf filter).
"""
from __future__ import annotations

import os
import tempfile
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401 - activates the Qt compatibility shim

from litebrowser.core import prefs, theme_data
from litebrowser.qt import QtGui, QtWidgets
from litebrowser.ui import theme, theme_art
from litebrowser.ui.shell.settings_page import SettingsPage

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["theme-wada-tests"])

WADA_MODES = (
    "wada-nadeshiko",
    "wada-asagi",
    "wada-kuchiba",
    "wada-shu",
    "wada-fuji",
    "wada-hinoki",
    "wada-uguisu",
    "wada-sumi",
    "wada-kon",
    "wada-murasaki",
    "wada-touhi",
    "wada-rikyu",
)


def _pixels(image):
    return [image.pixel(x, y) for x in range(image.width()) for y in range(image.height())]


def test_wada_shelf_has_twelve_distinct_palettes_with_labels_and_moods():
    assert len(theme_data.PALETTES) == 47
    assert len(WADA_MODES) == 12
    group_ids = {gid for gid, _title, _sub in theme_data.THEME_GROUPS}
    assert group_ids == {"cafe", "wada", "art"}
    group_title = next(title for gid, title, _sub in theme_data.THEME_GROUPS if gid == "wada")
    assert "Wada" in group_title
    reference_keys = set(theme_data.PALETTES[theme_data.DEFAULT_THEME])
    signatures = set()
    for mode in WADA_MODES:
        assert mode in theme_data.PALETTES, mode
        palette = theme_data.PALETTES[mode]
        assert set(palette) == reference_keys and len(palette) == 24, mode
        signature = tuple(sorted(palette.items()))
        assert signature not in signatures, f"{mode} duplicates another palette"
        signatures.add(signature)
        assert theme_data.theme_group(mode) == "wada", mode
        assert theme_data.theme_mood(mode) in theme_data.THEME_MOOD_LABELS
        title = theme_data.theme_title(mode)
        tagline = theme_data.theme_tagline(mode)
        assert title and tagline and "·" not in title
        assert theme_data.theme_display_name(mode) == f"{title} · {tagline}"
        tokens = theme_data._palette(mode, "brass")
        for ink, surface in (
            ("TEXT", "MAIN_BG"),
            ("TEXT", "CARD_BG"),
            ("TEXT", "SIDEBAR_BG"),
            ("TEXT", "INPUT_BG"),
            ("TEXT_MUTED", "MAIN_BG"),
            ("TEXT_MUTED", "CARD_BG"),
            ("TEXT_ON_ACCENT", "ACCENT"),
        ):
            assert theme_data.contrast_ratio(tokens[ink], tokens[surface]) >= 4.5, (mode, ink, surface)
    assert theme_data.theme_variant("wada-nadeshiko", dark=True) == "wada-murasaki"
    assert theme_data.theme_variant("wada-asagi", dark=False) == "wada-asagi"
    assert theme_data.theme_variant("wada-rikyu", dark=True) == "wada-rikyu"


def test_preview_stage_paints_the_combination_strip_at_wide_and_compact_sizes():
    for mode in ("wada-nadeshiko", "wada-sumi", "minimal"):
        for width, height in ((760, 252), (420, 236)):
            stage = theme_art.ThemePreviewStage(mode, "brass")
            stage.resize(width, height)
            stage.show()
            _app.processEvents()
            try:
                image = stage.grab().toImage()
                assert image.width() == stage.width() and image.height() == stage.height()
                pixels = _pixels(image)
                assert len(set(pixels)) >= 12, (mode, width)
                colors = {QtGui.QColor(pixel).name() for pixel in pixels}
                assert "#ff00ff" not in colors
                tokens = theme_data._palette(mode, "brass")
                # Each combination swatch colour appears somewhere in the stage.
                for key in ("ACCENT", "CLAY", "TEXT"):
                    assert tokens[key].lower() in colors, (mode, width, key)
            finally:
                stage.close()
                stage.deleteLater()
                _app.processEvents()


def test_theme_cards_include_a_combination_strip_and_full_tooltip():
    card = theme_art.ThemeCard("wada-kuchiba", "brass")
    try:
        card.resize(theme_art.CARD_WIDTH, theme_art.CARD_HEIGHT)
        card.show()
        _app.processEvents()
        image = card.grab().toImage()
        assert image.size() == card.size()
        assert len(set(_pixels(image))) >= 10
        tokens = theme_data._palette("wada-kuchiba", "brass")
        assert tokens["ACCENT"].lower() in {QtGui.QColor(pixel).name() for pixel in _pixels(image)}
        tooltip = card.toolTip()
        assert theme_data.theme_display_name("wada-kuchiba") in tooltip
        assert tokens["ACCENT"].upper() in tooltip
    finally:
        card.deleteLater()
        _app.processEvents()


def test_gallery_exposes_the_wada_shelf_and_shelf_notes():
    gallery = theme_art.ThemeGallery("brass")
    try:
        assert len(gallery._cards) == 47
        assert set(gallery._filter_buttons) == {"all", "cafe", "wada", "art"}
        gallery.set_filter("wada")
        visible = [mode for mode, card in gallery._cards.items() if not card.isHidden()]
        assert sorted(visible) == sorted(WADA_MODES)
        assert "Wada" in gallery._shelf_note.text()
        assert gallery._count_label.text() == "12 themes"
        gallery.set_filter("all")
        assert len([card for card in gallery._cards.values() if not card.isHidden()]) == 47
        assert "Sanzo Wada" in gallery._shelf_note.text()
    finally:
        gallery.deleteLater()
        _app.processEvents()


def test_settings_studio_shows_count_badge_accent_swatches_and_surprise_action():
    from test_ui_wiring import _StubShell

    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        prefs.set_auto_theme(base, False)
        prefs.set_shell_theme(base, "wada-asagi")
        prefs.set_accent(base, "teal")
        shell = _StubShell(base)
        page = SettingsPage(shell)
        try:
            page.refresh()
            studio = page.findChild(QtWidgets.QFrame, "ThemeStudio")
            assert studio is not None and studio is page.theme_studio
            assert page.lbl_theme_count.text() == "47 papers"
            assert set(page._accent_swatch_buttons) == set(theme.ACCENTS)
            assert page._accent_swatch_buttons["teal"].isChecked()
            assert not page._accent_swatch_buttons["sage"].isChecked()
            assert page.theme_gallery.selected_id() == "wada-asagi"
            assert page.theme_preview.mode_id == "wada-asagi"
            assert page.btn_surprise_theme.text() == "Surprise me"

            # Clicking a studio swatch updates the accent combo, stage and cards.
            page._accent_swatch_buttons["rose"].click()
            assert page.cmb_accent.currentData() == "rose"
            assert page.theme_gallery._accent_id == "rose"
            assert page.theme_preview._accent_id == "rose"
            assert page._accent_swatch_buttons["rose"].isChecked()
            assert not page._accent_swatch_buttons["teal"].isChecked()

            # Surprise me always lands on a different valid paper and syncs all views.
            before = page.theme_preview.mode_id
            with mock.patch("litebrowser.ui.shell.settings_page.random.choice", side_effect=lambda seq: seq[-1]):
                page.btn_surprise_theme.click()
            assert page.theme_preview.mode_id != before
            assert page.theme_gallery.selected_id() == page.theme_preview.mode_id
            assert page._current_theme_id() == page.theme_preview.mode_id

            # The theme studio keeps the scrolling settings column shrinkable.
            assert page.theme_studio.minimumSizeHint().width() <= 520
            page.resize(660, 700)
            page.show()
            _app.processEvents()
            assert page.settings_scroll.widget().minimumSizeHint().width() <= 660
        finally:
            page.close()
            page.deleteLater()
            shell.deleteLater()
            _app.processEvents()
