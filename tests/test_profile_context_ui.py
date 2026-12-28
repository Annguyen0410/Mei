"""Profile-scoped theme, motion, calendar and delegate context."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import litebrowser  # noqa: E402,F401 - activates the Qt compatibility shim
from PyQt5.QtWidgets import QApplication, QListWidget, QListWidgetItem, QWidget  # noqa: E402

from litebrowser.core import prefs, theme_data  # noqa: E402
from litebrowser.ui import components, motion, theme, theme_art  # noqa: E402
from litebrowser.ui import personal_widgets as pw  # noqa: E402
from litebrowser.ui.personal_window import PersonalWindow  # noqa: E402
from litebrowser.ui.shell.settings_page import SettingsPage  # noqa: E402

_app = QApplication.instance() or QApplication(["profile-context-tests"])


class _Shell(QWidget):
    def __init__(self, base_dir):
        super().__init__()
        self.profile_dir = base_dir
        self.base_dir = base_dir
        self.app_dir = base_dir

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


def _profiles(tmp_path):
    base_a = prefs.ensure_profile_layout(str(tmp_path / "profile-a"))
    base_b = prefs.ensure_profile_layout(str(tmp_path / "profile-b"))
    mode_a = "minimal-night"
    mode_b = "minimal"
    assert mode_a in theme_data.PALETTES and mode_b in theme_data.PALETTES
    accent_a, accent_b = sorted(theme_data.ACCENTS)[:2]
    prefs.set_shell_theme(base_a, mode_a)
    prefs.set_accent(base_a, accent_a)
    prefs.set_shell_theme(base_b, mode_b)
    prefs.set_accent(base_b, accent_b)
    prefs.save_pref(base_a, "reduced_motion", "allow")
    prefs.save_pref(base_b, "reduced_motion", "reduce")
    return base_a, base_b, (mode_a, accent_a), (mode_b, accent_b)


def test_two_profiles_keep_independent_theme_accent_and_motion_settings(tmp_path):
    base_a, base_b, (mode_a, accent_a), (mode_b, accent_b) = _profiles(tmp_path)
    assert prefs.get_shell_theme(base_a) == mode_a
    assert prefs.get_shell_theme(base_b) == mode_b
    assert prefs.get_accent(base_a) == accent_a
    assert prefs.get_accent(base_b) == accent_b
    assert motion.duration(base_a, "standard") > 0
    assert motion.allowed(base_a) is True
    assert motion.duration(base_b, "standard") == 0
    assert motion.allowed(base_b) is False

    palette_a = theme.palette(base_dir=base_a)
    palette_b = theme.palette(base_dir=base_b)
    assert palette_a["MAIN_BG"] == theme_data._palette(mode_a, accent_a)["MAIN_BG"]
    assert palette_b["MAIN_BG"] == theme_data._palette(mode_b, accent_b)["MAIN_BG"]
    assert palette_a["MAIN_BG"] != palette_b["MAIN_BG"]

    # Changing one profile's preferences never leaks into the other.
    prefs.set_shell_theme(base_a, mode_b)
    prefs.set_accent(base_a, accent_b)
    prefs.save_pref(base_a, "reduced_motion", "reduce")
    assert prefs.get_shell_theme(base_b) == mode_b
    assert prefs.get_accent(base_b) == accent_b
    assert motion.duration(base_b, "standard") == 0
    assert theme.palette(base_dir=base_b)["MAIN_BG"] == palette_b["MAIN_BG"]
    assert motion.duration(base_a, "standard") == 0


def test_theme_cards_gallery_preview_dialog_and_settings_use_active_profile(tmp_path):
    base_a, base_b, (mode_a, accent_a), (mode_b, accent_b) = _profiles(tmp_path)

    gallery_a = theme_art.ThemeGallery(accent_a, base_dir=base_a)
    gallery_b = theme_art.ThemeGallery(accent_b, base_dir=base_b)
    assert gallery_a._base_dir == base_a and gallery_b._base_dir == base_b
    assert gallery_a._cards and gallery_b._cards
    assert all(card._base_dir == base_a for card in gallery_a._cards.values())
    assert all(card._base_dir == base_b for card in gallery_b._cards.values())

    card_allow = next(iter(gallery_a._cards.values()))
    card_reduce = next(iter(gallery_b._cards.values()))
    card_allow._animate_hover(1.0)
    card_reduce._animate_hover(1.0)
    assert card_allow._hover_anim is not None
    assert card_reduce._hover_anim is None
    assert card_reduce._hover_t == 1.0
    card_allow._animate_hover(0.0)
    card_reduce._animate_hover(0.0)
    gallery_a.deleteLater()
    gallery_b.deleteLater()
    _app.processEvents()

    stage_a = theme_art.ThemePreviewStage(mode_a, accent_a, base_dir=base_a)
    stage_b = theme_art.ThemePreviewStage(mode_b, accent_b, base_dir=base_b)
    assert stage_a._base_dir == base_a and stage_b._base_dir == base_b
    stage_a.set_theme(mode_b, accent_b)
    stage_b.set_theme(mode_a, accent_a)
    assert stage_a._blend_anim is not None
    assert stage_b._blend_anim is None
    assert stage_b._from_tokens is None and stage_b._blend == 1.0
    if stage_a._blend_anim is not None:
        stage_a._blend_anim.stop()
    stage_a.deleteLater()
    stage_b.deleteLater()
    _app.processEvents()

    dialog = theme_art.ThemePickerDialog(base_dir=base_a)
    assert dialog._base_dir == base_a
    assert dialog.preview._base_dir == base_a
    assert dialog.gallery._base_dir == base_a
    assert dialog.preview.mode_id == mode_a
    assert dialog.gallery.selected_id() == mode_a
    assert all(card._base_dir == base_a for card in dialog.gallery._cards.values())
    # Choosing another card crossfades according to profile A's Allow setting.
    dialog._on_select(mode_b)
    assert dialog.preview.mode_id == mode_b
    assert dialog.preview._blend_anim is not None
    if dialog.preview._blend_anim is not None:
        dialog.preview._blend_anim.stop()
    dialog.deleteLater()
    _app.processEvents()

    dialog_reduce = theme_art.ThemePickerDialog(base_dir=base_b)
    dialog_reduce._on_select(mode_a)
    assert dialog_reduce.preview.mode_id == mode_a
    assert dialog_reduce.preview._blend_anim is None
    dialog_reduce.deleteLater()
    _app.processEvents()

    shell = _Shell(base_a)
    page = SettingsPage(shell)
    try:
        assert page._settings_pane._base_dir == base_a
        assert page.theme_preview._base_dir == base_a
        assert page.theme_gallery._base_dir == base_a
        assert all(card._base_dir == base_a for card in page.theme_gallery._cards.values())
    finally:
        page.close()
        page.deleteLater()
        shell.deleteLater()
        _app.processEvents()


def test_theme_gallery_escapes_ampersand_in_chip_label_preserving_semantics(tmp_path):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    groups = [(gid, title) for gid, title, _sub in theme_data.THEME_GROUPS if "&" in title]
    assert groups, "expected a theme group with an ampersand in its title"
    gallery = theme_art.ThemeGallery(sorted(theme_data.ACCENTS)[0], base_dir=base)
    try:
        for gid, title in groups:
            button = gallery._filter_buttons[gid]
            # Qt stores one & as the mnemonic marker; && renders as a literal &.
            assert button.text() == title.replace("&", "&&")
            assert button.accessibleName() == f"Theme filter: {title}"
            assert "&&" in button.text()
    finally:
        gallery.deleteLater()
        _app.processEvents()


def test_calendar_and_delegates_paint_with_the_active_profile_palette(tmp_path, monkeypatch):
    base_a, base_b, _a_prefs, _b_prefs = _profiles(tmp_path)
    real_palette = theme.palette

    cal = pw.MeiMonthCalendar(base_dir=base_a)
    cal.resize(340, 312)
    cal.show()
    _app.processEvents()
    calls = []

    def spy(*args, **kwargs):
        calls.append(kwargs.get("base_dir", args[0] if args else None))
        return real_palette(*args, **kwargs)

    monkeypatch.setattr(theme, "palette", spy)
    try:
        cal.grab()
        _app.processEvents()
        assert calls and all(call == base_a for call in calls), calls
    finally:
        cal.close()
        cal.deleteLater()
        _app.processEvents()

    delegate_types = (
        pw.NoteRowDelegate,
        pw.FileRowDelegate,
        pw.TaskRowDelegate,
        pw.SiteRowDelegate,
        components.LedgerRowDelegate,
    )
    for delegate_type in delegate_types:
        delegate = delegate_type(base_dir=base_b)
        assert delegate._base_dir == base_b, delegate_type.__name__

    # Painted rows actually consult the delegate's profile context.
    calls.clear()
    listing = QListWidget()
    listing.setItemDelegate(pw.NoteRowDelegate(listing, base_dir=base_b))
    item = QListWidgetItem("")
    item.setData(pw.NOTE_ROW_ROLE, {"title": "Note", "category": "Cat", "meta": "today"})
    listing.addItem(item)
    listing.resize(320, 76)
    listing.show()
    _app.processEvents()
    listing.grab()
    _app.processEvents()
    assert base_b in calls and all(call == base_b for call in calls), calls
    listing.close()
    listing.deleteLater()
    _app.processEvents()

    calls.clear()
    ledger = QListWidget()
    ledger.setItemDelegate(components.LedgerRowDelegate(ledger, base_dir=base_b))
    ledger.addItem(QListWidgetItem("A ledger row"))
    ledger.resize(360, 76)
    ledger.show()
    _app.processEvents()
    ledger.grab()
    _app.processEvents()
    assert base_b in calls and all(call == base_b for call in calls), calls
    ledger.close()
    ledger.deleteLater()
    _app.processEvents()


def test_personal_window_passes_profile_to_calendar_and_page_delegates(tmp_path):
    base = prefs.ensure_profile_layout(str(tmp_path / "profile"))
    prefs.save_pref(base, "reduced_motion", "reduce")
    window = PersonalWindow(base, embedded=True)
    try:
        assert window.calendar_widget._base_dir == base
        for list_name in ("notes_list", "tasks_list", "files_list", "sites_list", "boards_list"):
            listing = getattr(window, list_name)
            delegate = listing.itemDelegate()
            assert delegate._base_dir == base, list_name
    finally:
        window.close()
        window.deleteLater()
        _app.processEvents()
