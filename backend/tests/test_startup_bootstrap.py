"""Launcher failure modes using disposable directories and controlled subprocesses."""

import importlib
import io
import json
import socket
import subprocess
import sys
from argparse import Namespace
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def bootstrap(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    return importlib.import_module("bootstrap_environment")


def command_result(code=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], code, stdout, stderr)


@pytest.mark.parametrize("encoding", ["cp1252", "utf-8"])
def test_recovery_forwards_unicode_child_logs_to_restricted_stream(bootstrap, encoding):
    verifier = importlib.import_module("verify_startup_recovery")
    output = io.BytesIO()
    with io.TextIOWrapper(output, encoding=encoding, errors="strict", newline="\n") as stream:
        verifier.write_log(stream, "Vite \u279c ready\n")
        expected = "Vite ➜ ready\n" if encoding == "utf-8" else "Vite \\u279c ready\n"
        assert output.getvalue().decode(encoding) == expected


@pytest.fixture
def backend_setup(bootstrap, monkeypatch, tmp_path):
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("websockets==16.1.1 --hash=sha256:fixture", encoding="utf-8")
    environment = tmp_path / ".venv"
    attempts = []

    def identity():
        return {"python_version": "3.12.13", "requirements_sha256": bootstrap.digest(requirements)}

    def validate(*_):
        if not (environment / "installed").exists():
            raise bootstrap.BootstrapError("missing installation")
        return identity()

    def run(args, **_):
        attempts.append(list(args))
        if "venv" in args:
            environment.mkdir()
        else:
            (environment / "installed").touch()
        return command_result()

    monkeypatch.setattr(bootstrap, "validate_python", validate)
    monkeypatch.setattr(bootstrap, "discover_python", lambda: Path("python3.12"))
    monkeypatch.setattr(bootstrap, "assert_unused", lambda _: None)
    monkeypatch.setattr(bootstrap, "command", run)
    return SimpleNamespace(root=tmp_path, environment=environment, requirements=requirements,
                           identity=identity, attempts=attempts, run=run)


def test_fresh_environment_installs_complete_hashed_lock(bootstrap, backend_setup):
    s = backend_setup
    bootstrap.bootstrap_python(s.root)
    assert s.attempts[0][-2:] == ["venv", s.environment]
    assert s.attempts[1][-3:] == ["--require-hashes", "-r", s.requirements]
    assert bootstrap.read_state(s.environment / bootstrap.STATE)["validated_at"]


def test_healthy_environment_checks_dependencies_and_skips_installs(bootstrap, backend_setup):
    s = backend_setup
    bootstrap.bootstrap_python(s.root)
    manifest = bootstrap.read_state(s.environment / bootstrap.STATE)
    bootstrap.bootstrap_python(s.root)
    assert len(s.attempts) == 2
    assert bootstrap.read_state(s.environment / bootstrap.STATE)["installed_at"] == manifest["installed_at"]


def test_changed_requirements_fingerprint_and_unchanged_repeat(bootstrap, backend_setup):
    s = backend_setup
    bootstrap.bootstrap_python(s.root)
    s.requirements.write_text("websockets==16.1.1 --hash=sha256:new", encoding="utf-8")
    bootstrap.bootstrap_python(s.root)
    bootstrap.bootstrap_python(s.root)
    assert len(s.attempts) == 4 and len(list(s.root.glob(".venv-backup-*"))) == 1


@pytest.mark.parametrize(("failure", "message"), [
    ("do not match the hashes", "hash verification failed"),
    ("Temporary failure in connection", "package download failed"),
    ("No matching distribution", "unavailable for this interpreter"),
    ("interrupted", "installation failed"),
])
def test_failed_install_rolls_back_and_preserves_financial_database(bootstrap, backend_setup, monkeypatch, failure, message):
    s = backend_setup
    s.environment.mkdir()
    (s.environment / "previous").touch()
    (s.root / "data").mkdir()
    financial = s.root / "data" / "portfolio.sqlite3"
    financial.write_bytes(b"financial data fixture")
    secrets = s.root / ".env"
    secrets.write_bytes(b"environment fixture")
    monkeypatch.setattr(bootstrap, "command", lambda args, **kw: s.run(args, **kw) if "venv" in args
                        else command_result(1, stderr=failure))
    with pytest.raises(bootstrap.BootstrapError, match=message):
        bootstrap.bootstrap_python(s.root)
    assert (s.environment / "previous").exists()
    assert len(list(s.root.glob(".venv-recovery-*"))) == 1
    assert not (s.environment / bootstrap.STATE).exists()
    assert financial.read_bytes() == b"financial data fixture" and secrets.read_bytes() == b"environment fixture"


@pytest.mark.parametrize(("version", "metadata", "record", "message"), [
    ("17.4", True, True, "requires 16.1.1"),
    ("15.0", True, True, "requires 16.1.1"),
    ("16.1.1", True, False, "missing or empty RECORD"),
    ("16.1.1", False, True, "missing or invalid METADATA"),
    ("16.1.1", True, True, "provider_fixture import failed"),
])
def test_installed_distribution_verification(bootstrap, tmp_path, monkeypatch, version, metadata, record, message):
    # Inspect authentic dist-info files with stdlib metadata discovery.
    dist = tmp_path / f"websockets-{version}.dist-info"
    dist.mkdir()
    if metadata:
        (dist / "METADATA").write_text(f"Metadata-Version: 2.1\nName: websockets\nVersion: {version}\n", encoding="utf-8")
    if record:
        (dist / "RECORD").write_text(f"{dist.name}/METADATA,,\n{dist.name}/RECORD,,\n", encoding="utf-8")
    monkeypatch.setattr(bootstrap.sys, "prefix", str(tmp_path))
    monkeypatch.setattr(bootstrap, "_locked_versions", lambda _: {"websockets": "16.1.1"})
    monkeypatch.setattr(bootstrap, "RUNTIME_IMPORTS", ("provider_fixture",))
    real_pip = importlib.import_module("packaging.utils")
    monkeypatch.setitem(bootstrap.sys.modules, "pip._vendor.packaging.utils", real_pip)
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(bootstrap.BootstrapError, match=message):
        bootstrap.inspect_environment(tmp_path, tmp_path / "requirements.txt")


def test_corrupted_pip_stops_validation(bootstrap, tmp_path, monkeypatch):
    executable = bootstrap.environment_python(tmp_path / ".venv")
    executable.parent.mkdir(parents=True)
    executable.touch()
    monkeypatch.setattr(bootstrap, "command", lambda *_, **__: command_result(1, stderr="No module named pip"))
    with pytest.raises(bootstrap.BootstrapError, match="pip failed its startup check"):
        bootstrap.validate_python(tmp_path, tmp_path / ".venv")


def test_unsupported_python(bootstrap, monkeypatch):
    monkeypatch.delenv("TRADELY_PYTHON", raising=False)
    monkeypatch.setattr(bootstrap.shutil, "which", lambda _: None)
    monkeypatch.setattr(bootstrap, "command", lambda *_, **__: command_result(stdout="3.10\n"))
    with pytest.raises(bootstrap.BootstrapError, match="No supported Python"):
        bootstrap.discover_python()


def test_missing_vite_cli_is_detected_before_server_start(bootstrap, tmp_path, monkeypatch):
    monkeypatch.setattr(bootstrap, "command", lambda *args, **kwargs: command_result())
    cli = tmp_path / "node_modules/vite/bin/vite.js"
    cli.parent.mkdir(parents=True)
    for _ in range(2):
        with pytest.raises(bootstrap.BootstrapError, match="Vite launcher"):
            bootstrap.validate_frontend(tmp_path, Path("node"), Path("npm"))
        cli.touch()
    cli.write_text("// present", encoding="utf-8")
    bootstrap.validate_frontend(tmp_path, Path("node"), Path("npm"))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows batch launcher")
def test_batch_launcher_propagates_failure():
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(["cmd.exe", "/d", "/c", "run.bat", "--api-port", "5173", "--frontend-port", "5173"],
                            cwd=root, capture_output=True, text=True, check=False)
    assert "must use different ports" in result.stderr
    assert result.returncode == 2


def test_missing_node(bootstrap, monkeypatch):
    monkeypatch.setattr(bootstrap.shutil, "which", lambda _: None)
    with pytest.raises(bootstrap.BootstrapError, match="Node.js and npm"):
        bootstrap.frontend_tools()


@pytest.mark.parametrize("service", ["API", "frontend"])
def test_unrelated_listener_is_rejected_and_left_alive(bootstrap, monkeypatch, service):
    startup = importlib.import_module("start_tradely")
    monkeypatch.setattr(startup, "server_identity", lambda *_: {"application": "unrelated"})
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        with pytest.raises(bootstrap.BootstrapError, match=f"Port {port}.*incompatible"):
            startup.check_listener(port, "/health", {"application": "Tradely"}, service)
        assert startup.port_occupied(port)


@pytest.mark.parametrize("damage", ["validation", "lock"])
def test_frontend_recovers_invalid_dependencies_and_changed_lock(bootstrap, tmp_path, monkeypatch, damage):
    frontend = tmp_path / "frontend"
    modules = frontend / "node_modules"
    modules.mkdir(parents=True)
    lock = frontend / "package-lock.json"
    lock.write_text("{}", encoding="utf-8")
    (frontend / "package.json").write_text("{}", encoding="utf-8")
    identity = {"node": "v24.0.0", "lock_sha256": bootstrap.digest(lock),
                "package_sha256": bootstrap.digest(frontend / "package.json")}
    (modules / bootstrap.STATE).write_text(json.dumps({**identity, "installed_at": "test"}), encoding="utf-8")
    if damage == "lock":
        lock.write_text('{"changed":true}', encoding="utf-8")
    attempts = []

    def validate(*_):
        if damage == "validation" and not attempts:
            raise bootstrap.BootstrapError("invalid frontend installation")

    def run(args, **_):
        attempts.append(args)
        modules.mkdir()
        return command_result()

    monkeypatch.setattr(bootstrap, "frontend_tools", lambda: (Path("node"), Path("npm"), {"node": "v24.0.0"}))
    monkeypatch.setattr(bootstrap, "validate_frontend", validate)
    monkeypatch.setattr(bootstrap, "assert_unused", lambda _: None)
    monkeypatch.setattr(bootstrap, "command", run)
    bootstrap.bootstrap_frontend(tmp_path)
    bootstrap.bootstrap_frontend(tmp_path)
    assert attempts == [[Path("npm"), "ci", "--include=dev", "--no-fund", "--no-audit"]]
    assert len(list(frontend.glob("node_modules-backup-*"))) == 1


@pytest.mark.parametrize("failure", [None, "API", "Frontend"])
def test_compatible_servers_or_cleanup_after_startup_failure(bootstrap, tmp_path, monkeypatch, failure):
    startup = importlib.import_module("start_tradely")
    monkeypatch.setattr(startup, "startup_lock", lambda _: nullcontext())
    monkeypatch.setattr(startup, "check_listener", lambda *_: failure is None)
    (tmp_path / ".env").touch()
    owned = []
    monkeypatch.setattr(startup, "bootstrap_python", lambda _: Path("python"))
    monkeypatch.setattr(startup, "bootstrap_frontend", lambda _: Path("node"))
    monkeypatch.setattr(startup, "launch", lambda args, **_: args[0].name)
    monkeypatch.setattr(startup, "stop", owned.append)

    def wait(_process, _port, _route, _data, stage, _timeout):
        if stage == failure:
            raise bootstrap.BootstrapError(f"{stage} failed")

    monkeypatch.setattr(startup, "wait_ready", wait)
    args = Namespace(api_port=8001, frontend_port=5173, bootstrap_only=False, smoke=True, no_browser=True)
    if failure:
        with pytest.raises(bootstrap.BootstrapError, match=f"{failure} failed"):
            startup.supervise(tmp_path, args)
    else:
        startup.supervise(tmp_path, args)
    assert owned == {None: [], "API": ["python"], "Frontend": ["node", "python"]}[failure]
