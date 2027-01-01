#!/usr/bin/env python3
"""Reject financial backups and unsafe files before they enter Git history.

Run manually with ``python scripts/check_backup_limits.py`` or automatically via
the pre-commit hook in ``.githooks/pre-commit``.

The check operates on the Git index, i.e. exactly what the next commit would
contain.  It enforces:

* no tracked file under ``backups/`` and no ``*.json.gz`` backup anywhere
* no single tracked file above 5 MiB
* no secrets, SQLite databases/WAL/SHM, node_modules, bundles or research data

Financial backups stay on the owner's machine.  Git is not a backup target.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from git_index import changed_entries, entries, git_output, objects

MIB = 1024 * 1024
MAX_TOTAL_BACKUP_BYTES = 100 * MIB
WARN_TOTAL_BACKUP_BYTES = 75 * MIB
MAX_SINGLE_BACKUP_BYTES = 90 * MIB
MAX_ANY_FILE_BYTES = 5 * MIB
BACKUP_PREFIX = "backups/portable/"
BACKUP_SUFFIX = ".json.gz"


@dataclass
class Report:
    backup_files: list[tuple[str, int]] = field(default_factory=list)
    forbidden: list[tuple[str, str]] = field(default_factory=list)
    oversized: list[tuple[str, int]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def backup_total(self) -> int:
        return sum(size for _, size in self.backup_files)

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "backup_total_bytes": self.backup_total,
            "backup_total_mib": round(self.backup_total / MIB, 2),
            "backup_files": [
                {"path": path, "bytes": size} for path, size in self.backup_files
            ],
            "forbidden": [
                {"path": path, "reason": reason} for path, reason in self.forbidden
            ],
            "oversized": [
                {"path": path, "bytes": size} for path, size in self.oversized
            ],
            "warnings": self.warnings,
            "errors": self.errors,
        }


def forbidden_reason(path: str) -> str | None:
    normalized = path.replace("\\", "/").casefold()
    *parents, name = normalized.split("/")
    if name.endswith((".csv", ".tsv", ".xls", ".xlsx", ".xlsm", ".ods", ".ndjson", ".ipynb",
                      ".crt", ".cer", ".der", ".kdbx", ".dmp", ".bin", ".exe", ".dll", ".pdf",
                      ".zst", ".lz4", ".br", ".cab", ".trace", ".pcap", ".pcapng", ".tsbuildinfo")):
        return "export, credential or opaque file"
    if name == ".gitmodules" or {".git", ".idea", ".vscode", ".mypy_cache", ".ruff_cache"} & set(parents):
        return "nested repository or local tooling"
    if name.endswith(".json") and normalized not in {
        "frontend/package.json", "frontend/package-lock.json", "frontend/public/manus-routes.json",
        "frontend/tsconfig.json", "frontend/tsconfig.app.json", "frontend/tsconfig.node.json",
        "frontend/src/indicators/indicatorschema.generated.json",
    }:
        return "unreviewed JSON, possible state export"
    if ({"screenshots", ".screenshots", "captures", "browser-state", "browser-profile", "chrome-profile",
         "playwright-report", "test-results", "local storage", "session storage", "indexeddb", "profiles",
         "default", "network", "sessions", "extension state", ".playwright"} & set(parents)
            or any(part.startswith("profile ") or part.endswith("_files") for part in parents)
            or name in {"cookies", "login data", "web data", "preferences", "local state", "history",
                        "key4.db", "logins.json", "cookies.json", "tokens.json", "auth.json", "session.json"}
            or re.match(r"(cookies|login data|web data|history)-", name)
            or name.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp", ".webm",
                              ".mp4", ".mhtml", ".mht", ".webarchive", ".warc", ".ldb", ".jsonlz4"))
            or (name.endswith((".htm", ".html", ".xhtml")) and normalized not in {
                "frontend/index.html", "frontend/preferences.html"})):
        return "private browser capture or profile"
    if normalized.startswith("frontend/dist/"):
        return "generated frontend build"
    if {"tradingview ui extraction", "tradingview chart capture"} & set(parents):
        return "private browser capture"
    if (name != ".env.example" and re.search(r"\.env(?:\.|$)", name)) or name == ".envrc":
        return "environment file may contain secrets"
    if (normalized.startswith("data/") and normalized != "data/.gitkeep"
            or {"private_reports", "portfolio_exports", "trading view source files", ".auth", "user data"} & set(parents)
            or any(part.endswith((".studies", ".experiments")) for part in parents)
            or name.endswith((".har", ".sql", ".dump", ".local.json", ".private.json", ".log"))
            or ".log." in name or re.fullmatch(r"(?:storage[_-]?state|local[_-]?storage|session[_-]?storage)(?:[._-].+)?\.json", name)
            or name.startswith("secrets.") or name == "cookies.txt"
            or re.search(r"(?:portfolio|transactions?|holdings?|ledger)[_-]?(?:export|history)?\d*\.(?:csv|tsv|xlsx)", name)):
        return "private configuration, financial export or captured application state"
    if name.endswith((".pem", ".key", ".pfx", ".p12", ".jks")) or name in {
        ".npmrc", ".pypirc", ".netrc", "credentials.json", "id_rsa", "id_ed25519",
    }:
        return "credential or private key file"
    if {"backups", "local_backups", "portable_backups"} & set(parents) or name.endswith(".json.gz"):
        return "financial backup must never be committed"
    if {"node_modules", ".work", ".manus", ".venv", "__pycache__"} & set(parents) or any(
        part.startswith((".pytest-", ".pytest_cache")) for part in parents
    ):
        return "generated dependency/work directory"
    if re.search(r"\.(?:db\d*|sqlite\d*|s3db|sl3|db3)(?:$|[.\-])", name):
        return "SQLite database or journal file"
    if name.endswith((".zip", ".bundle", ".7z", ".rar", ".tar", ".tgz", ".gz", ".xz", ".bz2")):
        return "archive or bundle"
    if name.startswith("tmp_") and name.endswith(".py"):
        return "generated one-off script"
    if (name.endswith((".parquet", ".feather", ".jsonl", ".research-bundle"))
            or "exports" in parents
            or ("research" in parents and (name.endswith(".csv") or {"results", "data", "checkpoints"} & set(parents)))):
        return "large research dataset"
    if name.endswith((".tmp", ".bak", ".backup", "~", ".swp", ".part")):
        return "temporary or backup artifact"
    return None


def check(root: Path, files: Iterable[str] | None = None, *, revisions: str | None = None) -> Report:
    report = Report()
    allowed = None if files is None else set(files)
    source = changed_entries(root, revisions) if revisions else entries(root)
    staged = []
    for path, mode, oid in source:
        if mode not in {"100644", "100755"}:
            report.errors.append("Links and submodules are prohibited")
        elif allowed is None or path in allowed:
            staged.append((path, oid))
    if not staged:
        return report
    sizes = objects(root, (oid for _, oid in staged), content=False)
    for (path, _), size in zip(staged, sizes, strict=True):
        normalized = path.replace("\\", "/")
        if normalized.startswith(BACKUP_PREFIX) and normalized.endswith(BACKUP_SUFFIX):
            report.backup_files.append((normalized, size))
            if size > MAX_SINGLE_BACKUP_BYTES:
                report.oversized.append((normalized, size))
                report.errors.append(
                    f"{normalized} is {size} bytes; single backup limit is "
                    f"{MAX_SINGLE_BACKUP_BYTES} bytes"
                )
        if size > MAX_ANY_FILE_BYTES:
            report.oversized.append((normalized, size))
            report.errors.append(
                f"{normalized} is {size} bytes; no tracked file may exceed "
                f"{MAX_ANY_FILE_BYTES} bytes"
            )
        reason = forbidden_reason(normalized)
        if reason is not None:
            report.forbidden.append((normalized, reason))
            report.errors.append(f"{normalized}: {reason}")

    total = report.backup_total
    if total > MAX_TOTAL_BACKUP_BYTES:
        report.errors.append(
            f"tracked portable backups total {total} bytes; hard limit is "
            f"{MAX_TOTAL_BACKUP_BYTES} bytes"
        )
    elif total >= WARN_TOTAL_BACKUP_BYTES:
        report.warnings.append(
            f"tracked portable backups total {total} bytes, above the "
            f"{WARN_TOTAL_BACKUP_BYTES}-byte warning threshold"
        )
    return report


def print_report(report: Report) -> None:
    print(
        f"[backup-guard] portable backups: {len(report.backup_files)} file(s), "
        f"{report.backup_total} bytes ({report.backup_total / MIB:.2f} MiB) "
        f"of {MAX_TOTAL_BACKUP_BYTES // MIB} MiB"
    )
    for path, size in report.backup_files:
        print(f"  {size:>12,}  {path}")
    for warning in report.warnings:
        print(f"[backup-guard] WARNING: {warning}")
    for path, reason in report.forbidden:
        print(f"[backup-guard] FORBIDDEN: {path} ({reason})")
    for error in report.errors:
        if "forbidden" not in error.lower():
            print(f"[backup-guard] ERROR: {error}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        default=".",
        help="Repository root (defaults to the current directory).",
    )
    parser.add_argument(
        "--json", action="store_true", help="Emit machine-readable JSON."
    )
    parser.add_argument(
        "--staged",
        action="store_true",
        help="Accepted for hook compatibility; the Git index is always checked.",
    )
    parser.add_argument("--history", action="store_true", help="List prohibited paths in reachable history.")
    parser.add_argument("--range", dest="revisions", help="Scan paths and sizes introduced by every commit in a Git range.")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    if args.history:
        paths = git_output(root, "log", "--all", "--name-only", "--format=", "-z")
        findings = {
            (path, reason) for path in paths.decode("utf-8", "surrogateescape").split("\0")
            if (reason := forbidden_reason(path))
        }
        grouped: dict[str, int] = {}
        for path, reason in sorted(findings):
            grouped[reason] = grouped.get(reason, 0) + 1
            if not reason.startswith("generated"):
                print(f"[backup-guard] HISTORY {path!a}: {reason}")
        print(json.dumps(grouped, sort_keys=True))
        return int(bool(findings))
    report = check(root, revisions=args.revisions)
    if args.json:
        print(json.dumps(report.as_dict(), indent=2))
    else:
        print_report(report)
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
