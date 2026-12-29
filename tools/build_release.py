"""Build and verify a clean, commercial Windows release of Mei.

    python tools/build_release.py
    python tools/build_release.py --skip-smoke
    python tools/build_release.py --verify-only

A release must be safe to hand to a new user: only the application, the six UI
painter assets, the bundled plugin/chain data and the public ``web_support``
assets ship. Personal profile stores (``runtime_data``, ``profiles``,
``SafeVault``, ``BrowserData``, ``Downloads``) and developer leftovers
(``.venv``, logs, test folders, private ``web_support`` files) must never enter
the EXE or the folder beside it.

The public ``web_support`` bundle is staged in ``dist/web_support`` *before*
PyInstaller runs, so ``Mei.spec`` embeds it inside the one-file executable. A
fresh download is therefore only ``Mei.exe``: the frozen app mirrors the bundle
to ``%LOCALAPPDATA%\\Mei\\runtime_data\\web_support`` on first launch and never
creates a sidecar folder beside the executable.

The build goes through ``Mei.spec`` so the local build and the GitHub release
workflow cannot drift apart. After packaging, this script verifies the archive
contents, re-checks the public ``web_support`` bundle and optionally runs the
frozen executable against a throwaway data root.
"""
from __future__ import annotations

import argparse
import ast
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from litebrowser.core import product  # noqa: E402
from litebrowser.services import update_service  # noqa: E402

REQUIRED_UI_ASSETS = frozenset(
    {
        "check_dark.png",
        "check_light.png",
        "chevron_down.png",
        "chevron_down_light.png",
        "chevron_up.png",
        "chevron_up_light.png",
    }
)

# Archive / spec paths that belong to a developer machine, not a release.
PRIVATE_PATH_SEGMENTS = frozenset(
    {
        ".git",
        ".venv",
        ".venv-qt5",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "__pycache__",
        "runtime_data",
        "profiles",
        "safevault",
        "browserdata",
        "downloads",
        "favicons",
        "litebrowser-update",
    }
)
PRIVATE_FILE_NAMES = frozenset(
    {
        ".env",
        "sessions.json",
        "config.local.json",
        "credentials.json",
        "tokens.json",
        "prefs.json",
        "history.txt",
        "session.json",
    }
)
PRIVATE_SUFFIXES = (".log", "_log.txt", ".bak", ".old")


def _normalized_parts(value: str) -> list[str]:
    return [part.lower() for part in str(value).replace("\\", "/").split("/") if part]


def parse_spec_datas(spec_path: str | os.PathLike[str] = "") -> list[tuple[str, str]]:
    """Read the literal ``datas = [...]`` list from ``Mei.spec``."""
    path = Path(spec_path or (ROOT / "Mei.spec"))
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not isinstance(node.value, (ast.List, ast.Tuple)):
            continue
        if not any(isinstance(target, ast.Name) and target.id == "datas" for target in node.targets):
            continue
        entries = ast.literal_eval(node.value)
        if not isinstance(entries, (list, tuple)):
            break
        result = []
        for entry in entries:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                raise ValueError(f"Mei.spec datas entry is not a (source, destination) pair: {entry!r}")
            result.append((str(entry[0]), str(entry[1])))
        return result
    raise ValueError(f"{path} has no literal datas list")


def verify_spec_entries(entries, required_assets=REQUIRED_UI_ASSETS) -> None:
    """Refuse a spec whose datas list could package personal/local state."""
    if not entries:
        raise ValueError("Mei.spec datas list is empty")
    seen_assets = False
    seen_web_support = False
    for source, destination in entries:
        for field in (source, destination):
            text = str(field).replace("\\", "/")
            if not text or ":" in text or text.startswith("/"):
                raise ValueError(f"Mei.spec datas path must be relative to the repository: {field!r}")
            parts = _normalized_parts(text)
            if any(part in PRIVATE_PATH_SEGMENTS for part in parts):
                raise ValueError(f"Mei.spec datas includes a private/local directory: {field!r}")
            name = parts[-1] if parts else ""
            if name in PRIVATE_FILE_NAMES or name.endswith(PRIVATE_SUFFIXES):
                raise ValueError(f"Mei.spec datas includes a private/local file: {field!r}")
        if _normalized_parts(source) == ["litebrowser", "ui", "assets"]:
            seen_assets = True
        if _normalized_parts(destination) == ["web_support"]:
            seen_web_support = True
    if not seen_assets:
        raise ValueError("Mei.spec datas is missing litebrowser/ui/assets")
    if not seen_web_support:
        raise ValueError("Mei.spec datas is missing the bundled web_support folder")


def verify_spec_clean(spec_path: str | os.PathLike[str] = "") -> list[tuple[str, str]]:
    entries = parse_spec_datas(spec_path)
    verify_spec_entries(entries)
    return entries


def verify_archive_names(names, required_assets=REQUIRED_UI_ASSETS) -> int:
    """Check a PyInstaller archive TOC for private files and required assets."""
    normalized = [str(name).replace("\\", "/") for name in names]
    for raw, name in zip(names, normalized):
        if not name or name.startswith("/") or ":" in name:
            raise ValueError(f"Release archive contains an absolute/unsafe path: {raw!r}")
        parts = [part.lower() for part in name.split("/") if part]
        if any(part in PRIVATE_PATH_SEGMENTS for part in parts):
            raise ValueError(f"Release archive contains a private/local path: {name!r}")
        last = parts[-1] if parts else ""
        if last in PRIVATE_FILE_NAMES or last.endswith(PRIVATE_SUFFIXES):
            raise ValueError(f"Release archive contains a private/local file: {name!r}")
    shipped_assets = {
        name.rsplit("/", 1)[-1]
        for name in normalized
        if "/litebrowser/ui/assets/" in "/" + name
    }
    missing = sorted(set(required_assets) - shipped_assets)
    if missing:
        raise ValueError("Release archive is missing UI assets: " + ", ".join(missing))
    if not any(name == "litebrowser/data/chain.json" for name in normalized):
        raise ValueError("Release archive is missing litebrowser/data/chain.json")
    for required in ("web_support/hub/index.html", "web_support/boitoan/index.html"):
        if not any(name == required for name in normalized):
            raise ValueError(f"Release archive is missing bundled site: {required}")
    return len(normalized)


def verify_exe_archive(exe_path: str | os.PathLike[str]) -> int:
    from PyInstaller.archive.readers import CArchiveReader

    path = Path(exe_path)
    if not path.is_file():
        raise FileNotFoundError(f"Release executable not found: {path}")
    reader = CArchiveReader(str(path))
    names = list(reader.toc.keys())
    return verify_archive_names(names)


def verify_web_support_folder(folder: str | os.PathLike[str] = "") -> dict[str, int]:
    """Verify the staged public sites folder matches the release whitelist."""
    from tools import sync_web_support

    path = Path(folder or (ROOT / "dist" / "web_support"))
    if not path.is_dir():
        raise FileNotFoundError(f"web_support folder not found: {path}")
    if path.is_symlink():
        raise ValueError("web_support release folder must not be a symlink")
    files = 0
    total = 0
    relative_names: set[str] = set()
    for root, dirs, names in os.walk(path, topdown=True, followlinks=False):
        for name in list(dirs):
            candidate = Path(root, name)
            if candidate.is_symlink():
                raise ValueError(f"web_support release bundle contains a symlink: {candidate}")
        dirs[:] = [name for name in dirs if not Path(root, name).is_symlink()]
        for name in names:
            candidate = Path(root, name)
            if candidate.is_symlink():
                raise ValueError(f"web_support release bundle contains a symlink: {candidate}")
            if not candidate.is_file():
                continue
            relative = candidate.relative_to(path).as_posix()
            if not sync_web_support.is_public_relative(relative):
                raise ValueError(f"web_support release bundle contains a non-public file: {relative}")
            relative_names.add(relative)
            files += 1
            total += candidate.stat().st_size
    if "hub/index.html" not in relative_names:
        raise ValueError("web_support release bundle is missing hub/index.html")
    return {"files": files, "bytes": total}


def verify_release_artifacts(
    dist_dir: str | os.PathLike[str] = "",
    exe_name: str = "",
) -> dict:
    dist = Path(dist_dir or (ROOT / "dist"))
    exe = dist / (exe_name or product.ASSET_NAME)
    if not exe.is_file():
        raise FileNotFoundError(f"Release executable not found: {exe}")
    update_service.verify_package(str(exe))
    archive_entries = verify_exe_archive(exe)
    web_files = verify_web_support_folder(dist / "web_support")
    return {
        "exe": str(exe),
        "exe_size": exe.stat().st_size,
        "exe_sha256": update_service.file_sha256(str(exe)),
        "archive_entries": archive_entries,
        "web_support_files": web_files["files"],
        "web_support_bytes": web_files["bytes"],
    }


def run_frozen_smoke(exe_path: str | os.PathLike[str], timeout: int = 180) -> str:
    """Run the frozen build against a throwaway data root and require health."""
    exe = Path(exe_path).resolve()
    with tempfile.TemporaryDirectory(prefix="mei-release-smoke-", ignore_cleanup_errors=True) as tmp:
        marker = Path(tmp) / "ready.txt"
        env = os.environ.copy()
        env.update(
            {
                "QT_QPA_PLATFORM": "offscreen",
                "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu --disable-software-rasterizer",
                "LITEBROWSER_DATA_DIR": str(Path(tmp) / "data"),
                "MEI_SMOKE_MARKER": str(marker),
                "PYTHONIOENCODING": "utf-8",
            }
        )
        try:
            proc = subprocess.run(
                [str(exe), "--smoke-test"],
                cwd=str(exe.parent),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"Frozen smoke test did not exit within {timeout} seconds") from exc
        if proc.returncode != 0:
            detail = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[-1200:]
            raise RuntimeError(f"Frozen smoke test exited {proc.returncode}: {detail}")
        if not marker.is_file():
            raise RuntimeError("Frozen smoke test never wrote its ready marker")
        result = marker.read_text(encoding="utf-8").strip()
        expected = f"ok {product.APP_VERSION}"
        if result != expected:
            raise RuntimeError(f"Frozen smoke marker {result!r} != {expected!r}")
        return result


def _run_build_step(command: list[str], cwd: Path) -> None:
    proc = subprocess.run(command, cwd=str(cwd))
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(command[:3])} failed with exit code {proc.returncode}")


def build_release(
    repo_root: str | os.PathLike[str] = "",
    dist_dir: str | os.PathLike[str] = "",
    work_dir: str | os.PathLike[str] = "",
    *,
    skip_smoke: bool = False,
    log=print,
) -> dict:
    """Build through Mei.spec, stage public sites, verify and smoke-test."""
    from tools import sync_web_support

    repo = Path(repo_root or ROOT).resolve()
    dist = Path(dist_dir or (repo / "dist")).resolve()
    work = Path(work_dir or (repo / "build" / "release")).resolve()
    spec = repo / "Mei.spec"
    entries = verify_spec_clean(spec)
    log(f"Release spec check: {len(entries)} public data entries")

    _run_build_step([sys.executable, str(repo / "tools" / "build_shared_assets.py")], repo)
    # Stage the public sites BEFORE PyInstaller: Mei.spec embeds dist/web_support
    # inside Mei.exe, so the shipped exe needs no sidecar folder next to it.
    dist.mkdir(parents=True, exist_ok=True)
    web_files, web_bytes = sync_web_support.sync(
        str(repo / "web_support"), str(dist / "web_support"), log=log
    )
    log(f"Public web_support staged: {web_files} files, {web_bytes / (1024 * 1024):.2f} MB")
    _run_build_step(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--distpath",
            str(dist),
            "--workpath",
            str(work),
            str(spec),
        ],
        repo,
    )
    facts = verify_release_artifacts(dist)
    if not skip_smoke:
        marker = run_frozen_smoke(dist / product.ASSET_NAME)
        log(f"Frozen smoke test: {marker}")
        facts["smoke"] = marker
    else:
        facts["smoke"] = "skipped"
    return facts


def _print_summary(facts: dict) -> None:
    print(f"Release verified: {facts['exe']}")
    print(f"  size: {facts['exe_size'] / (1024 * 1024):.1f} MB")
    print(f"  sha256: {facts['exe_sha256']}")
    print(f"  archive entries: {facts['archive_entries']}")
    print(
        "  web_support: "
        f"{facts['web_support_files']} files, "
        f"{facts['web_support_bytes'] / (1024 * 1024):.2f} MB"
    )
    print(f"  frozen smoke: {facts.get('smoke', 'not run')}")
    print("Ship dist/Mei.exe (public sites are embedded; optionally build installer.iss).")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-smoke", action="store_true", help="Do not launch the frozen executable")
    parser.add_argument("--verify-only", action="store_true", help="Verify existing dist artifacts only")
    parser.add_argument("--dist", default="", help="Output directory (default: dist)")
    parser.add_argument("--work", default="", help="PyInstaller work directory (default: build/release)")
    args = parser.parse_args(argv)
    try:
        if args.verify_only:
            facts = verify_release_artifacts(args.dist or ROOT / "dist")
            if not args.skip_smoke:
                facts["smoke"] = run_frozen_smoke(Path(args.dist or ROOT / "dist") / product.ASSET_NAME)
        else:
            facts = build_release(
                dist_dir=args.dist,
                work_dir=args.work,
                skip_smoke=args.skip_smoke,
            )
    except (OSError, ValueError, RuntimeError, FileNotFoundError) as exc:
        print(f"Release build failed: {exc}", file=sys.stderr)
        return 1
    _print_summary(facts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
