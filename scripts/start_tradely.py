"""Bootstrap and supervise the loopback Tradely application."""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from bootstrap_environment import (
    ROOT,
    BootstrapError,
    bootstrap_frontend,
    bootstrap_python,
    stage,
    startup_lock,
)

LAUNCH_PROTOCOL = 4


def checkout_id(root: Path) -> str:
    path = root.resolve().as_posix()
    if os.name == "nt":
        path = path.lower()
    return hashlib.sha256(path.encode()).hexdigest()


def server_identity(port: int, endpoint: str) -> dict | None:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=0.8)
    try:
        connection.request("GET", endpoint)
        response = connection.getresponse()
        if response.status == 200:
            value = json.loads(response.read(4096))
            if isinstance(value, dict):
                return value
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        connection.close()
    return None


def matches(observed: dict | None, expected: dict) -> bool:
    return bool(observed and all(observed.get(key) == value for key, value in expected.items()))


def port_occupied(port: int) -> bool:
    for family, address in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family) as client:
                client.settimeout(0.25)
                if client.connect_ex((address, port)) == 0:
                    return True
        except OSError:
            continue
    return False


def check_listener(port: int, endpoint: str, expected: dict, name: str) -> bool:
    if matches(server_identity(port, endpoint), expected):
        stage(f"Reusing {name} for this checkout on port {port}.")
        return True
    if port_occupied(port):
        lookup = f"Get-NetTCPConnection -State Listen -LocalPort {port}" if os.name == "nt" else f"lsof -nP -iTCP:{port} -sTCP:LISTEN"
        raise BootstrapError(f"Port {port} is occupied by a server incompatible with this Tradely {name}. "
                             f"Identify its owner with {lookup}, then free the port or select another.")
    return False


def launch(args, *, cwd: Path, env: dict) -> subprocess.Popen:
    creation = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    return subprocess.Popen([str(arg) for arg in args], cwd=cwd, env=env, **creation)


def wait_ready(process: subprocess.Popen, port: int, endpoint: str, expected: dict, name: str, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = process.poll()
        if result is not None:
            raise BootstrapError(f"{name} exited during startup with status {result}. See its output above.")
        if matches(server_identity(port, endpoint), expected):
            return
        time.sleep(0.2)
    raise BootstrapError(f"{name} did not identify itself on port {port} within {seconds:g} seconds. See its output above.")


def stop(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        if os.name == "nt":
            process.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=45)
    except (OSError, subprocess.TimeoutExpired):
        if process.poll() is None:
            if os.name == "nt":
                process.kill()
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)


def supervise(root: Path, args: argparse.Namespace) -> None:
    api_origin = f"http://127.0.0.1:{args.api_port}"
    ui_origin = f"http://127.0.0.1:{args.frontend_port}"
    identity = {"checkout_id": checkout_id(root), "launch_protocol": LAUNCH_PROTOCOL}
    api = {**identity, "application": "Tradely", "access_policy": "loopback", "market_data_version": 2}
    ui = {**identity, "application": "Tradely Vite", "backend_origin": api_origin}
    owned: list[tuple[subprocess.Popen, str]] = []
    try:
        with startup_lock(root):
            reuse_api = reuse_ui = False
            if not args.bootstrap_only:
                reuse_api = check_listener(args.api_port, "/api/health", api, "API")
                reuse_ui = check_listener(args.frontend_port, "/__tradely/launcher", ui, "frontend")
            python = None if reuse_api else bootstrap_python(root)
            node = None if reuse_ui else bootstrap_frontend(root)
            if args.bootstrap_only:
                return
            if not (root / ".env").exists():
                with (root / ".env").open("xb") as destination, (root / ".env.example").open("rb") as source:
                    shutil.copyfileobj(source, destination)
            env = {**os.environ, "PYTHONUNBUFFERED": "1", "VITE_DEV_BACKEND": api_origin}
            if python is not None:
                stage(f"Starting the API on {api_origin}.")
                process = launch([python, "-m", "uvicorn", "app.main:app", "--app-dir", "backend",
                                  "--host", "127.0.0.1", "--no-proxy-headers", "--no-access-log",
                                  "--port", args.api_port, "--timeout-graceful-shutdown", "8"], cwd=root, env=env)
                owned.append((process, "API"))
                wait_ready(process, args.api_port, "/api/health", api, "API", 75)
            if node is not None:
                stage(f"Starting the frontend on {ui_origin}.")
                process = launch([node, root / "frontend/node_modules/vite/bin/vite.js", "--port", args.frontend_port,
                                  "--strictPort"], cwd=root / "frontend", env=env)
                owned.append((process, "Frontend"))
                wait_ready(process, args.frontend_port, "/__tradely/launcher", ui, "Frontend", 35)
        stage(f"Application ready at {ui_origin}.")
        if args.smoke:
            return
        if not args.no_browser:
            webbrowser.open(ui_origin)
        if owned:
            stage("Press Ctrl+C to stop the services started by this launcher.")
        while owned:
            for process, name in owned:
                if process.poll() is not None:
                    raise BootstrapError(f"{name} stopped with status {process.returncode}. See its output above.")
            time.sleep(0.3)
    finally:
        for process, _ in reversed(owned):
            stop(process)


def port(value: str) -> int:
    converted = int(value)
    if not 1 <= converted <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return converted


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-only", action="store_true")
    parser.add_argument("--smoke", action="store_true", help="Start, verify and stop this launcher's services.")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--api-port", type=port, default=8001)
    parser.add_argument("--frontend-port", type=port, default=5173)
    args = parser.parse_args()
    if args.api_port == args.frontend_port:
        parser.error("API and frontend must use different ports")
    signal.signal(signal.SIGTERM, lambda *_: signal.raise_signal(signal.SIGINT))
    try:
        supervise(ROOT, args)
    except KeyboardInterrupt:
        stage("Startup supervisor stopped.")
    except (BootstrapError, OSError, ValueError) as exc:
        print(f"[Tradely] Startup failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
