"""Repeatable local performance baseline for Mei's hot pure-Python paths.

This is deliberately *not* a "Mei is faster than Chrome" marketing benchmark.
It measures the code paths Mei owns and can regress: profile pref reads/writes,
adblock filter compilation and cosmetic CSS lookup, extension manifest parsing,
hibernation policy decisions, and cold import time of the ``litebrowser``
package.  The Chromium renderer itself is benchmarked by loading real sites in
a profile, which this offline tool does not do.

Usage (from the repository root)::

    python tools/benchmark_suite.py
    python tools/benchmark_suite.py --output docs/reports/benchmark.json
    python tools/benchmark_suite.py --quick

Every number is wall-clock on the current machine; run it twice and compare
the same machine rather than across machines.  Nothing here makes a network
request or reads a real profile.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _timed(callable_, repeats=1):
    start = time.perf_counter()
    result = None
    for _ in range(repeats):
        result = callable_()
    elapsed = time.perf_counter() - start
    return elapsed, result


def _cold_import_ms():
    code = (
        "import sys, time; sys.path.insert(0, sys.argv[1]);"
        "t = time.perf_counter(); import litebrowser;"
        "print(round((time.perf_counter() - t) * 1000, 2))"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code, str(ROOT)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )
    if completed.returncode != 0:
        return None
    try:
        return float(completed.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


def run(quick: bool = False) -> dict:
    import litebrowser  # noqa: F401  activates the Qt compatibility shim
    from litebrowser.browser import adblock, hibernation_policy
    from litebrowser.core import prefs
    from litebrowser.services import extension_runtime

    scale = 0.25 if quick else 1.0
    report = {
        "engine": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
        "measurements": {},
    }
    measurements = report["measurements"]

    cold_ms = _cold_import_ms()
    if cold_ms is not None:
        measurements["cold_import_litebrowser_ms"] = cold_ms

    rss = hibernation_policy.current_process_rss_mb()
    if rss is not None:
        measurements["process_rss_mb"] = round(rss, 1)

    with tempfile.TemporaryDirectory(prefix="mei-bench-") as temp:
        base = prefs.ensure_profile_layout(os.path.join(temp, "profile"))
        prefs.set_auto_theme(base, False)

        writes = max(2, int(50 * scale))
        elapsed, _ = _timed(lambda: prefs.save_pref(base, "bench_counter", time.time()), writes)
        measurements["prefs_save_ms_per_call"] = round(elapsed / writes * 1000, 3)

        reads = max(10, int(500 * scale))
        elapsed, _ = _timed(lambda: prefs.get_web_spellcheck_enabled(base), reads)
        measurements["prefs_read_ms_per_call"] = round(elapsed / reads * 1000, 4)

        rules_path = os.path.join(base, "bench-filters.txt")
        domain_count = max(200, int(5000 * scale))
        cosmetic_count = max(100, int(2000 * scale))
        lines = []
        for index in range(domain_count):
            lines.append(f"||ads{index}.example.com^")
        for index in range(cosmetic_count):
            lines.append(f"example.com##.ad-slot-{index}")
        with open(rules_path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")

        compile_repeats = 3 if quick else 5
        elapsed, compiled = _timed(lambda: adblock._load_filter_compiled(rules_path), compile_repeats)
        measurements["adblock_compile_ms_for_rules"] = round(elapsed / compile_repeats * 1000, 2)
        measurements["adblock_rules_in_file"] = domain_count + cosmetic_count
        measurements["adblock_compiled_domains"] = len(compiled[0])

        elapsed, cosmetic_rules = _timed(lambda: adblock._load_cosmetic_rules(rules_path), compile_repeats)
        measurements["cosmetic_load_ms_for_rules"] = round(elapsed / compile_repeats * 1000, 2)
        measurements["cosmetic_rules_loaded"] = len(cosmetic_rules)

        lookups = max(50, int(500 * scale))
        elapsed, css = _timed(
            lambda: adblock.cosmetic_css_for_url(cosmetic_rules, "https://example.com/page"),
            lookups,
        )
        measurements["cosmetic_lookup_ms_per_call"] = round(elapsed / lookups * 1000, 4)
        measurements["cosmetic_lookup_css_chars"] = len(css or "")

        manifest = {
            "manifest_version": 3,
            "name": "Benchmark Extension",
            "version": "1.0.0",
            "action": {"default_popup": "popup.html"},
            "content_scripts": [
                {
                    "matches": ["https://example.com/*"],
                    "js": ["content.js"],
                    "run_at": "document_idle",
                }
            ],
            "permissions": ["storage"],
        }
        parses = max(50, int(1000 * scale))
        elapsed, _ = _timed(lambda: extension_runtime.parse_manifest(manifest), parses)
        measurements["manifest_parse_ms_per_call"] = round(elapsed / parses * 1000, 4)

        decisions = max(1000, int(20000 * scale))
        elapsed, _ = _timed(
            lambda: hibernation_policy.adaptive_live_tab_limit(6, rss_mb=700.0),
            decisions,
        )
        measurements["hibernation_policy_ms_per_call"] = round(elapsed / decisions * 1000, 5)

    return report


def format_report(report: dict) -> str:
    lines = ["Mei offline benchmark baseline", "=" * 30]
    engine = report.get("engine", {})
    lines.append(
        "Environment: Python %s | %s | %s"
        % (engine.get("python", "?"), engine.get("platform", "?"), engine.get("machine", "?"))
    )
    for key, value in report.get("measurements", {}).items():
        lines.append(f"  {key}: {value}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", help="Write the JSON report to this path")
    parser.add_argument("--quick", action="store_true", help="Run a smaller baseline")
    args = parser.parse_args(argv)
    report = run(quick=args.quick)
    print(format_report(report), flush=True)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {output}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
