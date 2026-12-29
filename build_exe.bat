@echo off
cd /d "%~dp0"
REM Build a single-file Windows .exe of Mei with PyInstaller.
REM Run this inside the project folder. PyInstaller is already installed in .venv.

set PY=.venv\Scripts\python.exe
if not exist .venv\Scripts\python.exe set PY=python

REM Validate and regenerate shared manifests and extension before packaging.
"%PY%" tools\build_shared_assets.py
if errorlevel 1 exit /b 1

REM --- Free the space old builds are holding -------------------------------
REM dist\Mei.exe is deliberately NOT deleted here: PyInstaller overwrites it at
REM the END of a successful build, so a failed build never costs you the app.
echo Pruning stale builds (not dist\Mei.exe) ...
if exist "dist\PolarAppWin.exe" del /q "dist\PolarAppWin.exe"
if exist "dist\browser.exe"      del /q "dist\browser.exe"
if exist "dist\LiteBrowser.exe"  del /q "dist\LiteBrowser.exe"
if exist "dist\Mei.exe.bak"      del /q "dist\Mei.exe.bak"
if exist "dist\*.old"            del /q "dist\*.old"
if exist "build\Mei"             rmdir /s /q "build\Mei"
if exist "build\LiteBrowser"     rmdir /s /q "build\LiteBrowser"
if exist "build\browser"         rmdir /s /q "build\browser"

REM --- Require the engine we ship -----------------------------------------
REM Mei runs on PyQt6 6.11 (Chromium 140). The `from PyQt5 ...` imports in the
REM source are rewritten onto it by litebrowser\qt_compat.py, so a real PyQt5
REM install is not an alternative: it would package Qt 5.15 / Chromium 87 and
REM ship a browser that is not the one that was tested.
"%PY%" -c "import PyQt6.QtWebEngineWidgets" >nul 2>nul
if errorlevel 1 (
  echo ERROR: PyQt6-WebEngine is not installed in %PY%
  echo        Install it with: "%PY%" -m pip install PyQt6==6.11.0 PyQt6-WebEngine==6.11.0
  exit /b 1
)
set "QTVERSION=PyQt6"
set "QTFLAGS=--collect-all PyQt6.QtWebEngineCore --collect-all PyQt6.QtWebEngineWidgets --collect-all PyQt6.QtWebChannel --exclude-module PyQt5"
echo Building Mei.exe with %QTVERSION% ...

REM Stage the public web workspaces so they can be embedded in Mei.exe. The
REM frozen app mirrors them to %LOCALAPPDATA%\Mei\runtime_data\web_support on
REM first launch, so no web_support folder is needed beside the exe.
"%PY%" tools\sync_web_support.py web_support dist\web_support
if errorlevel 1 (
  echo.
  echo Build FAILED - could not stage the public web_support bundle.
  pause
  exit /b 1
)

"%PY%" -m PyInstaller ^
  --onefile ^
  --noconfirm ^
  --windowed ^
  --icon=icon.ico ^
  --name="Mei" ^
  --add-data "icon.png;." ^
  --add-data "icon.ico;." ^
  --add-data "icon-dark.png;." ^
  --add-data "icon-dark.ico;." ^
  --add-data "litebrowser\data\chain.json;litebrowser\data" ^
  --add-data "litebrowser\data\plugins;litebrowser\data\plugins" ^
  --add-data "litebrowser\ui\assets;litebrowser\ui\assets" ^
  --add-data "dist\web_support;web_support" ^
  --collect-all cryptography ^
  --collect-all segno ^
  %QTFLAGS% ^
  browser.py ^
  --clean

REM PyInstaller rewrites dist\Mei.exe at the very end, so a running Mei holds the
REM file open (WinError 5) and the build aborts AFTER the long compile. Report it
REM instead of printing "Done" over a stale exe.
if errorlevel 1 (
  echo.
  echo Build FAILED - PyInstaller could not finish.
  echo If it says "Access is denied: dist\Mei.exe", a Mei window is still open -
  echo close it, check the tray too, and run build_exe.bat again.
  pause
  exit /b 1
)

if not exist "dist\Mei.exe" (
  echo.
  echo Build FAILED - dist\Mei.exe was not produced. Your previous build is untouched.
  pause
  exit /b 1
)

echo.
echo -----------------------------------------------------
echo  Done. Sail away with one file:
echo    -  dist\Mei.exe  (local web workspaces are embedded inside it)
echo.
echo  On first launch Mei mirrors the sites to
echo  %%LOCALAPPDATA%%\Mei\runtime_data\web_support; keep nothing beside the exe.
echo  dist\web_support stays only as the release companion ZIP source.
echo.
echo  Let a Mei that is ALREADY installed upgrade itself
echo  (needs a higher version in litebrowser\core\product.py):
echo      "%PY%" tools\write_local_update.py dist
echo  then drop dist\update beside the installed exe and launch it.
echo -----------------------------------------------------
echo.
pause