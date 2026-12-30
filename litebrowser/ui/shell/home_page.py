"""Home dashboard page and its hand-painted charts (R4 extraction from ``shell.pages``).

Moved verbatim; the public surface is re-exported through ``shell.pages``.
"""
import time

from litebrowser.qt import QtCore, QtGui, QtWidgets

Qt = QtCore.Qt
QEvent = QtCore.QEvent
QTimer = QtCore.QTimer
QUrl = QtCore.QUrl
QColor = QtGui.QColor
QPainter = QtGui.QPainter
QPen = QtGui.QPen
QComboBox = QtWidgets.QComboBox
QDialog = QtWidgets.QDialog
QFrame = QtWidgets.QFrame
QGridLayout = QtWidgets.QGridLayout
QHBoxLayout = QtWidgets.QHBoxLayout
QLabel = QtWidgets.QLabel
QLineEdit = QtWidgets.QLineEdit
QListWidget = QtWidgets.QListWidget
QListWidgetItem = QtWidgets.QListWidgetItem
QMessageBox = QtWidgets.QMessageBox
QPushButton = QtWidgets.QPushButton
QScrollArea = QtWidgets.QScrollArea
QSizePolicy = QtWidgets.QSizePolicy
QVBoxLayout = QtWidgets.QVBoxLayout
QWidget = QtWidgets.QWidget

from litebrowser.core import app_version, prefs
from litebrowser.services import (
    brief_service,
    desk_service,
    flashcard_service,
    life_service,
    personal_service,
    security,
    study_flow,
    tab_sets,
)
from litebrowser.ui import components, dialogs, theme_art
from litebrowser.ui.dialogs.common import _stylesheet, ghost_button, primary_button, quiet_button
from litebrowser.ui.shell._page_support import _chart_tokens, _repolish

class _DomainWeekChart(QWidget):
    """Top domains this week as horizontal theme bars — the wellbeing view.

    Distraction domains tint with DANGER so the balance is honest at a glance."""

    _SCARY = ("facebook.com", "instagram.com", "tiktok.com", "x.com", "twitter.com", "reddit.com", "netflix.com", "youtube.com")

    def __init__(self, page):
        super().__init__()
        self._page = page
        self._rows = []  # (domain, count, scary?)
        self.setMinimumHeight(200)

    def refresh(self):
        from urllib.parse import urlparse as _urlparse

        from litebrowser.core import prefs as _prefs

        entries = _prefs.load_history_entries(self._page.shell.profile_dir)
        midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        counts = {}
        for ts, url in entries:
            ts = int(ts or 0)
            if ts < midnight - 6 * 86400:
                continue
            host = _urlparse(url).netloc.removeprefix("www.").lower() if "://" in url else ""
            if host:
                counts[host] = counts.get(host, 0) + 1
        ranked = sorted(counts.items(), key=lambda kv: -kv[1])[:6]
        self._rows = [
            (d, c, any(d == s or d.endswith("." + s) for s in self._SCARY))
            for d, c in ranked
        ]
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        w, h = self.width(), self.height()
        p = _chart_tokens(self._page)
        # No surface here on purpose: the surrounding #SectionCard paints the
        # card colour and this widget stays transparent on top of it. Filling the
        # rect with MAIN_BG_ALT painted the chart as a second, slightly different
        # surface inside the card — a pink block on light themes and an
        # off-black block on night ones (reported twice).
        if not self._rows:
            painter.setPen(QColor(p["TEXT_MUTED"]))
            painter.drawText(self.rect(), Qt.AlignCenter, "No browsing this week yet.")
            painter.end()
            return
        top = 8
        row_h = max(18, (h - 16) // max(1, len(self._rows)))
        max_count = max(c for _d, c, _s in self._rows) or 1
        label_w = int(min(150, w * 0.4))
        bar_x = label_w + 10
        bar_w_max = max(30, w - bar_x - 46)
        for i, (domain, count, scary) in enumerate(self._rows):
            y = top + i * row_h
            painter.setPen(QColor(p["TEXT"]))
            painter.drawText(6, y, label_w, row_h, Qt.AlignVCenter | Qt.AlignLeft, domain[:22])
            bar_w = int(bar_w_max * count / max_count)
            color = QColor(p["DANGER"]) if scary else QColor(p["ACCENT"])
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(bar_x, y + (row_h - 12) // 2, max(4, bar_w), 12, 4, 4)
            painter.setPen(QColor(p["TEXT_MUTED"]))
            painter.drawText(bar_x + max(4, bar_w) + 6, y, 40, row_h, Qt.AlignVCenter, str(count))
        painter.end()


class _WeekActivityChart(QWidget):
    """A quiet 7-day bar chart of browsing counts, painted with the theme.

    Pure QWidget painting: no chart dependency, follows the accent, and the
    today bar highlights so 'how much did I browse today' answers itself."""

    def __init__(self, page):
        super().__init__()
        self._page = page
        self._counts = [0] * 7
        self._day_labels = [""] * 7
        self.setMinimumHeight(200)

    def refresh(self):
        """Bucket the last seven *calendar days*, today included.

        The bucket used to be ``(midnight_today - ts) // 86400``, and a visit
        made today is *after* midnight, so that subtraction is negative and
        floor-divides to -1: every one of today's visits fell out of the window.
        The chart was a day late across the board — the reported week showed
        Friday's 40 on Thursday's bar, put Friday's 9 on today's bar, and never
        showed the 30 visits that had actually happened (the morning brief said
        "9 pages yesterday", which is what gave it away).
        """
        from datetime import date, timedelta

        from litebrowser.core import prefs as _prefs

        base_dir = self._page.shell.profile_dir
        counts = [0] * 7
        today = date.today()
        for ts, _url in _prefs.load_history_entries(base_dir):
            try:
                age_days = (today - date.fromtimestamp(int(ts or 0))).days
            except (OSError, OverflowError, ValueError):
                continue
            if 0 <= age_days < 7:
                counts[6 - age_days] += 1
        self._counts = counts
        self._day_labels = [(today - timedelta(days=6 - i)).strftime("%a") for i in range(7)]
        self.update()

    def paintEvent(self, _event):
        from litebrowser.ui import theme as _theme

        painter = QPainter(self)
        w, h = self.width(), self.height()
        p = _chart_tokens(self._page)
        # Transparent by design: the chart must read as part of its
        # #SectionCard, never as a second coloured panel inside it (see
        # _DomainWeekChart.paintEvent for the full story).
        # Vertical zones that never overlap or clip, bottom to top:
        #   [day labels] 4px .. bars .. [value labels above the bars]
        # The day labels keep a generous clear margin under them so the text
        # never touches (or looks sliced by) the card's bottom border.
        value_zone = 16  # counts drawn above each bar
        label_zone = 22  # day-of-week labels (with room under the descenders)
        top = 6 + value_zone  # tallest bar tops stop here (labels sit above)
        bottom = max(top + 4, h - label_zone - 4)  # bar baseline
        max_count = max(self._counts or [0]) or 1
        side = 12
        bar_w = max(10, min(52, (w - side * 2 - 6 * 8) // 7))
        step = (w - side * 2) / 7.0
        for i, count in enumerate(self._counts):
            x = side + int(i * step + (step - bar_w) / 2.0)
            is_today = i == 6
            if count <= 0:
                # No visits: draw a faint baseline dot instead of a stub bar,
                # so empty days do not masquerade as activity.
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(p["BORDER_SOFT"]))
                painter.drawRoundedRect(x + (bar_w - 5) // 2, bottom - 5, 5, 5, 2, 2)
                continue
            bar_h = int((count / max_count) * max(8, bottom - top))
            y = bottom - bar_h
            color = _theme.accent_bar_color(p, is_today)
            painter.setPen(QPen(QColor(p["INPUT_BORDER"]), 1))
            painter.setBrush(color)
            painter.drawRoundedRect(x, y, bar_w, max(4, bar_h), 4, 4)
            painter.setPen(QColor(p["TEXT"]))
            painter.drawText(x, max(0, y - 14), bar_w, 13, Qt.AlignCenter, str(count))
        # Day labels sit comfortably above the card edge (never flush/cut).
        painter.setPen(QColor(p["TEXT_MUTED"]))
        label_y = h - label_zone
        for i in range(7):
            x = side + int(i * step + (step - bar_w) / 2.0)
            label = self._day_labels[i] if i < len(self._day_labels) else ""
            painter.drawText(x, label_y + 2, bar_w, label_zone - 6, Qt.AlignCenter, label[:3])
        painter.end()


class _PourBar(QWidget):
    """The week's pour as a real 6px bar: paper-alt track, sage fill.

    The reflection used to underline its numbers with a text sparkline, which
    rendered as an empty line whenever the week was quiet.
    """

    def __init__(self, page):
        super().__init__(page)
        self._page = page
        self._minutes = 0
        self._target = 150
        self.setFixedHeight(6)

    def set_progress(self, minutes: int, target: int):
        self._minutes = max(0, int(minutes or 0))
        self._target = max(1, int(target or 150))
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        p = _chart_tokens(self._page)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(p["MAIN_BG_ALT"]))
        painter.drawRoundedRect(0, 0, self.width(), 6, 3, 3)
        ratio = min(1.0, self._minutes / self._target)
        fill = int(self.width() * ratio)
        if fill > 0:
            painter.setBrush(QColor(p["ACCENT"]))
            painter.drawRoundedRect(0, 0, max(4, fill), 6, 3, 3)
        painter.end()


class _EditorialSplit(QWidget):
    """Two columns of unequal weight that fold into one at narrow widths.

    A dashboard's job is not to prove it can make four equal rectangles.  The
    page sets a wide working column and a narrower margin column; when the desk
    gets small the margin column simply drops beneath the working one, in order,
    with nothing clipped and no horizontal scroll.
    """

    def __init__(self, primary: QWidget, secondary: QWidget, breakpoint: int = 980, parent=None):
        super().__init__(parent)
        self._primary = primary
        self._secondary = secondary
        self._breakpoint = breakpoint
        self._stacked = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        # One gutter for both axes, on the 24px spacing scale. The dashboard is
        # read as two columns, so the gap between them is the widest on the page.
        self._grid.setHorizontalSpacing(32)
        self._grid.setVerticalSpacing(26)
        self._reflow()

    def _reflow(self):
        stacked = self.width() < self._breakpoint
        if stacked == self._stacked:
            return
        while self._grid.count():
            self._grid.takeAt(0)
        for column in range(2):
            self._grid.setColumnStretch(column, 0)
        self._grid.addWidget(self._primary, 0, 0)
        if stacked:
            self._grid.setColumnStretch(0, 1)
            self._grid.addWidget(self._secondary, 1, 0)
        else:
            # 7:5 rather than 1:1 — the working column is where the eye lands.
            self._grid.setColumnStretch(0, 7)
            self._grid.setColumnStretch(1, 5)
            self._grid.addWidget(self._secondary, 0, 1)
        self._stacked = stacked
        self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow()


class HomeDashboardPage(QWidget):
    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.setObjectName("HomeDashboard")
        # The dashboard is ~1050px tall at its natural size.  Without a scroll
        # area a shorter viewport (half-screen shell, small laptop) squeezed
        # every row below its minimum: launcher tiles collapsed into glued
        # strips with their labels clipped away.  Scrolling keeps every tile
        # at full size and lets the page breathe at any window height.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.home_scroll = QScrollArea()
        self.home_scroll.setObjectName("HomeScroll")
        self.home_scroll.setWidgetResizable(True)
        self.home_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.home_scroll.setFrameShape(QFrame.NoFrame)
        # The canvas paints its theme's atmosphere (wash + quiet motif) behind
        # the paper cards instead of a single flat MAIN_BG fill.
        content = theme_art.AtmospherePane(self.shell.profile_dir)
        content.setObjectName("HomeScrollContent")
        self._content_pane = content
        content_layout = QVBoxLayout(content)
        # A tighter rhythm than the first pass: greeting, command line and the
        # first card are one scan, not three separate screens.
        content_layout.setContentsMargins(36, 28, 36, 32)
        content_layout.setSpacing(22)
        self.home_scroll.setWidget(content)
        layout.addWidget(self.home_scroll)
        layout = content_layout

        # ---- masthead: the page speaks first, like the top of a morning brief
        hour = time.localtime().tm_hour
        greeting = (
            "Good morning." if 5 <= hour < 12
            else "Good afternoon." if hour < 18
            else "Good evening."
        )
        trailing = QWidget()
        trailing_layout = QVBoxLayout(trailing)
        trailing_layout.setContentsMargins(0, 0, 0, 0)
        trailing_layout.setSpacing(2)
        trailing_layout.setAlignment(Qt.AlignRight | Qt.AlignTop)
        # The masthead kicker already carries the date; the trailing line is
        # just the clock, with the full date kept in its tooltip.
        self.lbl_today = QLabel(time.strftime("%H:%M"))
        self.lbl_today.setObjectName("MastheadDate")
        self.lbl_today.setAlignment(Qt.AlignRight)
        self.lbl_today.setToolTip(time.strftime("%A, %d %B %Y"))
        trailing_layout.addWidget(self.lbl_today)
        self.lbl_home_version = QLabel(f"v{app_version.APP_VERSION}")
        self.lbl_home_version.setObjectName("MutedLabel")
        self.lbl_home_version.setAlignment(Qt.AlignRight)
        trailing_layout.addWidget(self.lbl_home_version)
        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start(60000)
        masthead = components.masthead(
            time.strftime("%A · %d %B"),
            greeting,
            "A quiet table for reading, thinking, and keeping what matters. Everything here stays on this device.",
            trailing,
        )
        layout.addWidget(masthead)
        self.page_store_notice = components.PageStoreNotice(
            self.shell,
            (
                "tasks.json",
                "calendar.json",
                "boards.json",
                "saved_pages.json",
                "personal_plan.json",
                "flashcards.json",
                "bookmarks.json",
                "entity_links.json",
                "tab_sets.json",
            ),
        )
        layout.addWidget(self.page_store_notice)

        # Locked desk: one panel with one verb. The four blocks each used to
        # restate "your private desk is locked", and the margin column said it a
        # fifth time — the same sentence printed across the whole page.
        self._locked_panel = QWidget()
        locked_layout = QVBoxLayout(self._locked_panel)
        locked_layout.setContentsMargins(0, 0, 0, 0)
        self._locked_state = components.empty_state(
            "Your private desk is locked",
            "Open Personal to unlock today's plate, the agenda and your numbers.",
            kind="cup",
        )
        self._locked_cta = QPushButton("Unlock Personal")
        self._locked_cta.setObjectName("TopAccentButton")
        self._locked_cta.setMinimumHeight(34)
        self._locked_cta.clicked.connect(lambda: self.shell.switch_workspace("personal"))
        self._locked_state.layout().addWidget(self._locked_cta, 0, Qt.AlignHCenter)
        locked_layout.addWidget(self._locked_state)
        self._locked_panel.hide()
        layout.addWidget(self._locked_panel)

        # One entry point for search and commands: the shell omnibar. Home keeps
        # the table itself, so a second command line no longer competes with it.
        layout.addWidget(self._build_table())
        self._details_panel = QWidget()
        details_layout = QVBoxLayout(self._details_panel)
        details_layout.setContentsMargins(0, 0, 0, 0)
        details_layout.setSpacing(16)
        self._details_panel.hide()
        self.btn_home_details.toggled.connect(self._details_panel.setVisible)
        layout.addWidget(self._details_panel)
        # Keep spare viewport height below the content, not inside desk cards.
        layout.addStretch(1)
        # Secondary reporting remains available, but no longer competes with
        # the one next step when you sit down to study.
        layout = details_layout

        # Dashboard 2.0: 7-day browsing activity mini bar chart (pure paint,
        # no chart lib) driven straight from history timestamps.
        self.week_chart = _WeekActivityChart(self)
        self.domain_chart = _DomainWeekChart(self)
        chart_cards = []
        for title_text, subtitle, chart in (
            ("Your Week", "Pages visited per day (last 7 days)", self.week_chart),
            ("Where time goes", "Top domains this week — your digital wellbeing", self.domain_chart),
        ):
            card = QFrame()
            card.setObjectName("SectionCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(14, 12, 14, 12)
            card_layout.setSpacing(6)
            card_layout.addWidget(components.section_header(title_text, subtitle, kicker="Activity"))
            card_layout.addWidget(chart, 1)
            chart_cards.append(card)
        layout.addWidget(components.ResponsiveGrid(chart_cards, minimum_width=310, maximum_columns=2))

        self.btn_brief_refresh = QPushButton("Refresh")
        self.btn_brief_refresh.setObjectName("QuietButton")
        self.btn_brief_refresh.clicked.connect(self._refresh_brief)
        self.brief_card = QFrame()
        self.brief_card.setObjectName("HomeNotePanel")
        brief_layout = QVBoxLayout(self.brief_card)
        brief_layout.setContentsMargins(0, 0, 0, 0)
        brief_layout.setSpacing(6)
        brief_layout.addWidget(
            components.section_header("Morning brief", "A local digest of your day", self.btn_brief_refresh)
        )
        brief_layout.addWidget(components.rule())
        self.lbl_brief = QLabel("Pouring your brief...")
        self.lbl_brief.setObjectName("MutedLabel")
        self.lbl_brief.setWordWrap(True)
        brief_layout.addWidget(self.lbl_brief)
        self.btn_brief_save = QPushButton("Save as note")
        self.btn_brief_save.setObjectName("GhostButton")
        self.btn_brief_save.setToolTip("Save this briefing as a Markdown note in the vault")
        self.btn_brief_save.clicked.connect(self._save_brief_note)
        brief_layout.addWidget(self.btn_brief_save, 0, Qt.AlignLeft)
        layout.addWidget(self.brief_card)

        self.recent_notes = QListWidget()
        self.recent_notes.setObjectName("CafeList")
        self.recent_closed = QListWidget()
        self.recent_closed.setObjectName("CafeList")
        notes_card = self._card_with_list("Recent notes", "From SafeVault", self.recent_notes)
        closed_card = self._card_with_list("Recently closed", "Tabs you set down", self.recent_closed)
        layout.addWidget(components.ResponsiveGrid([notes_card, closed_card], minimum_width=280, maximum_columns=2))

        self.btn_browser, self.btn_ai, self.btn_personal, self.btn_task, self.btn_focus, self.btn_library, self.btn_history, self.btn_settings, self.btn_guide = self._launch_tiles

        self.btn_browser.clicked.connect(lambda: self.shell.switch_workspace("browser"))
        self.btn_ai.clicked.connect(lambda: self.shell.switch_workspace("ai"))
        self.btn_personal.clicked.connect(lambda: self.shell.switch_workspace("personal"))
        self.btn_task.clicked.connect(self.shell.quick_task_dialog)
        self.btn_focus.clicked.connect(self._start_focus)
        self.recent_tasks.itemDoubleClicked.connect(self._open_agenda_item)
        self.btn_library.clicked.connect(lambda: self.shell.switch_workspace("library"))
        self.btn_history.clicked.connect(lambda: self.shell.switch_workspace("history"))
        self.btn_settings.clicked.connect(lambda: self.shell.switch_workspace("settings"))
        def _open_hub():
            opener = getattr(self.shell, "open_mei_hub", None)
            if callable(opener):
                opener()
                return
            dialogs.show_browser_control_center(getattr(self.shell, "browser_page", self.shell))

        self.btn_guide.clicked.connect(_open_hub)
        self.recent_closed.itemDoubleClicked.connect(self._open_recent_closed)
        self.recent_notes.itemDoubleClicked.connect(self._open_agenda_item)

        self._apply_home_preferences()

    def _desk_widgets(self):
        """The parts of Home the locked panel replaces while the desk is closed."""
        return (
            "_desk_widget",
            "_today_widget",
            "_research_widget",
            "_reflect_widget",
            "brief_card",
        )

    def _home_preference(self):
        default_order = ["next", *[key for key in desk_service.DESK_BLOCKS if key != "next"]]
        value = prefs.get_pref(self.shell.profile_dir, "home_dashboard", {})
        if not isinstance(value, dict):
            value = {}
        raw_order = value.get("order", [])
        raw_order = raw_order if isinstance(raw_order, list) else []
        order = [key for key in raw_order if key in default_order]
        order.extend(key for key in default_order if key not in order)
        raw_visible = value.get("visible", default_order)
        raw_visible = raw_visible if isinstance(raw_visible, list) else default_order
        visible = [key for key in raw_visible if key in default_order]
        if not visible:
            visible = default_order
        size = value.get("size", "comfortable")
        if size not in {"compact", "comfortable", "spacious"}:
            size = "comfortable"
        return {"order": order, "visible": visible, "size": size}

    def _apply_home_preferences(self):
        if not getattr(self, "_desk_cards", None):
            return
        config = self._home_preference()
        self._desk_grid._widgets = [self._desk_cards[key]["card"] for key in config["order"]]
        self._desk_grid._columns = 0
        self._desk_grid._reflow()
        for key, widgets in self._desk_cards.items():
            widgets["card"].setVisible(key in config["visible"])
            self._fit_desk_list(key)

    def _desk_list_bounds(self):
        """Reading height for a desk list: a floor plus a size-dependent cap.

        The floor used to be 118px at the default size, which left a mostly
        empty box under a single next-step row. Lists now grow with their rows
        up to the chosen cap, so a quiet desk stays compact and a busy one still
        scrolls within the same calm frame.
        """
        return {
            "compact": (76, 108),
            "comfortable": (76, 168),
            "spacious": (76, 248),
        }[self._home_preference()["size"]]

    def _fit_desk_list(self, key: str):
        widgets = getattr(self, "_desk_cards", {}).get(key)
        if not widgets:
            return
        listing = widgets["list"]
        rows = listing.count()
        row_height = listing.sizeHintForRow(0) if rows else 26
        if key == "next":
            # One recommendation: the filled button carries the action, so the
            # row only needs room for its explanation.
            listing.setFixedHeight(max(30, min(48, row_height * max(1, rows) + 6)))
            return
        if listing.isHidden():
            listing.setMinimumHeight(0)
            listing.setMaximumHeight(0)
            listing.setFixedHeight(0)
            return
        minimum, maximum = self._desk_list_bounds()
        listing.setMinimumHeight(minimum)
        listing.setMaximumHeight(maximum)
        listing.setFixedHeight(max(minimum, min(maximum, row_height * max(1, rows) + 8)))

    def _customize_home(self):
        config = self._home_preference()
        dialog = QDialog(self)
        dialog.setWindowTitle("Customize Home")
        dialog.resize(430, 390)
        dialog.setStyleSheet(_stylesheet(self.shell))
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Show the cards you use, move them into your preferred order, and choose their reading height. These settings apply to this profile."))
        listing = QListWidget()
        listing.setAccessibleName("Home dashboard widgets")
        listing.setDragDropMode(QListWidget.InternalMove)
        for key in config["order"]:
            title = desk_service.BLOCK_TITLES[key]
            item = QListWidgetItem(title)
            item.setData(Qt.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
            item.setCheckState(Qt.Checked if key in config["visible"] else Qt.Unchecked)
            listing.addItem(item)
        layout.addWidget(listing, 1)
        size_combo = QComboBox()
        for label, value in (("Compact", "compact"), ("Comfortable", "comfortable"), ("Spacious", "spacious")):
            size_combo.addItem(label, value)
        size_combo.setCurrentIndex(max(0, size_combo.findData(config["size"])))
        layout.addWidget(QLabel("Card content height"))
        layout.addWidget(size_combo)
        buttons = QHBoxLayout()
        reset = QPushButton("Reset to default")
        save = primary_button("Save layout")
        close = quiet_button("Cancel")
        buttons.addWidget(reset)
        buttons.addStretch(1)
        buttons.addWidget(close)
        buttons.addWidget(save)
        layout.addLayout(buttons)
        reset_requested = [False]

        def reset_layout():
            prefs.save_pref(self.shell.profile_dir, "home_dashboard", {})
            reset_requested[0] = True
            dialog.accept()

        reset.clicked.connect(reset_layout)
        close.clicked.connect(dialog.reject)

        def save_layout():
            order = [listing.item(i).data(Qt.UserRole) for i in range(listing.count())]
            visible = [listing.item(i).data(Qt.UserRole) for i in range(listing.count()) if listing.item(i).checkState() == Qt.Checked]
            if not visible:
                QMessageBox.information(dialog, "Customize Home", "Keep at least one Home card visible.")
                return
            prefs.save_pref(self.shell.profile_dir, "home_dashboard", {
                "order": order, "visible": visible, "size": size_combo.currentData(),
            })
            dialog.accept()
            self._apply_home_preferences()

        save.clicked.connect(save_layout)
        dialog.exec_()
        if reset_requested[0]:
            self._apply_home_preferences()

    def _tick_clock(self):
        self.lbl_today.setText(time.strftime("%H:%M"))
        self.lbl_today.setToolTip(time.strftime("%A, %d %B %Y"))

    def _toggle_all_features(self, shown: bool):
        """Show/hide the launcher grid + quick commands (collapsed by default)."""
        self._more_panel.setVisible(bool(shown))

    def _build_table(self) -> QWidget:
        """Compose the table: a working column and a margin column.

        Left is the desk (the loop's next step, the day's plate, waiting and
        unfinished work) plus the quiet numbers. Right is the margin: today's
        agenda, where you were reading, and the week's evidence. The two
        columns fold into one on a narrow window instead of squeezing cards.
        """
        self._build_more_panel()

        primary = QWidget()
        primary.setObjectName("HomeDeskColumn")
        primary_layout = QVBoxLayout(primary)
        primary_layout.setContentsMargins(0, 0, 0, 0)
        primary_layout.setSpacing(22)
        desk_widget = self._desk_section()
        primary_layout.addWidget(desk_widget)
        primary_layout.addWidget(self._more_panel)
        # The quiet "Customize home" verb sits right under the desk, not below
        # the split (the margin column is taller, so a page-level row left a
        # long blank strip under the desk's waiting blocks).
        home_actions = QWidget()
        home_actions.setObjectName("HomeActions")
        home_actions_layout = QHBoxLayout(home_actions)
        home_actions_layout.setContentsMargins(0, 0, 0, 0)
        home_actions_layout.setSpacing(8)
        self.btn_customize_home = quiet_button("Customize home", "Choose which cards the table shows")
        self.btn_customize_home.clicked.connect(self._customize_home)
        home_actions_layout.addWidget(self.btn_customize_home)
        home_actions_layout.addStretch(1)
        primary_layout.addWidget(home_actions)
        primary_layout.addStretch(1)
        self._desk_widget = desk_widget
        self._home_actions = home_actions

        secondary = QWidget()
        secondary.setObjectName("HomeMarginColumn")
        secondary_layout = QVBoxLayout(secondary)
        secondary_layout.setContentsMargins(0, 0, 0, 0)
        secondary_layout.setSpacing(24)
        today_widget = self._today_card()
        research_widget = self._research_workspace_card()
        reflect_widget = self._reflect_card()
        for card in (today_widget, research_widget, reflect_widget):
            # The margin column's cards hug their content; the stretch below
            # them absorbs spare height instead of turning one quiet sentence
            # into a 250px empty rectangle.
            card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        secondary_layout.addWidget(today_widget)
        secondary_layout.addWidget(research_widget)
        secondary_layout.addWidget(reflect_widget)
        secondary_layout.addStretch(1)
        self._secondary_layout = secondary_layout
        self._secondary = secondary
        self._today_widget = today_widget
        self._research_widget = research_widget
        self._reflect_widget = reflect_widget

        return _EditorialSplit(primary, secondary)

    def _build_more_panel(self):
        """The launcher: still one click away, never the default view.

        Nine equally sized tiles used to open the page, which made Home read as
        a menu. They live behind "All features" now, still built from the same
        real actions.
        """
        launcher = QWidget()
        launcher.setObjectName("HomeLaunchGrid")
        self._launcher = launcher
        launcher_grid = QGridLayout(launcher)
        launcher_grid.setContentsMargins(0, 2, 0, 0)
        launcher_grid.setHorizontalSpacing(9)
        launcher_grid.setVerticalSpacing(9)
        launch_specs = (
            ("", "Browser", "Tabs and web", "browser"),
            ("", "Ask AI", "Local assistant", "ai"),
            ("", "Personal", "Life hub", "personal"),
            ("", "Quick Task", "Add a task", "task"),
            ("", "Study session", "25-minute pour", "focus"),
            ("", "Library", "Everything", "library"),
            ("", "History", "All activity", "history"),
            ("", "Settings", "Tune it all", "settings"),
            ("", "Mei Hub", "Every tool + help", "guide"),
        )
        self._launch_tiles = []
        for index, (glyph, label, hint, _key) in enumerate(launch_specs):
            tile = components.action_tile(glyph, label, hint)
            self._launch_tiles.append(tile)
            row, column = divmod(index, 3)
            launcher_grid.addWidget(tile, row, column)
            launcher_grid.setColumnStretch(column, 1)

        self._more_panel = QWidget()
        more_layout = QVBoxLayout(self._more_panel)
        more_layout.setContentsMargins(0, 6, 0, 0)
        more_layout.setSpacing(10)
        more_layout.addWidget(launcher)
        cmd_row = QHBoxLayout()
        cmd_row.setSpacing(6)
        self.lbl_quick_commands = QLabel("Quick commands")
        self.lbl_quick_commands.setObjectName("MutedLabel")
        cmd_row.addWidget(self.lbl_quick_commands)
        for cmd, tip in (("/task ", "Create task"), ("/note ", "Create note"), ("/board ", "New board"), ("/focus 25", "Start pour"), ("/hub", "Project Hub"), ("/cql", "Management Hub")):
            chip = components.chip(cmd, checkable=False)
            chip.setToolTip(tip)
            chip.clicked.connect(lambda checked=False, c=cmd, s=self.shell: self._send_quick_command(c, s))
            cmd_row.addWidget(chip)
        cmd_row.addStretch(1)
        more_layout.addLayout(cmd_row)
        self._more_panel.setVisible(False)

        self.btn_all_features = components.chip("All features", checkable=True, checked=False)
        self.btn_all_features.setToolTip("Show the launcher grid and the quick-command chips")
        self.btn_all_features.toggled.connect(self._toggle_all_features)

    def _desk_section(self):
        """The desk: what the working session actually needs.

        Four blocks, but not four identical cards: the next step carries the
        accent spine, the day's plate is a normal paper card, and the two
        waiting lists are open columns under a shared heading.
        """
        section = QWidget()
        section.setObjectName("HomeDesk")
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(
            components.section_header(
                "The desk",
                "Your next step, today's plate, and what is still waiting",
                self.btn_all_features,
            )
        )
        self._desk_cards = {}
        for key in desk_service.DESK_BLOCKS:
            self._desk_card(key)
            # A block hugs its own content. Without a Maximum hint the tallest
            # card in a row stretched every block to the same height, and the
            # one-line Due block sat inside an empty box next to the desk.
            self._desk_cards[key]["card"].setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self._desk_grid = components.ResponsiveGrid(
            [self._desk_cards[key]["card"] for key in ("next", *[value for value in desk_service.DESK_BLOCKS if value != "next"])],
            minimum_width=272, maximum_columns=2,
            # Below 960px of the host window the cards stack into one column:
            # "The one thing" and "On the plate" stay full width instead of
            # squeezing into half-width boxes. Crossing the breakpoint animates.
            single_column_below=960,
            base_dir=getattr(getattr(self, "shell", None), "profile_dir", None),
        )
        self._desk_grid.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        # Alignment pins the section to the top of its column: without it a
        # re-entered page centers the capped desk in the spare height.
        layout.addWidget(self._desk_grid, 0, Qt.AlignTop)
        # QGridLayout stretches every row to fill the grid's height (which the
        # scroll content stretches to the viewport). The desk's blocks hug
        # their own content, so the rows must not also share out leftover
        # space: pin each column to its own height, like a desktop where the
        # waiting row sits right under the primary one.
        self._desk_grid.installEventFilter(self)
        return section

    def showEvent(self, event):
        super().showEvent(event)
        # Re-entering Home re-activates the split's grid layout; settle the
        # desk columns back to their content-sized heights.
        timer = getattr(self, "_desk_show_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._settle_desk_after_show)
            self._desk_show_timer = timer
        timer.start(0)

    def _settle_desk_after_show(self):
        if not self.isVisible():
            return
        grid = getattr(self, "_desk_grid", None)
        if grid is not None:
            self._sync_desk_column_heights()

    def eventFilter(self, obj, event):
        if obj is getattr(self, "_desk_grid", None) and event.type() == QEvent.Type.Resize:
            self._sync_desk_column_heights()
        return super().eventFilter(obj, event)

    def _sync_desk_column_heights(self):
        cards = getattr(self, "_desk_cards", None)
        grid = getattr(self, "_desk_grid", None)
        if not cards or grid is None:
            return
        grid_layout = getattr(grid, "_grid", None)
        if grid_layout is None:
            return
        gap = 12
        room = grid.width()
        if room < 8:
            room = grid.sizeHint().width()
        visible = [k for k in ("next", "today", "due", "in_progress")
                   if k in cards and not cards[k]["card"].isHidden()]
        columns = max(1, min(grid._maximum_columns, len(visible) or 1,
                             (room + gap) // (max(1, grid._minimum_width) + gap)))
        window = grid.window()
        below = getattr(grid, "_single_column_below", 0)
        if below and window is not None and 0 < window.width() < below:
            columns = 1
        current_widgets = list(getattr(grid, "_widgets", ()))
        wanted_widgets = [cards[key]["card"] for key in visible]
        dirty = columns != getattr(grid, "_columns", 0) or current_widgets != wanted_widgets
        if dirty:
            while grid_layout.count():
                grid_layout.takeAt(0)
            for col in range(grid._maximum_columns):
                grid_layout.setColumnStretch(col, 1 if col < columns else 0)
            for index, key in enumerate(visible):
                grid_layout.addWidget(cards[key]["card"], index // columns, index % columns)
            grid._columns = columns
            grid._widgets = wanted_widgets
            grid_layout.activate()
        rows = grid_layout.rowCount()
        columns = max(1, grid_layout.columnCount())
        for column in range(columns):
            for row in (0, 1):
                if row >= rows:
                    break
                item = grid_layout.itemAtPosition(row, column)
                widget = item.widget() if item is not None else None
                if widget is not None:
                    widget.setFixedHeight(widget.sizeHint().height())
                    break
        # The grid stretches its rows to the widget's current height, so read
        # each card's own hint instead of its stretched geometry.
        row_heights = {}
        for row in range(rows):
            for column in range(columns):
                item = grid_layout.itemAtPosition(row, column)
                widget = item.widget() if item is not None else None
                if widget is not None and not widget.isHidden():
                    row_heights[row] = max(row_heights.get(row, 0), widget.sizeHint().height())
        total = sum(row_heights.values())
        if len(row_heights) > 1:
            total += grid_layout.spacing() * (len(row_heights) - 1)
        section = grid.parentWidget()
        if dirty:
            # A fresh wrapper row (QGridLayout re-adds its rows) starts flat;
            # cap the section at its own natural height so the stretch below
            # the desk absorbs spare room instead of the grid's rows.
            if section is not None and section is not self:
                section.setMinimumHeight(0)
                section.setMaximumHeight(16777215)
                section.setFixedHeight(section.sizeHint().height())
            total = 0
        if total > 0 and grid.height() != total:
            # QGridLayout stretches rows to its own height, and a VBox hands a
            # sized-by-content child extra room unless it is capped. The grid
            # lives in a VBox whose last item is a stretch after the details
            # panel, so the scroll content's leftover height is absorbed below
            # the desk, not inside its rows.
            grid.setFixedHeight(total)
            section = grid.parentWidget()
            if section is not None and section is not self:
                section.setFixedHeight(section.sizeHint().height())
        # The column's spare height (if any) must fall below the desk, not
        # between the desk and the page's margin column: Qt's split grid
        # re-centers a capped column in a re-entered page, so pin the column
        # back to the top whenever its geometry settles.
        column = grid.parentWidget().parentWidget() if grid.parentWidget() is not None else None
        if column is not None and column.objectName() == "HomeDeskColumn":
            if column.sizePolicy().verticalPolicy() != QSizePolicy.Expanding:
                column.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            if column.y() != 0:
                column.move(column.x(), 0)
            self._pin_desk_column_later(column)

    def _pin_desk_column_later(self, column):
        def _pin():
            try:
                if column.isVisible() and column.y() != 0:
                    column.move(column.x(), 0)
                self._pin_margin_cards()
            except RuntimeError:
                pass
        timer = getattr(self, "_desk_pin_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            self._desk_pin_timer = timer
        try:
            timer.timeout.disconnect()
        except TypeError:
            pass
        timer.timeout.connect(_pin)
        timer.start(0)

    def _pin_margin_cards(self):
        """Settle the margin column's cards to their own content heights.

        QVBoxLayout compresses children whose minimumSizeHint is smaller than
        their sizeHint when the column is shorter than sum(sizeHint). The
        split row is sized by the desk column's hint, so without this the
        margin cards stayed 15-45px short of their own height and the last
        verb ("week and recent activity") was clipped inside the card.
        """
        layout = getattr(self, "_secondary_layout", None)
        if layout is None:
            return
        for index in range(layout.count()):
            item = layout.itemAt(index)
            widget = item.widget() if item is not None else None
            if widget is None:
                continue
            hint = widget.sizeHint().height()
            if hint > 0 and widget.minimumHeight() != hint:
                widget.setMinimumHeight(hint)
                widget.setMaximumHeight(hint)
        secondary = getattr(self, "_secondary", None)
        if secondary is not None:
            needed = layout.totalMinimumSize().height()
            if needed > secondary.minimumHeight():
                secondary.setMinimumHeight(needed)
                split = secondary.parentWidget()
                if split is not None and getattr(split, "_reflow", None) is not None:
                    split._grid.setRowMinimumHeight(0, needed)
                    split.updateGeometry()

    def _research_workspace_card(self):
        card = QFrame()
        card.setObjectName("HomeNotePanel")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.btn_research_manage = quiet_button("Manage", "Manage saved research workspaces")
        self.btn_research_manage.clicked.connect(self._manage_research_workspaces)
        layout.addWidget(
            components.section_header(
                "Where you were",
                "A saved line of work across browser, notes and tasks",
                self.btn_research_manage,
            )
        )
        layout.addWidget(components.rule())
        self.lbl_research_workspace = QLabel("No active research workspace")
        self.lbl_research_workspace.setObjectName("HeroSubtitle")
        self.lbl_research_workspace.setWordWrap(True)
        layout.addWidget(self.lbl_research_workspace)
        self.lbl_research_links = QLabel("")
        self.lbl_research_links.setObjectName("MutedLabel")
        self.lbl_research_links.setWordWrap(True)
        layout.addWidget(self.lbl_research_links)
        self.research_items = QListWidget()
        self.research_items.setObjectName("CafeList")
        self.research_items.setMaximumHeight(104)
        self.research_items.setTextElideMode(Qt.ElideRight)
        self.research_items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.research_items.setToolTip("Double-click a linked item to open it where it lives")
        self.research_items.itemDoubleClicked.connect(self._open_research_item)
        layout.addWidget(self.research_items)
        # One row of verbs: the margin card is wide enough for three short
        # labels, and the old 2x2 grid left a dead row under an empty desk.
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 4, 0, 0)
        actions.setSpacing(6)
        self.btn_research_resume = ghost_button("Resume", "Restore this desk's saved tabs")
        self.btn_research_ai = ghost_button("Ask AI", "Ask the assistant with this desk's linked items as context")
        self.btn_research_capture = ghost_button("Capture", "Save a note, task, page, or card into this desk")
        self.btn_research_resume.clicked.connect(self._resume_research_workspace)
        self.btn_research_ai.clicked.connect(self._ask_research_workspace)
        self.btn_research_capture.clicked.connect(self.shell.open_quick_capture)
        actions.addWidget(self.btn_research_resume)
        actions.addWidget(self.btn_research_ai)
        actions.addStretch(1)
        actions.addWidget(self.btn_research_capture)
        layout.addLayout(actions)
        return card

    def _refresh_research_workspace(self):
        workspace = tab_sets.get_active_research_workspace(self.shell.profile_dir)
        self._active_research = workspace
        active = bool(workspace)
        # The resume/ask verbs only mean something with an active desk; hiding
        # them is calmer than two greyed-out buttons. Capture always stays put.
        self.btn_research_resume.setVisible(active)
        self.btn_research_ai.setVisible(active)
        self.btn_research_resume.setEnabled(active)
        self.btn_research_ai.setEnabled(active)
        self.btn_research_manage.setEnabled(True)
        if not workspace:
            self.lbl_research_workspace.setText("No active research desk yet.")
            self.lbl_research_links.setText("Save a tab set from Browser → Options → Sessions & Spaces.")
            self.research_items.clear()
            self.research_items.clearSelection()
            self.research_items.setVisible(False)
            return
        counts = [f"{len(workspace.get('tabs', []))} tabs"]
        self.research_items.clear()
        reference_kinds = {"notes": "note", "tasks": "task", "saved_pages": "saved-page", "flashcards": "flashcard"}
        note_map = {str(note.get("id")): note.get("title", "Note") for note in personal_service.list_notes(self.shell.profile_dir)}
        task_map = {str(task.get("id")): task.get("title", "Task") for task in life_service.load_tasks(self.shell.profile_dir)}
        page_map = {str(page.get("id")): page.get("title", "Saved page") for page in life_service.load_saved_pages(self.shell.profile_dir)}
        card_map = {str(card.get("id")): card.get("front", "Flashcard") for card in flashcard_service.load_cards(self.shell.profile_dir)}
        for field, label, mapping in (
            ("notes", "notes", note_map), ("tasks", "tasks", task_map),
            ("saved_pages", "saved links", page_map), ("flashcards", "cards", card_map),
        ):
            ids = workspace.get(field, [])
            if ids:
                counts.append(f"{len(ids)} {label}")
                for item_id in ids:
                    title = mapping.get(item_id)
                    if not title:
                        continue
                    item = QListWidgetItem(f"{label.rstrip('s')}: {str(title)[:140]}")
                    item.setToolTip(str(title))
                    item.setData(Qt.UserRole, {"kind": reference_kinds[field], "id": item_id})
                    self.research_items.addItem(item)
        self.lbl_research_workspace.setText(f"{workspace.get('title', 'Research workspace')}  ·  " + "  ·  ".join(counts))
        self.lbl_research_links.setText("Double-click a linked item to open it." if self.research_items.count() else "No linked items yet. Capture something to this desk to start the chain.")
        self.research_items.setVisible(bool(self.research_items.count()))
        self._fit_research_list()

    def _fit_research_list(self):
        """A linked-items list grows with its rows, not to a fixed empty box."""
        rows = self.research_items.count()
        row_height = self.research_items.sizeHintForRow(0) if rows else 26
        self.research_items.setFixedHeight(max(34, min(104, row_height * max(1, rows) + 8)))

    def _open_research_item(self, item):
        payload = item.data(Qt.UserRole) if item is not None else None
        if isinstance(payload, dict) and payload.get("id"):
            self.shell.open_library_item(payload)

    def _resume_research_workspace(self):
        workspace = getattr(self, "_active_research", None)
        if not workspace or not self.shell.switch_workspace("browser"):
            return
        self.shell.browser_page.restore_tab_set(workspace["id"], mode="merge")

    def _ask_research_workspace(self):
        if not getattr(self, "_active_research", None) or not self.shell.switch_workspace("ai"):
            return
        checkbox = getattr(self.shell.ai_page, "chk_research_context", None)
        if checkbox is not None:
            checkbox.setChecked(True)
        self.shell.ai_page.ed_question.setFocus()

    def _manage_research_workspaces(self):
        if self.shell.switch_workspace("browser"):
            dialogs.show_tab_sets_dialog(self.shell.browser_page)

    def _desk_card(self, key: str):
        """One desk block.  The four blocks share data, not silhouettes."""
        emphasis = {"next": "primary", "today": "quiet"}.get(key, "open")
        card = QFrame()
        card.setObjectName("DeskPanel")
        card.setProperty("emphasis", emphasis)
        card.setProperty("deskBlock", key)
        # A block hugs its own content. Four equal-height cards once left the next
        # step as a large empty rectangle, because a busier neighbour stretched
        # the whole grid row.
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        card_row = QHBoxLayout(card)
        card_row.setContentsMargins(0, 0, 0, 0)
        card_row.setSpacing(0)
        if emphasis == "primary":
            # The one brass edge is painted by this rule, not by the shared card
            # border (see #DeskPanel in theme.py for why).
            spine = QFrame()
            spine.setObjectName("DeskAccent")
            spine.setFixedWidth(3)
            spine.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
            card_row.addWidget(spine)
        body = QWidget()
        body.setObjectName("DeskBody")
        card_row.addWidget(body, 1)
        layout = QVBoxLayout(body)
        # Inner spacer is a plain QWidget: the brass spine needs a QFrame.
        if emphasis == "open":
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(4)
        else:
            # The primary and the plate share the same inner rhythm, so their
            # headings and list rows start on one baseline beside each other.
            layout.setContentsMargins(0, 2, 0, 2)
            layout.setSpacing(6)
        header_row = QHBoxLayout()
        header_row.setSpacing(6)
        # "Next step" already says what it is; the reason row and the button's
        # tooltip carry the loop's explanation without a second subtitle line.
        subtitle = desk_service.BLOCK_SUBTITLES[key] if key == "today" else ""
        header_row.addWidget(
            components.section_header(
                desk_service.BLOCK_TITLES[key],
                subtitle,
            ),
            1,
        )
        badge = components.badge("0", "plain")
        header_row.addWidget(badge, 0, Qt.AlignVCenter)
        layout.addLayout(header_row)
        layout.addWidget(components.rule())
        listing = QListWidget()
        listing.setObjectName("CafeList")
        # The section is a plain QWidget (not the page): give it an explicit
        # Expanding policy so a rendered card keeps the width of its column.
        listing.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        listing.setToolTip("Double-click a row to open where it lives")
        listing.setTextElideMode(Qt.ElideRight)
        listing.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        listing.itemDoubleClicked.connect(self._open_desk_row)
        layout.addWidget(listing)
        # An empty block is a line of prose, not a list with one grey row in it:
        # a single placeholder row also picks up the list's selection paint,
        # which drew a border the block never meant to have.
        empty = components.empty_state("Nothing here", compact=True, kind="clock")
        empty._empty_art.hide()
        empty.layout().setContentsMargins(0, 4, 0, 4)
        empty.hide()
        layout.addWidget(empty)
        if key == "next":
            self.btn_desk_continue = QPushButton("Continue")
            self.btn_desk_continue.setObjectName("TopAccentButton")
            self.btn_desk_continue.setMinimumWidth(0)
            self.btn_desk_continue.setToolTip("Run the next step of the loop")
            self.btn_desk_continue.clicked.connect(self._run_flow_next)
            self.btn_desk_ritual = QPushButton("Study session")
            self.btn_desk_ritual.setObjectName("QuietButton")
            self.btn_desk_ritual.setToolTip("Sit down properly: pick a pour, set the timer, study")
            self.btn_desk_ritual.clicked.connect(self._start_ritual)
            actions = QVBoxLayout()
            actions.setSpacing(4)
            actions.addWidget(self.btn_desk_continue)
            actions.addWidget(self.btn_desk_ritual, 0, Qt.AlignLeft)
            layout.addLayout(actions)
        self._desk_cards[key] = {"card": card, "list": listing, "badge": badge, "empty": empty}
        return card

    def _refresh_desk(self):
        """One service call fills the four blocks; the UI only renders."""
        if not getattr(self, "_desk_cards", None):
            return
        desk = desk_service.build_desk(self.shell.profile_dir)
        self._desk = desk
        for key, widgets in self._desk_cards.items():
            block = desk_service.block_by_key(desk, key)
            listing = widgets["list"]
            listing.clear()
            count = block.get("count", 0)
            badge = widgets["badge"]
            badge.setText(str(count))
            badge.setObjectName("BadgeAccent" if count else "Badge")
            badge.setVisible(bool(count))
            _repolish(badge)
            rows = block.get("rows", [])
            for row in rows:
                title = row.get("title", "")
                reason = row.get("subtitle", "")
                if key == "next":
                    # The next step's button already carries the recommendation;
                    # repeating it inside the same card made the action appear
                    # twice. The row explains why the loop chose it instead.
                    text = reason or title
                else:
                    text = title
                silent = key == "due" and row.get("kind") == "due-cards"
                if silent:
                    # The accent "Review N due cards" button right above this
                    # block already names the action; the row still routes and
                    # counts, but its text is not painted a second time.
                    text = ""
                item = QListWidgetItem(text)
                item.setToolTip(f"{title} — {reason}" if key == "next" and reason else (reason or title))
                item.setData(Qt.UserRole, row)
                listing.addItem(item)
            if not rows:
                empty_text = block.get("empty") or "Nothing here"
                empty = widgets.get("empty")
                if empty is not None and hasattr(empty, "_empty_title"):
                    empty._empty_title.setText(empty_text)
                    empty.setVisible(True)
                listing.clearSelection()
                listing.hide()
            else:
                widgets["empty"].hide()
                listing.show()
                if key == "due" and rows and all(not listing.item(i).text() for i in range(listing.count())):
                    # Silent due-cards row: the sentence lives on the accent
                    # button above, so the list collapses to nothing.
                    listing.hide()
            self._fit_desk_list(key)
            if key == "next":
                action = block.get("flow") or {}
                label = action.get("label") or "Continue"
                self.btn_desk_continue.setAccessibleName(label)
                # The verb keeps the loop's own words; a hard 25-character cut
                # used to break titles mid-word. Qt clips a button's text, so the
                # full sentence (and the reason) lives in the tooltip.
                self.btn_desk_continue.setText(label)
                self.btn_desk_continue.setEnabled(bool(action))
                # A disabled filled button is just a pale brass block; the ghost
                # Study session verb is the only action on a clear desk.
                self.btn_desk_continue.setVisible(bool(action))
                self.btn_desk_continue.setToolTip(
                    "\n".join(part for part in (label, action.get("reason", "")) if part)
                    or "The loop is clear"
                )

    def _open_desk_row(self, item):
        """A desk row either runs a command or routes to wherever it lives."""
        data = item.data(Qt.UserRole) if item is not None else None
        if not isinstance(data, dict):
            return
        command = (data.get("command") or "").strip()
        if command:
            self._send_quick_command(command, self.shell)
            return
        self.shell.open_library_item(data)

    def _start_ritual(self):
        """Open the study-session dialog — the ritual front door to a pour.

        The desk is recomputed when it is missing so the dialog can always offer
        the loop's next step as the default thing to finish.
        """
        from litebrowser.ui.dialogs import study_ritual

        desk = getattr(self, "_desk", None) or desk_service.build_desk(self.shell.profile_dir)
        study_ritual.show_study_ritual(self.shell, desk)

    def resizeEvent(self, event):
        """Trim secondary hero chrome on narrow viewports.

        The hero keeps its natural (wrap-friendly) width, so at small shell
        sizes these extras would be the only things forcing horizontal
        overflow; dropping them lets the dashboard fit without a sideways
        scrollbar."""
        super().resizeEvent(event)
        width = max(0, self.width())
        if hasattr(self, "lbl_today"):
            self.lbl_today.setVisible(width >= 700)
        if hasattr(self, "lbl_home_version"):
            self.lbl_home_version.setVisible(width >= 1150)
        if hasattr(self, "lbl_quick_commands"):
            self.lbl_quick_commands.setVisible(width >= 1000)

    def _open_recent_closed(self, item):
        url = item.data(Qt.UserRole) or ""
        if not url:
            return
        self.shell.switch_workspace("browser")
        self.shell.browser_page.add_new_tab(QUrl(url), item.text())

    def _send_quick_command(self, cmd: str, shell):
        shell.omnibar.setText(cmd)
        if cmd.endswith(" "):
            shell.omnibar.setFocus()
            shell.omnibar.setCursorPosition(len(cmd))
            return
        shell.handle_omnibar()

    def _today_card(self):
        """The day's agenda, aligned with the desk's own header rhythm.

        The section heading and the loop's pulse sit outside the paper, so the
        agenda card starts on the same baseline as the desk cards beside it.
        Continue remains a quiet doorway here — the filled primary lives on the
        Next step card, where there is exactly one.
        """
        if not hasattr(self, "recent_tasks"):
            self.recent_tasks = QListWidget()
            self.recent_tasks.setObjectName("CafeList")
            self.recent_tasks.setTextElideMode(Qt.ElideRight)
            self.recent_tasks.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        section = QWidget()
        section.setObjectName("HomeTodayColumn")
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.btn_flow_next = quiet_button("Continue", "Run the next step of the loop")
        self.btn_flow_next.clicked.connect(self._run_flow_next)
        self.btn_agenda_promote = quiet_button(
            "Open planner",
            "Promote the selected inbox task into the Weekly Plan (the two stay linked)",
        )
        self.btn_agenda_promote.clicked.connect(self._promote_agenda_task)
        actions = QWidget()
        actions.setObjectName("SectionActions")
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(2)
        actions_layout.addWidget(self.btn_flow_next)
        actions_layout.addWidget(self.btn_agenda_promote)
        layout.addWidget(components.section_header("Today", "", actions))
        layout.addWidget(components.rule())
        self.lbl_flow = QLabel("")
        self.lbl_flow.setObjectName("MutedLabel")
        self.lbl_flow.setWordWrap(True)
        layout.addWidget(self.lbl_flow)
        agenda_card = QFrame()
        agenda_card.setObjectName("HomeNotePanel")
        agenda_layout = QVBoxLayout(agenda_card)
        agenda_layout.setContentsMargins(0, 0, 0, 0)
        agenda_layout.setSpacing(0)
        agenda_layout.addWidget(self.recent_tasks)
        self._agenda_empty = components.empty_state(
            "Nothing scheduled today",
            "Deadlines, inbox tasks and focus blocks for today land here.",
            compact=True,
            kind="clock",
        )
        self._agenda_empty._empty_art.hide()
        self._agenda_empty.layout().setContentsMargins(0, 4, 0, 4)
        self._agenda_empty.hide()
        agenda_layout.addWidget(self._agenda_empty)
        layout.addWidget(agenda_card)
        return section

    def _reflect_card(self):
        """The week's evidence: what was poured, what the streak is, what was skipped.

        The loop's last station used to be prose in the brief; reading the four
        stores that study, review and plan already write lets the dashboard say
        what *happened* instead of only what is due — and name the one row that
        has been waiting the longest.
        """
        card = QFrame()
        card.setObjectName("HomeReflection")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.btn_reflect_study = quiet_button(
            "Study the oldest one",
            "Pour a focus session for the item that has waited longest",
        )
        self.btn_reflect_study.clicked.connect(self._study_neglected)
        layout.addWidget(
            components.section_header(
                "This week",
                "Poured minutes and what got skipped",
                self.btn_reflect_study,
            )
        )
        layout.addWidget(components.rule())
        self.lbl_reflect = QLabel("")
        self.lbl_reflect.setObjectName("MutedLabel")
        self.lbl_reflect.setWordWrap(True)
        layout.addWidget(self.lbl_reflect)
        self.reflect_bar = _PourBar(self)
        self.reflect_bar.setToolTip(
            f"Minutes poured this week toward the {study_flow.WEEK_MINUTES_TARGET}-minute mark"
        )
        layout.addWidget(self.reflect_bar)
        self.reflect_items = QListWidget()
        self.reflect_items.setObjectName("CafeList")
        self.reflect_items.setMaximumHeight(104)
        self.reflect_items.setTextElideMode(Qt.ElideRight)
        self.reflect_items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.reflect_items.setToolTip("Double-click a row to open it in the Weekly Plan")
        self.reflect_items.itemDoubleClicked.connect(self._open_reflect_item)
        layout.addWidget(self.reflect_items)
        # The week's detail folds into Reflection instead of a second button
        # beside the one action row (docs/design/mei-quiet-table-redesign.md).
        self.btn_home_details = quiet_button(
            "week and recent activity",
            "Show the week chart and where time goes",
        )
        self.btn_home_details.setObjectName("QuietButton")
        self.btn_home_details.setMinimumWidth(0)
        self.btn_home_details.setAccessibleName("Show week and recent activity")
        self.btn_home_details.setCheckable(True)
        self.btn_home_details.setChecked(False)
        layout.addWidget(self.btn_home_details, 0, Qt.AlignLeft)
        return card

    def _refresh_reflect(self):
        """One call fills the reflection: the line, the list, and the button."""
        review = study_flow.weekly_review(self.shell.profile_dir)
        self._reflect = review
        self.lbl_reflect.setText(study_flow.review_line(review))
        self.reflect_bar.set_progress(
            int(review.get("minutes_total", 0) or 0), study_flow.WEEK_MINUTES_TARGET
        )
        self.reflect_items.clear()
        for row in review.get("neglected", []):
            item = QListWidgetItem(f"{row.get('title', '')} — {row.get('detail', '')}")
            item.setToolTip(f"{row.get('title', '')} — {row.get('detail', '')}")
            item.setData(Qt.UserRole, {"kind": row.get("kind", "planner-item"), "id": row.get("id", "")})
            self.reflect_items.addItem(item)
        if self.reflect_items.count() == 0:
            self.reflect_items.addItem(components.hint_list_item("Nothing was skipped this week"))
            self.reflect_items.clearSelection()
        self._fit_reflect_list()
        has_rows = bool(review.get("neglected"))
        self.btn_reflect_study.setEnabled(has_rows)
        # A disabled verb above an empty week is just another grey box; the
        # sentence already says there is nothing to study.
        self.btn_reflect_study.setVisible(has_rows)

    def _fit_reflect_list(self):
        rows = self.reflect_items.count()
        row_height = self.reflect_items.sizeHintForRow(0) if rows else 26
        self.reflect_items.setFixedHeight(max(34, min(104, row_height * max(1, rows) + 8)))

    def _study_neglected(self):
        """Reflect → study: the row at the top of the list becomes the next pour."""
        rows = (getattr(self, "_reflect", None) or {}).get("neglected") or []
        if not rows:
            return
        top = rows[0]
        self.shell.open_flow_step(
            {
                "step": "study",
                "label": f"Study “{top.get('title', '')}”",
                "reason": top.get("detail", ""),
                "kind": top.get("kind", "planner-item"),
                "id": top.get("id", ""),
                "minutes": int(top.get("minutes", 0) or 0),
                "start": True,
            }
        )

    def _open_reflect_item(self, row):
        data = row.data(Qt.UserRole) if row is not None else None
        if isinstance(data, dict) and data.get("id"):
            self.shell.open_library_item(data)

    def _refresh_flow(self):
        flow = study_flow.build_flow(self.shell.profile_dir)
        action = flow.get("next") or {}
        self.lbl_flow.setText(flow.get("pulse", ""))
        self.lbl_flow.setToolTip(" → ".join(step["title"] for step in flow.get("steps", [])))
        self._flow_next = action
        label = action.get("label") or "Continue"
        self.btn_flow_next.setAccessibleName(label)
        # The filled Continue lives on the Next step card. This one is the same
        # route in the margin, so it stays a short, quiet doorway.
        self.btn_flow_next.setText("Continue")
        self.btn_flow_next.setToolTip(action.get("reason") or "The loop is clear")
        self.btn_flow_next.setEnabled(bool(action))
        # "Continue" next to a header that has nothing to continue is a dead verb.
        self.btn_flow_next.setVisible(bool(action))

    def _run_flow_next(self):
        action = getattr(self, "_flow_next", None) or study_flow.next_step(self.shell.profile_dir)
        self.shell.open_flow_step(action)

    def _promote_agenda_task(self):
        """Capture → plan hand-off for the row selected in Today."""
        row = self.recent_tasks.currentItem()
        data = row.data(Qt.UserRole) if row is not None else None
        data = data if isinstance(data, dict) else {}
        if data.get("kind") != "task":
            QMessageBox.information(
                self,
                "Weekly Plan",
                "Select an inbox row in Today first, then promote it into the planner.",
            )
            return
        item = study_flow.promote_task(self.shell.profile_dir, data.get("id", ""))
        if item is None:
            return
        self.shell.refresh_shell()
        QMessageBox.information(
            self,
            "Weekly Plan",
            f"“{item.get('title', '')}” is on the weekly plan now — inbox and planner stay linked.",
        )

    def _card_with_list(self, title_text: str, subtitle: str, list_widget: QListWidget):
        card = QFrame()
        card.setObjectName("SectionCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 12, 12, 12)
        header = components.section_header(title_text, subtitle)
        layout.addWidget(header)
        # A generous floor keeps the Recent Notes / Today's Focus / Recently
        # Closed cards from collapsing into a single cramped row on shorter
        # viewports; extra window height then grows them further.
        list_widget.setMinimumHeight(150)
        layout.addWidget(list_widget, 1)
        return card

    def _start_focus(self):
        from litebrowser.services import focus_service
        focus_service.start_focus(self.shell.profile_dir, minutes=25, label="Home quick pour")
        self.shell.refresh_shell()
        QMessageBox.information(self, "Café Focus", "25-minute pour started. Track it with /status or /focus.")

    def refresh(self):
        self._content_pane.refresh_theme()
        self.page_store_notice.refresh()
        locked = getattr(self.shell, "_private_locked", False) is True or (
            security.has_passcode(self.shell.profile_dir) and not (
                security.is_unlocked(self.shell.profile_dir) or getattr(self.shell, "_unlocked_spaces", set())
            )
        )
        if locked:
            # Home is public chrome, not a bypass around Personal's passcode — and
            # the locked desk is one panel, not the same sentence printed inside
            # every block.
            for listing in (self.recent_notes, self.recent_tasks, self.recent_closed, self.reflect_items):
                listing.clear()
                listing.clearSelection()
            for key, widgets in self._desk_cards.items():
                widgets["list"].clear()
                widgets["list"].clearSelection()
                widgets["empty"].hide()
                widgets["badge"].setText("—")
                widgets["badge"].setObjectName("Badge")
                _repolish(widgets["badge"])
                self._fit_desk_list(key)
            self._flow_next = {}
            self._desk = {}
            self.lbl_flow.clear()
            self.lbl_reflect.clear()
            self.reflect_bar.set_progress(0, study_flow.WEEK_MINUTES_TARGET)
            self.lbl_brief.setText("Unlock Personal to see your morning brief.")
            self.lbl_research_workspace.setText("Unlock Personal to see your research desk.")
            self.lbl_research_links.clear()
            self.research_items.clear()
            self.research_items.clearSelection()
            self.research_items.setVisible(False)
            self._active_research = None
            self.btn_research_resume.setVisible(False)
            self.btn_research_ai.setVisible(False)
            self.btn_research_capture.setEnabled(False)
            self.btn_reflect_study.setVisible(False)
            self.btn_desk_continue.setEnabled(False)
            self.btn_desk_continue.setVisible(False)
            self.btn_flow_next.setEnabled(False)
            self.btn_flow_next.setVisible(False)
            self.btn_desk_ritual.setEnabled(False)
            self._fit_reflect_list()
            self.week_chart._counts = [0] * 7
            self.domain_chart._rows = []
            self.week_chart.update()
            self.domain_chart.update()
            self._locked_panel.show()
            for name in self._desk_widgets():
                widget = getattr(self, name, None)
                if widget is not None:
                    widget.hide()
            return
        self._locked_panel.hide()
        for name in self._desk_widgets():
            widget = getattr(self, name, None)
            if widget is not None:
                widget.show()
        self.btn_desk_ritual.setEnabled(True)
        self._refresh_research_workspace()
        self.btn_research_capture.setEnabled(True)
        if getattr(self, "week_chart", None) is not None:
            self.week_chart.refresh()
        if getattr(self, "domain_chart", None) is not None:
            self.domain_chart.refresh()

        self.recent_notes.clear()
        for note in personal_service.list_notes(self.shell.profile_dir)[:8]:
            row = QListWidgetItem(note["title"])
            row.setToolTip(note.get("snippet", ""))
            row.setData(Qt.UserRole, {"kind": "note", "id": note["id"]})
            self.recent_notes.addItem(row)
        if self.recent_notes.count() == 0:
            self.recent_notes.addItem(components.hint_list_item("No notes yet"))
            self.recent_notes.clearSelection()

        self.recent_tasks.clear()
        # One day across both systems: planner deadlines + planner blocks + the
        # legacy quick-task inbox, overdue first.
        agenda = life_service.today_agenda(self.shell.profile_dir)
        for entry in agenda["items"][:10]:
            parts = [entry.get("title", "")]
            subtitle = entry.get("subtitle", "")
            if subtitle:
                parts.append(subtitle)
            if entry.get("overdue"):
                parts.append("Overdue")
            row = QListWidgetItem(" — ".join(part for part in parts if part))
            row.setToolTip(f"{entry.get('title', '')} — double-click to open")
            row.setData(
                Qt.UserRole,
                {"kind": entry.get("kind", ""), "id": entry.get("id", ""), "subtitle": subtitle},
            )
            self.recent_tasks.addItem(row)
        if self.recent_tasks.count() == 0:
            self.recent_tasks.addItem(components.hint_list_item("Nothing scheduled today"))
            self.recent_tasks.clearSelection()
        self.recent_tasks.setVisible(bool(agenda["items"]))
        self._agenda_empty.setVisible(not agenda["items"])
        # The loop's pulse sentence repeats the desk headline; it is only useful
        # when there are agenda rows for it to explain.
        self.lbl_flow.setVisible(bool(agenda["items"]))
        # Agenda rows decide the height too: an empty day is one quiet line,
        # not a 150px hole that pushes the research desk down the page.
        rows = self.recent_tasks.count()
        row_height = self.recent_tasks.sizeHintForRow(0) if rows else 26
        self.recent_tasks.setFixedHeight(max(34, min(230, row_height * max(1, rows) + 8)))

        self.recent_closed.clear()
        state = prefs.session_state_load(self.shell.profile_dir)
        closed = [entry for entry in state.get("recently_closed", []) if entry.get("kind") == "tab" and entry.get("url")][:10]
        for entry in closed:
            row = QListWidgetItem((entry.get("title") or entry.get("url") or "").strip() or entry.get("url"))
            row.setToolTip(entry.get("url", ""))
            row.setData(Qt.UserRole, entry.get("url", ""))
            self.recent_closed.addItem(row)
        if self.recent_closed.count() == 0:
            self.recent_closed.addItem(components.hint_list_item("Nothing closed recently"))
            self.recent_closed.clearSelection()

        self._refresh_flow()
        self._refresh_desk()
        self._refresh_reflect()
        self.brief_card.setVisible(prefs.get_show_morning_brief(self.shell.profile_dir))
        self._refresh_brief()

    def _refresh_brief(self):
        brief = brief_service.build_morning_brief(self.shell.profile_dir)
        self.lbl_brief.setText(brief_service.brief_text(brief))

    def _open_agenda_item(self, row: QListWidgetItem):
        """Home agenda row -> wherever the item actually lives."""
        data = row.data(Qt.UserRole) or {}
        if data:
            self.shell.open_library_item(data)

    def _save_brief_note(self):
        """Keep today's briefing in the vault as Markdown (the export format)."""
        brief = brief_service.build_morning_brief(self.shell.profile_dir)
        title = f"Morning Brief — {time.strftime('%Y-%m-%d')}"
        personal_service.create_note(
            self.shell.profile_dir, title, brief_service.brief_markdown(brief), category="Brief"
        )
        QMessageBox.information(self, "Morning Brief", "Saved to your vault as a Markdown note.")
