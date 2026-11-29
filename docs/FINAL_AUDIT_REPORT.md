# Tradely implementation audit

## Scope and outcomes

Work began on `main` at `b66d53a`. The delivered changes address repository stabilization, transaction recovery, backtest window and risk-ratio correctness, tick generation, and bridge admission. The [implementation checklist](IMPLEMENTATION_CHECKLIST.md) maps delivered and open work to the full directive.

| Area | Status | Result |
|---|---|---|
| Repository guards and lint | Implemented and verified locally | Fixed 57 locally reproduced Ruff violations and removed 11 disposable fixtures from Git tracking. Guard coverage now includes nested pytest work directories and additional SQLite filename variants. |
| Transaction recovery | Implemented and verified locally | Persists an opaque key before submission. Ledger status works without a provider and across database reopen. Atomic cancellation and commit cannot both succeed. Existing signed previews and fingerprint conflict checks remain in the commit path. |
| Database migration | Implemented and verified locally | Schema 11 adds `cancelled_transaction_requests` to the existing additive initialization path. Existing ledgers and exact-value columns are retained. The pre-migration backup workflow is unchanged. |
| Tick generation | Implemented and verified locally | Decimal text conversion gives a stable fallback tick across runtime versions. Exact provider order filters and a decimal request pipeline remain open. |
| Backtesting | Partial, verified for the delivered behavior | Added session-close or UTC-day-close risk sampling, 30-observation eligibility, and independent historical warm-up for an explicit day count. Full execution models and strategy research are open. |
| TradingView bridge | Partial, verified for the delivered behavior | Bounds admission and wait time, emits structured queue errors, and adds retry jitter. Provider integration was tested with fixtures and a loopback smoke test. Live provider latency and rate-limit recovery remain unverified. |
| CI | Implemented for the checks listed in the workflow, hosted execution outstanding | Added independent guard/check outcomes, Windows backend tests, and separate bridge and Playwright jobs. The checked hosted run predates these changes. |

## Verification and hosted status

The latest hosted run inspected failed in the tracked backup guard, backend lint, and frontend tests. Later checks were skipped. No branch was pushed and there is no hosted result for this working tree. [GitHub Actions run](https://github.com/Ralware/Tradely/actions/runs/46279915599)

Local verification used isolated SQLite databases and deterministic provider fixtures. The backend suite passed 308 tests. Vitest passed 158 tests with Node 22, and TypeScript and the production build passed. Chromium passed all 24 Playwright tests, including a server commit whose response the browser dropped before reloading. Three bridge tests passed. Ruff, both repository guards, `pip-audit --strict`, and npm audits for the frontend and vendored provider passed. `run.sh` passed Bash syntax validation. Linux runtime and clean launcher runs remain unverified. The locally rebuilt frontend bundle remains tracked because FastAPI can serve it directly from a checkout.

See [performance benchmarks](PERFORMANCE_BENCHMARKS.md) for the measured before-and-after results and their limits.

## Repository history and exposure

The public `main` history includes six unique portable backup blobs. Five contain ledger rows and watchlist rows. The historical SQLite database, its WAL and SHM sidecars, and a root `.env` path are also reachable. The history review inspected 2,101 eligible text blobs with the repository's credential patterns. Matches were confined to four vendored TradingView client and account paths. The scan does not verify whether matches are active credentials and excludes binary blobs and text above its size limit. No raw account rows or token values were emitted.

The local Git object packs total approximately 193.35 MiB. The largest reachable objects include historical Bitcoin candle datasets, an optimization output, and a frontend archive, with individual uncompressed sizes up to about 92.5 MB. Removing tracked files in a new revision does not remove these objects or the historical exposure.

Repository-owner remediation is open. Review the historical `.env` and vendored findings privately, revoke or rotate any credentials exposed there, and handle the financial records as publicly accessible. Coordinate a history purge and GitHub cached-reference cleanup before changing public history. Copies fetched by third parties may persist.

## Files and architecture

- Backend behavior lives in `backend/app/api/routes.py`, `backend/app/core/database.py`, `backend/app/core/sessions.py`, and `backend/app/services/backtest.py`. Other backend, backup, and benchmark edits resolve lint findings.
- Frontend behavior lives in `PortfolioPage.tsx`, `TransactionForm.tsx`, `ClosePositionDialog.tsx`, `portfolioService.ts`, `BacktestingPage.tsx`, `types/api.ts`, and `utils/precision.ts`. The regenerated `frontend/dist` bundle contains the production build of these changes.
- Bridge edits include `server.mjs`, `package.json`, and the new `request-queue.mjs`, `request-queue.test.mjs`, and `server.test.mjs`.
- Workflow, launcher, and repository guard edits include `.github/workflows/ci.yml`, `run.bat`, `run.sh`, `.env.example`, `.gitignore`, `scripts/check_secrets.py`, and `scripts/check_backup_limits.py`. The launchers install from the available Node lockfiles. The 11 removed `backend/.pytest-tmp/` paths are recorded in the staged diff.
- Regression coverage includes `test_backtest.py`, `test_database.py`, `test_portfolio_api.py`, `portfolioService.test.ts`, `precision.test.ts`, and `frontend/tests/browser/test_journeys.py`. The README, changelog, and engineering documents describe current behavior and outstanding work.
