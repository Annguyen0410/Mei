"""Window geometry and layout persistence for the app shell (R4 extraction).

Moved verbatim; ``AppShell`` mixes this in, so every caller and patch site
sees the same methods on the same class.
"""
from litebrowser.qt import QtCore, QtWidgets

QApplication = QtWidgets.QApplication
QRect = QtCore.QRect

from litebrowser.core import prefs


class WindowStateMixin:
    """Save/restore the shell geometry, splitter state and compact layout."""

    def _window_prefs_key(self):
        return "shell_window_primary" if self.window_slot == "primary" else "shell_window_secondary"

    def _restore_window_state(self):
        pref_key = self._window_prefs_key()
        prefs_data = prefs.load_prefs(self.profile_dir)
        state = prefs_data.get(pref_key, {})
        if isinstance(state, dict):
            x = state.get("x")
            y = state.get("y")
            w = state.get("width")
            h = state.get("height")
            if all(isinstance(v, int) for v in (x, y, w, h)):
                # Validate against current screens: after a monitor change the
                # saved geometry could be off-screen entirely (invisible window).
                visible = False
                for screen in QApplication.screens():
                    if screen.availableGeometry().intersects(QRect(x, y, max(w, 1), max(h, 1))):
                        visible = True
                        break
                if visible:
                    self.setGeometry(x, y, w, h)
                    return
        screen = self.screen()
        if not screen:
            return
        available = screen.availableGeometry()
        left_width = available.width() // 2
        right_width = available.width() - left_width
        if self.window_slot == "primary":
            self.setGeometry(available.x(), available.y(), left_width, available.height())
        else:
            self.setGeometry(available.x() + left_width, available.y(), right_width, available.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Only re-run the full compact pass when a size class boundary is
        # crossed; v6.4 re-set the splitter and ~15 widget properties on every
        # pixel of a window drag, fighting any manual splitter adjustment.
        width = max(0, self.width())
        bucket = 680 if width < 680 else 900 if width < 900 else 1080 if width < 1080 else 1320 if width < 1320 else 1 << 30
        if bucket != getattr(self, "_compact_bucket", None):
            self._compact_bucket = bucket
            self._apply_compact_shell_layout()

    def _apply_compact_shell_layout(self):
        width = max(0, self.width())
        compact = width < 1320
        narrow = width < 1080
        tiny = width < 900
        xtiny = width < 680
        rail_collapsed = getattr(self, "_rail_collapsed", False)

        rail_width = 48 if rail_collapsed else (68 if xtiny else 96 if tiny else 112 if narrow else 132 if compact else 158)
        # A visible Insights panel keeps its width even in the Browser workspace
        # once the user toggled it on, so "enable AI insights" works while browsing.
        insight_visible = self.insights.isVisible()
        insight_width = 0 if not insight_visible else (128 if xtiny else 148 if tiny else 172 if narrow else 196 if compact else 216)
        middle_width = max(320, width - rail_width - insight_width - 18)
        # Only push sizes when something structural changed (rail collapse /
        # expand, Insights visibility, or a size-class boundary); a blind
        # setSizes on every call fought the user's splitter drags and, with
        # setChildrenCollapsible(True), a 0-width entry could COLLAPSE a pane
        # entirely - dragging it afterwards was impossible (pre-1.0 bug).
        # Tracking only the Insights flag (as an earlier fix did) left the rail
        # toggle with no way to push its new width, so the rail would not
        # compress or expand at all.
        layout_key = (
            rail_collapsed,
            insight_visible,
            getattr(self, "_compact_bucket", None),
        )
        if layout_key != getattr(self, "_last_shell_layout_key", None):
            self._last_shell_layout_key = layout_key
            self.split.setSizes([rail_width, middle_width, insight_width])
        self.split.setChildrenCollapsible(False)

        if hasattr(self, "btn_rail_toggle"):
            self.btn_rail_toggle.setText("»" if rail_collapsed else "«")
        self.omnibar.setMinimumHeight(30 if xtiny else 34 if tiny else 38 if narrow else 40)
        # Keep the top-bar actions exactly as tall as the search field: the row is
        # one line of controls, not three pills of slightly different heights.
        bar_height = self.omnibar.minimumHeight()
        topbar_collapsed = bool(getattr(self, "_topbar_collapsed", False))
        for control in (self.btn_sync, self.btn_insights):
            control.setMinimumHeight(bar_height)
            control.setMaximumHeight(bar_height)
        if topbar_collapsed:
            self.btn_toggle_topbar.setMinimumHeight(0)
            self.btn_toggle_topbar.setMaximumHeight(28)
        else:
            self.btn_toggle_topbar.setMinimumHeight(bar_height)
            self.btn_toggle_topbar.setMaximumHeight(bar_height)
            self.btn_toggle_topbar.setMaximumWidth(16777215)
        self.btn_sync.setText("↻" if tiny else "↻  Snapshot")
        self.btn_insights.setText("✦" if tiny else "✦  Insights")
        self.lbl_status_context.setVisible(not tiny)
        self.lbl_sync_pill.setVisible(not narrow)
        self.lbl_status.setVisible(not xtiny)
        self.omnibar.setPlaceholderText("Search or run a command…" if not tiny else "Search…")
        self.rail_meta.setVisible(not rail_collapsed and not xtiny)
        for section_label in self.rail_section_labels:
            section_label.setVisible(False)

        for key, button in self.nav_buttons.items():
            labels = {
                "home": ("Home", "◧", 1),
                "browser": ("Browser", "↗", 2),
                "history": ("History", "◷", 3),
                "ai": ("Ask AI", "✦", 4),
                "personal": ("Personal", "◍", 5),
                "library": ("Library", "▤", 6),
                "settings": ("Settings", "⚙", 7),
            }
            name, glyph, shortcut = labels.get(key, (key, "◆", 0))
            button.setVisible(True)
            button.setAccessibleName(name)
            # The icon-only rail speaks through its tooltips: the full label
            # plus the keyboard shortcut that reaches the same screen.
            button.setToolTip(f"{name} (Ctrl+{shortcut})" if shortcut else name)
            icon_only = rail_collapsed or xtiny or tiny
            if icon_only:
                button.setText(glyph)
            else:
                # Three spaces reserve one glyph column so every label starts on
                # the same vertical line — the rail reads as a spine, not a list.
                button.setText(glyph + "   " + name)
            # A glyph-only rail needs a larger mark and true centring; at 12px
            # left aligned the spine read as a column of dust at small widths.
            if bool(button.property("iconOnly")) != icon_only:
                button.setProperty("iconOnly", icon_only)
                style = button.style()
                if style is not None:
                    style.unpolish(button)
                    style.polish(button)
            button.setMinimumHeight(36 if icon_only else 38)
            button.setMaximumHeight(44)

        self.btn_ai_global.setVisible(not tiny)
        self.ai_preview.setVisible(not narrow)
        self.insight_list.setSpacing(1)
        self.sleeping_tabs_list.setSpacing(1)
        # The sliding brass marker follows the buttons' new geometry.
        sync = getattr(self, "_sync_rail_indicator", None)
        if callable(sync):
            def _sync_safe():
                try:
                    sync(animate=False)
                except RuntimeError:
                    pass  # the window is already gone

            QtCore.QTimer.singleShot(0, _sync_safe)

    def _save_window_state(self):
        geom = self.geometry()
        prefs.save_pref(self.profile_dir, self._window_prefs_key(), {
            "x": int(geom.x()),
            "y": int(geom.y()),
            "width": int(geom.width()),
            "height": int(geom.height()),
        })
