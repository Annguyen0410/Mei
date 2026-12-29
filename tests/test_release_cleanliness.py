"""Commercial release hygiene: clean specs, public web bundle, isolated profiles."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
from unittest import mock

import pytest

import litebrowser  # noqa: F401 - activates the Qt compatibility shim
from litebrowser.core import app_paths
from tools import build_release, sync_web_support

ROOT = Path(__file__).resolve().parents[1]


def _clean_spec_entries():
    return [
        ("icon.png", "."),
        ("litebrowser\\data\\chain.json", "litebrowser\\data"),
        ("litebrowser\\data\\plugins", "litebrowser\\data\\plugins"),
        ("litebrowser\\ui\\assets", "litebrowser\\ui\\assets"),
        ("dist\\web_support", "web_support"),
    ]


def _archive_names():
    return [
        "browser.py",
        "litebrowser/data/chain.json",
        "litebrowser/ui/assets/check_dark.png",
        "litebrowser/ui/assets/check_light.png",
        "litebrowser/ui/assets/chevron_down.png",
        "litebrowser/ui/assets/chevron_down_light.png",
        "litebrowser/ui/assets/chevron_up.png",
        "litebrowser/ui/assets/chevron_up_light.png",
        "web_support/hub/index.html",
        "web_support/boitoan/index.html",
    ]


def test_real_spec_datas_are_public_and_include_the_ui_assets():
    entries = build_release.verify_spec_clean(ROOT / "Mei.spec")
    assert ("litebrowser\\ui\\assets", "litebrowser\\ui\\assets") in entries
    assert ("litebrowser\\data\\chain.json", "litebrowser\\data") in entries
    assert ("dist\\web_support", "web_support") in entries


@pytest.mark.parametrize(
    "bad",
    [
        ("runtime_data", "runtime_data"),
        ("profiles/Default", "profiles/Default"),
        ("SafeVault", "SafeVault"),
        ("BrowserData/Default", "BrowserData"),
        ("web_support/sessions.json", "web_support"),
        ("build_log.txt", "."),
        ("web_support/hub/dev.log", "web_support/hub"),
        ("C:\\Users\\person\\profile", "."),
    ],
)
def test_spec_entries_reject_private_or_absolute_paths(bad):
    entries = _clean_spec_entries()
    entries.append(bad)
    with pytest.raises(ValueError):
        build_release.verify_spec_entries(entries)


def test_spec_entries_require_ui_assets_directory():
    entries = [entry for entry in _clean_spec_entries() if "assets" not in entry[0]]
    with pytest.raises(ValueError, match="assets"):
        build_release.verify_spec_entries(entries)


def test_spec_entries_require_the_bundled_web_support_folder():
    entries = [entry for entry in _clean_spec_entries() if entry[1] != "web_support"]
    with pytest.raises(ValueError, match="web_support"):
        build_release.verify_spec_entries(entries)


def test_archive_verifier_rejects_a_missing_bundled_site():
    names = [name for name in _archive_names() if name != "web_support/hub/index.html"]
    with pytest.raises(ValueError, match="web_support/hub/index.html"):
        build_release.verify_archive_names(names)


def test_archive_verifier_accepts_clean_build_and_rejects_personal_data():
    assert build_release.verify_archive_names(_archive_names()) == len(_archive_names())

    for bad in (
        "runtime_data/profiles/Default/prefs.json",
        "profiles/Default/notes.json",
        "SafeVault/vault.json",
        "litebrowser/ui/assets/../profiles/Default/prefs.json",
        "C:/Users/someone/Mei.exe",
    ):
        with pytest.raises(ValueError):
            build_release.verify_archive_names(_archive_names() + [bad])

    missing_one = [name for name in _archive_names() if not name.endswith("chevron_up_light.png")]
    with pytest.raises(ValueError, match="chevron_up_light"):
        build_release.verify_archive_names(missing_one)


def test_web_support_verifier_matches_public_bundle_policy():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "hub").mkdir()
        (folder / "hub" / "index.html").write_text("<html>ok</html>", encoding="utf-8")
        (folder / "hub" / "style.css").write_text("body{}", encoding="utf-8")
        facts = build_release.verify_web_support_folder(folder)
        assert facts["files"] == 2

        (folder / "hub" / "dev.log").write_text("local log", encoding="utf-8")
        with pytest.raises(ValueError, match="non-public"):
            build_release.verify_web_support_folder(folder)
        (folder / "hub" / "dev.log").unlink()

        private = folder / "server"
        private.mkdir()
        (private / ".env").write_text("TOKEN=secret", encoding="utf-8")
        with pytest.raises(ValueError, match="non-public"):
            build_release.verify_web_support_folder(folder)


def test_web_support_verifier_requires_hub_entrypoint():
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "index.html").write_text("<html></html>", encoding="utf-8")
        with pytest.raises(ValueError, match="hub/index.html"):
            build_release.verify_web_support_folder(folder)


def test_private_dir_policy_is_shared_with_sync_tool():
    for name in ("profiles", "runtime_data", "safevault", "browserdata", "downloads"):
        assert name in sync_web_support.PRIVATE_DIRS


def test_release_workflow_uses_clean_spec_builder_not_duplicate_cli_args():
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    builder = (ROOT / "tools" / "build_release.py").read_text(encoding="utf-8")
    assert "tools/build_release.py" in workflow
    assert "--skip-smoke" in workflow
    assert "--add-data" not in workflow
    assert "python -m PyInstaller" not in workflow
    assert "Mei.spec" in builder
    assert "sync_web_support" in builder
    assert "run_frozen_smoke" in builder
    # The public sites must be staged before PyInstaller so Mei.spec can embed
    # them in the exe (no sidecar folder beside Mei.exe).
    assert builder.index("sync_web_support.sync") < builder.index('"PyInstaller"')


def test_build_exe_script_stages_web_support_before_packaging():
    script = (ROOT / "build_exe.bat").read_text(encoding="utf-8")
    assert '--add-data "dist\\web_support;web_support"' in script
    assert '--add-data "web_support\\boitoan;web_support\\boitoan"' not in script
    assert script.index("tools\\sync_web_support.py") < script.index("-m PyInstaller")


def test_installer_ships_one_self_contained_exe_without_a_desktop_icon():
    installer = (ROOT / "installer.iss").read_text(encoding="utf-8")
    assert "autodesktop" not in installer
    assert "desktopicon" not in installer
    assert 'Source: "dist\\web_support' not in installer
    assert 'Source: "dist\\{#MyAppExeName}"' in installer


def test_theme_icons_are_packaged_for_frozen_builds():
    entries = build_release.verify_spec_clean(ROOT / "Mei.spec")
    assert ("icon.png", ".") in entries
    assert ("icon.ico", ".") in entries
    assert ("icon-dark.png", ".") in entries
    assert ("icon-dark.ico", ".") in entries
    script = (ROOT / "build_exe.bat").read_text(encoding="utf-8")
    for name in ("icon.png", "icon.ico", "icon-dark.png", "icon-dark.ico"):
        assert f'--add-data "{name};."' in script, name
    assert "litebrowser\\ui\\assets" in script


def test_frozen_data_root_is_outside_the_install_folder_and_created_empty():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        install = root / "Program Files" / "Mei"
        install.mkdir(parents=True)
        exe = install / "Mei.exe"
        exe.write_bytes(b"MZ")
        local = root / "AppData" / "Local"
        local.mkdir(parents=True)
        env = {"LOCALAPPDATA": str(local), "LITEBROWSER_DATA_DIR": ""}
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
            app_paths.sys, "frozen", True, create=True
        ), mock.patch.object(app_paths.sys, "executable", str(exe)):
            data_root = Path(app_paths.data_root())
            profile = Path(app_paths.profiles_root())
        assert data_root == local / "Mei" / "runtime_data"
        assert data_root.is_dir()
        assert profile.is_dir()
        assert profile.is_relative_to(data_root)
        assert not data_root.is_relative_to(install)
        # A fresh user gets no app profile data copied into the install folder.
        assert not (install / "runtime_data").exists()
        assert not (install / "profiles").exists()
