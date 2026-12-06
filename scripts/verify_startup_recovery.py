"""Exercise a real launch and corrupted metadata recovery in a disposable checkout."""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TextIO

from bootstrap_environment import ROOT, discover_python, environment_python


def write_log(stream: TextIO, message: str) -> None:
    """Forward child logs even when a redirected stream has a legacy encoding."""
    encoding = getattr(stream, "encoding", None)
    if encoding:
        message = message.encode(encoding, errors="backslashreplace").decode(encoding)
    stream.write(message)
    stream.flush()


def free_ports() -> tuple[int, int]:
    with socket.socket() as api, socket.socket() as frontend:
        for server in (api, frontend):
            server.bind(("127.0.0.1", 0))
        return api.getsockname()[1], frontend.getsockname()[1]


def verify(root: Path, launcher: str, python_version: str | None) -> None:
    for name in ("scripts", "backend", "frontend"):
        shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns(
            "__pycache__", "node_modules*", "dist", "*.tsbuildinfo", "test-results", "coverage",
        ))
    for name in ("requirements.txt", ".env.example", "run.bat", "run.sh"):
        shutil.copy2(ROOT / name, root / name)
    data = root / "data"
    data.mkdir()
    financial = data / "financial-sentinel.sqlite3"
    with sqlite3.connect(financial) as connection:
        connection.execute("CREATE TABLE ledger (amount INTEGER)")
        connection.execute("INSERT INTO ledger VALUES (137)")
    financial_bytes = financial.read_bytes()
    environment = {**os.environ, "DATABASE_PATH": str(data / "startup.sqlite3"),
                   "BACKUP_ENABLED": "false", "BACKUP_AUTO_ENABLED": "false", "BACKUP_ON_STARTUP": "false",
                   "BACKUP_ON_SHUTDOWN": "false", "MARKET_STREAM_ENABLED": "false",
                   "PYTHONIOENCODING": "utf-8:backslashreplace", "PYTHONUTF8": "1"}
    if python_version:
        if f"{sys.version_info.major}.{sys.version_info.minor}" != python_version:
            raise RuntimeError(f"Expected Python {python_version}, got {sys.version.split()[0]}")
        environment["TRADELY_PYTHON"] = sys._base_executable
    api, ui = free_ports()

    def run(*arguments: str) -> str:
        command = (["cmd.exe", "/d", "/c", "run.bat"] if launcher == "bat" else ["bash", "run.sh"])
        output = subprocess.run([*command, *arguments, "--api-port", str(api), "--frontend-port", str(ui)],
                                cwd=root, env=environment, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=900, check=False)
        write_log(sys.stdout, output.stdout)
        write_log(sys.stderr, output.stderr)
        if output.returncode:
            raise RuntimeError(f"Launcher returned {output.returncode}")
        return output.stdout

    first = run("--smoke")
    if "hash verification" not in first or "Application ready" not in first:
        raise RuntimeError("Fresh installation did not run the hashed launcher path")
    venv = root / ".venv"
    location = subprocess.check_output([environment_python(venv), "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
                                       text=True).strip()
    site = Path(location).resolve()
    if not site.is_relative_to(venv.resolve()):
        raise RuntimeError("Corruption fixture resolved outside the disposable environment")
    record, = site.glob("websockets-*.dist-info/RECORD")
    record.unlink()
    recovery = run("--smoke")
    if "missing or empty RECORD" not in recovery or len(list(root.glob(".venv-backup-*"))) != 1:
        raise RuntimeError("Launcher did not detect and preserve the corrupted environment")
    healthy = run("--smoke")
    if healthy.count("installation skipped") != 2 or "Application ready" not in healthy:
        raise RuntimeError("Healthy repeat launch did not skip both installers")
    if financial.read_bytes() != financial_bytes:
        raise RuntimeError("The launcher modified the disposable financial database")
    if not (data / "startup.sqlite3").is_file():
        raise RuntimeError("The launcher did not initialize the designated startup database")
    print(f"PASS launcher={launcher}, interpreter={environment.get('TRADELY_PYTHON') or discover_python()}, "
          "three launches and financial preservation")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if reconfigure := getattr(stream, "reconfigure", None):
            try:
                reconfigure(encoding="utf-8", errors="backslashreplace")
            except (OSError, ValueError):
                pass  # write_log also handles non-reconfigurable streams.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", choices=("bat", "sh"), default="bat" if os.name == "nt" else "sh")
    parser.add_argument("--python-version", help="Require the invoking interpreter to have this major.minor version.")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="tradely-startup-", ignore_cleanup_errors=True) as directory:
        verify(Path(directory), args.launcher, args.python_version)


if __name__ == "__main__":
    main()
