# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

# Paths are spelled with backslashes on purpose: tests/test_plugins.py pins the
# shipped datas entries in this file. `dist\web_support` is the public site bundle
# staged by tools/build_release.py / build_exe.bat (sync_web_support.py filters
# out private stores and logs); it is embedded in Mei.exe and mirrored to the
# user's data root on first launch, so no folder is needed beside the exe.
datas = [('icon.png', '.'), ('icon.ico', '.'), ('icon-dark.png', '.'), ('icon-dark.ico', '.'), ('litebrowser\\data\\chain.json', 'litebrowser\\data'), ('litebrowser\\data\\plugins', 'litebrowser\\data\\plugins'), ('litebrowser\\ui\\assets', 'litebrowser\\ui\\assets'), ('dist\\web_support', 'web_support')]
binaries = []
hiddenimports = []
tmp_ret = collect_all('cryptography')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('segno')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('PyQt6.QtWebEngineCore')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('PyQt6.QtWebEngineWidgets')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('PyQt6.QtWebChannel')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['browser.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PyQt5'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Mei',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.ico'],
)
