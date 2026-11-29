#!/usr/bin/env python3
"""Fail when a tracked file looks like it contains a live credential.

The scan is intentionally conservative: it looks for well-known token shapes
and for high-signal assignments (``api_key = ...``) while ignoring obvious
placeholders. It is dependency-free so it can run in the pre-commit hook and in
CI without installing a secret-scanning service.

Run ``python scripts/check_secrets.py`` from the repository root.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

MAX_BYTES = 2 * 1024 * 1024
# Vendored third-party source contains credential *field names*, not values.
SKIP_PREFIXES = ("TradingView-API/", "tradingview-bridge/node_modules/")
SKIP_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz",
    ".woff", ".woff2", ".ttf", ".eot", ".mp4", ".sqlite3", ".pyc",
}
PLACEHOLDERS = (
    "example", "placeholder", "changeme", "change-me", "your-", "your_",
    "dummy", "sample", "redacted", "not-a-real", "xxxx", "<", "${",
)

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("OpenAI key", re.compile(r"\bsk-[A-Za-z0-9]{32,}\b")),
    ("Stripe key", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b")),
    (
        "credential assignment",
        re.compile(
            r"(?i)\b(?:api[_-]?key|secret|client[_-]?secret|access[_-]?token|"
            r"auth[_-]?token|password|passwd)\b\s*[:=]\s*[\"']?([A-Za-z0-9_\-./+=]{16,})"
        ),
    ),
)


def _git(root: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return completed.stdout.decode("utf-8", "surrogateescape")


def tracked_files(root: Path) -> list[str]:
    return [item for item in _git(root, "ls-files", "-z").split("\0") if item]


def _is_placeholder(value: str) -> bool:
    lowered = value.lower()
    return any(marker in lowered for marker in PLACEHOLDERS)


def scan_text(path: str, text: str) -> list[str]:
    findings: list[str] = []
    for line_number, line in enumerate(text.splitlines(), 1):
        for label, pattern in PATTERNS:
            match = pattern.search(line)
            if match is None:
                continue
            captured = match.group(1) if match.lastindex else match.group(0)
            if _is_placeholder(captured) or _is_placeholder(line):
                continue
            findings.append(f"{path}:{line_number}: possible {label}")
    return findings


def scan(root: Path) -> list[str]:
    findings: list[str] = []
    for relative in tracked_files(root):
        path = root / relative
        if relative.replace("\\", "/").startswith(SKIP_PREFIXES):
            continue
        if path.suffix.lower() in SKIP_SUFFIXES or not path.is_file():
            continue
        try:
            if path.stat().st_size > MAX_BYTES:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        findings.extend(scan_text(relative, text))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="Repository root.")
    parser.add_argument(
        "--staged",
        action="store_true",
        help="Accepted for hook compatibility; tracked files are always scanned.",
    )
    args = parser.parse_args(argv)
    findings = scan(Path(args.root).resolve())
    for finding in findings:
        print(f"[secret-guard] {finding}")
    if findings:
        print(f"[secret-guard] {len(findings)} potential secret(s) found", file=sys.stderr)
        return 1
    print("[secret-guard] no tracked credentials detected")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
