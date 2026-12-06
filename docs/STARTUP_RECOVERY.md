# Startup recovery

The Windows launcher stopped while pip tried to remove WebSockets 17.4. The existing `.venv` contained `websockets-17.4.dist-info` without `METADATA` or `RECORD`. Pip could neither identify the installed distribution nor determine which files it could remove. The launcher requirements now pin WebSockets 16.1.1, within the supported `>=15,<17` range. Both lockfiles retain their existing package constraints and hashes.

Both launchers run `scripts/start_tradely.py`, which uses `scripts/bootstrap_environment.py` to verify the environments before starting either service. The bootstrap prefers Python 3.12 for new environments and accepts 3.11 through 3.14. If it detects broken metadata, pip, package versions or imports, it checks process ownership and moves the environment to a unique `.venv-backup-*` directory. It creates a new environment at `.venv`, installs the complete hashed requirements and runs validation again. On failure it preserves the unfinished installation in `.venv-recovery-*`, restores the previous environment and reports the failure. The frontend follows the same preservation model with `npm ci` and the committed npm lockfile.

## Launch and diagnose

From a Windows Command Prompt:

```bat
cd /d D:\Tradely
run.bat --bootstrap-only
run.bat
```

From a Unix shell:

```sh
cd /path/to/Tradely
bash run.sh --bootstrap-only
bash run.sh
```

Use `--smoke` to start, verify and stop the services started by that invocation. A smoke launch uses the same database configuration as a normal launch. Set `DATABASE_PATH` to a disposable path for a test run. Use `--api-port` and `--frontend-port` to select different loopback ports. If the default ports are occupied, the launcher reports the owning-process lookup command. Stop a process manually only after identifying it. Compatible services in the same checkout can be reused.

## Manual environment recovery

Stop Tradely first. If automatic recovery cannot move the old environment, for example because files are open, close the process holding it and retry. If a manual move is needed, run the following from the checkout root in PowerShell. A fresh bootstrap recreates the environment at its original path and verifies the lock.

```powershell
$tradelyStamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
Move-Item -LiteralPath .venv -Destination ".venv-backup-$tradelyStamp"
cmd.exe /d /c run.bat --bootstrap-only
```

In a Unix shell:

```sh
tradely_stamp="$(date -u +%Y%m%dT%H%M%SZ)-$$"
mv -- .venv ".venv-backup-$tradely_stamp"
bash run.sh --bootstrap-only
```

If installation reports a package hash failure, check the committed lock and registry access before retrying. A network or package-availability error leaves the prior environment available for diagnosis. The bootstrap operates on dependency directories and local state manifests. SQLite, financial backups and an existing `.env` stay outside its replacement steps.

The Windows recovery verifier uses UTF-8 for subprocess output and its own logs. When the output stream cannot be configured, it escapes characters the stream cannot represent. The local regression exercised fresh installation, a deliberately missing WebSockets `RECORD` file and a healthy repeat launch with a CP1252 startup environment. The disposable financial sentinel remained byte-identical.
