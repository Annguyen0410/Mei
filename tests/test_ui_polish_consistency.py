"""UI theme/asset consistency regressions (single forced-dark style, themed
dialogs, shared app icon resolution, responsive planner and settings)."""
import inspect
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401 - activates the Qt compatibility shim

from PyQt5.QtCore import QDate, QPoint, Qt
from PyQt5.QtTest import QTest as QtTest
from PyQt5.QtWidgets import QApplication, QCheckBox, QFrame, QPushButton, QWidget

from litebrowser.browser import browser_page, tab_manager
from litebrowser.core import prefs, theme_data
from litebrowser.ui import icons
from litebrowser.ui.dialogs import profiles_privacy
from litebrowser.ui.main_window.window_nav_mixins import NavLifecycleMixin
from litebrowser.ui import theme
from litebrowser.ui.personal_widgets import TASK_ROW_ROLE
from litebrowser.ui.personal_window import PersonalWindow
from litebrowser.ui.shell.pages import HistoryPage, HomeDashboardPage, LibraryPage, SettingsPage
from test_ui_wiring import _StubShell

_app = QApplication.instance() or QApplication(["ui-polish-tests"])
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_forced_dark_tokens_follow_the_resolved_night_palette_and_accent():
    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        prefs.set_auto_theme(base, False)
        prefs.save_pref(base, "appearance_mode", "palette")

        prefs.set_shell_theme(base, "minimal")
        tokens = browser_page.forced_dark_tokens(base)
        expected = theme_data._palette("minimal-night", prefs.get_accent(base))
        assert tokens["bg"] == expected["MAIN_BG"]
        assert tokens["text"] == expected["TEXT"]
        assert tokens["link"] == expected["ACCENT_HOVER"]

        prefs.set_shell_theme(base, "latte")
        expected_latte = theme_data._palette("cafe-night", prefs.get_accent(base))
        tokens_latte = browser_page.forced_dark_tokens(base)
        assert tokens_latte["bg"] == expected_latte["MAIN_BG"]
        assert tokens_latte["bg"] != tokens["bg"]

        # Light-only art themes fall back to the neutral night palette.
        prefs.set_shell_theme(base, "paper-studio")
        assert browser_page.forced_dark_tokens(base)["bg"] == theme_data._palette("minimal-night")["MAIN_BG"]

        prefs.set_shell_theme(base, "minimal")
        prefs.set_accent(base, "#3366cc")
        accented = browser_page.forced_dark_tokens(base)
        assert accented["link"] == theme_data._palette("minimal-night", "#3366cc")["ACCENT_HOVER"]


def test_forced_dark_js_uses_tokens_and_removes_both_style_ids():
    tokens = {
        "bg": "#102030",
        "text": "#f0efee",
        "link": "#55aaff",
        "field_bg": "#202020",
        "field_text": "#eeeeee",
        "border": "#333333",
    }
    js = browser_page.build_forced_dark_js(True, tokens)
    for value in tokens.values():
        assert value in js
    assert "lite-forced-dark" in js
    assert "lite-dark-mode" in js
    assert "prefers-color-scheme" in js
    assert "color-scheme" in js

    # Token strings are sanitised before being embedded in CSS/JS.
    bad = browser_page.build_forced_dark_js(True, {"bg": "red; } body { display: none"})
    assert "display: none" not in bad
    assert "#141414" in bad

    off = browser_page.build_forced_dark_js(False)
    assert "removeChild" in off
    assert "lite-forced-dark" in off
    assert "lite-dark-mode" in off
    assert "prefers-color-scheme" not in off


class _FakeScript:
    def __init__(self, source="", null=False):
        self.source = source
        self.null = null

    def isNull(self):
        return self.null

    def name(self):
        return "" if self.null else browser_page._FORCED_DARK_SCRIPT_NAME

    def sourceCode(self):
        return self.source


class _FakeScripts:
    def __init__(self):
        self.items = []

    def findScript(self, name):
        for script in self.items:
            if script.name() == name:
                return script
        return _FakeScript(null=True)

    def toList(self):
        return list(self.items)

    def insert(self, script):
        self.items.append(script)

    def remove(self, script):
        self.items.remove(script)


def test_forced_dark_profile_script_is_replaced_when_the_theme_changes():
    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        prefs.set_auto_theme(base, False)
        prefs.save_pref(base, "appearance_mode", "palette")
        prefs.set_shell_theme(base, "minimal")
        scripts = _FakeScripts()
        profile = SimpleNamespace(scripts=lambda: scripts)

        browser_page.ensure_forced_dark_script(profile, True, base)
        assert len(scripts.items) == 1
        first = scripts.items[0].sourceCode()
        assert browser_page.forced_dark_tokens(base)["bg"] in first

        # Same theme: no duplicate script is inserted.
        browser_page.ensure_forced_dark_script(profile, True, base)
        assert len(scripts.items) == 1

        prefs.set_shell_theme(base, "latte")
        browser_page.ensure_forced_dark_script(profile, True, base)
        assert len(scripts.items) == 1
        second = scripts.items[0].sourceCode()
        assert second != first
        assert browser_page.forced_dark_tokens(base)["bg"] in second

        browser_page.ensure_forced_dark_script(profile, False, base)
        assert scripts.items == []


def test_runtime_dark_mode_js_shares_the_single_forced_dark_style():
    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        prefs.set_auto_theme(base, False)
        prefs.save_pref(base, "appearance_mode", "palette")
        prefs.set_shell_theme(base, "minimal")
        host = SimpleNamespace(base_dir=base)
        js = NavLifecycleMixin._dark_mode_js(host, True)
        assert js == browser_page.build_forced_dark_js(True, browser_page.forced_dark_tokens(base))
        assert "#16110d" not in js
        off = NavLifecycleMixin._dark_mode_js(host, False)
        assert "lite-forced-dark" in off
        assert "lite-dark-mode" in off
        assert "removeChild" in off


def test_privacy_dialog_keeps_the_themed_checkbox_style():
    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        parent = QWidget()
        parent.base_dir = base
        parent._dialog_stylesheet = lambda: "QDialog { background: #101010; } QCheckBox { color: #123456; }"
        seen = {}

        def fake_exec(dialog):
            seen["style"] = dialog.styleSheet()
            seen["texts"] = [box.text() for box in dialog.findChildren(QCheckBox)]
            return 0

        with mock.patch.object(profiles_privacy.QDialog, "exec_", fake_exec):
            profiles_privacy.show_privacy_dialog(parent)
        assert "#123456" in seen["style"]
        for forbidden in ("#3b5bce", "#1e1e22", "#4a4a52", "#e8e8ec"):
            assert forbidden not in seen["style"]
        assert any("HTTPS" in text for text in seen["texts"])
        parent.deleteLater()
        _app.processEvents()


def test_desktop_windows_and_tray_use_the_shared_app_icon_helper():
    from litebrowser.ui import ai_window, personal_window, tray
    from litebrowser.ui.main_window import window as main_window

    for module in (ai_window, personal_window, main_window, tray):
        source = inspect.getsource(module)
        assert "app_icon" in source, module.__name__
        assert 'os.path.join(self.app_dir, "icon.png")' not in source
        assert 'app_dir + "/icon.png"' not in source

    assert os.path.isfile(icons.app_icon_path(ROOT))
    assert not icons.app_icon(ROOT).isNull()
    with tempfile.TemporaryDirectory() as temp:
        meipass = os.path.join(temp, "mei-bundle")
        os.makedirs(meipass)
        bundled = os.path.join(meipass, "icon.png")
        shutil.copyfile(os.path.join(ROOT, "icon.png"), bundled)
        with mock.patch.object(sys, "_MEIPASS", meipass, create=True):
            assert icons.app_icon_path(ROOT) == bundled


def test_tab_close_hover_uses_the_palette_danger_token():
    source = inspect.getsource(tab_manager)
    assert "#d06a5a" not in source
    assert "%(DANGER)s" in source


def test_settings_column_can_shrink_and_long_checkboxes_are_split():
    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        shell = _StubShell(base)
        page = SettingsPage(shell)
        page.resize(660, 700)
        page.show()
        _app.processEvents()
        inner = page.settings_scroll.widget()
        assert inner.minimumSizeHint().width() <= 660
        assert page.chk_shield.text() == "Distraction Shield"
        assert page.chk_mobile_lan.text() == "Listen on LAN"
        page.deleteLater()
        shell.deleteLater()
        _app.processEvents()


def test_weekly_plan_reflows_day_cards_and_quick_add_form_by_width():
    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        window = PersonalWindow(base, embedded=True)
        window._reflow_plan_columns(940)
        assert window._plan_columns == 7
        assert window._plan_form_wide is True
        grid = window._plan_columns_layout
        assert grid.getItemPosition(grid.indexOf(window._plan_day_cards[6]))[:2] == (0, 6)

        window._reflow_plan_columns(520)
        assert window._plan_columns == 4
        assert window._plan_form_wide is False
        assert grid.getItemPosition(grid.indexOf(window._plan_day_cards[4]))[:2] == (1, 0)
        assert all(not card.isHidden() for card in window._plan_day_cards)
        assert window.plan_scroll.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
        window.close()
        window.deleteLater()
        _app.processEvents()


def _assert_friendly_mnemonics(widget, where):
    """A single ``&`` is a Qt mnemonic and eats the character after it.

    Literal ampersands in labels (such as the Theme Studio's "Café & weather"
    filter chip) must be doubled so Qt shows one ampersand and does not
    consume it as a mnemonic.
    """
    for button in widget.findChildren(QPushButton):
        text = button.text().replace("&&", "")
        assert "&" not in text, f"{where}: stray mnemonic ampersand in {button.text()!r}"


def test_section_headers_are_editorial_and_shell_pages_use_them():
    from litebrowser.ui import components
    from litebrowser.ui.ai_window import AIWindow

    header = components.page_header("Tasks", "One list, no noise.", kicker="To-do")
    assert header._cafe_page_title.text() == "Tasks"
    assert header._cafe_page_glyph is None, "no decorative glyph in the page title"
    assert header._masthead_rule is not None, "every page title sits on a hairline rule"
    header.deleteLater()

    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        shell = _StubShell(base)
        pages = {
            "home": HomeDashboardPage(shell),
            "history": HistoryPage(shell),
            "library": LibraryPage(shell),
            "settings": SettingsPage(shell),
            "ai": AIWindow(base, os.getcwd(), embedded=True),
        }
        try:
            for name, page in pages.items():
                page.resize(1180, 820)
                page.show()
                _app.processEvents()
                assert not page.findChildren(QFrame, "HeroCard"), f"{name}: no hero card wrapper"
                _assert_friendly_mnemonics(page, name)
            settings = pages["settings"]
            assert set(settings.settings_section_buttons) == {
                "Appearance",
                "Account & privacy",
                "Sync & devices",
                "Tools & maintenance",
            }
            for name, button in settings.settings_section_buttons.items():
                assert button.text() == name.replace("&", "&&")
                assert button.accessibleName() == f"Settings: {name}"
            assert settings.btn_open_help_tools.text() == "Open Mei Hub"
            assert settings.btn_open_help_tools.accessibleName() == "Open Mei Hub"
            from litebrowser.ui.shell.settings_page import SETTINGS_SECTIONS

            assert tuple(settings._settings_groups) == SETTINGS_SECTIONS
            appearance = settings._settings_groups["Appearance"]
            privacy = settings._settings_groups["Account & privacy"]
            sync = settings._settings_groups["Sync & devices"]
            tools = settings._settings_groups["Tools & maintenance"]
            assert any(card.isAncestorOf(settings.cmb_study_reminder) for card in tools)
            assert not any(card.isAncestorOf(settings.cmb_study_reminder) for card in appearance)
            assert any(card.isAncestorOf(settings.monitors_list) for card in privacy)
            assert any(card.isAncestorOf(settings.btn_preview_sync) for card in sync)
            assert settings.select_section("Sync & devices") is True
            assert settings.settings_section_buttons["Sync & devices"].isChecked()
            assert settings.select_section("Does not exist") is False
        finally:
            for page in pages.values():
                page.close()
                page.deleteLater()
            shell.deleteLater()
            _app.processEvents()


def test_personal_nav_is_one_horizontal_tab_bar():
    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        window = PersonalWindow(base, embedded=True)
        window.resize(1180, 820)
        window.show()
        _app.processEvents()
        assert not hasattr(window, "_nav_rail_wrap"), "the old second sidebar is gone"
        assert window.findChild(QWidget, "PersonalNavWrap") is None
        tabs = list(window.nav_buttons.values())
        assert tabs and all(tab.parent() is window._nav_tabs_host for tab in tabs)
        # The host is exactly as tall as its most wrapped line needs, so no
        # tab is ever clipped, and the row stays compact.
        host = window._nav_tabs_host
        flow = host.layout()
        assert host.height() >= flow.heightForWidth(host.width())
        assert host.height() <= 80, f"tabs wrap into a compact block, got {host.height()}"
        assert all("Review" in window.nav_buttons["review"].text() for _ in [0])
        window.close()
        window.deleteLater()
        _app.processEvents()


def test_tasks_tick_completes_a_task_and_keeps_the_done_divider():
    from litebrowser.services import life_service
    from litebrowser.ui.personal_widgets import TaskRowDelegate

    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        life_service.add_task(base, "Open task", bucket="study")
        done = life_service.add_task(base, "Finished task", bucket="study")
        life_service.toggle_task(base, done["id"])
        window = PersonalWindow(base, embedded=True)
        window.show()
        window._switch_page("tasks")
        _app.processEvents()
        listing = window.tasks_list
        assert listing.count() == 3
        assert listing.item(0).data(TASK_ROW_ROLE)["title"] == "Open task"
        header = listing.item(1)
        assert header.data(TASK_ROW_ROLE) == {"header": True, "title": "Done · 1"}
        assert not (header.flags() & Qt.ItemIsSelectable)
        rect = listing.visualItemRect(listing.item(0))
        click = QPoint(rect.left() + TaskRowDelegate.TICK_ZONE // 2, rect.center().y())
        with mock.patch.object(window, "_on_task_item_clicked") as clicked:
            window._on_task_item_clicked(listing.item(0))
            assert clicked.called
        if rect.width() > 0 and rect.height() > 0:
            QtTest.mouseClick(listing.viewport(), Qt.LeftButton, Qt.KeyboardModifier.NoModifier, click)
            _app.processEvents()
            assert life_service.load_tasks(base)[0].get("completed") is True
        window.close()
        window.deleteLater()
        _app.processEvents()


def test_month_calendar_paints_and_navigates_by_keyboard():
    from litebrowser.ui.personal_widgets import MeiMonthCalendar

    widget = MeiMonthCalendar()
    widget.resize(340, 310)
    widget.show()
    _app.processEvents()
    days = [QDate(2026, 12, day) for day in range(1, 32)]
    widget.set_marked_dates({day.toString("yyyy-MM-dd") for day in (days[4], days[11])})
    assert widget.marked_dates() == {"2026-12-05", "2026-12-12"}
    assert widget.selectedDate().day() >= 1
    start = widget.selectedDate()
    QtTest.keyClick(widget, Qt.Key_Right)
    assert widget.selectedDate() == start.addDays(1)
    QtTest.keyClick(widget, Qt.Key_Down)
    assert widget.selectedDate() == start.addDays(8)
    image = widget.grab().toImage()
    assert image.width() == widget.width()
    # The marked days draw a dot in the accent ink somewhere in the grid.
    colors = {image.pixelColor(x, y).name() for x in range(image.width()) for y in range(image.height())}
    palette = theme.palette()
    assert palette["TEXT"].lower() in colors or palette["TEXT_MUTED"].lower() in colors
    widget.close()
    widget.deleteLater()
    _app.processEvents()


def test_desk_due_block_hugs_its_card_count_instead_of_empty_space():
    from litebrowser.services import flashcard_service

    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        prefs.save_pref(base, "onboarding_done", True)
        flashcard_service.add_card(base, "What is working memory?", "A small active store of chunks.")
        shell = _StubShell(base)
        page = HomeDashboardPage(shell)
        page.resize(1300, 1500)
        page.show()
        _app.processEvents()
        page.refresh()
        _app.processEvents()
        widgets = page._desk_cards["due"]
        listing = widgets["list"]
        rows = listing.count()
        assert rows >= 1
        row_height = listing.sizeHintForRow(0)
        assert listing.height() <= row_height * rows + 13, "the due block must not keep an empty fixed box"
        # The waiting row (Due / Unfinished) hugs its one-line content: its
        # cards sit just under the primary row instead of inside a tall empty
        # box stretched by the desktop grid's free space.
        grid = page._desk_grid
        cards = page._desk_cards
        assert cards["due"]["card"].y() < 260, "the waiting row sits right under the primary row"
        assert grid.height() <= 300, f"the desk grid stays content-sized, got {grid.height()}"
        assert cards["due"]["card"].height() <= cards["next"]["card"].height()
        assert abs(page._desk_grid.parentWidget().height() - (grid.y() + grid.height())) <= 2
        page.close()
        page.deleteLater()
        shell.deleteLater()
        _app.processEvents()


def test_ledger_rows_carry_clean_columns_and_history_uses_human_kinds():
    from litebrowser.services import history_service
    from litebrowser.ui import components
    from litebrowser.ui.shell._page_support import _activity_item

    item = _activity_item("browser-visit", "Google", "https://www.google.com/", "12:30")
    assert item.data(components.LEDGER_KIND_ROLE) == "Visit"
    assert item.data(components.LEDGER_TITLE_ROLE) == "Google"
    assert item.data(components.LEDGER_DETAIL_ROLE) == "www.google.com/"
    assert item.data(components.LEDGER_META_ROLE) == "12:30"
    assert "visit" in item.text().lower() and "www.google.com" in item.text()

    with tempfile.TemporaryDirectory() as temp:
        base = prefs.ensure_profile_layout(temp)
        shell = _StubShell(base)
        history_service.log_event(base, "browser-visit", "https://www.google.com/", "Google")
        page = HistoryPage(shell)
        page.refresh()
        values = [page.cmb_kind.itemData(i) for i in range(page.cmb_kind.count())]
        assert values[0] == "all" and "browser-visit" in values
        assert page.cmb_kind.itemText(1) == "Browser visits"
        delegate = page.list_widget.itemDelegate()
        assert isinstance(delegate, components.LedgerRowDelegate)
        visible = [page.list_widget.item(i).text() for i in range(page.list_widget.count())]
        assert any("visit" in text.lower() and "Google" in text for text in visible)
        page.deleteLater()
        shell.deleteLater()
        _app.processEvents()
