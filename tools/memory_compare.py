"""Compare Mei's process-tree memory against installed Chrome/Edge on a URL.

Each browser is launched with an isolated throwaway profile (Chrome/Edge use
``--user-data-dir``, Mei uses ``LITEBROWSER_DATA_DIR``) plus ``--url``, given a
short warmup, then sampled through ``tools.soak_probe.sample_tree``.  Numbers are
working-set RSS summed over the browser's whole process tree on this machine;
they are not a scientific browser benchmark and vary by page, cache and OS.

Usage (from the repository root)::

    python tools/memory_compare.py --list
    python tools/memory_compare.py --url https://example.com --browsers mei,chrome,edge
    python tools/memory_compare.py --url https://en.wikipedia.org/wiki/Web_browser --output docs/reports/memory-compare.json

Only browser executables that actually exist are run; missing ones are listed as
``not installed`` instead of being faked.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import soak_probe  # noqa: E402

DEFAULT_URL = "https://example.com"

_WINDOWS_CANDIDATES = {
    "chrome": (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),
    ),
    "edge": (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ),
}


def discover_browsers(exists=None, extra_paths=None) -> dict:
    """Return ``{name: path-or-empty}`` for Mei, Chrome and Edge on this machine."""
    exists = exists or os.path.isfile
    extra = dict(extra_paths or {})
    found = {}
    if extra.get("mei"):
        found["mei"] = extra["mei"] if exists(extra["mei"]) else ""
    else:
        candidates = [str(ROOT / "dist" / "Mei.exe")]
        found["mei"] = next((path for path in candidates if exists(path)), "")
    for name in ("chrome", "edge"):
        if name in extra:
            found[name] = extra[name] if exists(extra[name]) else ""
            continue
        candidates = list(_WINDOWS_CANDIDATES.get(name, ()))
        which = shutil.which(name) or shutil.which(name + ".exe")
        if which and which not in candidates:
            candidates.append(which)
        found[name] = next((path for path in candidates if path and exists(path)), "")
    return found


def build_launch_plan(browser: str, path: str, url: str, temp_root: str) -> dict:
    """Build command + env + isolated data path for one browser launch."""
    if browser == "mei":
        data_dir = os.path.join(temp_root, "mei-data")
        os.makedirs(os.path.join(data_dir, "profiles", "Default"), exist_ok=True)
        with open(os.path.join(data_dir, "last_profile.txt"), "w", encoding="utf-8") as handle:
            handle.write("Default")
        env = dict(os.environ)
        env["LITEBROWSER_DATA_DIR"] = data_dir
        env["LITEBROWSER_UPDATE_METADATA_URL"] = ""
        if path and path.lower().endswith(".exe"):
            argv = [path, "--url", url]
        else:
            argv = [sys.executable, str(ROOT / "browser.py"), "--url", url]
        return {"argv": argv, "env": env, "data_dir": data_dir}
    profile_dir = os.path.join(temp_root, browser + "-profile")
    os.makedirs(profile_dir, exist_ok=True)
    env = dict(os.environ)
    argv = [
        path,
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--new-window",
        url,
    ]
    return {"argv": argv, "env": env, "data_dir": profile_dir}


def summarize_comparison(rows: list[dict]) -> dict:
    """Add a simple ranking and Mei-relative ratios to measured rows."""
    measured = [row for row in rows or [] if row.get("measured")]
    ranked = sorted(measured, key=lambda row: float(row.get("rss_avg_mb") or 0.0))
    mei_row = next((row for row in measured if row.get("browser") == "mei"), None)
    ratios = {}
    if mei_row and float(mei_row.get("rss_avg_mb") or 0.0) > 0:
        base = float(mei_row["rss_avg_mb"])
        for row in measured:
            ratios[row["browser"]] = round(float(row.get("rss_avg_mb") or 0.0) / base, 3)
    return {
        "measured": len(measured),
        "ranking_lowest_rss": [row["browser"] for row in ranked],
        "rss_avg_ratio_vs_mei": ratios,
        "rows": rows or [],
    }


def _stop_process(proc, psutil) -> None:
    if proc is None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=False,
            )
        except Exception:
            pass
    try:
        parent = psutil.Process(proc.pid)
        children = parent.children(recursive=True)
    except Exception:
        children = []
    for item in [*children, proc]:
        try:
            item.terminate() if hasattr(item, "terminate") else None
        except Exception:
            pass
    try:
        psutil.wait_procs(children, timeout=4)
    except Exception:
        pass
    try:
        proc.wait(timeout=8)
    except Exception:
        try:
            proc.kill()
            proc.wait(timeout=4)
        except Exception:
            pass
    try:
        if os.name == "nt":
            time.sleep(0.8)
    except Exception:
        pass


def measure_browser(browser: str, path: str, url: str, *, warmup: float, seconds: float, interval: float, psutil_module=None) -> dict:
    psutil = psutil_module or __import__("psutil")
    with tempfile.TemporaryDirectory(prefix=f"mei-bench-{browser}-", ignore_cleanup_errors=True) as temp_root:
        plan = build_launch_plan(browser, path, url, temp_root)
        try:
            proc = subprocess.Popen(plan["argv"], cwd=str(ROOT), env=plan["env"])
        except OSError as exc:
            return {"browser": browser, "path": path, "measured": False, "error": str(exc)}
        try:
            time.sleep(max(0.0, warmup))
            report = soak_probe.run_probe(
                proc.pid, max(0.5, seconds), interval=max(0.2, interval), psutil_module=psutil
            )
        finally:
            _stop_process(proc, psutil)
    summary = report["summary"]
    return {
        "browser": browser,
        "path": path,
        "measured": bool(summary.get("alive_samples")),
        "rss_min_mb": summary.get("rss_min_mb", 0.0),
        "rss_avg_mb": summary.get("rss_avg_mb", 0.0),
        "rss_max_mb": summary.get("rss_max_mb", 0.0),
        "processes_max": summary.get("processes_max", 0),
        "gpu_processes_max": summary.get("gpu_processes_max", 0),
        "slope_mb_per_hour": summary.get("slope_mb_per_hour", 0.0),
        "samples": len(report.get("samples", [])),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--browsers", default="mei,chrome,edge")
    parser.add_argument("--warmup", type=float, default=8.0, help="Seconds to wait before sampling")
    parser.add_argument("--seconds", type=float, default=15.0, help="Total sampling seconds")
    parser.add_argument("--interval", type=float, default=3.0)
    parser.add_argument("--output", help="Write JSON report here")
    parser.add_argument("--list", action="store_true", help="Show discovered browser paths and exit")
    args = parser.parse_args(argv)
    found = discover_browsers()
    if args.list:
        for name, path in found.items():
            print(f"{name}: {path or 'not installed'}")
        return 0
    names = [name.strip().lower() for name in args.browsers.split(",") if name.strip()]
    rows = []
    for name in names:
        path = found.get(name, "")
        if not path and name != "mei":
            print(f"{name}: not installed - skipped", flush=True)
            rows.append({"browser": name, "path": "", "measured": False, "error": "not installed"})
            continue
        print(f"Measuring {name} ({path or 'dev browser.py'}) ...", flush=True)
        rows.append(
            measure_browser(
                name,
                path if path else "python",
                args.url,
                warmup=args.warmup,
                seconds=args.seconds,
                interval=args.interval,
            )
        )
    comparison = summarize_comparison(rows)
    comparison["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    comparison["url"] = args.url
    print(json.dumps(comparison, indent=2), flush=True)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {output}", flush=True)
    return 0 if comparison["measured"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
