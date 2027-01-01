"""Validate and recover the local environments used by both Tradely launchers."""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import importlib.metadata
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
SUPPORTED = ((3, 12), (3, 13), (3, 14), (3, 11))
RUNTIME_IMPORTS = (
    "fastapi", "uvicorn", "pydantic_settings", "httpx", "numpy", "pandas",
    "exchange_calendars", "yfinance", "websockets.asyncio.client",
)
STATE = ".tradely-dependency-state.json"


class BootstrapError(RuntimeError):
    """A prerequisite, validation or installation step failed."""


def stage(message: str) -> None:
    print(f"[Tradely] {message}", flush=True)


def command(args, *, cwd: Path | None = None, timeout: float = 45) -> subprocess.CompletedProcess:
    try:
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        return subprocess.run([str(part) for part in args], cwd=cwd, timeout=timeout, check=False,
                              text=True, encoding="utf-8", errors="replace", capture_output=True, **options)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BootstrapError(f"{Path(args[0]).name} could not run ({exc})") from exc


def result_detail(result: subprocess.CompletedProcess) -> str:
    output = (result.stderr + "\n" + result.stdout).strip()
    return "\n".join(output.splitlines()[-14:]) if output else f"exit code {result.returncode}"


def read_state(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(path: Path, state: dict) -> None:
    temporary = path.with_name(path.name + f".{uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def digest(path: Path) -> str:
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def now() -> str:
    return datetime.now(UTC).isoformat()


@contextmanager
def startup_lock(root: Path):
    """OS ownership releases the lock on process exit, including interrupted installs."""
    path = root / ".tradely-startup.lock"
    with path.open("a+b") as handle:
        if path.stat().st_size == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise BootstrapError("Another Tradely launcher is checking this checkout. Wait for it to finish.") from exc
        yield


def discover_python() -> Path:
    explicit = os.environ.get("TRADELY_PYTHON")
    if explicit:
        candidate = Path(explicit).resolve()
        result = command([candidate, "-I", "-c", "import sys; print('%d.%d' % sys.version_info[:2])"])
        if result.returncode or result.stdout.strip() not in {f"{major}.{minor}" for major, minor in SUPPORTED}:
            raise BootstrapError(f"TRADELY_PYTHON does not point to a supported Python interpreter: {candidate}")
        return candidate
    registered = []
    if os.name == "nt" and shutil.which("py"):
        listing = command(["py", "-0p"])
        registered = [Path(match.group(1)) for line in listing.stdout.splitlines()
                      if (match := re.search(r"\s([A-Za-z]:[\\/].+?\.exe)\s*$", line))]
    for major, minor in SUPPORTED:
        candidates = [shutil.which(f"python{major}.{minor}"), *registered, sys._base_executable]
        for candidate in dict.fromkeys(candidates):
            if not candidate or not Path(candidate).is_file():
                continue
            result = command([candidate, "-I", "-c", "import sys; print('%d.%d' % sys.version_info[:2])"])
            if result.returncode == 0 and result.stdout.strip() == f"{major}.{minor}":
                return Path(candidate)
    raise BootstrapError("No supported Python interpreter was found. Install Python 3.12 (preferred) or 3.11–3.14.")


def environment_python(environment: Path) -> Path:
    return environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _locked_versions(requirements: Path) -> dict[str, str]:
    from pip._vendor.packaging.requirements import Requirement
    from pip._vendor.packaging.utils import canonicalize_name

    output = {}
    for line in requirements.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith((" ", "\t", "#")):
            continue
        requirement = Requirement(line.removesuffix("\\").strip())
        if requirement.marker and not requirement.marker.evaluate():
            continue
        pins = list(requirement.specifier)
        if len(pins) != 1 or pins[0].operator != "==" or "*" in pins[0].version:
            raise BootstrapError(f"Requirements entry {requirement.name} is not pinned")
        output[canonicalize_name(requirement.name)] = pins[0].version
    return output


def inspect_environment(environment: Path, requirements: Path) -> dict:
    """Run in the candidate interpreter so metadata and native imports are actually tested."""
    from pip._vendor.packaging.utils import canonicalize_name

    if sys.version_info[:2] not in SUPPORTED:
        raise BootstrapError(f"Unsupported Python {platform.python_version()}")
    if Path(sys.prefix).resolve() != environment.resolve() or sys.prefix == sys.base_prefix:
        raise BootstrapError(f"Interpreter is not bound to {environment.name}")
    locked = _locked_versions(requirements)
    installed = {}
    for dist in importlib.metadata.distributions():
        location = getattr(dist, "_path", None)
        if not isinstance(location, Path) or not location.name.endswith(".dist-info"):
            continue
        if not location.resolve().is_relative_to(environment.resolve()):
            continue
        raw = dist.read_text("METADATA")
        name = dist.metadata.get("Name") if raw else None
        version = dist.version if raw else None
        if not name or not version or not dist.metadata.get("Metadata-Version"):
            raise BootstrapError(f"{location.name}: missing or invalid METADATA")
        record = dist.read_text("RECORD")
        if not record:
            raise BootstrapError(f"{location.name}: missing or empty RECORD")
        try:
            rows = list(csv.reader(io.StringIO(record), strict=True))
        except csv.Error as exc:
            raise BootstrapError(f"{location.name}: invalid RECORD ({exc})") from exc
        recorded = {row[0].rsplit("/", 1)[-1] for row in rows if len(row) == 3}
        if not rows or any(len(row) != 3 for row in rows) or not {"METADATA", "RECORD"} <= recorded:
            raise BootstrapError(f"{location.name}: invalid RECORD")
        key = canonicalize_name(name)
        if key in installed:
            raise BootstrapError(f"{name}: duplicate installed metadata")
        installed[key] = version
    mismatched = [f"{name}={installed.get(name, 'missing')} (requires {version})"
                  for name, version in locked.items() if installed.get(name) != version]
    if mismatched:
        raise BootstrapError("Installed versions differ from the lock: " + ", ".join(mismatched))
    for package in RUNTIME_IMPORTS:
        try:
            importlib.import_module(package)
        except Exception as exc:
            raise BootstrapError(f"{package} import failed ({type(exc).__name__}: {exc})") from exc
    exe = Path(sys._base_executable).resolve()
    stat = exe.stat()
    return {
        "requirements_sha256": digest(requirements), "python_version": platform.python_version(),
        "python_executable": str(exe), "executable_size": stat.st_size, "executable_mtime_ns": stat.st_mtime_ns,
        "platform": sys.platform, "architecture": platform.machine(),
    }


def validate_python(root: Path, environment: Path) -> dict:
    exe = environment_python(environment)
    if not exe.is_file():
        raise BootstrapError("the virtual environment interpreter is missing")
    pip = command([exe, "-I", "-m", "pip", "--version"], cwd=root)
    if pip.returncode:
        raise BootstrapError("pip failed its startup check: " + result_detail(pip))
    inspection = command([exe, "-I", __file__, "--inspect-python", environment, root / "requirements.txt"], cwd=root)
    if inspection.returncode:
        raise BootstrapError(result_detail(inspection))
    check = command([exe, "-I", "-m", "pip", "--isolated", "check"], cwd=root)
    if check.returncode:
        raise BootstrapError("pip check failed: " + result_detail(check))
    return json.loads(inspection.stdout.splitlines()[-1])


def assert_unused(directory: Path) -> None:
    """Refuse to replace a directory named by a running process."""
    if os.name == "nt":
        result = command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                          "Get-CimInstance Win32_Process | Select-Object ProcessId,ExecutablePath,CommandLine | ConvertTo-Json -Compress"])
        if result.returncode:
            raise BootstrapError("Could not verify process ownership before recovery: " + result_detail(result))
        rows = json.loads(result.stdout or "[]")
        if isinstance(rows, dict):
            rows = [rows]
        processes = [(row["ProcessId"], f"{row.get('ExecutablePath')} {row.get('CommandLine')}") for row in rows]
    else:
        result = command(["ps", "-ax", "-o", "pid=,command="])
        if result.returncode:
            raise BootstrapError("Could not verify process ownership before recovery: " + result_detail(result))
        processes = [(int(pid), args) for line in result.stdout.splitlines()
                     if (fields := line.strip().split(None, 1)) and len(fields) == 2 for pid, args in [fields]]
    path = str(directory.resolve()).replace("\\", "/")
    if os.name == "nt":
        path = path.casefold()
    for pid, args in processes:
        normalized = args.replace("\\", "/")
        if os.name == "nt":
            normalized = normalized.casefold()
        if pid != os.getpid() and (path + "/" in normalized or
                                   normalized.endswith(path) or f'{path}"' in normalized):
            raise BootstrapError(f"{directory.name} is in use by PID {pid}. Stop that process before dependency recovery.")


def backup_name(path: Path, label: str) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return path.with_name(f"{path.name}-{label}-{stamp}-{uuid4().hex[:8]}")


def installation_failure(result: subprocess.CompletedProcess, package_manager: str) -> BootstrapError:
    details = result_detail(result)
    lower = (result.stderr + result.stdout).lower()
    if ("do not match the hashes" in lower or "require-hashes" in lower or "eintegrity" in lower):
        category = "package hash verification failed"
    elif any(marker in lower for marker in ("connection", "network", "econn", "etimedout", "temporary failure")):
        category = "package download failed"
    elif "no matching distribution" in lower or "requires a different python" in lower:
        category = "locked package is unavailable for this interpreter or platform"
    else:
        category = "installation failed"
    return BootstrapError(f"{package_manager} {category}:\n{details}")


def bootstrap_python(root: Path) -> Path:
    environment = root / ".venv"
    state_path = environment / STATE
    manifest = read_state(state_path)
    try:
        identity = validate_python(root, environment)
        if all(manifest.get(key) == value for key, value in identity.items()) and manifest.get("installed_at"):
            save_state(state_path, {**manifest, "validated_at": now()})
            stage(f"Python {identity['python_version']} dependencies verified; installation skipped.")
            return environment_python(environment)
        reason = "the dependency manifest is missing or its fingerprint changed"
    except (BootstrapError, ValueError) as exc:
        reason = str(exc)
    interpreter = discover_python()
    stage(f"Python environment requires setup: {reason}")
    backup = None
    if environment.is_symlink():
        raise BootstrapError(f"{environment} is a symlink. Move it explicitly before recovery.")
    if environment.exists():
        assert_unused(environment)
        backup = backup_name(environment, "backup")
        environment.rename(backup)
        stage(f"Preserved the existing environment as {backup.name}.")
    try:
        stage(f"Creating the Python virtual environment using {interpreter}.")
        creation = command([interpreter, "-I", "-m", "venv", environment], cwd=root, timeout=180)
        if creation.returncode:
            raise BootstrapError("Python virtual environment creation failed: " + result_detail(creation))
        stage("Installing the locked Python dependencies with hash verification.")
        result = command([environment_python(environment), "-I", "-m", "pip", "--isolated", "install",
                          "--disable-pip-version-check", "--require-hashes", "-r", root / "requirements.txt"],
                         cwd=root, timeout=600)
        if result.returncode:
            raise installation_failure(result, "pip")
        identity = validate_python(root, environment)
        save_state(state_path, {**identity, "installed_at": now(), "validated_at": now()})
    except (BootstrapError, OSError, ValueError, KeyboardInterrupt):
        if environment.exists():
            failed = backup_name(environment, "recovery")
            environment.rename(failed)
            stage(f"Preserved the unfinished installation as {failed.name}.")
        if backup:
            backup.rename(environment)
            stage(f"Restored the previous environment at {environment.name}.")
        raise
    stage(f"Python {identity['python_version']} environment is ready.")
    return environment_python(environment)


def frontend_tools() -> tuple[Path, Path, dict]:
    node = shutil.which("node")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not node or not npm:
        raise BootstrapError("Node.js and npm are required on PATH. Install Node.js 22.12+ or 24 LTS with npm.")
    node_version = command([node, "--version"])
    version = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", node_version.stdout.strip())
    if node_version.returncode or not version or tuple(map(int, version.groups()[:2])) < (22, 12):
        raise BootstrapError(f"Node.js {node_version.stdout.strip() or 'unknown'} is unsupported. Use Node.js 22.12+.")
    npm_version = command([npm, "--version"])
    if npm_version.returncode:
        raise BootstrapError("npm failed its startup check: " + result_detail(npm_version))
    return Path(node), Path(npm), {"node": node_version.stdout.strip(), "npm": npm_version.stdout.strip(),
                                  "platform": sys.platform, "architecture": platform.machine()}


def validate_frontend(frontend: Path, node: Path, npm: Path) -> None:
    # The package import uses a different entry point than the dev server.
    # A partially installed Vite can pass npm ls and import but lack its CLI.
    cli = frontend / "node_modules/vite/bin/vite.js"
    if not cli.is_file() or not cli.stat().st_size:
        raise BootstrapError("Vite launcher is missing or empty (node_modules/vite/bin/vite.js)")
    result = command([npm, "ls", "--depth=0", "--json"], cwd=frontend)
    if result.returncode:
        raise BootstrapError("frontend dependencies are missing or invalid: " + result_detail(result))
    probe = """
const expected = require('./package-lock.json').packages;
for (const name of ['react','react-dom','react-router-dom','vite','typescript','esbuild','rollup','lightweight-charts']) {
    const path = 'node_modules/' + name;
    const version = require('./' + path + '/package.json').version;
    if (expected[path]?.version !== version) throw new Error(name + ' does not match package-lock.json');
}
require('rollup'); require('esbuild').transformSync('const value = 1');
import('vite').catch(error => { console.error(error); process.exitCode = 1; });
"""
    result = command([node, "-e", probe], cwd=frontend)
    if result.returncode:
        raise BootstrapError("frontend import check failed: " + result_detail(result))


def bootstrap_frontend(root: Path) -> Path:
    frontend = root / "frontend"
    node, npm, identity = frontend_tools()
    identity.update(lock_sha256=digest(frontend / "package-lock.json"),
                    package_sha256=digest(frontend / "package.json"))
    modules = frontend / "node_modules"
    state_path = modules / STATE
    manifest = read_state(state_path)
    try:
        validate_frontend(frontend, node, npm)
        if all(manifest.get(key) == value for key, value in identity.items()) and manifest.get("installed_at"):
            save_state(state_path, {**manifest, "validated_at": now()})
            stage(f"Frontend dependencies verified with Node.js {identity['node']}; installation skipped.")
            return node
        reason = "the package-lock or dependency fingerprint changed"
    except BootstrapError as exc:
        reason = str(exc)
    stage(f"Frontend dependencies require setup: {reason}")
    if modules.is_symlink():
        raise BootstrapError(f"{modules} is a symlink. Move it explicitly before recovery.")
    if modules.exists():
        assert_unused(modules)
        backup = backup_name(modules, "backup")
        modules.rename(backup)
    else:
        backup = None
    try:
        stage("Installing frontend dependencies with npm ci.")
        result = command([npm, "ci", "--include=dev", "--no-fund", "--no-audit"], cwd=frontend, timeout=600)
        if result.returncode:
            raise installation_failure(result, "npm")
        validate_frontend(frontend, node, npm)
        save_state(state_path, {**identity, "installed_at": now(), "validated_at": now()})
    except (BootstrapError, OSError, ValueError, KeyboardInterrupt):
        if modules.exists():
            modules.rename(backup_name(modules, "recovery"))
        if backup:
            backup.rename(modules)
        raise
    return node


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect-python", nargs=2, type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--backend-only", action="store_true")
    args = parser.parse_args()
    try:
        if args.inspect_python:
            print(json.dumps(inspect_environment(*args.inspect_python)))
        else:
            with startup_lock(ROOT):
                bootstrap_python(ROOT)
                if not args.backend_only:
                    bootstrap_frontend(ROOT)
    except (BootstrapError, OSError, ValueError) as exc:
        print(f"[Tradely] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
