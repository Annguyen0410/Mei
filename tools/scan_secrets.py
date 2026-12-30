"""Scan public repository files for committed secrets and key material.

This is a release-hygiene guard, not a replacement for history scanning. It
walks files that already exist in git's working view (tracked + untracked,
ignored build/dist/profile folders excluded), matches high-confidence secret
patterns, and writes a JSON report. Any non-placeholder finding exits non-zero.

Run:
    python tools/scan_secrets.py --out docs/reports/secret-scan.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "build",
    "dist",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "BrowserData",
    "Recovery",
}

DANGEROUS_NAMES = re.compile(
    r"(^\.env(\.|$)|^id_(rsa|dsa|ecdsa|ed25519)$|\.(pem|key|pfx|p12|ppk)$|"
    r"^secrets\.dat$|^proxy_config\.json$|update[_-]?signing[_-]?key.*\.txt$)",
    re.IGNORECASE,
)

# High-confidence credential shapes. Placeholder values are filtered below so
# documentation examples and test fixtures do not create noise.
RULES = [
    ("private_key_block", re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{12,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("openai_like_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    (
        "assigned_signing_secret",
        re.compile(
            r"(?:MEI_UPDATE_SIGNING_KEY|AZURE_CLIENT_SECRET|MEI_SIGNING_PFX_PASSWORD)"
            r"\s*[:=]\s*['\"]?([A-Za-z0-9+/=_-]{24,})"
        ),
    ),
]

PLACEHOLDER_HINTS = (
    "abcdefghijklmnopqrstuv",
    "example",
    "dummy",
    "fake",
    "placeholder",
    "redacted",
    "your-",
    "your_",
    "<",
    "...",
    "xxxx",
    "0000",
    "not-a-",
    "not_a_",
    "sample",
    "test-",
    "test_",
    "testing",
)


def _candidate_paths(root: str) -> list[str]:
    """Tracked plus untracked-not-ignored files, falling back to a walk."""
    try:
        proc = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=root,
            capture_output=True,
            check=True,
            timeout=60,
        )
        entries = [name for name in proc.stdout.decode("utf-8", "replace").split("\0") if name]
        return sorted(set(entries))
    except (OSError, subprocess.SubprocessError):
        found = []
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            for name in files:
                rel = os.path.relpath(os.path.join(base, name), root).replace("\\", "/")
                found.append(rel)
        return sorted(found)


def _is_placeholder(line: str, match_text: str) -> bool:
    lowered_line = line.lower()
    lowered_match = match_text.lower()
    for hint in PLACEHOLDER_HINTS:
        if hint in lowered_line or hint in lowered_match:
            return True
    stripped = re.sub(r"[^A-Za-z0-9]", "", match_text)
    return bool(stripped) and (len(set(stripped)) <= 2)


def scan(root: str = ROOT) -> dict:
    root = os.path.abspath(root)
    findings: list[dict] = []
    skipped_placeholders = 0
    files_scanned = 0
    bytes_scanned = 0

    for rel in _candidate_paths(root):
        parts = rel.split("/")
        if any(part in SKIP_DIRS for part in parts[:-1]):
            continue
        full = os.path.join(root, rel.replace("/", os.sep))
        if not os.path.isfile(full):
            continue
        if DANGEROUS_NAMES.search(parts[-1]):
            findings.append(
                {
                    "path": rel,
                    "line": 0,
                    "rule": "dangerous_filename",
                    "excerpt": parts[-1],
                }
            )
            continue
        try:
            size = os.path.getsize(full)
        except OSError:
            continue
        if size > 5 * 1024 * 1024:
            continue
        try:
            with open(full, "rb") as handle:
                raw = handle.read()
        except OSError:
            continue
        if b"\x00" in raw[:4096]:
            continue
        text = raw.decode("utf-8", "replace")
        files_scanned += 1
        bytes_scanned += len(raw)
        for line_no, line in enumerate(text.splitlines(), start=1):
            for rule, pattern in RULES:
                for match in pattern.finditer(line):
                    matched = match.group(0)
                    if _is_placeholder(line, matched):
                        skipped_placeholders += 1
                        continue
                    findings.append(
                        {
                            "path": rel,
                            "line": line_no,
                            "rule": rule,
                            "excerpt": line.strip()[:160],
                        }
                    )

    return {
        "tool": "tools/scan_secrets.py",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope": "git tracked + untracked non-ignored public files (excludes .git/build/dist/profiles)",
        "files_scanned": files_scanned,
        "bytes_scanned": bytes_scanned,
        "rules": [name for name, _ in RULES] + ["dangerous_filename"],
        "placeholder_matches_skipped": skipped_placeholders,
        "findings": findings,
        "ok": not findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=ROOT)
    parser.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "secret-scan.json"))
    args = parser.parse_args(argv)
    report = scan(args.root)
    out_path = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    status = "ok" if report["ok"] else f"{len(report['findings'])} finding(s)"
    print(
        f"secret scan: {status}; files={report['files_scanned']} "
        f"bytes={report['bytes_scanned']} placeholders_skipped={report['placeholder_matches_skipped']}"
    )
    for finding in report["findings"][:20]:
        print(f"  {finding['path']}:{finding['line']} [{finding['rule']}] {finding['excerpt']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
