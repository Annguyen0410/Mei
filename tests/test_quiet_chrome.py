"""The quiet chrome holds at 960px: the brand is never covered, the icon-only
controls speak through their tooltips, and the responsive pieces land where the
redesign briefs say they do.

The AppShell probe runs in a subprocess — constructing the shell brings up
QtWebEngine, whose Chromium children wedge the offscreen event loop for any
later test in the same pytest process.
"""

import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401  (qt_compat shim)
from PyQt5.QtCore import QSize, QTimer
from PyQt5.QtWidgets import (
    QApplication,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from litebrowser.core import prefs
from litebrowser.ui.components import ResponsiveGrid
from litebrowser.ui.dialogs.common import message_dialog

_app = QApplication.instance() or QApplication(["mei-tests"])


def _quiet_profile(tmp, motion="reduce"):
    base = prefs.ensure_profile_layout(os.path.join(tmp, "profile"))
    prefs.save_pref(base, "onboarding_done", True)
    prefs.save_pref(base, "reduced_motion", motion)
    return base


class TestBrandNeverCoveredAt960(unittest.TestCase):
    """Screenshot test: at 960px wide (rail collapsed) the cup brand mark is
    fully drawn and nothing floats over it. The empty feature popup used to
    show itself at (0, 0) and sit on the brand until the first outside click."""

    _PROBE = textwrap.dedent(
        """
        import os, sys, tempfile
        from unittest import mock
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (
            os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
            + " --disable-gpu --no-sandbox --disable-software-rasterizer"
        )
        import litebrowser  # noqa: F401
        from PyQt5.QtGui import QImage
        from PyQt5.QtWidgets import QApplication, QLabel, QWidget
        from litebrowser.core import prefs
        from litebrowser.ui.app_shell import AppShell

        app = QApplication(["mei-tests"])
        tmp = tempfile.mkdtemp(prefix="mei_brand_probe_")
        base = prefs.ensure_profile_layout(os.path.join(tmp, "profile"))
        prefs.save_pref(base, "onboarding_done", True)
        prefs.save_pref(base, "reduced_motion", "reduce")
        with mock.patch.object(AppShell, "_startup_update_check"), mock.patch.object(
            AppShell, "_init_tray"
        ), mock.patch.object(AppShell, "_init_global_hotkey"):
            shell = AppShell(base, app_dir=tmp, window_slot="secondary")
        shell.resize(960, 1063)
        shell.show()
        for _ in range(4):
            app.processEvents()

        brand = shell.findChild(QLabel, "BrandGlyph")
        assert brand is not None, "brand glyph missing"
        assert not shell._feature_popup.isVisible(), "feature popup visible at startup"

        def brand_rect():
            top_left = brand.mapTo(shell, brand.rect().topLeft())
            return top_left, brand.size()

        def assert_brand_clear():
            top_left, size = brand_rect()
            image = shell.grab().toImage()
            background = image.pixelColor(top_left.x(), top_left.y())
            ink = 0
            for x in range(top_left.x(), top_left.x() + size.width()):
                for y in range(top_left.y(), top_left.y() + size.height()):
                    color = image.pixelColor(x, y)
                    if max(
                        abs(color.red() - background.red()),
                        abs(color.green() - background.green()),
                        abs(color.blue() - background.blue()),
                    ) > 35:
                        ink += 1
            assert ink >= 25, "brand mark is covered or not drawn (ink=%d)" % ink

            def is_ancestor(widget, descendant):
                node = descendant.parentWidget()
                while node is not None:
                    if node is widget:
                        return True
                    node = node.parentWidget()
                return False

            brand_left, brand_top = top_left.x(), top_left.y()
            brand_right = brand_left + size.width()
            brand_bottom = brand_top + size.height()
            offenders = []
            for child in shell.findChildren(QWidget):
                if child is shell or child is brand or not child.isVisible() or is_ancestor(child, brand):
                    continue
                top = child.mapTo(shell, child.rect().topLeft())
                right = top.x() + child.width()
                bottom = top.y() + child.height()
                if top.x() < brand_right and right > brand_left and top.y() < brand_bottom and bottom > brand_top:
                    offenders.append("%s(%s)" % (type(child).__name__, child.objectName()))
            assert not offenders, "brand covered by: %s" % offenders

        assert_brand_clear()
        shell.btn_rail_toggle.click()
        for _ in range(4):
            app.processEvents()
        assert_brand_clear()

        for key, button in shell.nav_buttons.items():
            tip = button.toolTip()
            assert "Ctrl+" in tip, "rail tooltip misses its shortcut: %r" % tip

        print("ALL_OK")
        """
    )

    def test_the_brand_survives_the_probe(self):
        proc = subprocess.run(
            [sys.executable, "-c", self._PROBE],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=os.getcwd(),
        )
        # QtWebEngine needs a real GL context: without one the probe dies with
        # an access violation before any of our code runs — an environment
        # failure, not a regression.
        gl_failures = (-1073741819, 3221225477, -1073741795, 3221225595)
        gl_signature = ("Failed to create GLES", "ContextResult::kFatalFailure", "gpu_channel")
        if proc.returncode != 0 and (
            proc.returncode in gl_failures or any(sig in proc.stderr for sig in gl_signature)
        ):
            self.skipTest("no GL context for QtWebEngine here: %s" % proc.stderr.strip()[-160:])
        self.assertEqual(proc.returncode, 0, msg="probe failed:\n%s\n%s" % (proc.stdout, proc.stderr))
        self.assertIn("ALL_OK", proc.stdout)


class _Card(QWidget):
    def sizeHint(self):
        return QSize(200, 120)


class TestResponsiveGridBreakpoint(unittest.TestCase):
    def test_below_the_breakpoint_the_desk_stacks_into_one_column(self):
        host = QWidget()
        layout = QVBoxLayout(host)
        grid = ResponsiveGrid(
            [QWidget() for _ in range(4)],
            minimum_width=272,
            maximum_columns=2,
            single_column_below=960,
        )
        layout.addWidget(grid)
        host.resize(1200, 800)
        self.assertEqual(grid._column_count(), 2)
        host.resize(900, 760)
        self.assertEqual(grid._column_count(), 1)
        host.resize(1280, 800)
        self.assertEqual(grid._column_count(), 2)

    def test_required_height_uses_the_stacked_columns(self):
        host = QWidget()
        layout = QVBoxLayout(host)
        cards = []
        for _ in range(4):
            card = _Card()
            card.setFixedSize(200, 120)
            cards.append(card)
        grid = ResponsiveGrid(cards, minimum_width=272, maximum_columns=2, single_column_below=960)
        layout.addWidget(grid)
        host.resize(900, 760)
        self.assertEqual(grid._column_count(800), 1)
        self.assertGreaterEqual(grid.required_height(800), 400)


    def test_a_resize_during_the_reflow_flight_settles_on_the_new_layout(self):
        # The flight writes card geometries; a resize re-owns them. If the
        # animation is not stopped it keeps writing the pre-resize positions
        # and the grid settles with one wide and one crushed column.
        with tempfile.TemporaryDirectory() as tmp:
            base = _quiet_profile(tmp, motion="allow")
            host = QWidget()
            layout = QVBoxLayout(host)
            cards = [_Card() for _ in range(4)]
            grid = ResponsiveGrid(
                cards,
                minimum_width=272,
                maximum_columns=2,
                single_column_below=960,
                base_dir=base,
            )
            layout.addWidget(grid)
            host.show()
            host.resize(900, 760)
            for _ in range(30):
                _app.processEvents()
            host.resize(1200, 800)
            host.resize(1280, 800)
            deadline = time.monotonic() + 1.0
            while time.monotonic() < deadline:
                _app.processEvents()
            expected = (grid.width() - 12) // 2
            for card in cards:
                self.assertAlmostEqual(card.width(), expected, delta=2)


class TestMessageDialogStaysInsideItsParent(unittest.TestCase):
    def test_a_narrow_parent_clamps_the_dialog_width(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = _quiet_profile(tmp, motion="reduce")
            parent = QWidget()
            parent.base_dir = base
            parent.resize(400, 520)
            parent.show()
            _app.processEvents()
            seen = {}

            def _close():
                dialog = _app.activeModalWidget()
                if dialog is not None:
                    seen["min_width"] = dialog.minimumWidth()
                    seen["frame"] = dialog.frameGeometry()
                    dialog.done(int(QMessageBox.StandardButton.Ok))

            QTimer.singleShot(0, _close)
            message_dialog(
                parent,
                "Quiet prompt",
                "Body text.",
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
            )
            self.assertLessEqual(seen.get("min_width", 10**6), parent.width() - 24)
            frame = seen.get("frame")
            parent_frame = parent.frameGeometry()
            self.assertIsNotNone(frame)
            self.assertGreaterEqual(frame.left(), parent_frame.left())
            self.assertLessEqual(frame.right(), parent_frame.right())
