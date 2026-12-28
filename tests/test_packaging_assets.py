"""Packaging must carry every UI asset the generated QSS references.

The EXE build and the wheel/editable package both need the six painter assets
in ``litebrowser/ui/assets``.  A QSS ``url(...)`` pointing at a missing file
silently drops the checkmark/chevron at runtime, so this test parses the two
PyInstaller configurations, the setuptools package data, and every generated
theme stylesheet.
"""
from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

import litebrowser  # noqa: F401 - activates the Qt compatibility shim

from litebrowser.ui import theme

ROOT = Path(__file__).resolve().parents[1]
ASSET_DIR = ROOT / "litebrowser" / "ui" / "assets"
REQUIRED_ASSETS = {
    "check_dark.png",
    "check_light.png",
    "chevron_down.png",
    "chevron_down_light.png",
    "chevron_up.png",
    "chevron_up_light.png",
}


def test_pyinstaller_configs_include_the_ui_asset_directory():
    spec = ast.parse((ROOT / "Mei.spec").read_text(encoding="utf-8"))
    data = next(
        node.value
        for node in spec.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "datas" for target in node.targets)
    )
    entries = ast.literal_eval(data)
    assert ("litebrowser\\ui\\assets", "litebrowser\\ui\\assets") in entries

    script = (ROOT / "build_exe.bat").read_text(encoding="utf-8")
    assert '--add-data "litebrowser\\ui\\assets;litebrowser\\ui\\assets"' in script

    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    package_data = package["tool"]["setuptools"]["package-data"]
    assert "assets/*.png" in package_data["litebrowser.ui"]


def test_every_qss_referenced_asset_exists_and_is_shipped_config():
    names = {path.name for path in ASSET_DIR.iterdir() if path.is_file()}
    assert REQUIRED_ASSETS <= names, REQUIRED_ASSETS - names

    referenced = set()
    for mode in theme.PALETTES:
        for accent in (None, *theme.ACCENTS):
            for qss in (theme.main_qss(mode, accent), theme.dialog_qss(mode, accent)):
                assert "%(" not in qss, (mode, accent)
                for raw in re.findall(r"url\(([^)]+)\)", qss):
                    asset_path = raw.strip().strip("\"'").replace("\\", "/")
                    assert asset_path.startswith(theme._ASSET_DIR + "/"), asset_path
                    name = asset_path.rsplit("/", 1)[-1]
                    assert name in REQUIRED_ASSETS, (mode, accent, name)
                    assert (ASSET_DIR / name).is_file(), asset_path
                    referenced.add(name)
    assert referenced == REQUIRED_ASSETS, referenced


def test_chevron_assets_follow_the_palette_lightness():
    light = theme._palette("minimal", "brass")
    dark = theme._palette("minimal-night", "brass")
    assert light["CHEVRON_UP_ASSET"] == "chevron_up.png"
    assert light["CHEVRON_DOWN_ASSET"] == "chevron_down.png"
    assert dark["CHEVRON_UP_ASSET"] == "chevron_up_light.png"
    assert dark["CHEVRON_DOWN_ASSET"] == "chevron_down_light.png"
    assert "chevron_up.png" in theme.main_qss("minimal", "brass")
    assert "chevron_up_light.png" not in theme.main_qss("minimal", "brass")
    assert "chevron_up_light.png" in theme.main_qss("minimal-night", "brass")
