"""Local screen OCR bridge and Quick Capture OCR insertion."""
import os
import subprocess
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import litebrowser  # noqa: F401 - activates the Qt compatibility shim

from PyQt5.QtWidgets import QApplication

from litebrowser.core import prefs
from litebrowser.services import ocr_service
from litebrowser.ui import screen_ocr
from litebrowser.ui.dialogs.quick_capture import QuickCaptureDialog

_app = QApplication.instance() or QApplication([])


class TestLocalOcrService(unittest.TestCase):
    def setUp(self):
        handle, self.image = tempfile.mkstemp(suffix=".png")
        os.close(handle)
        with open(self.image, "wb") as handle:
            handle.write(b"\x89PNG\r\n\x1a\nfake")

    def tearDown(self):
        try:
            os.remove(self.image)
        except OSError:
            pass

    def test_run_local_ocr_returns_clean_utf8_text(self):
        completed = subprocess.CompletedProcess([], 0, stdout=" Xin chào\r\nWorld \r\n\r\n".encode("utf-8"), stderr=b"")
        with mock.patch.object(ocr_service, "_powershell_executable", return_value="powershell.exe"), mock.patch.object(
            ocr_service.subprocess, "run", return_value=completed
        ) as run:
            text = ocr_service.run_local_ocr(self.image, timeout=5)
        self.assertEqual(text, "Xin chào\nWorld")
        argv = run.call_args.args[0]
        self.assertEqual(argv[0], "powershell.exe")
        self.assertIn("-EncodedCommand", argv)
        self.assertEqual(run.call_args.kwargs["env"]["MEI_OCR_IMAGE"], self.image)

    def test_run_local_ocr_reports_missing_file_failure_and_timeout(self):
        with self.assertRaises(ValueError):
            ocr_service.run_local_ocr(os.path.join(tempfile.gettempdir(), "definitely-missing-mei.png"))
        failed = subprocess.CompletedProcess([], 1, stdout=b"", stderr=b"Windows OCR unavailable")
        with mock.patch.object(ocr_service, "_powershell_executable", return_value="powershell.exe"), mock.patch.object(
            ocr_service.subprocess, "run", return_value=failed
        ):
            with self.assertRaises(RuntimeError) as ctx:
                ocr_service.run_local_ocr(self.image)
        self.assertIn("Windows OCR unavailable", str(ctx.exception))
        with mock.patch.object(ocr_service, "_powershell_executable", return_value="powershell.exe"), mock.patch.object(
            ocr_service.subprocess, "run", side_effect=subprocess.TimeoutExpired("powershell.exe", 1)
        ):
            with self.assertRaises(RuntimeError) as ctx:
                ocr_service.run_local_ocr(self.image)
        self.assertIn("timed out", str(ctx.exception))

    def test_ocr_available_requires_powershell_on_windows(self):
        with mock.patch.object(ocr_service.os, "name", "nt"), mock.patch.object(
            ocr_service, "_powershell_executable", return_value="powershell.exe"
        ):
            self.assertTrue(ocr_service.ocr_available())
        with mock.patch.object(ocr_service.os, "name", "posix"):
            self.assertFalse(ocr_service.ocr_available())


class TestScreenOcrBridge(unittest.TestCase):
    def test_unavailable_and_no_screen_return_errors(self):
        with mock.patch.object(screen_ocr.ocr_service, "ocr_available", return_value=False):
            text, error = screen_ocr.capture_screen_ocr()
        self.assertEqual(text, "")
        self.assertIn("not available", error.lower())
        with mock.patch.object(screen_ocr.ocr_service, "ocr_available", return_value=True), mock.patch.object(
            screen_ocr.QtWidgets.QApplication, "primaryScreen", return_value=None
        ):
            text, error = screen_ocr.capture_screen_ocr()
        self.assertEqual(text, "")
        self.assertIn("no screen", error.lower())

    def test_successful_capture_deletes_temporary_screenshot(self):
        saved = {}

        class _FakePixmap:
            def isNull(self):
                return False

            def save(self, path, fmt):
                saved["path"] = path
                with open(path, "wb") as handle:
                    handle.write(b"png")
                return True

        class _FakeScreen:
            def grabWindow(self, _window_id):
                return _FakePixmap()

        with mock.patch.object(screen_ocr.ocr_service, "ocr_available", return_value=True), mock.patch.object(
            screen_ocr.QtWidgets.QApplication, "primaryScreen", return_value=_FakeScreen()
        ), mock.patch.object(screen_ocr.ocr_service, "run_local_ocr", return_value="Recognized text") as run:
            text, error = screen_ocr.capture_screen_ocr()
        self.assertEqual((text, error), ("Recognized text", ""))
        run.assert_called_once_with(saved["path"])
        self.assertFalse(os.path.exists(saved["path"]))


class TestQuickCaptureOcr(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = prefs.ensure_profile_layout(os.path.join(self._tmp.name, "profile"))

    def tearDown(self):
        self._tmp.cleanup()

    def test_ocr_button_adds_recognized_text_to_note_form(self):
        dialog = QuickCaptureDialog(self.base)
        try:
            with mock.patch(
                "litebrowser.ui.dialogs.quick_capture.capture_screen_ocr",
                return_value=("Hello from screen", ""),
            ):
                dialog._capture_ocr()
            self.assertEqual(dialog.cmb_kind.currentData(), "note")
            self.assertEqual(dialog._forms["note"]["title"].text(), "Screen capture")
            self.assertIn("Hello from screen", dialog._forms["note"]["content"].toPlainText())
            self.assertIn("Added", dialog.lbl_ocr_status.text())
            self.assertEqual(dialog.lbl_error.text(), "")
        finally:
            dialog.deleteLater()

    def test_ocr_errors_are_shown_and_do_not_modify_note(self):
        dialog = QuickCaptureDialog(self.base)
        try:
            with mock.patch(
                "litebrowser.ui.dialogs.quick_capture.capture_screen_ocr",
                return_value=("", "OCR engine unavailable"),
            ):
                dialog._capture_ocr()
            self.assertIn("OCR engine unavailable", dialog.lbl_error.text())
            self.assertEqual(dialog._forms["note"]["content"].toPlainText(), "")
            with mock.patch(
                "litebrowser.ui.dialogs.quick_capture.capture_screen_ocr",
                return_value=("   ", ""),
            ):
                dialog._capture_ocr()
            self.assertIn("No readable text", dialog.lbl_error.text())
            self.assertTrue(dialog.btn_ocr.isEnabled())
        finally:
            dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
