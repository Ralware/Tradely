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
import json
import re
import sys
from pathlib import Path

from check_backup_limits import MAX_ANY_FILE_BYTES
from git_index import changed_entries, entries, objects

PLACEHOLDERS = (
    "example", "placeholder", "changeme", "change-me", "your-", "your_",
    "dummy", "sample", "redacted", "not-a-real", "xxxx", "<", "${",
)

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("bearer credential", re.compile(r"(?i)\bbearer[ \t]+([\w./+=-]{24,})")),
    ("session cookie", re.compile(r"(?i)\b(?:sessionid|sessionid_sign|refresh_token)=([\w./%+=-]{16,})")),
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----")),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{60,})\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("OpenAI key", re.compile(r"\bsk-(?:(?:proj|svcacct)-)?[A-Za-z0-9_-]{32,}\b")),
    ("Google API key", re.compile(r"\bAIza[A-Za-z0-9_-]{35}\b")),
    ("Stripe key", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b")),
    (
        "credential assignment",
        re.compile(
            r"(?i)\b(?:[\w-]+[_-])?(?:api[_-]?key|secret|client[_-]?secret|access[_-]?token|"
            r"auth[_-]?token|password|passwd|tradingview[_-](?:session|signature))"
            r"\b[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9_\-./+=]{16,})"
        ),
    ),
)


def _is_placeholder(value: str) -> bool:
    lowered = value.lower()
    return lowered.startswith(PLACEHOLDERS)


def is_secret(path: str, line: str, match: re.Match[str]) -> bool:
    if not match.lastindex:
        return True
    value = match.group(1)
    if _is_placeholder(value):
        return False
    if (
        value == "unauthorized_user_token"
        and path.startswith("TradingView-API/TradingView-API-main/")
        and path.endswith(("/client/client.ts", "/client/client.js"))
    ):
        return False  # Upstream's public anonymous-access sentinel in retained Git history.
    if Path(path).suffix in {".py", ".js", ".ts", ".mjs", ".tsx"}:
        quoted = line[match.start(1) - 1] in {"'", '"'}
        if not quoted and re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+", value):
            return False  # Source expression referring to another variable.
    return True


def scan_text(path: str, text: str) -> list[str]:
    findings: list[str] = []
    for line_number, line in enumerate(text.splitlines(), 1):
        for label, pattern in PATTERNS:
            if any(is_secret(path, line, match) for match in pattern.finditer(line)):
                findings.append(f"{path!a}:{line_number}: possible {label}")
    return findings


def financial_content(data: bytes) -> str | None:
    if data.startswith((b"\x37\x7f\x06\x82", b"\x37\x7f\x06\x83", b"\xd9\xd5\x05\xf9\x20\xa1\x63\xd7")):
        return "SQLite journal signature"
    if data.startswith(b"SQLite format 3\0"):
        return "SQLite database signature"
    if data.startswith((b"\x1f\x8b", b"PK\x03\x04", b"7z\xbc\xaf\x27\x1c")):
        return "compressed archive signature"
    prefix = data[:4096].decode("utf-8-sig", errors="replace").splitlines()
    if prefix:
        columns = {field.strip(' "').lower() for field in re.split("[,;\t]", prefix[0])}
        if {"instrument_id", "quantity", "price"} <= columns and {"side", "intent", "trade_time"} & columns:
            return "financial ledger export columns"
    if data.lstrip().startswith((b"[", b"{")) and b'"quantity"' in data and b'"instrument_id"' in data:
        try:
            decoded = json.loads(data)
        except (ValueError, UnicodeError, RecursionError):
            decoded = None
        pending = [decoded]
        while pending:
            item = pending.pop()
            if isinstance(item, list):
                pending.extend(item)
            elif isinstance(item, dict):
                if {"instrument_id", "quantity", "price"} <= item.keys() and {"trade_time", "intent", "side"} & item.keys():
                    return "financial transaction export"
                pending.extend(item.values())
    if data.lstrip().startswith(b"{") and b'"watchlist"' in data and (
        b'"transactions"' in data or b'"holding_transactions"' in data
    ):
        try:
            package = json.loads(data)
        except (ValueError, UnicodeError, RecursionError):
            return None
        if isinstance(package, dict):
            tables = package.get("data", package.get("tables", package))
            if isinstance(tables, dict) and "watchlist" in tables and (
                "transactions" in tables or "holding_transactions" in tables
            ):
                return "financial backup structure"
    return None


def scan(root: Path, revisions: str | None = None) -> list[str]:
    findings: list[str] = []
    source = changed_entries(root, revisions) if revisions else entries(root)
    staged = [(path, oid) for path, mode, oid in source if mode != "160000"]
    sizes = objects(root, (oid for _, oid in staged), content=False)
    eligible = [(path, oid) for (path, oid), size in zip(staged, sizes, strict=True) if size <= MAX_ANY_FILE_BYTES]
    blobs = objects(root, (oid for _, oid in eligible), content=True)
    for (relative, _), blob in zip(eligible, blobs, strict=True):
        if reason := financial_content(blob):
            findings.append(f"{relative!a}: {reason}")
        if blob.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = blob.decode("utf-16", errors="replace")
        else:
            text = blob.decode("utf-8-sig", errors="replace")
        findings.extend(scan_text(relative, text))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="Repository root.")
    parser.add_argument("--range", dest="revisions", help="Scan content introduced by every commit in a Git range.")
    parser.add_argument(
        "--staged",
        action="store_true",
        help="Accepted for hook compatibility; Git index blobs are always scanned.",
    )
    args = parser.parse_args(argv)
    findings = scan(Path(args.root).resolve(), args.revisions)
    for finding in findings:
        print(f"[secret-guard] {finding}")
    if findings:
        print(f"[secret-guard] {len(findings)} potential secret(s) found", file=sys.stderr)
        return 1
    print("[secret-guard] no tracked credentials detected")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
