# Dependency management

`uv.lock` is the source lock for Python development and CI. `requirements.txt` is its committed runtime export for the launchers. CI regenerates the export and checks for drift. The launchers install with `python -I -m pip --isolated install --require-hashes -r requirements.txt`. The frontend uses `npm ci` with the integrity entries in `frontend/package-lock.json`.

Python validation checks that the interpreter is bound to the virtual environment, pip starts, installed distribution metadata and `RECORD` are valid, active locked requirements match their installed versions, `pip check` succeeds and critical runtime imports work. Those imports include FastAPI, Uvicorn, pandas, NumPy, HTTPX, the exchange calendars, yfinance and `websockets.asyncio.client`. `TRADELY_PYTHON` accepts an optional absolute base interpreter path for environment creation. Existing healthy environments are retained.

The Python `.tradely-dependency-state.json` records the requirements SHA-256, base interpreter path and executable identity, interpreter version, platform, architecture and installation and validation times. Frontend state records both package-file hashes, Node and npm versions, platform, architecture and timestamps. Bootstrap validates the environment before trusting either fingerprint and writes the completed manifest atomically. Missing or changed fingerprints trigger a synchronized installation.

Node.js 22.12 or later with npm is required. The frontend check verifies top-level dependency installation, exact locked versions of critical packages and working Vite, Rollup and esbuild imports. Test discovery is restricted to application sources so preserved npm directories cannot add third-party test suites.

`scripts/verify_startup_recovery.py` copies launcher inputs into a disposable directory, performs a fresh install, removes WebSockets `RECORD` inside the copy, verifies recovery, then checks a healthy repeat launch skips both installers. CI runs this launcher path on Windows, macOS and Ubuntu with Python 3.12 and adds Ubuntu coverage for supported alternate interpreters.
