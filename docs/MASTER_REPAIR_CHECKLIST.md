# Tradely Master Repair Checklist

Status at 2026-11-29. The audit brief is broader than the changes in this pass;
items marked deferred remain open and must not be treated as verified.

## Fixed and verified

- [x] Require a nonblank idempotency key on transaction commits.
- [x] Require signed preview authorization for new commits; return an existing
  committed result by idempotency key before checking preview expiry.
- [x] Resolve trading rules before requesting the execution quote and re-fetch
  and validate a final quote before the atomic ledger write.
- [x] Apply one frontend live quote eligibility check to Portfolio summaries
  and Position Details, with time-based expiration while the page is open.
- [x] Derive live position value, P&L, and return through one shared function.
- [x] Keep market Net Profit incomplete when an affected position lacks a valid
  live valuation; other native-currency markets remain independent.
- [x] Keep strict verified backtesting as the default and add an explicit
  exploratory policy for Indian history with unknown/unadjusted provenance.
  Store the selected policy in the response/cache identity and label exploratory
  results with a warning.
- [x] Report dynamic configured warm-up requirements and available candle count.
- [x] Add regression coverage for transaction authorization, Long/Short
  valuation, exploratory backtesting, and dynamic warm-up diagnostics.

## Still open

- [ ] Persist pending transaction recovery identity across navigation/reload and
  provide a recovery flow that does not depend on a current quote or preview.
- [ ] Expose a single backend-owned structured quote-quality/expiry contract to
  all frontend consumers; reconcile configured execution age and display TTL.
- [ ] Measure and redesign Analytics payload delivery so initial chart loads do
  not require complete 20,000-bar indicator histories; add selective history,
  incremental updates, and bounded in-memory caches.
- [ ] Complete Backtesting history-window/warm-up separation, historical
  freshness rules, persistence/cancellation, and diagnostics.
- [ ] Complete remaining provider selection/prioritization, TradingView live
  availability checks, and real provider integration measurements.
- [ ] Review remaining Watchlist, News, market-session, candle-finality,
  responsive UI, accessibility, database, security, and observability items in
  the master brief.
- [ ] Compare the Portfolio against the supplied redesign image. The available
  attachment for this task contains the text brief only; no image was present.
- [ ] Re-run `scripts/check_backup_limits.py` after resolving the already-tracked
  `backend/.pytest-tmp` backup fixtures that make the guard fail at repository
  root. Do not delete or rewrite those existing files without review.
- [ ] Measure before/after performance and document actual provider limits.

## Verification

- Backend: full `backend/tests` suite passed (293 collected tests).
- Frontend: typecheck passed; Vitest passed (24 files, 151 tests); production
  build passed.
- Browser: Playwright journeys passed in installed Chrome (23 cases).
- `scripts/check_secrets.py`, `node --check tradingview-bridge/server.mjs`, and
  `git diff --check` passed.
- Backup guard: failed because committed backup fixtures under
  `backend/.pytest-tmp` are treated as forbidden files. This is a repository
  baseline issue, not a modified backup or financial database.
