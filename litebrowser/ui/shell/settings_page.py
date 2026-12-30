"""Settings page (R4 extraction from ``shell.pages``).

Moved verbatim; its public surface is re-exported through ``shell.pages``.
"""
import os
import random
import socket

from litebrowser.qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
QUrl = QtCore.QUrl
QColor = QtGui.QColor
QDesktopServices = QtGui.QDesktopServices
QGuiApplication = QtGui.QGuiApplication
QIcon = QtGui.QIcon
QImage = QtGui.QImage
QPainter = QtGui.QPainter
QPen = QtGui.QPen
QPixmap = QtGui.QPixmap
QCheckBox = QtWidgets.QCheckBox
QColorDialog = QtWidgets.QColorDialog
QComboBox = QtWidgets.QComboBox
QFileDialog = QtWidgets.QFileDialog
QFrame = QtWidgets.QFrame
QGridLayout = QtWidgets.QGridLayout
QHBoxLayout = QtWidgets.QHBoxLayout
QInputDialog = QtWidgets.QInputDialog
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QScrollArea = QtWidgets.QScrollArea
QSizePolicy = QtWidgets.QSizePolicy
QSpinBox = QtWidgets.QSpinBox
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.core import app_paths, app_version, prefs
from litebrowser.core import time_utils as _time_utils
from litebrowser.services import (
    android_bridge_service,
    diagnostics,
    engine_diagnostics,
    google_auth,
    life_service,
    page_monitor,
    plugins,
    security,
    sync_folder,
)
from litebrowser.ui import components, dialogs, theme, theme_art
from litebrowser.ui.dialogs.common import ghost_button, menu_action, more_menu, primary_button, quiet_button
from litebrowser.ui.shell._page_support import _log, _ui_versions


def _shrinkable_combo(combo, chars: int = 6):
    """Let a long-item combo shrink with the settings column.

    A default QComboBox reports its widest item as its minimum width, which
    pushed the 900px settings column 478px past the viewport. The popup still
    shows the full labels; only the closed field's minimum shrinks.
    """
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(chars)
    combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    return combo


def _checkbox_with_hint(checkbox, hint_text: str) -> QWidget:
    """A checkbox with a short title and a wrapped, indented muted hint."""
    holder = QWidget()
    holder_layout = QVBoxLayout(holder)
    holder_layout.setContentsMargins(0, 0, 0, 0)
    holder_layout.setSpacing(2)
    holder_layout.addWidget(checkbox)
    hint = QLabel(hint_text)
    hint.setObjectName("MutedLabel")
    hint.setWordWrap(True)
    hint.setContentsMargins(24, 0, 0, 0)
    holder_layout.addWidget(hint)
    return holder


SETTINGS_SECTIONS = (
    "Appearance",
    "Account & privacy",
    "Sync & devices",
    "Tools & maintenance",
)


class SettingsPage(QWidget):
    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.setObjectName("SettingsWorkspace")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 24, 32, 28)
        layout.setSpacing(14)

        self.lbl_settings_profile = components.badge("LOCAL PROFILE", "accent")
        self._settings_header_wrap = QWidget()
        self._settings_header_layout = QVBoxLayout(self._settings_header_wrap)
        self._settings_header_layout.setContentsMargins(0, 0, 0, 0)
        self._settings_header_layout.setSpacing(0)
        self._settings_header_layout.addWidget(
            components.page_header(
                "Settings",
                "Appearance, privacy, and your local workspace.",
                kicker="Preferences",
                trailing=self.lbl_settings_profile,
            )
        )
        layout.addWidget(self._settings_header_wrap)
        self.page_store_notice = components.PageStoreNotice(
            self.shell,
            (
                "prefs.json",
                "profile_meta.json",
                "permissions.json",
                "ai_settings.json",
                "monitors.json",
                "feeds.json",
            ),
        )
        layout.addWidget(self.page_store_notice)

        self.settings_scroll = QScrollArea()
        self.settings_scroll.setObjectName("SettingsScroll")
        self.settings_scroll.setWidgetResizable(True)
        self.settings_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._settings_pane = theme_art.AtmospherePane(self.shell.profile_dir, strength=0.85)
        content = self._settings_pane
        content.setObjectName("SettingsContent")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 2, 0)
        content_layout.setSpacing(16)
        # One quiet reading column. Stretched to 1600 the two-field rows became
        # two empty boxes 700px apart, and every card read as a blank sheet.
        # The margins are set from the viewport in _align_settings_column, since
        # a centered wrapper would still hand the cards their size hint.
        self._settings_content_layout = content_layout
        self.settings_scroll.setWidget(content)
        layout.addWidget(self.settings_scroll, 1)

        account_card = QFrame()
        account_card.setObjectName("SectionCard")
        account_layout = QVBoxLayout(account_card)
        account_layout.setContentsMargins(12, 12, 12, 12)
        account_layout.setSpacing(6)
        account_layout.addWidget(components.section_header("Account", "Profile identity & local sync readiness"))
        account_summary = QHBoxLayout()
        self.lbl_account_initial = QLabel("LB")
        self.lbl_account_initial.setObjectName("HeroBadge")
        self.lbl_account_initial.setMinimumWidth(42)
        self.lbl_account_initial.setAlignment(Qt.AlignCenter)
        account_summary.addWidget(self.lbl_account_initial, 0, Qt.AlignTop)
        account_copy = QVBoxLayout()
        self.lbl_account_summary = QLabel("Personal workspace")
        self.lbl_account_summary.setFont(components._font(13, components.WEIGHT_BOLD))
        account_copy.addWidget(self.lbl_account_summary)
        self.lbl_account_detail = QLabel("Stored locally on this device")
        self.lbl_account_detail.setObjectName("MutedLabel")
        account_copy.addWidget(self.lbl_account_detail)
        account_summary.addLayout(account_copy, 1)
        account_layout.addLayout(account_summary)
        self.ed_display_name = QLineEdit()
        self.ed_display_name.setPlaceholderText("Display name")
        self.ed_email = QLineEdit()
        self.ed_email.setPlaceholderText("Email")
        self.chk_local_snapshot = QCheckBox("Keep a local profile snapshot")
        account_layout.addWidget(self.ed_display_name)
        account_layout.addWidget(self.ed_email)
        account_layout.addWidget(self.chk_local_snapshot)
        self.btn_save_account = QPushButton("Save account")
        self.btn_save_account.setObjectName("TopAccentButton")
        account_layout.addWidget(self.btn_save_account, 0, Qt.AlignLeft)
        content_layout.addWidget(account_card)

        ui_card = QFrame()
        ui_card.setObjectName("SectionCard")
        ui_layout = QVBoxLayout(ui_card)
        ui_layout.setContentsMargins(12, 12, 12, 12)
        ui_layout.setSpacing(6)
        ui_layout.addWidget(components.section_header("Interface", "Theme, density, motion, and performance"))
        self.cmb_appearance = _shrinkable_combo(QComboBox())
        for label, value in (("System", "system"), ("Light", "light"), ("Dark", "dark"), ("Palette / scheduled", "palette")):
            self.cmb_appearance.addItem(label, value)
        self.cmb_appearance.setAccessibleName("Appearance mode")
        self.cmb_density = _shrinkable_combo(QComboBox())
        self.cmb_density.addItems(["compact", "comfortable", "tablet"])
        self.cmb_motion = _shrinkable_combo(QComboBox())
        for label, value in (("System", "system"), ("Reduce", "reduce"), ("Allow", "allow")):
            self.cmb_motion.addItem(label, value)
        self.cmb_motion.setToolTip(
            "System follows Windows' reduced-animation setting when available. "
            "Reduce disables Mei's nonessential motion; Allow keeps it on."
        )
        # The combo is hidden behind the painted theme gallery, but stays a
        # child widget so the existing draft-preservation and round-trip paths
        # (``_form_values`` + ``save_ui``) keep working unchanged.
        self.cmb_theme = _shrinkable_combo(QComboBox(self))
        # Pretty display names + a live color swatch per entry (a bare key
        # list like 'sand-day' told users nothing about the vibe).
        self._theme_ids = []
        for mode_id in sorted(theme.PALETTES.keys()):
            pal = theme._palette(mode_id, None)
            self.cmb_theme.addItem(theme.theme_display_name(mode_id))
            self._theme_ids.append(mode_id)
            pixmap = QPixmap(34, 18)
            pixmap.fill(QColor(pal["CARD_BG"]))
            painter = QPainter(pixmap)
            painter.setPen(QPen(QColor(pal["BORDER_SOFT"]), 1))
            painter.drawRect(0, 0, 33, 17)
            painter.setBrush(QColor(pal["ACCENT"]))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(3, 4, 12, 10, 2, 2)
            painter.setBrush(QColor(pal["MAIN_BG_ALT"]))
            painter.drawRoundedRect(18, 4, 12, 10, 2, 2)
            painter.end()
            self.cmb_theme.setItemIcon(self.cmb_theme.count() - 1, QIcon(pixmap))
        self.cmb_accent = _shrinkable_combo(QComboBox())
        for accent_id in sorted(theme.ACCENTS.keys()):
            self.cmb_accent.addItem(theme.accent_display_name(accent_id), accent_id)
            pixmap = QPixmap(24, 18)
            pixmap.fill(QColor("transparent"))
            painter = QPainter(pixmap)
            painter.setPen(QPen(QColor(theme._palette(theme.DEFAULT_THEME, None)["BORDER_SOFT"]), 1))
            painter.setBrush(QColor(theme.ACCENTS[accent_id][0]))
            painter.drawRoundedRect(3, 3, 18, 12, 4, 4)
            painter.end()
            self.cmb_accent.setItemIcon(self.cmb_accent.count() - 1, QIcon(pixmap))
        self.btn_custom_accent = ghost_button("Custom accent…", "Choose any accent color; text contrast adapts automatically")
        self.btn_custom_accent.clicked.connect(self._choose_custom_accent)
        self.spin_max_live_tabs = QSpinBox()
        self.spin_max_live_tabs.setRange(1, 32)
        self.spin_max_live_tabs.setToolTip("Fewer live tabs = lighter RAM/CPU when hundreds of tabs are open.")
        self.cmb_search_engine = _shrinkable_combo(QComboBox())
        self.cmb_search_engine.addItems(list(prefs.SEARCH_ENGINE_NAMES))
        _initial_engine = prefs.get_search_engine(self.shell.profile_dir)
        _initial_engine_idx = self.cmb_search_engine.findText(_initial_engine)
        if _initial_engine_idx >= 0:
            self.cmb_search_engine.setCurrentIndex(_initial_engine_idx)
        self.cmb_search_engine.setToolTip(
            "Search engine used by the address bar and new tabs. "
            "These are search providers (Google, DuckDuckGo, Bing, Startpage, Brave Search, Ecosia), not browsers."
        )
        self.chk_auto_theme = QCheckBox("Day / night schedule (06:00–18:00)")
        self.chk_auto_theme.setToolTip(
            "On: day palettes from 6:00 to 18:00, their night siblings otherwise.\n"
            "Pairs: Latte Cream ↔ Midnight Mocha, Sakura ↔ Ember Night, Matcha ↔ Matcha Night..."
        )
        controls_grid = QGridLayout()
        controls_grid.setContentsMargins(0, 0, 0, 0)
        controls_grid.setHorizontalSpacing(10)
        controls_grid.setVerticalSpacing(5)
        for column, (label, control) in enumerate(
            (
                ("Appearance", self.cmb_appearance),
                ("Accent", self.cmb_accent),
                ("Density", self.cmb_density),
                ("Motion", self.cmb_motion),
                ("Live tab limit", self.spin_max_live_tabs),
                ("Search engine", self.cmb_search_engine),
            )
        ):
            field = QWidget()
            field_layout = QVBoxLayout(field)
            field_layout.setContentsMargins(0, 0, 0, 0)
            field_layout.setSpacing(4)
            field_label = QLabel(label)
            field_label.setObjectName("MutedLabel")
            field_layout.addWidget(field_label)
            field_layout.addWidget(control)
            control.setAccessibleName(label)
            control.setMinimumWidth(0)
            control.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            controls_grid.addWidget(field, column // 2, column % 2)
            controls_grid.setColumnStretch(column % 2, 1)
        ui_layout.addLayout(controls_grid)
        ui_layout.addWidget(self.btn_custom_accent, 0, Qt.AlignLeft)

        # Theme studio: the combo stays as the stable state holder (other
        # callers and the save path read its index), but the user picks from a
        # painted gallery and watches the large live preview change light, ink
        # and surface -- not just a tiny colour swatch.  The studio itself is a
        # dedicated paper-toned frame with an accent atelier and Wada-style
        # combination strips so the theme shelf reads as a collection, not a
        # long combo box.
        self.cmb_theme.setVisible(False)
        profile_dir = getattr(self.shell, "profile_dir", None)
        initial_theme = self._theme_ids[self.cmb_theme.currentIndex()] if self.cmb_theme.currentIndex() >= 0 else theme.DEFAULT_THEME
        self.theme_studio = QFrame()
        self.theme_studio.setObjectName("ThemeStudio")
        studio_layout = QVBoxLayout(self.theme_studio)
        studio_layout.setContentsMargins(16, 14, 16, 16)
        studio_layout.setSpacing(12)
        theme_header_row = QHBoxLayout()
        theme_header_row.setSpacing(12)
        theme_header = QVBoxLayout()
        theme_header.setContentsMargins(0, 0, 0, 0)
        theme_header.setSpacing(2)
        theme_eyebrow = QLabel("ATMOSPHERE STUDIO · SANZO WADA COLOUR STUDIES")
        theme_eyebrow.setObjectName("ThemeEyebrow")
        theme_eyebrow.setWordWrap(True)
        theme_eyebrow.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        theme_header.addWidget(theme_eyebrow)
        theme_title = QLabel("Theme & atmosphere")
        theme_title.setObjectName("SectionTitle")
        theme_header.addWidget(theme_title)
        theme_hint = QLabel(
            f"{len(theme.PALETTES)} hand-painted papers across {len(theme.THEME_GROUPS)} shelves: "
            "café light, Sanzo Wada colour combinations and art editions. Every paper carries its own "
            "painted wash, motif and ink; the preview follows your accent and Apply saves it for every window."
        )
        theme_hint.setObjectName("MutedLabel")
        theme_hint.setWordWrap(True)
        theme_header.addWidget(theme_hint)
        theme_header_row.addLayout(theme_header, 1)
        studio_actions = QVBoxLayout()
        studio_actions.setContentsMargins(0, 0, 0, 0)
        studio_actions.setSpacing(6)
        self.lbl_theme_count = QLabel(f"{len(theme.PALETTES)} papers")
        self.lbl_theme_count.setObjectName("ThemeBadge")
        self.lbl_theme_count.setAlignment(Qt.AlignCenter)
        self.lbl_theme_count.setToolTip(
            f"{len(theme.PALETTES)} palettes: {len(theme.THEME_GROUPS)} shelves including Sanzo Wada colour studies"
        )
        studio_actions.addWidget(self.lbl_theme_count, 0, Qt.AlignRight)
        self.btn_surprise_theme = ghost_button("Surprise me", "Shuffle to another paper and preview it here")
        self.btn_surprise_theme.clicked.connect(self._pick_surprise_theme)
        studio_actions.addWidget(self.btn_surprise_theme, 0, Qt.AlignRight)
        theme_header_row.addLayout(studio_actions)
        studio_layout.addLayout(theme_header_row)

        # Accent atelier: clickable swatches synced with the accent combo. The
        # label sits above the dots so the row stays narrow enough to shrink
        # inside the 660px settings column.
        accent_block = QVBoxLayout()
        accent_block.setContentsMargins(0, 0, 0, 0)
        accent_block.setSpacing(5)
        accent_label = QLabel("Accent washes")
        accent_label.setObjectName("MutedLabel")
        accent_block.addWidget(accent_label)
        accent_row = QHBoxLayout()
        accent_row.setSpacing(5)
        self._accent_swatch_buttons = {}
        self._syncing_accent_swatches = False
        for accent_id in sorted(theme.ACCENTS.keys()):
            dot = QPushButton()
            dot.setObjectName("AccentDot")
            dot.setCheckable(True)
            dot.setFixedSize(24, 24)
            dot.setCursor(Qt.PointingHandCursor)
            label = theme.accent_display_name(accent_id)
            dot.setToolTip(f"Accent: {label}")
            dot.setAccessibleName(f"Accent: {label}")
            dot.clicked.connect(lambda checked=False, aid=accent_id: self._choose_accent_swatch(aid))
            accent_row.addWidget(dot)
            self._accent_swatch_buttons[accent_id] = dot
        accent_row.addStretch(1)
        accent_block.addLayout(accent_row)
        studio_layout.addLayout(accent_block)

        self.theme_preview = theme_art.ThemePreviewStage(
            initial_theme,
            self.cmb_accent.currentData() or "brass",
            base_dir=profile_dir,
        )
        self.theme_preview.setFixedHeight(252)
        studio_layout.addWidget(self.theme_preview)
        self.theme_gallery = theme_art.ThemeGallery(
            self.cmb_accent.currentData() or "brass",
            on_select=self._on_gallery_theme_selected,
            on_hover=self._on_gallery_theme_hovered,
            base_dir=profile_dir,
        )
        self.theme_gallery.select(initial_theme)
        studio_layout.addWidget(self.theme_gallery)
        studio_layout.addWidget(self.chk_auto_theme)
        ui_layout.addWidget(self.theme_studio)
        self._syncing_theme_controls = False
        self._sync_accent_swatches()
        self.cmb_appearance.currentIndexChanged.connect(lambda: self.chk_auto_theme.setEnabled(self.cmb_appearance.currentData() == "palette"))
        self.cmb_theme.currentIndexChanged.connect(self._on_theme_combo_changed)
        self.cmb_accent.currentIndexChanged.connect(self._on_accent_combo_changed)
        self.btn_save_ui = QPushButton("Apply UI preferences")
        self.btn_save_ui.setObjectName("TopAccentButton")
        ui_layout.addWidget(self.btn_save_ui, 0, Qt.AlignLeft)
        content_layout.addWidget(ui_card)

        extras_card = QFrame()
        extras_card.setObjectName("SectionCard")
        extras_layout = QVBoxLayout(extras_card)
        extras_layout.setContentsMargins(12, 12, 12, 12)
        extras_layout.setSpacing(6)
        extras_layout.addWidget(components.section_header("Interface extras", "Little touches you can turn on or off"))
        self.chk_new_tab_steam = QCheckBox("Animated steam on the new-tab café cup")
        self.chk_new_tab_greeting = QCheckBox("Café time-greeting on the new-tab hero")
        self.chk_show_brief = QCheckBox("Show Morning Brief card on Home")
        self.chk_shield = QCheckBox("Distraction Shield")
        self.chk_shield.setToolTip("Always block social and autoplay hosts; also switches on during focus pours.")
        extras_layout.addWidget(self.chk_new_tab_steam)
        extras_layout.addWidget(self.chk_new_tab_greeting)
        extras_layout.addWidget(self.chk_show_brief)
        extras_layout.addWidget(
            _checkbox_with_hint(
                self.chk_shield,
                "Always block social and autoplay hosts; also switches on automatically during focus pours.",
            )
        )
        content_layout.addWidget(extras_card)

        # The loop, out loud: the shell can start the next step instead of only
        # answering when the Home card is opened.
        study_card = QFrame()
        study_card.setObjectName("SectionCard")
        study_layout = QVBoxLayout(study_card)
        study_layout.setContentsMargins(12, 12, 12, 12)
        study_layout.setSpacing(6)
        study_layout.addWidget(
            components.section_header("Study reminders", "Mei tells you the next step instead of waiting to be asked")
        )
        reminder_help = QLabel(
            "A native toast with the loop's next step — an overdue deadline, cards that are due, "
            "or a day with nothing poured. Quiet from 22:00 to 08:00, and never while a pour is running."
        )
        reminder_help.setWordWrap(True)
        reminder_help.setObjectName("MutedLabel")
        study_layout.addWidget(reminder_help)
        self.cmb_study_reminder = _shrinkable_combo(QComboBox())
        for label, minutes in (
            ("Off", 0),
            ("At most every 30 minutes", 30),
            ("At most every hour", 60),
            ("At most every 2 hours", 120),
            ("At most every 4 hours", 240),
            ("At most every 8 hours", 480),
        ):
            self.cmb_study_reminder.addItem(label, minutes)
        self.cmb_study_reminder.setToolTip("How often Mei may start a nudge for the current next step")
        self.cmb_study_reminder.currentIndexChanged.connect(self._save_study_reminder)
        study_layout.addWidget(self.cmb_study_reminder)
        content_layout.addWidget(study_card)

        google_card = QFrame()
        google_card.setObjectName("SectionCard")
        google_layout = QVBoxLayout(google_card)
        google_layout.setContentsMargins(12, 12, 12, 12)
        google_layout.setSpacing(6)
        google_layout.addWidget(
            components.section_header("Google account", "Browser sign-in (PKCE loopback) — no password ever reaches Mei")
        )
        self.lbl_google_status = QLabel("")
        self.lbl_google_status.setWordWrap(True)
        self.lbl_google_status.setObjectName("MutedLabel")
        google_layout.addWidget(self.lbl_google_status)
        # Four equal boxes became: the verb you came for, the token check beside
        # it, and one menu holding the setup and the sign-out.
        google_row = QHBoxLayout()
        self.btn_google_sign_in = primary_button("Sign in with Google")
        self.btn_google_verify = ghost_button("Verify token", "Re-check the cached access token")
        # The card's occasional verbs (the client ID, the sign-out) live in one
        # menu; its sign-out action is kept by name so refresh() can grey it out
        # — a session with no account has nothing to sign out of.
        self.btn_google_more = more_menu(
            (
                ("Set the client ID…", self._set_google_client_id),
                (None, None),
                ("Sign out of Google", self._google_sign_out),
            ),
            tooltip="Google account chores",
        )
        self.google_sign_out_action = menu_action(self.btn_google_more, "Sign out of Google")
        google_row.addWidget(self.btn_google_sign_in)
        google_row.addWidget(self.btn_google_more)
        google_row.addWidget(self.btn_google_verify)
        google_row.addStretch(1)
        google_layout.addLayout(google_row)
        content_layout.addWidget(google_card)

        security_card = QFrame()
        security_card.setObjectName("SectionCard")
        security_layout = QVBoxLayout(security_card)
        security_layout.setContentsMargins(12, 12, 12, 12)
        security_layout.setSpacing(6)
        security_layout.addWidget(
            components.section_header("Passcode lock", "Personal and AI ask for the passcode once per session")
        )
        self.lbl_lock_status = QLabel("")
        self.lbl_lock_status.setWordWrap(True)
        self.lbl_lock_status.setObjectName("MutedLabel")
        security_layout.addWidget(self.lbl_lock_status)
        self.btn_lock_now = ghost_button("Lock now", "Re-lock Personal and AI without restarting Mei")
        security_layout.addWidget(self.btn_lock_now, 0, Qt.AlignLeft)
        self.lbl_secret_status = QLabel("")
        self.lbl_secret_status.setWordWrap(True)
        self.lbl_secret_status.setObjectName("MutedLabel")
        self.lbl_secret_status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        security_layout.addWidget(self.lbl_secret_status)
        content_layout.addWidget(security_card)

        monitors_card = QFrame()
        monitors_card.setObjectName("SectionCard")
        monitors_layout = QVBoxLayout(monitors_card)
        monitors_layout.setContentsMargins(12, 12, 12, 12)
        monitors_layout.setSpacing(6)
        monitors_layout.addWidget(
            components.section_header("Watched pages", "One toast when a watched page changes (~every 15 min)")
        )
        self.monitors_list = QListWidget()
        self.monitors_list.setObjectName("CafeList")
        self.monitors_list.setMaximumHeight(150)
        monitors_layout.addWidget(self.monitors_list)
        self.btn_monitor_remove = ghost_button("Stop watching selected", "Remove the highlighted page from the watch list")
        monitors_layout.addWidget(self.btn_monitor_remove, 0, Qt.AlignLeft)
        content_layout.addWidget(monitors_card)

        sync_card = QFrame()
        sync_card.setObjectName("SectionCard")
        sync_layout = QVBoxLayout(sync_card)
        sync_layout.setContentsMargins(12, 12, 12, 12)
        sync_layout.setSpacing(6)
        sync_layout.addWidget(components.section_header("Self-hosted sync", "Push / pull your profile to your own endpoint"))
        sync_help = QLabel(
            "Point both machines at the same HTTP endpoint (a tiny API you run — see README). "
            "Data travels with a Bearer token; nothing is sent to any cloud."
        )
        sync_help.setWordWrap(True)
        sync_help.setObjectName("MutedLabel")
        sync_layout.addWidget(sync_help)
        self.chk_sync_enabled = QCheckBox("Enable sync")
        sync_layout.addWidget(self.chk_sync_enabled)
        endpoint_label = QLabel("Endpoint (e.g. http://192.168.1.10:8901)")
        endpoint_label.setWordWrap(True)
        sync_layout.addWidget(endpoint_label)
        self.ed_sync_endpoint = QLineEdit()
        self.ed_sync_endpoint.setPlaceholderText("http://127.0.0.1:8901")
        sync_layout.addWidget(self.ed_sync_endpoint)
        sync_layout.addWidget(QLabel("Bearer token"))
        self.ed_sync_token = QLineEdit()
        self.ed_sync_token.setPlaceholderText("Shared secret")
        self.ed_sync_token.setEchoMode(QLineEdit.Password)
        sync_layout.addWidget(self.ed_sync_token)
        sync_row = QHBoxLayout()
        self.btn_sync_now = QPushButton("Sync now (push + pull)")
        self.btn_save_sync = QPushButton("Save sync settings")
        self.btn_save_sync.setObjectName("TopAccentButton")
        sync_row.addWidget(self.btn_sync_now)
        sync_row.addWidget(self.btn_save_sync)
        sync_row.addStretch(1)
        sync_layout.addLayout(sync_row)
        self.lbl_sync_status = QLabel("")
        self.lbl_sync_status.setWordWrap(True)
        self.lbl_sync_status.setObjectName("MutedLabel")
        sync_layout.addWidget(self.lbl_sync_status)
        content_layout.addWidget(sync_card)

        mobile_card = QFrame()
        mobile_card.setObjectName("SectionCard")
        mobile_layout = QVBoxLayout(mobile_card)
        mobile_layout.setContentsMargins(12, 12, 12, 12)
        mobile_layout.setSpacing(6)
        mobile_layout.addWidget(
            components.section_header("Mobile / Android bridge", "Phone ↔ desktop sync over HTTP + JSON")
        )
        mobile_help = QLabel(
            "Loopback mode is reachable only from this PC. “Listen on LAN” opens the bridge to "
            "your Wi‑Fi/LAN: without TLS it uses plain HTTP, so anyone who can capture traffic or "
            "read the token can act as a paired device. Enable “HTTPS with SPKI pin” to serve "
            "TLS with a local self-signed certificate and get MEI2 pairing codes that pin the key "
            "(the Android app must verify the pin; a browser extension needs the cert trusted by "
            "the OS/browser). Otherwise keep LAN to a network you trust or a VPN."
        )
        mobile_help.setWordWrap(True)
        mobile_help.setObjectName("MutedLabel")
        mobile_layout.addWidget(mobile_help)
        self.chk_mobile_bridge = QCheckBox("Enable mobile bridge receiver")
        mobile_layout.addWidget(self.chk_mobile_bridge)
        port_row = QHBoxLayout()
        port_row.addWidget(QLabel("Port"))
        self.spin_mobile_port = QSpinBox()
        self.spin_mobile_port.setRange(1, 65535)
        self.spin_mobile_port.setValue(prefs.MOBILE_BRIDGE_DEFAULT_PORT)
        port_row.addWidget(self.spin_mobile_port)
        port_row.addStretch(1)
        mobile_layout.addLayout(port_row)
        self.chk_mobile_tls = QCheckBox("Use HTTPS with SPKI pin (MEI2 pairing code)")
        self.chk_mobile_tls.setToolTip(
            "Generate a local self-signed certificate, serve the bridge over TLS, and put "
            "its SHA-256 SPKI pin in MEI2 pairing codes."
        )
        mobile_layout.addWidget(
            _checkbox_with_hint(
                self.chk_mobile_tls,
                "TLS 1.2+ with a self-signed cert; MEI2 codes carry the pin. Browser "
                "extensions still need the certificate trusted to use HTTPS.",
            )
        )
        self.chk_mobile_lan = QCheckBox("Listen on LAN")
        self.chk_mobile_lan.setToolTip("Listen on 0.0.0.0 — reachable from Wi-Fi devices on your local network.")
        mobile_layout.addWidget(
            _checkbox_with_hint(
                self.chk_mobile_lan,
                "Reachable from Wi‑Fi devices on 0.0.0.0 (unencrypted HTTP — read the note above).",
            )
        )
        mobile_layout.addWidget(QLabel("Shared token (Bearer)"))
        self.ed_mobile_token = QLineEdit()
        self.ed_mobile_token.setPlaceholderText("Paste token or generate below")
        mobile_layout.addWidget(self.ed_mobile_token)
        self.lbl_mobile_status = QLabel("")
        self.lbl_mobile_status.setWordWrap(True)
        self.lbl_mobile_status.setObjectName("MutedLabel")
        self.lbl_mobile_status.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.lbl_mobile_status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_mobile_status.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.lbl_mobile_status.setMinimumHeight(76)
        mobile_layout.addWidget(self.lbl_mobile_status)
        mobile_layout.addSpacing(4)
        token_row = QHBoxLayout()
        self.btn_mobile_token_gen = QPushButton("Generate token")
        self.btn_save_mobile = QPushButton("Save mobile bridge settings")
        self.btn_save_mobile.setObjectName("TopAccentButton")
        token_row.addWidget(self.btn_mobile_token_gen)
        token_row.addWidget(self.btn_save_mobile)
        self.btn_manage_devices = QPushButton("Manage paired devices…")
        token_row.addWidget(self.btn_manage_devices)
        token_row.addStretch(1)
        mobile_layout.addLayout(token_row)

        mobile_layout.addSpacing(6)
        mobile_layout.addWidget(
            components.section_header("Quick pairing", "Scan with Mei Remote, or paste the code into the Mei Bridge extension")
        )
        pairing_actions = QHBoxLayout()
        self.btn_copy_pairing = QPushButton("Copy pairing code")
        self.btn_copy_pairing.setObjectName("TopAccentButton")
        pairing_actions.addWidget(self.btn_copy_pairing)
        self.btn_extension_pairing = QPushButton("New extension pairing code")
        self.btn_extension_pairing.setToolTip(
            "Registers (or rotates) a separate 'Mei Bridge extension' device, so the browser "
            "extension never needs the shared token used by the phone."
        )
        pairing_actions.addWidget(self.btn_extension_pairing)
        pairing_actions.addStretch(1)
        mobile_layout.addLayout(pairing_actions)
        self.lbl_pairing_code = QLabel("")
        self.lbl_pairing_code.setObjectName("MutedLabel")
        self.lbl_pairing_code.setWordWrap(True)
        self.lbl_pairing_code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        mobile_layout.addWidget(self.lbl_pairing_code)
        self.lbl_pairing_qr = QLabel()
        self.lbl_pairing_qr.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.lbl_pairing_qr.setMinimumSize(220, 220)
        mobile_layout.addWidget(self.lbl_pairing_qr)
        content_layout.addWidget(mobile_card)

        backup_card = QFrame()
        backup_card.setObjectName("SectionCard")
        backup_layout = QVBoxLayout(backup_card)
        backup_layout.setContentsMargins(12, 12, 12, 12)
        backup_layout.setSpacing(6)
        backup_layout.addWidget(components.section_header("Data location & backup", "Where your profile lives"))
        self.lbl_backup_paths = QLabel("")
        self.lbl_backup_paths.setWordWrap(True)
        self.lbl_backup_paths.setObjectName("MutedLabel")
        self.lbl_backup_paths.setTextInteractionFlags(Qt.TextSelectableByMouse)
        backup_layout.addWidget(self.lbl_backup_paths)
        backup_hint = QLabel(
            "Use History → Export backup: .zip with profile.json + vault/; tick “Include BrowserData” "
            "there to pack WebEngine state in the same zip."
        )
        backup_hint.setWordWrap(True)
        backup_hint.setObjectName("MutedLabel")
        backup_layout.addWidget(backup_hint)
        open_row = QHBoxLayout()
        self.btn_open_profile_folder = QPushButton("Open profile folder")
        self.btn_open_data_folder = QPushButton("Open runtime data folder")
        open_row.addWidget(self.btn_open_profile_folder)
        open_row.addWidget(self.btn_open_data_folder)
        open_row.addStretch(1)
        backup_layout.addLayout(open_row)
        self.btn_data_management = primary_button("Data Management…")
        self.btn_data_management.setToolTip(
            "Versioned backups, verified restore, integrity checks and sync conflicts"
        )
        self.btn_import_chromium = ghost_button(
            "Import from Chrome / Edge…",
            "Copy bookmarks, history and an exported password CSV into this profile",
        )
        backup_actions = QHBoxLayout()
        backup_actions.addWidget(self.btn_data_management)
        backup_actions.addWidget(self.btn_import_chromium)
        backup_actions.addStretch(1)
        backup_layout.addLayout(backup_actions)
        content_layout.addWidget(backup_card)

        guide_card = QFrame()
        guide_card.setObjectName("SectionCard")
        guide_layout = QVBoxLayout(guide_card)
        guide_layout.setContentsMargins(12, 12, 12, 12)
        guide_layout.setSpacing(6)
        guide_layout.addWidget(components.section_header("Help & Browser Tools", "Consolidated help panel"))
        guide_copy = QLabel("Open one consolidated help panel for shell commands, browser tools, AI workflow, and Personal Hub usage.")
        guide_copy.setWordWrap(True)
        guide_copy.setObjectName("MutedLabel")
        guide_layout.addWidget(guide_copy)
        self.btn_open_help_tools = QPushButton("Open Mei Hub")
        self.btn_open_help_tools.setToolTip("All browser tools, settings shortcuts and help in one place (F1)")
        self.btn_open_help_tools.setAccessibleName("Open Mei Hub")
        guide_layout.addWidget(self.btn_open_help_tools, 0, Qt.AlignLeft)
        content_layout.addWidget(guide_card)

        updates_card = QFrame()
        updates_card.setObjectName("SectionCard")
        updates_layout = QVBoxLayout(updates_card)
        updates_layout.setContentsMargins(12, 12, 12, 12)
        updates_layout.setSpacing(6)
        updates_layout.addWidget(components.section_header("App Updates", "Compare your installed build"))
        self.lbl_app_version = QLabel("")
        self.lbl_app_version.setObjectName("MutedLabel")
        updates_layout.addWidget(self.lbl_app_version)
        self.lbl_update_status = QLabel("Check for updates to compare your installed build with the latest published release.")
        self.lbl_update_status.setWordWrap(True)
        self.lbl_update_status.setObjectName("MutedLabel")
        updates_layout.addWidget(self.lbl_update_status)
        self.btn_check_updates = primary_button("Check for updates")
        self.btn_install_update = ghost_button("Download and install update")
        self.btn_open_release_page = quiet_button("Open release page")
        update_actions = QHBoxLayout()
        update_actions.addWidget(self.btn_check_updates)
        update_actions.addWidget(self.btn_install_update)
        update_actions.addWidget(self.btn_open_release_page)
        update_actions.addStretch(1)
        updates_layout.addLayout(update_actions)
        content_layout.addWidget(updates_card)

        folder_card = QFrame()
        folder_card.setObjectName("SectionCard")
        folder_layout = QVBoxLayout(folder_card)
        folder_layout.setContentsMargins(12, 12, 12, 12)
        folder_layout.setSpacing(6)
        folder_layout.addWidget(
            components.section_header("Folder sync", "Two machines, one folder you own")
        )
        folder_copy = QLabel(
            "Pick a folder you already have — OneDrive, a network share, Syncthing — and Mei keeps "
            "your notes, plan, deck, tasks and saved pages in step through it. No account, no server. "
            "Merging is per record against the last agreed state, a delete travels only when the other "
            "machine did not edit since, and anything ambiguous keeps both copies. Preview first: it "
            "writes nothing. Browser history, bookmarks, cookies and passwords never travel."
        )
        folder_copy.setWordWrap(True)
        folder_copy.setObjectName("MutedLabel")
        folder_layout.addWidget(folder_copy)
        folder_row = QHBoxLayout()
        folder_row.setSpacing(8)
        self.lbl_sync_folder = QLabel("No folder chosen")
        self.lbl_sync_folder.setObjectName("MutedLabel")
        self.lbl_sync_folder.setWordWrap(True)
        folder_row.addWidget(self.lbl_sync_folder, 1)
        self.btn_choose_sync_folder = ghost_button("Choose folder…")
        self.btn_clear_sync_folder = quiet_button("Turn off")
        folder_row.addWidget(self.btn_choose_sync_folder)
        folder_row.addWidget(self.btn_clear_sync_folder)
        folder_layout.addLayout(folder_row)
        folder_actions = QHBoxLayout()
        folder_actions.setSpacing(8)
        self.btn_preview_sync = ghost_button("Preview", "Show what a sync would change — writes nothing")
        self.btn_apply_sync = primary_button("Sync now", "Merge with the folder (a snapshot is taken first)")
        folder_actions.addWidget(self.btn_preview_sync)
        folder_actions.addWidget(self.btn_apply_sync)
        folder_actions.addStretch(1)
        folder_layout.addLayout(folder_actions)
        auto_row = QHBoxLayout()
        auto_row.setSpacing(8)
        self.chk_folder_auto_sync = QCheckBox("Auto-sync in background every")
        self.spin_folder_auto_minutes = QSpinBox()
        self.spin_folder_auto_minutes.setRange(1, 240)
        self.spin_folder_auto_minutes.setValue(15)
        self.spin_folder_auto_minutes.setSuffix(" min")
        self.spin_folder_auto_minutes.setToolTip(
            "Periodically merge changes with the chosen folder while Mei is open. "
            "Each sync still previews the merge in memory and snapshots stores before writing."
        )
        auto_row.addWidget(self.chk_folder_auto_sync)
        auto_row.addWidget(self.spin_folder_auto_minutes)
        auto_row.addStretch(1)
        folder_layout.addLayout(auto_row)
        self.lbl_sync_status = QLabel("")
        self.lbl_sync_status.setObjectName("MutedLabel")
        self.lbl_sync_status.setWordWrap(True)
        folder_layout.addWidget(self.lbl_sync_status)
        content_layout.addWidget(folder_card)

        plugins_card = QFrame()
        plugins_card.setObjectName("SectionCard")
        plugins_layout = QVBoxLayout(plugins_card)
        plugins_layout.setContentsMargins(12, 12, 12, 12)
        plugins_layout.setSpacing(6)
        plugins_layout.addWidget(
            components.section_header("Plugins", "Doors for other apps — declared, never executed")
        )
        plugins_copy = QLabel(
            "A plugin is a JSON manifest, not a program: it says which store it reads or writes and "
            "Mei does the work, so there is no code to sandbox and nothing to trust. Drop a folder "
            "with plugin.json into your plugins directory to add one (CSV import/export in API 1)."
        )
        plugins_copy.setWordWrap(True)
        plugins_copy.setObjectName("MutedLabel")
        plugins_layout.addWidget(plugins_copy)
        self.plugins_list = QListWidget()
        self.plugins_list.setObjectName("CafeList")
        self.plugins_list.setMaximumHeight(120)
        self.plugins_list.setToolTip("Select a plugin, then run it")
        plugins_layout.addWidget(self.plugins_list)
        plugins_actions = QHBoxLayout()
        plugins_actions.setSpacing(8)
        self.btn_run_plugin = primary_button("Run…", "Import a file, or export one, with the selected plugin")
        self.btn_open_plugins_folder = ghost_button("Open plugins folder", "Where your own manifest folders live")
        plugins_actions.addWidget(self.btn_run_plugin)
        plugins_actions.addWidget(self.btn_open_plugins_folder)
        plugins_actions.addStretch(1)
        plugins_layout.addLayout(plugins_actions)
        self.lbl_plugin_problems = QLabel("")
        self.lbl_plugin_problems.setObjectName("MutedLabel")
        self.lbl_plugin_problems.setWordWrap(True)
        plugins_layout.addWidget(self.lbl_plugin_problems)
        content_layout.addWidget(plugins_card)

        diagnostics_card = QFrame()
        diagnostics_card.setObjectName("SectionCard")
        diag_layout = QVBoxLayout(diagnostics_card)
        diag_layout.setContentsMargins(12, 12, 12, 12)
        diag_layout.setSpacing(6)
        diag_layout.addWidget(
            components.section_header("Diagnostics", "Evidence for a bug report")
        )
        diag_copy = QLabel(
            "Pack the log tail, the version of every component and the size/schema of each store "
            "into one zip. Note text, passwords, vault files and browsing history are never included."
        )
        diag_copy.setWordWrap(True)
        diag_copy.setObjectName("MutedLabel")
        diag_layout.addWidget(diag_copy)
        # The engine is the product surface of a browser and it was invisible
        # here: everything else in this card was only readable inside the zip.
        self.lbl_engine = QLabel("")
        self.lbl_engine.setObjectName("MutedLabel")
        self.lbl_engine.setWordWrap(True)
        diag_layout.addWidget(self.lbl_engine)
        self.btn_export_diagnostics = primary_button("Export diagnostics zip")
        self.btn_browser_diagnostics = ghost_button(
            "Browser diagnostics", "Engine, GPU, sandbox, profile and compatibility warnings"
        )
        self.btn_open_log_folder = ghost_button("Open log folder", "Where mei.log lives")
        diag_actions = QHBoxLayout()
        diag_actions.addWidget(self.btn_export_diagnostics)
        diag_actions.addWidget(self.btn_browser_diagnostics)
        diag_actions.addWidget(self.btn_open_log_folder)
        diag_actions.addStretch(1)
        diag_layout.addLayout(diag_actions)
        content_layout.addWidget(diagnostics_card)
        content_layout.addStretch(1)

        self.btn_save_account.clicked.connect(self.save_account)
        self.btn_save_ui.clicked.connect(self.save_ui)
        self.btn_sync_now.clicked.connect(self.sync_now)
        self.btn_save_sync.clicked.connect(self.save_sync)
        self.btn_mobile_token_gen.clicked.connect(self._generate_mobile_token)
        self.btn_manage_devices.clicked.connect(self._open_device_manager)
        self.btn_save_mobile.clicked.connect(self.save_mobile_bridge)
        self.btn_copy_pairing.clicked.connect(self._copy_pairing)
        self.btn_extension_pairing.clicked.connect(self._new_extension_pairing)
        self.btn_google_sign_in.clicked.connect(self._google_sign_in)
        self.btn_google_verify.clicked.connect(self._google_verify)
        self.btn_lock_now.clicked.connect(self._lock_now)
        self.btn_monitor_remove.clicked.connect(self._remove_monitor)
        self.btn_open_help_tools.clicked.connect(lambda: dialogs.show_browser_control_center(self.shell.browser_page))
        self.btn_check_updates.clicked.connect(lambda: self.shell.run_update_check(manual=True))
        self.btn_install_update.clicked.connect(self.shell.install_available_update)
        self.btn_open_release_page.clicked.connect(lambda: self.shell.open_release_page())
        self.btn_export_diagnostics.clicked.connect(self._export_diagnostics)
        self.btn_browser_diagnostics.clicked.connect(self._show_browser_diagnostics)
        self.btn_choose_sync_folder.clicked.connect(self._choose_sync_folder)
        self.btn_clear_sync_folder.clicked.connect(self._clear_sync_folder)
        self.btn_preview_sync.clicked.connect(self._preview_sync)
        self.btn_apply_sync.clicked.connect(self._apply_sync)
        self.chk_folder_auto_sync.toggled.connect(self._save_folder_auto_sync)
        self.spin_folder_auto_minutes.valueChanged.connect(self._save_folder_auto_sync)
        self.btn_run_plugin.clicked.connect(self._run_selected_plugin)
        self.btn_open_plugins_folder.clicked.connect(self._open_plugins_folder)
        self.btn_open_log_folder.clicked.connect(self._open_log_folder)
        self.btn_open_profile_folder.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.shell.profile_dir))
        )
        self.btn_open_data_folder.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(app_paths.data_root(self.shell.app_dir)))
        )
        self.btn_data_management.clicked.connect(lambda: dialogs.show_data_management(self.shell))
        self.btn_import_chromium.clicked.connect(
            lambda: dialogs.show_browser_import_dialog(getattr(self.shell, "browser_page", self.shell))
        )
        # Paint the folder and plugin cards once at build time, so a profile
        # without a folder cannot show an enabled "Sync now" for a sync that has
        # nowhere to go, and the plugin list is never empty-but-claimed.
        self._refresh_folder_sync()
        self._refresh_plugins()
        self._refresh_engine_notice()
        # Keep all capabilities, but show one focused settings category at a time.
        groups = {
            "Appearance": (ui_card, extras_card),
            "Account & privacy": (account_card, google_card, security_card, monitors_card),
            "Sync & devices": (sync_card, mobile_card, folder_card),
        }
        assigned = {card for cards in groups.values() for card in cards}
        groups["Tools & maintenance"] = tuple(content_layout.itemAt(i).widget() for i in range(content_layout.count()) if content_layout.itemAt(i).widget() and content_layout.itemAt(i).widget() not in assigned)
        self._settings_groups = groups
        # Categories are a short shelf of tabs, not a full-width dropdown:
        # a combo box spanning the page read as an empty text field.
        section_row = QWidget()
        section_row.setObjectName("SettingsTabs")
        section_layout = QHBoxLayout(section_row)
        section_layout.setContentsMargins(0, 0, 0, 0)
        section_layout.setSpacing(6)
        self.settings_section_buttons = {}
        for name in groups:
            tab = components.chip(name.replace("&", "&&"), checkable=True)
            tab.setObjectName("SettingsTab")
            tab.setAccessibleName(f"Settings: {name}")
            tab.setToolTip(name)
            tab.clicked.connect(lambda checked=False, section=name: self._select_settings_section(section))
            section_layout.addWidget(tab)
            self.settings_section_buttons[name] = tab
        section_layout.addStretch(1)
        layout.insertWidget(1, section_row)
        self._settings_tab_layout = section_layout
        self._select_settings_section("Appearance")
        self._form_baseline = {}
        self._align_settings_column()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._align_settings_column()

    def _align_settings_column(self):
        """Keep one ~920px column (and its tabs) centered at any window width."""
        scroll = getattr(self, "settings_scroll", None)
        content_layout = getattr(self, "_settings_content_layout", None)
        if scroll is None or content_layout is None:
            return
        # The scroll viewport can lag the page resize by one layout pass, which
        # left the column flush left at 1600; the page width is already current.
        available = max(0, self.width() - 48)
        pad = max(0, (available - 920) // 2)
        content_layout.setContentsMargins(pad, 0, pad + 2, 0)
        tab_layout = getattr(self, "_settings_tab_layout", None)
        if tab_layout is not None:
            tab_layout.setContentsMargins(pad, 0, pad, 0)
        header_layout = getattr(self, "_settings_header_layout", None)
        if header_layout is not None:
            header_layout.setContentsMargins(pad, 0, pad, 0)

    def select_section(self, section: str) -> bool:
        """Show one Settings category by name; used by Mei Hub shortcuts."""
        if section not in getattr(self, "_settings_groups", {}):
            return False
        self._select_settings_section(section)
        return True

    def _select_settings_section(self, section):
        for name, tab in getattr(self, "settings_section_buttons", {}).items():
            tab.setChecked(name == section)
        self._show_settings_section(section)
        try:
            from litebrowser.ui import motion

            button = getattr(self, "settings_section_buttons", {}).get(section)
            motion.pulse_property(button, "pulse", base_dir=getattr(self.shell, "profile_dir", None))
        except Exception:
            pass

    def _show_settings_section(self, section):
        for name, cards in self._settings_groups.items():
            for card in cards:
                card.setVisible(name == section)
        try:
            from litebrowser.ui import motion

            motion.scroll_to(self.settings_scroll.verticalScrollBar(), 0, base_dir=getattr(self.shell, "profile_dir", None))
        except Exception:
            self.settings_scroll.verticalScrollBar().setValue(0)

    def _current_theme_id(self):
        index = self.cmb_theme.currentIndex()
        if 0 <= index < len(self._theme_ids):
            return self._theme_ids[index]
        return theme.DEFAULT_THEME

    def _current_accent_id(self):
        return self.cmb_accent.currentData() or "brass"

    def _on_gallery_theme_selected(self, mode_id):
        if getattr(self, "_syncing_theme_controls", False):
            return
        try:
            index = self._theme_ids.index(mode_id)
        except ValueError:
            return
        self._syncing_theme_controls = True
        try:
            self.cmb_theme.setCurrentIndex(index)
        finally:
            self._syncing_theme_controls = False
        self.theme_preview.set_theme(mode_id, self._current_accent_id())
        try:
            from litebrowser.ui import motion

            motion.pop(self.theme_gallery._cards.get(mode_id), 1.06, base_dir=getattr(self.shell, "profile_dir", None))
        except Exception:
            pass

    def _on_gallery_theme_hovered(self, mode_id):
        mode_id = mode_id or self._current_theme_id()
        self.theme_preview.set_theme(mode_id, self._current_accent_id())

    def _on_theme_combo_changed(self, _index):
        if getattr(self, "_syncing_theme_controls", False):
            return
        mode_id = self._current_theme_id()
        self.theme_gallery.select(mode_id)
        self.theme_preview.set_theme(mode_id, self._current_accent_id())

    def _on_accent_combo_changed(self, _index):
        accent_id = self._current_accent_id()
        self.theme_gallery.set_accent(accent_id)
        self.theme_preview.set_theme(self._current_theme_id(), accent_id)
        self._sync_accent_swatches()

    def _sync_theme_widgets(self):
        mode_id = self._current_theme_id()
        accent_id = self._current_accent_id()
        self._syncing_theme_controls = True
        try:
            self.theme_gallery.set_accent(accent_id)
            self.theme_gallery.select(mode_id)
            self.theme_preview.set_theme(mode_id, accent_id)
        finally:
            self._syncing_theme_controls = False
        self._sync_accent_swatches()

    def _sync_accent_swatches(self):
        """Mirror the accent combo on the studio's clickable colour dots."""
        if getattr(self, "_syncing_accent_swatches", False):
            return
        buttons = getattr(self, "_accent_swatch_buttons", None)
        if not buttons:
            return
        current = self._current_accent_id()
        self._syncing_accent_swatches = True
        try:
            for accent_id, dot in buttons.items():
                checked = accent_id == current
                dot.setChecked(checked)
                color = QColor(theme.ACCENTS[accent_id][0])
                ring = "#171a1c" if color.lightness() > 150 else "#ffffff"
                border = theme._blend_hex(ring, color.name(), 0.78 if checked else 0.38)
                dot.setStyleSheet(
                    "QPushButton#AccentDot { background-color: %s; border: %dpx solid %s; "
                    "border-radius: 12px; padding: 0; }" % (color.name(), 2 if checked else 1, border)
                )
        finally:
            self._syncing_accent_swatches = False

    def _choose_accent_swatch(self, accent_id):
        if accent_id not in theme.ACCENTS:
            return
        index = self.cmb_accent.findData(accent_id)
        if index >= 0:
            self.cmb_accent.setCurrentIndex(index)
        self._sync_accent_swatches()

    def _pick_surprise_theme(self):
        """Preview a different paper from any shelf (never a no-op)."""
        current = self._current_theme_id()
        choices = [mode for mode in self._theme_ids if mode != current]
        if not choices:
            return
        mode_id = random.choice(choices)
        self.cmb_theme.setCurrentIndex(self._theme_ids.index(mode_id))
        self.theme_gallery.select(mode_id)
        self.theme_preview.set_theme(mode_id, self._current_accent_id())

    def _choose_custom_accent(self):
        current = self.cmb_accent.currentData() or "brass"
        value = current if str(current).startswith("#") else theme.ACCENTS[current][0]
        color = QColorDialog.getColor(QColor(value), self, "Custom accent")
        if color.isValid():
            index = self.cmb_accent.findData(color.name())
            if index < 0:
                pixmap = QPixmap(24, 18)
                pixmap.fill(color)
                self.cmb_accent.addItem(QIcon(pixmap), color.name().upper(), color.name())
                index = self.cmb_accent.count() - 1
            self.cmb_accent.setCurrentIndex(index)

    def _form_values(self):
        result = {}
        for widget in self.findChildren((QLineEdit, QComboBox, QCheckBox, QSpinBox)):
            if isinstance(widget, QLineEdit):
                result[widget] = widget.text()
            elif isinstance(widget, QComboBox):
                result[widget] = widget.currentIndex()
            elif isinstance(widget, QCheckBox):
                result[widget] = widget.isChecked()
            else:
                result[widget] = widget.value()
        return result

    def refresh(self):
        self._settings_pane.refresh_theme()
        self.page_store_notice.refresh()
        values = self._form_values()
        drafts = {w: value for w, value in values.items() if w in self._form_baseline and value != self._form_baseline[w]}
        account = life_service.load_sync_account(self.shell.profile_dir)
        state = life_service.load_sync_state(self.shell.profile_dir)
        prefs_data = prefs.load_prefs(self.shell.profile_dir)
        self.ed_display_name.setText(account.get("display_name", ""))
        self.ed_email.setText(account.get("email", ""))
        self.chk_local_snapshot.setChecked(bool(state.get("enabled")))
        display_name = (account.get("display_name") or "").strip()
        email = (account.get("email") or "").strip()
        identity = display_name or email or "Mei user"
        initials = "".join(part[0] for part in identity.replace("@", " ").split()[:2]).upper() or "LB"
        self.lbl_account_initial.setText(initials[:2])
        self.lbl_account_summary.setText(identity)
        sync_label = "Local snapshot enabled" if state.get("enabled") else "Stored locally on this device"
        self.lbl_account_detail.setText(sync_label)
        self.lbl_settings_profile.setText("LOCAL SNAPSHOT" if state.get("enabled") else "LOCAL PROFILE")
        density = prefs_data.get("shell_density", "comfortable")
        theme_name = prefs_data.get("shell_theme", theme.DEFAULT_THEME)
        accent = prefs_data.get("accent", "brass")
        idx = self.cmb_density.findText(density)
        if idx >= 0:
            self.cmb_density.setCurrentIndex(idx)
        motion_idx = self.cmb_motion.findData(prefs_data.get("reduced_motion", "system"))
        self.cmb_motion.setCurrentIndex(max(0, motion_idx))
        # Theme/accent combos store pretty labels; map back through ids.
        try:
            theme_idx = self._theme_ids.index(theme_name)
            self.cmb_theme.setCurrentIndex(theme_idx)
        except (ValueError, AttributeError) as exc:
            _log.debug("stored theme is not in the picker; leaving the selection unchanged: %s", exc)
        appearance = prefs_data.get("appearance_mode", "palette")
        self.cmb_appearance.setCurrentIndex(max(0, self.cmb_appearance.findData(appearance)))
        accent_id = accent if theme.valid_accent(accent) else "brass"
        accent_idx = self.cmb_accent.findData(accent_id)
        if accent_idx < 0 and str(accent_id).startswith("#"):
            pixmap = QPixmap(24, 18)
            pixmap.fill(QColor(accent_id))
            self.cmb_accent.addItem(QIcon(pixmap), accent_id.upper(), accent_id)
            accent_idx = self.cmb_accent.count() - 1
        if accent_idx >= 0:
            self.cmb_accent.setCurrentIndex(accent_idx)
        self.spin_max_live_tabs.setValue(prefs.get_max_live_tabs(self.shell.profile_dir))
        engine = prefs.get_search_engine(self.shell.profile_dir)
        engine_idx = self.cmb_search_engine.findText(engine)
        if engine_idx >= 0:
            self.cmb_search_engine.setCurrentIndex(engine_idx)
        self.chk_new_tab_steam.setChecked(prefs.get_new_tab_steam(self.shell.profile_dir))
        self.chk_new_tab_greeting.setChecked(prefs.get_new_tab_greeting(self.shell.profile_dir))
        self.chk_show_brief.setChecked(prefs.get_show_morning_brief(self.shell.profile_dir))
        self.chk_shield.setChecked(prefs.get_pref(self.shell.profile_dir, "shield_always_on", False))
        self.chk_auto_theme.setChecked(prefs.get_auto_theme(self.shell.profile_dir))
        self._load_study_reminder()
        self._refresh_google()
        self._refresh_security()
        self._refresh_monitors()
        self._refresh_folder_sync()
        self._refresh_plugins()
        self._refresh_engine_notice()
        self.chk_sync_enabled.setChecked(prefs.get_sync_enabled(self.shell.profile_dir))
        self.ed_sync_endpoint.setText(prefs.get_sync_endpoint(self.shell.profile_dir))
        self.ed_sync_token.setText(prefs.get_sync_token(self.shell.profile_dir))
        self._refresh_sync_status()
        self.lbl_app_version.setText(f"Installed version: {app_version.APP_VERSION}")
        self.lbl_update_status.setText(self.shell.update_status_text)
        self.btn_install_update.setEnabled(bool(getattr(self.shell, "_pending_update_info", None) and self.shell._pending_update_info.has_update))
        self.chk_mobile_bridge.setChecked(prefs.get_mobile_bridge_enabled(self.shell.profile_dir))
        self.spin_mobile_port.setValue(prefs.get_mobile_bridge_port(self.shell.profile_dir))
        self.chk_mobile_lan.setChecked(prefs.get_mobile_bridge_lan(self.shell.profile_dir))
        self.chk_mobile_tls.setChecked(prefs.get_mobile_bridge_tls(self.shell.profile_dir))
        self.ed_mobile_token.setText(prefs.get_mobile_bridge_token(self.shell.profile_dir))
        self._refresh_mobile_bridge_status()
        self._refresh_pairing()
        profiles_root = app_paths.profiles_root(self.shell.app_dir)
        data_root = app_paths.data_root(self.shell.app_dir)
        self.lbl_backup_paths.setText(
            f"Active profile (notes, prefs, SafeVault, BrowserData, sessions):\n{self.shell.profile_dir}\n\n"
            f"Profiles root:\n{profiles_root}\n\n"            f"Runtime data root:\n{data_root}"
        )
        self._form_baseline = self._form_values()
        for widget, value in drafts.items():
            widget.blockSignals(True)
            if isinstance(widget, QLineEdit):
                widget.setText(value)
            elif isinstance(widget, QComboBox):
                widget.setCurrentIndex(value)
            elif isinstance(widget, QCheckBox):
                widget.setChecked(value)
            else:
                widget.setValue(value)
            widget.blockSignals(False)
        self.chk_auto_theme.setEnabled(self.cmb_appearance.currentData() == "palette")
        self._sync_theme_widgets()

    # -- study reminders, Google account, passcode lock, watched pages -------
    def _load_study_reminder(self):
        minutes = prefs.get_study_reminder_minutes(self.shell.profile_dir)
        index = self.cmb_study_reminder.findData(minutes)
        # Loading must not look like the user choosing: the combo writes prefs.
        self.cmb_study_reminder.blockSignals(True)
        self.cmb_study_reminder.setCurrentIndex(index if index >= 0 else self.cmb_study_reminder.findData(120))
        self.cmb_study_reminder.blockSignals(False)

    def _save_study_reminder(self, _index: int = 0):
        prefs.set_study_reminder_minutes(self.shell.profile_dir, self.cmb_study_reminder.currentData() or 0)

    def _google_client_id(self) -> str:
        stored = prefs.get_google_oauth_client_id(self.shell.profile_dir)
        return (stored or os.environ.get("LITEBROWSER_GOOGLE_CLIENT_ID", "")).strip()

    def _set_google_client_id(self):
        current = prefs.get_google_oauth_client_id(self.shell.profile_dir)
        value, ok = QInputDialog.getText(
            self,
            "Google OAuth",
            "OAuth client ID (a 'Desktop app' id from Google Cloud Console,\nending in .apps.googleusercontent.com):",
            text=current,
        )
        if not ok:
            return ""
        client_id = (value or "").strip()
        prefs.set_google_oauth_client_id(self.shell.profile_dir, client_id)
        self._refresh_google()
        return client_id

    def _log_dir(self) -> str:
        return os.path.join(app_paths.data_root(self.shell.app_dir), "logs")

    def _export_diagnostics(self):
        """Write the support bundle where the user asks, then say what it holds.

        The dialog names the exclusions on purpose: a person attaching a file to a
        public issue should know what is *not* in it before they send it.
        """
        # The profile's own downloads folder, not QStandardPaths: Qt 5 and Qt 6
        # spell that enum differently (`DownloadLocation` vs
        # `StandardLocation.DownloadLocation`) and this page runs on both.
        suggested = os.path.join(
            app_paths.downloads_dir(self.shell.profile_dir), diagnostics.default_bundle_name()
        )
        path, _selected = QFileDialog.getSaveFileName(
            self, "Save diagnostics bundle", suggested, "Zip archive (*.zip)"
        )
        if not path:
            return
        try:
            result = diagnostics.build_bundle(
                self.shell.profile_dir, path, app_dir=self.shell.app_dir, ui=_ui_versions()
            )
        except Exception as exc:  # noqa: BLE001 - report, never crash the page
            QMessageBox.warning(self, "Diagnostics", f"Could not write the bundle:\n{exc}")
            return
        size_kb = max(1, result["bytes"] // 1024)
        QMessageBox.information(
            self,
            "Diagnostics",
            f"Wrote {os.path.basename(result['path'])} ({size_kb} KB, {len(result['members'])} files).\n\n"
            "It holds the log tail, the component versions and the shape of your stores — "
            "no note text, no passwords, no browsing history. Read the log inside it if you "
            "had private pages open: Mei logs page titles at debug level.",
        )

    def _load_folder_auto_sync_controls(self, folder_enabled):
        minutes = prefs.get_folder_sync_auto_minutes(self.shell.profile_dir)
        self.chk_folder_auto_sync.blockSignals(True)
        self.spin_folder_auto_minutes.blockSignals(True)
        self.chk_folder_auto_sync.setChecked(minutes > 0)
        self.spin_folder_auto_minutes.setValue(minutes if minutes > 0 else 15)
        self.chk_folder_auto_sync.setEnabled(folder_enabled)
        self.spin_folder_auto_minutes.setEnabled(folder_enabled and minutes > 0)
        self.chk_folder_auto_sync.blockSignals(False)
        self.spin_folder_auto_minutes.blockSignals(False)

    def _save_folder_auto_sync(self):
        enabled = self.chk_folder_auto_sync.isChecked()
        minutes = self.spin_folder_auto_minutes.value() if enabled else 0
        self.spin_folder_auto_minutes.setEnabled(enabled and self.chk_folder_auto_sync.isEnabled())
        prefs.set_folder_sync_auto_minutes(self.shell.profile_dir, minutes)
        configure = getattr(self.shell, "_configure_folder_auto_sync", None)
        if callable(configure):
            configure()

    def _refresh_folder_sync(self):
        """Paint the folder card from the service's own status."""
        state = sync_folder.status(self.shell.profile_dir)
        self._load_folder_auto_sync_controls(bool(state["enabled"]))
        if getattr(self, "_folder_sync_running", False):
            for button in (self.btn_apply_sync, self.btn_preview_sync, self.btn_choose_sync_folder, self.btn_clear_sync_folder):
                button.setEnabled(False)
            return
        if not state["enabled"]:
            self.lbl_sync_folder.setText("No folder chosen")
            self.lbl_sync_status.setText("")
            self.btn_preview_sync.setEnabled(False)
            self.btn_apply_sync.setEnabled(False)
            self.btn_clear_sync_folder.setEnabled(False)
            return
        folder = state["folder"]
        self.lbl_sync_folder.setText(folder)
        self.lbl_sync_folder.setToolTip(folder)
        self.btn_preview_sync.setEnabled(True)
        self.btn_apply_sync.setEnabled(True)
        self.btn_clear_sync_folder.setEnabled(True)
        bits = []
        if not state["folder_exists"]:
            bits.append("that folder is not reachable right now")
        elif state["payload_exists"]:
            bits.append("a sync file is already there")
        else:
            bits.append("the sync file will be written on the first sync")
        if state["last_sync"]:
            bits.append(f"last merged {state['last_sync']}")
        bits.append(f"{state['tracked_records']} record(s) tracked")
        self.lbl_sync_status.setText(" · ".join(bits))

    def _choose_sync_folder(self):
        chosen = QFileDialog.getExistingDirectory(
            self, "Choose the folder Mei syncs through", self.lbl_sync_folder.text() or ""
        )
        if not chosen:
            return
        try:
            sync_folder.set_folder(self.shell.profile_dir, chosen)
        except OSError as exc:  # noqa: BLE001 - report, never crash the page
            QMessageBox.warning(self, "Folder sync", f"That folder cannot be used:\n{exc}")
            return
        self._refresh_folder_sync()

    def _clear_sync_folder(self):
        sync_folder.set_folder(self.shell.profile_dir, "")
        self._refresh_folder_sync()

    def _preview_sync(self):
        """Read-only merge computation uses the same background relay as Apply."""
        if getattr(self, "_folder_sync_running", False):
            return
        if getattr(type(self.shell), "run_in_background", None) is not None:
            self._folder_sync_running = True
            self._refresh_folder_sync()
            self.lbl_sync_status.setText("Checking the shared folder… No data will be changed.")
            try:
                self.shell.run_in_background(lambda: sync_folder.compute(self.shell.profile_dir), self._finish_folder_preview)
            except RuntimeError as exc:
                self._folder_sync_running = False
                self.btn_choose_sync_folder.setEnabled(True)
                self._refresh_folder_sync()
                QMessageBox.warning(self, "Folder sync", str(exc))
            return
        try:
            report = sync_folder.compute(self.shell.profile_dir)
        except (sync_folder.SyncFormatError, OSError, ValueError) as exc:
            QMessageBox.warning(self, "Folder sync", str(exc))
            return
        self._show_folder_preview(report)

    def _finish_folder_preview(self, future):
        self._folder_sync_running = False
        self.btn_choose_sync_folder.setEnabled(True)
        self._refresh_folder_sync()
        try:
            report = future.result()
        except (sync_folder.SyncFormatError, OSError, ValueError) as exc:
            self.lbl_sync_status.setText("Preview could not be completed. No data was changed.")
            QMessageBox.warning(self, "Folder sync", str(exc))
            return
        self._show_folder_preview(report)

    def _show_folder_preview(self, report):
        self.lbl_sync_status.setText(sync_folder.summary_line(report))
        changes = report.get("changes", [])
        warnings = report.get("warnings") or []
        if not changes and not warnings:
            QMessageBox.information(self, "Folder sync", "Nothing to merge — this machine is already in step.")
            return
        lines = [f"{change['action']}: {change['title']}  ({change['store_label']})" for change in changes[:12]]
        if len(changes) > 12:
            lines.append(f"… and {len(changes) - 12} more")
        if warnings:
            lines.append("")
            lines.extend(f"- {warning}" for warning in warnings[:6])
        QMessageBox.information(
            self,
            "Folder sync — preview",
            "A sync would do this (it writes nothing until you press Sync now):\n\n" + "\n".join(lines),
        )

    def _apply_sync(self):
        """Merge off the GUI thread; keep controls stable until it finishes."""
        if getattr(self, "_folder_sync_running", False):
            return
        runner = getattr(type(self.shell), "run_in_background", None)
        if runner is not None:
            self._folder_sync_running = True
            for button in (self.btn_apply_sync, self.btn_preview_sync, self.btn_choose_sync_folder, self.btn_clear_sync_folder):
                button.setEnabled(False)
            self.lbl_sync_status.setText("Syncing locally… Your previous data is backed up first.")
            try:
                self.shell.run_in_background(lambda: sync_folder.sync(self.shell.profile_dir), self._finish_folder_sync)
            except RuntimeError as exc:
                self._folder_sync_running = False
                self._refresh_folder_sync()
                QMessageBox.warning(self, "Folder sync", str(exc))
            return
        # Small non-executor hosts (tests/embedded pages) remain synchronous.
        try:
            report = sync_folder.sync(self.shell.profile_dir)
        except (sync_folder.SyncFormatError, sync_folder.SyncApplyError) as exc:
            QMessageBox.warning(self, "Folder sync", str(exc))
            return
        except OSError as exc:  # noqa: BLE001 - a missing folder drive is not a crash
            QMessageBox.warning(self, "Folder sync", f"The sync folder could not be written:\n{exc}")
            return
        self._show_folder_sync_report(report)

    def _finish_folder_sync(self, future):
        self._folder_sync_running = False
        self.btn_choose_sync_folder.setEnabled(True)
        self._refresh_folder_sync()
        try:
            report = future.result()
        except (sync_folder.SyncFormatError, sync_folder.SyncApplyError, OSError, ValueError) as exc:
            self.lbl_sync_status.setText("Sync was not completed. Your backup is retained.")
            QMessageBox.warning(self, "Folder sync", str(exc))
            return
        self._show_folder_sync_report(report)

    def _show_folder_sync_report(self, report):
        line = sync_folder.summary_line(report)
        self.lbl_sync_status.setText(line)
        self._refresh_folder_sync()
        conflicts = sum(int(counts.get("conflicts", 0) or 0) for counts in report.get("summary", {}).values())
        self.lbl_sync_status.setText(
            line + (" · both copies were kept for the conflicts" if conflicts else "")
        )
        if report.get("snapshot"):
            self.lbl_sync_status.setToolTip(f"Backup before this merge: {report['snapshot']}")
        if report.get("applied"):
            self.shell.refresh_shell(force_deep=True)

    def _show_browser_diagnostics(self):
        """Settings → Browser Diagnostics.

        Reports the engine the app is *actually* running, with ``Unknown`` for
        anything that cannot be determined. It is deliberately not a marketing
        panel: the Chromium floor and the legacy-PyQt5 warning are the point.
        """
        facts = _ui_versions()
        try:
            profile = getattr(self.shell, "profile", None)
            if profile is not None:
                facts["user_agent"] = profile.httpUserAgent()
        except Exception as exc:  # noqa: BLE001
            _log.debug("could not read the browser user agent for diagnostics: %s", exc)
        try:
            raw_profile = str(getattr(self.shell, "profile_dir", "")).replace(chr(92), "/")
            facts["profile"] = os.path.basename(raw_profile.rstrip("/"))
        except Exception as exc:  # noqa: BLE001
            _log.debug("could not read the profile path for diagnostics: %s", exc)
        try:
            from litebrowser.qt import QtWebEngineCore
            facts["qtwebengine"] = getattr(QtWebEngineCore, "QTWEBENGINE_VERSION_STR", "") or ""
        except Exception as exc:  # noqa: BLE001
            _log.debug("could not read the QtWebEngine version for diagnostics: %s", exc)
        report = engine_diagnostics.collect(facts)
        box = QMessageBox(self)
        box.setWindowTitle("Browser diagnostics")
        box.setText("The engine facts this build can verify")
        box.setDetailedText(engine_diagnostics.format_report(report))
        box.setStandardButtons(QMessageBox.Ok)
        box.exec_()

    def _refresh_engine_notice(self):
        """Say which engine this build is running, and flag the old branch."""
        line = diagnostics.engine_notice(_ui_versions())
        self.lbl_engine.setText(line)
        self.lbl_engine.setToolTip(
            "Chromium is the engine under the tabs. The PyQt6-WebEngine package "
            "brings the newer one; Qt 5.15 pins Chromium 87."
        )

    def _refresh_plugins(self):
        """List every accepted manifest, and name every refused one."""
        found = plugins.load_plugins(self.shell.profile_dir)
        self.plugins_list.clear()
        for plugin in found["plugins"]:
            origin = "shipped with Mei" if plugin.builtin else "yours"
            row = QListWidgetItem(f"{plugin.name}  ·  v{plugin.version}  ·  {plugin.kind}")
            row.setToolTip(f"{plugin.touches()}\nAPI {plugin.api} · {origin}\n{plugin.path}")
            # The manifest rides on the row itself (a QListWidgetItem cannot be a
            # dict key — PyQt makes it unhashable).
            row.setData(Qt.UserRole, plugin)
            self.plugins_list.addItem(row)
        self.btn_run_plugin.setEnabled(bool(found["plugins"]))
        problems = found.get("problems", [])
        if problems:
            first = problems[0]
            more = f" (+{len(problems) - 1} more)" if len(problems) > 1 else ""
            self.lbl_plugin_problems.setText(
                f"{len(problems)} manifest(s) refused — {os.path.basename(os.path.dirname(first['path']))}: "
                f"{first['reason']}{more}"
            )
            self.lbl_plugin_problems.setToolTip("\n".join(f"{item['path']}: {item['reason']}" for item in problems))
        else:
            self.lbl_plugin_problems.setText(f"{len(found['plugins'])} plugin(s) ready.")
            self.lbl_plugin_problems.setToolTip("")

    def _selected_plugin(self):
        row = self.plugins_list.currentItem()
        chosen = row.data(Qt.UserRole) if row is not None else None
        return chosen if isinstance(chosen, plugins.Plugin) else None

    def _run_selected_plugin(self):
        """One file dialog, one service call, one honest report."""
        plugin = self._selected_plugin()
        if plugin is None:
            QMessageBox.information(self, "Plugins", "Select a plugin in the list first.")
            return
        if plugin.kind == "importer":
            path, _filter = QFileDialog.getOpenFileName(
                self, f"Import with {plugin.name}", "", "CSV / TSV (*.csv *.tsv *.txt);;All files (*)"
            )
        else:
            suggested = os.path.join(app_paths.downloads_dir(self.shell.profile_dir), f"{plugin.id}.csv")
            path, _filter = QFileDialog.getSaveFileName(
                self, f"Export with {plugin.name}", suggested, "CSV (*.csv)"
            )
        if not path:
            return
        try:
            report = plugins.run_plugin(plugin, self.shell.profile_dir, path)
        except plugins.PluginError as exc:
            QMessageBox.warning(self, "Plugins", f"{plugin.name} could not run:\n{exc}")
            return
        except OSError as exc:  # noqa: BLE001 - a locked or missing file is not a crash
            QMessageBox.warning(self, "Plugins", f"The file could not be used:\n{exc}")
            return
        self.lbl_plugin_problems.setText(plugins.report_line(report, plugin))
        if plugin.kind == "importer":
            self.shell.refresh_shell(force_deep=True)
        QMessageBox.information(self, "Plugins", plugins.report_line(report, plugin))

    def _open_plugins_folder(self):
        folder = plugins.plugins_dir(self.shell.profile_dir)
        os.makedirs(folder, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def _open_log_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self._log_dir()))

    def _refresh_google(self):
        account = prefs.get_google_account(self.shell.profile_dir)
        cached = prefs.get_google_token_cache(self.shell.profile_dir)
        if account:
            label = account.get("email") or account.get("name") or "a Google account"
            token_note = "token cached" if cached.get("access_token") else "no cached token"
            self.lbl_google_status.setText(f"Signed in as {label} · {token_note}.")
        elif self._google_client_id():
            self.lbl_google_status.setText(
                "Client ID set — use “Sign in with Google” to sign in through your browser (PKCE loopback, device-code fallback)."
            )
        else:
            self.lbl_google_status.setText(
                "Not signed in yet. Set a client ID, then sign in through your browser — no password is typed into Mei."
            )
        self.btn_google_verify.setEnabled(bool(cached.get("access_token")))
        if self.google_sign_out_action is not None:
            self.google_sign_out_action.setEnabled(bool(account))

    def _google_sign_in(self):
        client_id = self._google_client_id()
        if not client_id:
            client_id = self._set_google_client_id()
            if not client_id:
                return
        self.btn_google_sign_in.setEnabled(False)
        self.lbl_google_status.setText("Waiting for Google — finish the sign-in in the browser window that just opened…")
        self.shell.run_in_background(
            lambda: self._background_google_sign_in(client_id), self._finish_google_sign_in
        )

    @staticmethod
    def _background_google_sign_in(client_id):
        """Loopback PKCE first (system browser), device-code fallback.

        Loopback Authorization Code + PKCE is the RFC 8252 flow for native apps
        and does not rely on Google accepting Mei's embedded engine. A Desktop
        client that cannot use a loopback redirect, or a busy local port, still
        gets the device-code flow. A user denial/timeout is raised unchanged so
        the UI can say what happened instead of silently retrying.
        """
        try:
            return google_auth.sign_in_via_loopback(client_id)
        except google_auth.GoogleAuthDenied:
            raise
        except google_auth.GoogleAuthError as exc:
            _log.warning("Loopback Google sign-in unavailable (%s); falling back to device code", exc)
            return google_auth.sign_in_via_device_code(client_id)

    def _finish_google_sign_in(self, future):
        self.btn_google_sign_in.setEnabled(True)
        try:
            result = future.result()
        except Exception as exc:
            self.lbl_google_status.setText(f"Sign-in failed: {exc}")
            return
        if not result:
            self.lbl_google_status.setText("Sign-in was denied or timed out — try again.")
            return
        prefs.set_google_account(self.shell.profile_dir, result.get("account", {}))
        prefs.set_google_token_cache(self.shell.profile_dir, result.get("tokens", {}))
        self._refresh_google()

    def _google_verify(self):
        client_id = self._google_client_id()
        cached = prefs.get_google_token_cache(self.shell.profile_dir)
        self.lbl_google_status.setText("Checking the cached token (refreshing only if it is stale)…")

        def _work():
            token = google_auth.ensure_valid_token(client_id, dict(cached) if cached else None)
            if token:
                prefs.set_google_token_cache(self.shell.profile_dir, token)
            return token

        self.shell.run_in_background(_work, self._finish_google_verify)

    def _finish_google_verify(self, future):
        try:
            token = future.result()
        except Exception as exc:
            self.lbl_google_status.setText(f"Token check failed: {exc}")
            return
        self._refresh_google()
        self.lbl_google_status.setText(
            "Token is valid — reused without a network call, refreshed when stale."
            if token
            else "No usable token left. Sign in again."
        )

    def _google_sign_out(self):
        from litebrowser.core import secret_store

        try:
            prefs.clear_google_account(self.shell.profile_dir)
        except secret_store.SecretStorageError as exc:
            QMessageBox.warning(
                self,
                "Google account",
                "The saved Google token could not be removed from the OS credential store. "
                f"Nothing else was changed. Details: {exc}",
            )
            return
        self._refresh_google()

    def _refresh_security(self):
        has_passcode = security.has_passcode(self.shell.profile_dir)
        locked = not security.is_unlocked(self.shell.profile_dir)
        if has_passcode:
            state = "locked" if locked else "unlocked for this session"
            self.lbl_lock_status.setText(f"A passcode is set — Personal and AI are currently {state}.")
        else:
            self.lbl_lock_status.setText("No passcode yet: the first visit to Personal or AI offers to set one.")
        self.btn_lock_now.setEnabled(has_passcode and not locked)
        from litebrowser.core import secret_store

        info = secret_store.status(self.shell.profile_dir)
        hint = secret_store.recovery_hint(self.shell.profile_dir)
        if hint:
            self.lbl_secret_status.setText(hint)
        elif info.get("protected"):
            self.lbl_secret_status.setText(
                "Saved credentials (AI key, sync and bridge tokens, proxy password) are "
                "protected by Windows for this user account. They are not part of sync or backups."
            )
        else:
            self.lbl_secret_status.setText(
                info.get("warning")
                or "Saved credentials are stored in this profile; this platform has no OS vault."
            )

    def _lock_now(self):
        security.lock(self.shell.profile_dir)
        self._refresh_security()
        QMessageBox.information(
            self, "Passcode", "Locked — Personal and AI ask for the passcode again on the next visit."
        )

    def _refresh_monitors(self):
        monitors = page_monitor.load_monitors(self.shell.profile_dir)
        self.monitors_list.clear()
        for monitor in monitors:
            row = QListWidgetItem(monitor.get("title") or monitor.get("url", ""))
            tip = monitor.get("url", "")
            if monitor.get("last_error"):
                tip += "\nLast check failed: " + monitor["last_error"]
            row.setToolTip(tip)
            row.setData(Qt.UserRole, monitor.get("id", ""))
            self.monitors_list.addItem(row)
        if not monitors:
            self.monitors_list.addItem(
                components.hint_list_item("Nothing watched yet — right-click a page and watch it")
            )
        self.btn_monitor_remove.setEnabled(bool(monitors))

    def _remove_monitor(self):
        row = self.monitors_list.currentItem()
        monitor_id = row.data(Qt.UserRole) if row is not None else ""
        if not monitor_id:
            return
        page_monitor.remove_monitor(self.shell.profile_dir, monitor_id)
        self._refresh_monitors()

    def _local_ipv4_hint(self) -> str:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except OSError:
            return ""

    def _refresh_mobile_bridge_status(self):
        port = prefs.get_mobile_bridge_port(self.shell.profile_dir)
        lan = prefs.get_mobile_bridge_lan(self.shell.profile_dir)
        scheme = "https" if prefs.get_mobile_bridge_tls(self.shell.profile_dir) else "http"
        if android_bridge_service.is_running():
            ip_hint = self._local_ipv4_hint()
            if lan and ip_hint:
                self.lbl_mobile_status.setText(
                    f"Running {scheme} — point the Android app at {scheme}://{ip_hint}:{port}/ (LAN). Emulator: {scheme}://10.0.2.2:{port}/"
                )
            elif lan:
                self.lbl_mobile_status.setText(f"Running on 0.0.0.0:{port} ({scheme}) — use this PC’s LAN IPv4 in the app.")
            else:
                self.lbl_mobile_status.setText(f"Running on 127.0.0.1:{port} ({scheme}) — phone must use LAN mode + firewall if testing from another device.")
        else:
            self.lbl_mobile_status.setText("Stopped — enable and save, or fix port conflict.")
        self.lbl_mobile_status.updateGeometry()
        parent = self.lbl_mobile_status.parentWidget()
        if parent and parent.layout():
            parent.layout().activate()

    def _display_pairing_code(self, code: str, introduction: str):
        self._current_pairing_code = code
        self.lbl_pairing_code.setText(introduction + "\n" + code)
        cached_code = getattr(self, "_pairing_qr_code", None)
        cached_pixmap = getattr(self, "_pairing_qr_pixmap", None)
        if code == cached_code and cached_pixmap is not None:
            if self.lbl_pairing_qr.pixmap() != cached_pixmap:
                self.lbl_pairing_qr.setPixmap(cached_pixmap)
            return
        try:
            png = android_bridge_service.pairing_qr_png(code)
            image = QImage.fromData(png, "PNG")
            pixmap = QPixmap.fromImage(image)
            self.lbl_pairing_qr.setPixmap(pixmap)
            self._pairing_qr_code = code
            self._pairing_qr_pixmap = pixmap
        except Exception:
            self._pairing_qr_code = None
            self._pairing_qr_pixmap = None
            self.lbl_pairing_qr.clear()

    def _refresh_pairing(self):
        code = android_bridge_service.pairing_code(
            self.shell.profile_dir, lan_ip=self._local_ipv4_hint()
        )
        tls_note = (
            "TLS mode: MEI2 codes include the certificate SPKI pin (verify it in the Android app; "
            "browser extensions need the Mei cert trusted). "
            if prefs.get_mobile_bridge_tls(self.shell.profile_dir)
            else ""
        )
        self._display_pairing_code(
            code,
            tls_note
            + "Pairing code — paste into Mei Remote (Settings). For the Mei Bridge extension "
            "in Chrome / Opera GX, use “New extension pairing code” so it gets its own revocable "
            "device token. A pairing code contains an access token, so treat it like a password "
            "and never post it publicly:",
        )

    def _new_extension_pairing(self):
        try:
            code = android_bridge_service.pairing_code_for_device(
                self.shell.profile_dir,
                "Mei Bridge extension",
                lan_ip=self._local_ipv4_hint(),
            )
        except Exception as exc:
            QMessageBox.warning(
                self,
                "Extension pairing",
                f"Could not create an extension pairing code: {exc}",
            )
            return
        self._display_pairing_code(
            code,
            "Extension pairing code — paste into the Mei Bridge extension (Extensions/tab-window-bridge) "
            "in Chrome / Opera GX. It rotates the “Mei Bridge extension” device token; the previous "
            "extension pairing stops working, while phones stay connected. Contains an access token: "
            "treat it like a password:",
        )
        QGuiApplication.clipboard().setText(code)
        QMessageBox.information(
            self,
            "Extension pairing",
            "Extension pairing code generated and copied. It belongs to its own paired device, "
            "so you can revoke or rotate it under Manage paired devices… without disconnecting "
            "your phone. Paired devices rotate the extension token the next time you press this button.",
        )

    def _copy_pairing(self):
        code = getattr(self, "_current_pairing_code", "")
        if code:
            QGuiApplication.clipboard().setText(code)
            QMessageBox.information(
                self,
                "Quick pairing",
                "Pairing code copied — paste it into Mei Remote, or into the Mei Bridge extension "
                "(Extensions/tab-window-bridge) for “send this tab to Mei”.",
            )

    def _open_device_manager(self):
        from litebrowser.ui.dialogs.device_manager import show_device_manager_dialog

        show_device_manager_dialog(self, self.shell.profile_dir)

    def _generate_mobile_token(self):
        self.ed_mobile_token.setText(prefs.generate_mobile_bridge_token())
        QMessageBox.information(
            self,
            "Mobile bridge token",
            "A new token is ready. It takes effect only when you save — and saving it "
            "disconnects every phone and extension that was paired with the old token.",
        )

    def save_mobile_bridge(self):
        was_lan = prefs.get_mobile_bridge_lan(self.shell.profile_dir)
        enabling_lan = self.chk_mobile_lan.isChecked() and not was_lan
        tls_on = self.chk_mobile_tls.isChecked()
        if enabling_lan:
            if tls_on:
                warning_text = (
                    "LAN mode with HTTPS uses a local self-signed certificate and puts its SPKI "
                    "pin in MEI2 pairing codes. The bearer token and data are encrypted in transit, "
                    "but a client that ignores the pin or trusts the cert can still be spoofed; "
                    "only the Android app verifies the MEI2 pin. Browser extensions need the cert "
                    "trusted to connect over HTTPS.\n\nEnable LAN mode?"
                )
            else:
                warning_text = (
                    "LAN mode uses plain HTTP. The bearer token and the data you send travel "
                    "unencrypted across the network, and anyone who reads the token can act as "
                    "a paired device.\n\nUse this only on a network you trust, or through a VPN. "
                    "Keep loopback mode for this PC only.\n\nEnable LAN mode?"
                )
            answer = QMessageBox.warning(
                self,
                "Enable LAN mode?",
                warning_text,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                self.chk_mobile_lan.setChecked(False)
                return
        token = self.ed_mobile_token.text().strip()
        if self.chk_mobile_bridge.isChecked() and not token:
            token = prefs.generate_mobile_bridge_token()
            self.ed_mobile_token.setText(token)
        existing_token = prefs.get_mobile_bridge_token(self.shell.profile_dir)
        if existing_token and token and token != existing_token:
            answer = QMessageBox.question(
                self,
                "Replace the bridge token?",
                "Saving this new token disconnects every phone and browser extension paired "
                "with the old one; they will need the new pairing code.\n\nContinue?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                self.ed_mobile_token.setText(existing_token)
                return
        prefs.set_mobile_bridge_enabled(self.shell.profile_dir, self.chk_mobile_bridge.isChecked())
        prefs.set_mobile_bridge_port(self.shell.profile_dir, self.spin_mobile_port.value())
        prefs.set_mobile_bridge_lan(self.shell.profile_dir, self.chk_mobile_lan.isChecked())
        prefs.set_mobile_bridge_tls(self.shell.profile_dir, tls_on)
        from litebrowser.core import secret_store

        try:
            prefs.set_mobile_bridge_token(self.shell.profile_dir, token)
        except secret_store.SecretStorageError as exc:
            QMessageBox.warning(
                self,
                "Mobile bridge",
                "The bridge token could not be protected on this device, so the previous "
                f"token was kept and the listener was not restarted. Details: {exc}",
            )
            return
        ok = android_bridge_service.restart(self.shell.profile_dir)
        self.shell.refresh_shell()
        self._refresh_mobile_bridge_status()
        self._refresh_pairing()
        if self.chk_mobile_bridge.isChecked() and not ok:
            QMessageBox.warning(self, "Mobile bridge", "Could not start the listener (port may be in use).")
        else:
            QMessageBox.information(self, "Mobile bridge", "Mobile bridge settings saved.")

    def save_account(self):
        life_service.save_sync_account(
            self.shell.profile_dir,
            self.ed_email.text().strip(),
            self.ed_display_name.text().strip(),
            enabled=self.chk_local_snapshot.isChecked(),
        )
        self.shell.refresh_shell()
        QMessageBox.information(self, "Settings", "Profile account state saved.")

    def _refresh_sync_status(self):
        from litebrowser.services import sync_service
        last = sync_service.last_sync(self.shell.profile_dir)
        if last:
            self.lbl_sync_status.setText("Last sync: %s" % _time_utils.format_ts(last))
        else:
            self.lbl_sync_status.setText("Never synced yet — save settings, then press \u201cSync now\u201d.")

    def save_sync(self):
        from litebrowser.services import sync_service

        endpoint = self.ed_sync_endpoint.text().strip()
        _, error = sync_service.validate_endpoint(endpoint)
        if endpoint and error:
            QMessageBox.warning(self, "Sync", error)
            return
        warning = sync_service.endpoint_warning(endpoint)
        if warning:
            answer = QMessageBox.question(
                self,
                "Sync endpoint is not encrypted",
                warning + "\n\nSave this endpoint anyway?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        from litebrowser.core import secret_store

        prefs.set_sync_enabled(self.shell.profile_dir, self.chk_sync_enabled.isChecked())
        prefs.set_sync_endpoint(self.shell.profile_dir, endpoint)
        try:
            prefs.set_sync_token(self.shell.profile_dir, self.ed_sync_token.text())
        except secret_store.SecretStorageError as exc:
            QMessageBox.warning(
                self,
                "Sync",
                "The bearer token could not be protected on this device, so the previous "
                f"token was kept. The endpoint and switch were saved. Details: {exc}",
            )
            self._refresh_sync_status()
            return
        self.shell.refresh_shell()
        QMessageBox.information(self, "Sync", "Sync settings saved.")

    def sync_now(self):
        from litebrowser.services import sync_service
        endpoint = self.ed_sync_endpoint.text().strip()
        token = self.ed_sync_token.text().strip()
        ok, msg = sync_service.sync_now(self.shell.profile_dir, endpoint, token)
        self._refresh_sync_status()
        QMessageBox.information(self, "Sync", msg if ok else msg)

    def save_ui(self):
        # Combos carry display labels; map back to stable theme/accent ids.
        try:
            theme_id = self._theme_ids[self.cmb_theme.currentIndex()]
        except (AttributeError, IndexError):
            theme_id = theme.DEFAULT_THEME
        accent_id = self.cmb_accent.currentData() or "brass"
        prefs.save_pref(self.shell.profile_dir, "appearance_mode", self.cmb_appearance.currentData() or "system")
        prefs.set_shell_theme(self.shell.profile_dir, theme_id)
        prefs.set_accent(self.shell.profile_dir, accent_id)
        prefs.save_pref(self.shell.profile_dir, "reduced_motion", self.cmb_motion.currentData() or "system")
        prefs.set_max_live_tabs(self.shell.profile_dir, self.spin_max_live_tabs.value())
        prefs.set_search_engine(self.shell.profile_dir, self.cmb_search_engine.currentText())
        prefs.set_new_tab_steam(self.shell.profile_dir, self.chk_new_tab_steam.isChecked())
        prefs.set_new_tab_greeting(self.shell.profile_dir, self.chk_new_tab_greeting.isChecked())
        prefs.set_show_morning_brief(self.shell.profile_dir, self.chk_show_brief.isChecked())
        prefs.save_pref(self.shell.profile_dir, "shield_always_on", self.chk_shield.isChecked())
        prefs.set_auto_theme(self.shell.profile_dir, self.chk_auto_theme.isChecked())
        # Keep the shell's auto-theme watcher in sync with the new setting.
        if hasattr(self.shell, "_sync_auto_theme_timer"):
            self.shell._sync_auto_theme_timer()
        data = prefs.load_prefs(self.shell.profile_dir)
        data["shell_density"] = self.cmb_density.currentText()
        prefs.save_prefs(self.shell.profile_dir, data)
        self.shell.refresh_shell()
        # A toast, not a modal: the change is already live on every open window
        # — the confirmation must not stand between Apply and the next click.
        from litebrowser.ui.notices import show_toast

        try:
            show_toast(self, "UI preferences saved.", self.shell.profile_dir)
        except Exception:
            pass
