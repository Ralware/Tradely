# Tradely remediation verification

## Assessment

The main changes address incomplete simulation histories, venue constraints, fill uncertainty, reproducible input storage and frontend trust boundaries. The public history remains the highest outstanding risk. No user database, backup, Git history, branch rule, hosted service configuration or credentials were changed. The implementation is an uncommitted working tree on the starting revision. No new commit, push or CI run was requested.

## Baseline

Clean main tracked origin/main at f892007cd7c5725a95d5dbaef942941f60f876ab after fetch (0 ahead, 0 behind). Isolated Windows checkout. 508 tracked files, 7,365,830 working bytes excluding ignored state and Git objects. Application files under backend/app (85 Python) and frontend/src (157 TypeScript, TSX and CSS excluding tests) contain 41,792 lines. 31 backend and 53 frontend test/support files. 23 generated dist files total 1,192,493 bytes, 444,123 individually gzipped. Direct dependencies include 11 Python runtime, five dev, one browser and four npm runtime plus 14 dev. SQLite version 16 uses Database._migrate and an integrity-checked pre-upgrade copy.

Largest modules by lines include analytics_precompute.py (1036), PriceChart.tsx (907), database.py (859), api.ts (833), manager.py (803). Python AST spans include AnalyticsPrecompute (984), Database (750), BackupManager (677) and run_trend_breakout_backtest (371). See the accompanying file inventory for classification.

The bullish flat fixture with 245 observations and a low of 90 at offset 222 produced a loss of 5 on 1000. Deleting that row produced zero P&L. A stop on entry at offset 220 reported zero hours. Static exits bypassed the dated-only test in settle. The last close mark used the candle label. The experiment archive held only the result and request. REST batches bypassed validateQuote.

## Audit disposition

| ID | Evidence and disposition |
|---|---|
| A01 | Open, owner authorization required. Public historical files remain reachable. Guard changes and exposure classes appear in the [security report](SECURITY_REMEDIATION.md). |
| A02 | Strict API and study coverage check added. test_verified_history.py reproduces the hidden stop and rejects missing execution, signal and warm-up bars. |
| A03 | Both venue paths call validate_fill. Paired fixtures reject off-tick liquidation and gap notional failures. |
| A04 | Dated requests check completed windows through the requested cutoff. test_dated_strict_coverage_and_exploratory_replay verifies strict rejection and explicit uncertainty. |
| A05 | Owner decision pending. GitHub reported main unprotected. See the [proposed rules](SECURITY_REMEDIATION.md). |
| A06 | Range-only stops carry bounds. Exact exit time and holding duration can be null. The trades table identifies intrabar exits. |
| A07 | Initial open and subsequent close marks are chronological. The final mark incorporates settlement. The [financial report](FINANCIAL_CORRECTNESS.md) explains sampling. |
| A08 | New experiments retain content-addressed input frames with dependency and engine checks. The browser and API reproduce from saved data. Legacy runs retain read access only. |
| A09 | QuoteHub validates complete REST batches before merging and checks SSE values, current subscriptions and observation order. Tests cover queued forced refresh and a released request. |
| A10 | Separate verified research export and restore preserve experiments, studies, checkpoint checksums and referenced inputs. The ledger format remains unchanged. |
| A11 | The eight baseline skips were exercised separately with capture enabled and isolated real provider history. See browser evidence below. |
| A12 | Partial. Session coverage, study recovery and performance metrics have separate modules. Simulation statement count fell from 279 before metric extraction to 195 under coverage. The large chart, database, analytics, backup and quote modules remain maintenance work. |
| A13 | Daily-named annualization fields remain aliases with frequency-neutral replacements. Legacy presets and experiments are documented. No broad configuration renaming was attempted. |

Existing protections at the starting revision included next-open execution, delayed trailing updates, signed transaction previews and idempotency, FIFO allocation, separate native currencies, price basis revisions, completed-close replay filtering, staged and intermediate Git checks, and migration safety copies. These were retained. No full audit finding was assumed fixed solely on the basis of prior reports.

## Verification method

The isolated checkout used locked Python dev and browser extras and npm ci. The default Python launcher and initial version argument differed. Repeating with the actual locked interpreter, Python 3.13.5, passed the fresh Windows install, damaged RECORD repair and reuse with a byte-preserved ledger sentinel. Git Bash parsed run.sh. Linux and macOS launcher execution and hosted CI status were not reverified. Runtime dependency audits passed and the hashed requirements export was unchanged. The indicator schema export matched Git. No dependency upgrades or SQLite migrations were needed. Existing migration and restore tests ran against disposable files only.

The first backend run collected 493 tests and completed at 85.93% combined line and branch coverage. Frontend baseline was 229 passes. The final Windows suite passed 519 backend cases including seeded sizing, coverage, archive, portfolio, migration and restore cases. Combined coverage was 86.03% with the 75% floor enforced. Coverage was 97% for backtest, 100% for performance_metrics, 92% for research coverage and 91% for experiments. Ruff, selected Python security rules and mypy on 88 modules passed. Test database context managers now close their connections. The last run emitted 29 warnings including dependency deprecations. The 90% project target remains unmet.

## Browser evidence

The baseline had 70 passing Chromium journeys and eight opt-in skips. Visual capture ran against disposable fixtures. The seven live cases used a temporary loopback backend and a new database containing public BTC, ETH and ALGO instruments. The live suite passed Analytics overview, indicator catalog, drawings, ALGO replay and indicator editing on Edge, Chrome and Firefox, and IndexedDB close-time migration on Edge. The standalone spot, perpetual and equity provider probes passed. Live checks reflect a single execution window. To repeat, set TRADELY_REAL_URL to an isolated populated server, install Firefox and the Chrome and Edge channels, set TRADELY_MOTION_CAPTURE to a private output directory and run pytest frontend/tests/browser. Keep these prerequisites optional in deterministic CI.

## Scope and remaining work

The [inventory](COMPREHENSIVE_FILE_INVENTORY.csv) distinguishes automated checks and targeted changes. Inspection includes AST structure, TypeScript compilation, test execution, local documentation references and artifact signatures. Screenshots were checked structurally. This is not a manual semantic audit of every line, indicator, pixel or API consumer. The [performance report](PERFORMANCE_REMEDIATION.md) records measured workloads and missing baselines.

Independent candidate variants are Python research hypotheses. The existing workflow does not enforce a global holdout-use registry across different study IDs, minimum-trade qualification across all plans, dependence-aware inference or automated regime and cost stress matrices. There is no automatic dataset garbage collection, quota manager, complete compatibility emulator or deployment certification. No real holdout was optimized. Estimated calendars, ambiguous price bases and incomplete datasets can reduce strict availability. Use the API for verified runs. Direct simulator callers must prepare coverage themselves. Legacy archives cannot reconstruct unavailable historical rows. Browser and research recovery are separate from automatic ledger backups. Whole-bundle publication across multiple files is not transactional. See the [recovery guide](../BACKUP_AND_RECOVERY.md).

## Frontend verification

The final frontend passed 232 Vitest cases, strict lint and type checking. Two production builds matched byte-for-byte across 26 files (1,199,582 bytes, 447,224 individually gzipped). The optional standalone browser backup page runs on the same origin. Its round-trip test verifies non-overwrite, exclusion of transaction recovery state and refusal of damaged input. The backtest browser case also reopens and reproduces a saved simulation.

The last fixture run passed 72 tests with visual capture enabled and seven live cases excluded. All seven live cases passed on the first live run. On a later run six passed and the Edge IndexedDB case encountered a Playwright predicate blocked by the production CSP. Replacing string evaluation with a bounded asynchronous condition preserved the CSP. The corrected live test passed independently. The final preferences download handler adjustment passed the two focused browser cases covering backup and experiment reproduction. No skipped case is counted as a pass.

## Working-tree reconciliation

The 508 starting paths plus 29 new files yield 537 inventory rows. Of the original paths, 47 have changed content and 14 fingerprinted dist files were superseded. That leaves 523 files in the proposed tree. No handwritten source was deleted. The backend source digest for reproduction is c69fe9b3807e62aff32a578ccd8d69f04e9e42f24624263a6f09b378c1c829e4 on this Windows checkout. A temporary independent index was used for proposed-tree guards. The user's index remains unstaged.
