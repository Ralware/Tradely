# Tradely engineering overhaul checklist

This checklist tracks the 35-section directive, the subsequent requirement to remove sign-in, and the request for app-rendered controls and dialogs. Detailed verification and owner actions are recorded in the [overhaul report](OVERHAUL_REPORT.md).

| Directive | Status | Delivered and outstanding |
| --- | --- | --- |
| 1–3 Repository audit and visual preservation | PARTIALLY IMPLEMENTED | Audited the paths changed in this pass and compared all five route shells at desktop and mobile sizes. A repository-wide dead-code, dependency-license, and accessibility audit remains open. |
| Follow-up on sign-in and browser controls | IMPLEMENTED AND VERIFIED | The running loopback app opens directly. Browser journeys cover custom color and option selection, modal focus, and the absence of native pickers on the five routes. |
| 4 Security and privacy | PARTIALLY IMPLEMENTED | Exact Host/Origin checks, peer validation, request limits, configured bridge URL validation, redacted validation errors, and index/CI guards. Complete external URL, logging and sensitive API review remains open. |
| 4 Public history remediation | REQUIRES OWNER AUTHORIZATION | Verify credential exposure and coordinate rotation, private retention, and any Git history cleanup. |
| 5 CI and reproducible installation | IMPLEMENTED BUT NOT FULLY VERIFIED | Fixed the Windows quote test deterministically, locked Python, pinned workflow actions, added macOS to the test matrix and made the frontend build verifiable. Local Windows checks passed. Hosted CI, Linux, and macOS execution remain unverified for this working tree. |
| 6 Financial precision | PARTIALLY IMPLEMENTED | Exact provider text where available and decimal portfolio marks/P&L. Verified venue order filters, price/quantity increments and full exactness across backtests and other conversions remain open. |
| 7 Portfolio accounting | PARTIALLY IMPLEMENTED | Existing FIFO, hedge mode, transaction idempotency and recovery remain covered. Append-only corrections, historical holdings and valuations, cash flows, FX, corporate actions, returns, CSV and attribution remain open. |
| 8 Quote quality | PARTIALLY IMPLEMENTED | Unified live eligibility and exclusive expiry, with exact marks and stale-write protection. Broader historical quality, provider entitlement and clock diagnostics remain open. |
| 9–10 Data providers and bridge | PARTIALLY IMPLEMENTED | Bounded quote caches, a reserved quote slot, disconnect cleanup for queued work and queue diagnostics. Cancellation inside the vendored in-flight operations, licensed equity adapters and live provider verification remain open. |
| 11 Indicators | PARTIALLY IMPLEMENTED | Retained the working tree's MLMA/SMC and backed indicator preferences. Tested the existing calculations and settings flows. A full parity audit, reusable registry and backend SMC calculation remain open. |
| 12–13 Analytics performance and cache architecture | PARTIALLY IMPLEMENTED | Revision-pinned history pages, selective indicator responses, shared browser payload budget, cancellation and stale-publication checks. The existing chart still consumes the full bundle. Incremental calculations and extended memory profiling remain open. |
| 14–15 Backtesting execution and metrics | PARTIALLY IMPLEMENTED | Existing next-open, protective-stop and fee coverage. Daily return alignment, volatility, payoff, recovery, drawdown bars, and streaks. Exchange fills, leverage, funding, borrow, full independent metric parity and evaluation end dates remain open. |
| 16–17 Strategy and research workflows | NOT IMPLEMENTED | General strategy definitions, out-of-sample and walk-forward analysis, data versioning and persistent research jobs remain open. |
| 18 Portfolio risk | NOT IMPLEMENTED | Risk analytics require verified, aligned histories and cash-flow-aware valuations. |
| 19–20 Watchlists, screeners and alerts | NOT IMPLEMENTED | Additional watchlist organization, screening jobs and persistent alerts remain open. |
| 21 News | PARTIALLY IMPLEMENTED | Existing provider, search and caching covered by the browser suite. Provider fallback, announcements, calendars, bookmark/read state and retention work remain open. |
| 22 Trading journal | NOT IMPLEMENTED | Persistent lifecycle notes, tags, attachments and strategy reporting remain open. |
| 23 Database | PARTIALLY IMPLEMENTED | Serialized quote snapshot validation and writes. The existing indicator-preferences migration and backup round trip passed. Broader schema and contention work remain open. |
| 24 Backup and recovery | PARTIALLY IMPLEMENTED | Existing integrity, isolated restore and dry-run paths passed. Authenticated encryption, scheduled off-device backups and retention diagnostics remain open. |
| 25 Backend structure | PARTIALLY IMPLEMENTED | Extracted snapshot paging from the API and reused one quote validator. Decomposition and generated client types remain open. |
| 26 Frontend internals | PARTIALLY IMPLEMENTED | Cache ordering, coordinated eviction, shared candle cancellation and modal picker keyboard behavior. Keep testing long sessions and concurrent tabs. |
| 27 Observability | PARTIALLY IMPLEMENTED | Framework validation no longer echoes submitted values. Comprehensive correlations, sanitized rotating logs and resource diagnostics remain open. |
| 28–29 Benchmarks and tests | PARTIALLY IMPLEMENTED | Recorded deterministic payload benchmarks and Windows unit, browser, coverage and build results. Full latency, long-duration and platform benchmarks remain open. |
| 30 Installation and runtime | PARTIALLY IMPLEMENTED | Hashed Python requirements and shared API port. Isolated Windows runtime and Unix syntax checks passed. Full launcher matrix and packaging remain open. |
| 31–35 Documentation, overall delivery and release | PARTIALLY IMPLEMENTED | Updated operational and calculation docs, test results and owner remediation. Release sign-off remains open. |
