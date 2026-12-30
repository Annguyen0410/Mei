"""Long-run soak/stability probe for Mei (or any process tree).

Samples a process and all its children every ``--interval`` seconds for
``--seconds``: total RSS / private bytes, CPU percent, process count, renderer/
GPU child counts.  The report is written as JSON with min/avg/max and a leak
slope estimate (MB/hour over the sampled window).  It does not claim stability
by itself; the evidence is the sampled series and max/leak numbers.

Usage (from the repository root)::

    python tools/soak_probe.py --pid 12345 --seconds 8h --interval 30
    python tools/soak_probe.py --exe dist/Mei.exe --seconds 60 --interval 5 --output soak.json
    python tools/soak_probe.py --exe dist/Mei.exe --arg=--url --arg=https://example.com --seconds 120

For a deterministic self-test of the sampler against this Python process::

    python tools/soak_probe.py --pid <pid> --seconds 2 --interval 1
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _parse_duration(text: str) -> float:
    raw = str(text or "").strip().lower()
    if not raw:
        return 0.0
    if raw.endswith("h"):
        return float(raw[:-1]) * 3600.0
    if raw.endswith("m"):
        return float(raw[:-1]) * 60.0
    if raw.endswith("s"):
        return float(raw[:-1])
    return float(raw)


def sample_tree(pid: int, psutil_module=None) -> dict:
    """Return one sample of ``pid`` and its descendants; empty if gone."""
    psutil = psutil_module or __import__("psutil")
    try:
        root = psutil.Process(pid)
        processes = [root] + root.children(recursive=True)
    except Exception:
        return {
            "pid": pid,
            "alive": False,
            "rss_mb": 0.0,
            "private_mb": 0.0,
            "cpu_percent": 0.0,
            "processes": 0,
            "gpu_processes": 0,
            "renderer_processes": 0,
        }
    rss = 0
    private = 0
    cpu = 0.0
    gpu = 0
    renderer = 0
    alive = 0
    for proc in processes:
        try:
            info = proc.memory_info()
            rss += int(getattr(info, "rss", 0) or 0)
            private += int(getattr(info, "private", getattr(info, "uss", 0)) or 0)
            cpu += float(proc.cpu_percent(interval=None) or 0.0)
            cmd = " ".join(proc.cmdline() or []).lower()
            if "--type=gpu-process" in cmd or "gpu-process" in cmd:
                gpu += 1
            if "--type=renderer" in cmd or "renderer" in cmd:
                renderer += 1
            alive += 1
        except Exception:
            continue
    return {
        "pid": pid,
        "alive": alive > 0,
        "rss_mb": round(rss / (1024 * 1024), 2),
        "private_mb": round(private / (1024 * 1024), 2),
        "cpu_percent": round(cpu, 2),
        "processes": alive,
        "gpu_processes": gpu,
        "renderer_processes": renderer,
    }


def summarize_samples(samples: list[dict]) -> dict:
    """Aggregate a sample series and estimate the RSS slope in MB/hour."""
    rows = [row for row in samples or [] if isinstance(row, dict) and row.get("alive", True)]
    if not rows:
        return {
            "samples": len(samples or []),
            "alive_samples": 0,
            "rss_min_mb": 0.0,
            "rss_avg_mb": 0.0,
            "rss_max_mb": 0.0,
            "cpu_avg_percent": 0.0,
            "processes_max": 0,
            "slope_mb_per_hour": 0.0,
        }
    rss_values = [float(row.get("rss_mb") or 0.0) for row in rows]
    cpu_values = [float(row.get("cpu_percent") or 0.0) for row in rows]
    slope = 0.0
    if len(rows) >= 2:
        times = [float(row.get("t") or 0.0) for row in rows]
        span_hours = (times[-1] - times[0]) / 3600.0
        if span_hours > 0:
            # Least-squares slope (not just first/last) in MB/hour.
            n = len(rows)
            mean_x = sum(times) / n
            mean_y = sum(rss_values) / n
            denom = sum((x - mean_x) ** 2 for x in times)
            if denom > 0:
                numerator = sum((x - mean_x) * (y - mean_y) for x, y in zip(times, rss_values))
                slope = numerator / denom * 3600.0
    return {
        "samples": len(samples or []),
        "alive_samples": len(rows),
        "rss_min_mb": round(min(rss_values), 2),
        "rss_avg_mb": round(sum(rss_values) / len(rss_values), 2),
        "rss_max_mb": round(max(rss_values), 2),
        "cpu_avg_percent": round(sum(cpu_values) / len(cpu_values), 2),
        "processes_max": max(int(row.get("processes") or 0) for row in rows),
        "gpu_processes_max": max(int(row.get("gpu_processes") or 0) for row in rows),
        "slope_mb_per_hour": round(slope, 2),
    }


def _terminate_tree(proc, psutil) -> None:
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
        children = proc.children(recursive=True)
    except Exception:
        children = []
    for child in children:
        try:
            child.terminate()
        except Exception:
            pass
    try:
        proc.terminate()
    except Exception:
        pass
    try:
        psutil.wait_procs(children + [proc], timeout=5)
    except Exception:
        pass
    for item in [proc, *children]:
        try:
            if item.is_running():
                item.kill()
        except Exception:
            pass


def run_probe(pid: int, seconds: float, interval: float = 5.0, psutil_module=None) -> dict:
    psutil = psutil_module or __import__("psutil")
    deadline = time.monotonic() + max(0.1, seconds)
    samples = []
    while True:
        sample = sample_tree(pid, psutil)
        sample["t"] = round(time.time(), 3)
        samples.append(sample)
        if not sample.get("alive") or time.monotonic() >= deadline:
            break
        time.sleep(min(interval, max(0.1, deadline - time.monotonic())))
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "pid": pid,
        "seconds": seconds,
        "interval": interval,
        "samples": samples,
        "summary": summarize_samples(samples),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, help="Existing process id to monitor")
    parser.add_argument("--exe", help="Executable to launch and monitor")
    parser.add_argument("--arg", action="append", default=[], help="Argument passed to --exe (repeatable)")
    parser.add_argument("--seconds", default="60", help="Duration (e.g. 60, 30m, 8h)")
    parser.add_argument("--interval", type=float, default=5.0, help="Sample interval in seconds")
    parser.add_argument("--output", help="Write JSON report here")
    args = parser.parse_args(argv)
    seconds = _parse_duration(args.seconds)
    if args.pid and args.exe:
        parser.error("use either --pid or --exe, not both")
    if not args.pid and not args.exe:
        parser.error("either --pid or --exe is required")
    psutil = __import__("psutil")
    proc = None
    pid = args.pid
    if args.exe:
        if not os.path.exists(args.exe):
            print(f"Executable not found: {args.exe}", file=sys.stderr)
            return 2
        proc = subprocess.Popen([args.exe, *args.arg], cwd=str(ROOT))
        pid = proc.pid
        print(f"Launched {args.exe} pid={pid}", flush=True)
    report = run_probe(int(pid), seconds, interval=args.interval, psutil_module=psutil)
    if proc is not None:
        _terminate_tree(proc, psutil)
        report["launched"] = args.exe
        report["args"] = list(args.arg)
    print(json.dumps(report["summary"], indent=2), flush=True)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {output}", flush=True)
    return 0 if report["summary"].get("alive_samples", 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
