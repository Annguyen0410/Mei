"""Local OCR for optional Quick Capture screenshots.

Uses the OCR engine built into Windows 10/11 (``Windows.Media.Ocr``) through
Windows PowerShell, so no network request, API key, or extra Python dependency
is needed.  The screenshot itself is a caller-owned temporary file; this module
only reads it and never uploads or stores it.
"""
from __future__ import annotations

import base64
import os
import shutil
import subprocess

_MAX_IMAGE_BYTES = 20 * 1024 * 1024

_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$path = $env:MEI_OCR_IMAGE
if (-not $path -or -not (Test-Path -LiteralPath $path)) {
    throw 'Screenshot file is missing.'
}
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($op, $type) {
    $task = $asTaskGeneric.MakeGenericMethod($type).Invoke($null, @($op))
    $task.Wait(-1) | Out-Null
    $task.Result
}
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { throw 'Windows OCR is not installed for this user.' }
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$result.Text
"""


def _powershell_executable() -> str:
    return (
        shutil.which("powershell.exe")
        or shutil.which("powershell")
        or shutil.which("pwsh")
        or ""
    )


def ocr_available() -> bool:
    """Return True when the local Windows OCR bridge can be launched."""
    return bool(_powershell_executable()) and os.name == "nt"


def run_local_ocr(image_path: str, *, timeout: int = 30) -> str:
    """Recognize text in a local image file and return the plain text.

    Raises ``ValueError`` for missing/oversized files and ``RuntimeError`` when
    the local OCR engine is unavailable or fails.
    """
    path = str(image_path or "").strip()
    if not path or not os.path.isfile(path):
        raise ValueError("Screenshot file does not exist.")
    try:
        if os.path.getsize(path) > _MAX_IMAGE_BYTES:
            raise ValueError("Screenshot is too large for local OCR.")
    except OSError as exc:
        raise ValueError(f"Could not read screenshot: {exc}") from exc
    if os.name != "nt":
        raise RuntimeError("Local OCR is available on Windows only.")
    executable = _powershell_executable()
    if not executable:
        raise RuntimeError("Windows PowerShell was not found for local OCR.")
    encoded = base64.b64encode(_PS_SCRIPT.encode("utf-16-le")).decode("ascii")
    env = dict(os.environ)
    env["MEI_OCR_IMAGE"] = path
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        completed = subprocess.run(
            [executable, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            capture_output=True,
            timeout=timeout,
            env=env,
            creationflags=creationflags,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Local OCR timed out.") from exc
    except OSError as exc:
        raise RuntimeError(f"Could not start local OCR: {exc}") from exc
    stdout = completed.stdout.decode("utf-8", errors="replace") if isinstance(completed.stdout, (bytes, bytearray)) else str(completed.stdout or "")
    stderr = completed.stderr.decode("utf-8", errors="replace") if isinstance(completed.stderr, (bytes, bytearray)) else str(completed.stderr or "")
    if completed.returncode != 0:
        detail = " ".join(stderr.split())[:300] or f"exit code {completed.returncode}"
        raise RuntimeError(f"Local OCR failed: {detail}")
    return "\n".join(line.strip() for line in stdout.replace("\r\n", "\n").replace("\r", "\n").split("\n") if line.strip())
