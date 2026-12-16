# Development and testing

## Requirements and setup

Use Python 3.11–3.14 (the Windows launcher prefers 3.12), Node.js 22.12+, and npm. From the repository root, install the locked Python environment and frontend packages:

```bash
uv sync --locked --extra dev
cd frontend
npm ci
```

The launchers `run.bat` and `run.sh` perform dependency verification and start the application. See [startup recovery](STARTUP_RECOVERY.md) and [dependency management](DEPENDENCY_MANAGEMENT.md) for installation recovery behavior.

## Checks

From the repository root:

```bash
uv run --no-sync ruff check backend scripts
uv run --no-sync pytest --basetemp=.pytest-backend --cov
python scripts/check_secrets.py
python scripts/check_backup_limits.py
```

From `frontend/`:

```bash
npm run typecheck
npm test
npm run build
```

The build updates the committed `frontend/dist/` production assets. Keep those assets consistent with the source and retain packaged third-party license and NOTICE files.

## Browser journeys

Install the optional browser dependencies and Playwright browser, build the frontend, then run browser tests against their disposable test environment:

```bash
uv sync --locked --extra dev --extra browser
uv run --no-sync playwright install chromium
cd frontend && npm ci && npm run build && cd ..
uv run --no-sync pytest frontend/tests/browser --basetemp=.pytest-browser
```

Do not point tests at the user's active database. CI runs browser checks in a separate job and verifies startup recovery across supported operating systems and Python versions.

## Dependency policy

Keep `frontend/package.json` and `frontend/package-lock.json` consistent. Python project metadata and `uv.lock` are the source for the locked Python environment; `requirements.txt` is the hashed launcher export and is checked by CI. Avoid unrelated major upgrades in maintenance changes. Lightweight Charts is pinned to 5.3.0 and must retain its distribution notices.

## Security and artifact guards

Never commit `.env`, local databases, private backup files, personal IDE configuration, or screenshots containing user data. The CI secret scanner checks tracked content and introduced Git revisions. Backup guards prevent private or oversized generated database material from entering the repository. Use narrow exceptions only for verified historical content.

## Incremental verification

Run `npm run lint` in frontend before type checking, tests and the production build. From the repository root, run `uv run --no-sync mypy backend/app/services/execution.py backend/app/services/observations.py backend/app/research` after installing the dev extra. CI uses branch-aware pytest coverage with a combined project floor of 75 percent. The deterministic CPU benchmark is `uv run --no-sync python scripts/benchmark_research.py`. It reports milliseconds and does not enforce an absolute cross-machine speed threshold.
