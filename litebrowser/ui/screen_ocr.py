"""Grab the current screen and run local OCR for Quick Capture."""
from __future__ import annotations

import os
import tempfile

from litebrowser.qt import QtWidgets
from litebrowser.core.log import get_logger
from litebrowser.services import ocr_service

_log = get_logger("screen_ocr")


def capture_screen_ocr(parent=None) -> tuple[str, str]:
    """Return ``(text, error)`` from a screenshot of the primary screen.

    The dialog in ``parent`` is briefly hidden so the capture shows what is
    behind it.  The temporary PNG is deleted immediately after OCR.
    """
    if not ocr_service.ocr_available():
        return "", "Local OCR is not available on this system."
    screen = QtWidgets.QApplication.primaryScreen()
    if screen is None:
        return "", "No screen is available to capture."
    hidden = False
    if parent is not None and hasattr(parent, "hide") and hasattr(parent, "isVisible"):
        try:
            hidden = bool(parent.isVisible())
            if hidden:
                parent.hide()
                QtWidgets.QApplication.processEvents()
        except Exception:
            hidden = False
    temp_path = ""
    try:
        pixmap = screen.grabWindow(0)
        if hidden and parent is not None:
            try:
                parent.show()
                parent.raise_()
                parent.activateWindow()
            finally:
                hidden = False
        if pixmap is None or pixmap.isNull():
            return "", "Could not capture the screen."
        handle, temp_path = tempfile.mkstemp(prefix="mei-ocr-", suffix=".png")
        os.close(handle)
        if not pixmap.save(temp_path, "PNG"):
            return "", "Could not save the screenshot for OCR."
        text = ocr_service.run_local_ocr(temp_path)
        return text, ""
    except (OSError, RuntimeError, ValueError) as exc:
        _log.info("screen OCR failed: %s", exc)
        return "", str(exc)
    finally:
        if hidden and parent is not None:
            try:
                parent.show()
                parent.raise_()
                parent.activateWindow()
            except Exception:
                pass
        if temp_path:
            try:
                os.remove(temp_path)
            except OSError:
                pass
