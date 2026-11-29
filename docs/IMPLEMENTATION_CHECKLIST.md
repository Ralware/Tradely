# Implementation checklist

This checklist follows the original master directive. The subsequent [Portfolio hedge-mode report](PORTFOLIO_HEDGE_MODE.md) covers the updated financial inputs, quote contract, and live delivery.

| Directive area | Status | Work remaining |
|---|---|---|
| 3–4 Repository and CI | Partial | Local lint, tests, guards, dependency audits, and bridge coverage are in place. Hosted verification, a Python lockfile, and comprehensive dead-code review remain open. Public-history remediation requires repository-owner coordination. |
| 5 Exact financial pipeline | Partial | Fixed cross-runtime tick display. Existing SQLite decimal shadows and Decimal FIFO remain. Numeric request inputs, numeric API display fields, and exact quote ingestion still require coordinated changes. |
| 6 Interrupted transactions | Implemented | Status lookup, durable cancellation, loss recovery, and duplicate prevention are covered. Web Locks serialize across supporting tabs. Browser storage must be available. |
| 7 Quote quality | Open | Publish one backend eligibility and expiry contract across quote consumers. Existing checks are described in [market data quality](MARKET_DATA_QUALITY.md). |
| 8 Portfolio accounting and analytics | Open | Historical holdings and cash flows, verified FX, and corporate-action inputs are needed for the requested returns and attribution. CSV import, tags, and correction history remain open. |
| 9–11 Backtesting correctness and execution | Partial | Session-close sampling and bounded-window warm-up are in place. Explicit historical end dates, a full metric audit, exchange execution constraints, borrow and funding costs, and versioned datasets remain open. |
| 12 Strategy research | Open | Persistent experiments, parameter search, robustness analysis, and background jobs need a strategy and dataset contract. |
| 13–15 Analytics and caches | Open | Progressive transmission, chart profiling, incremental history, and coordinated cache bounds need separate implementation and measurement. |
| 16–17 Providers and bridge | Partial | Bridge admission, queue deadlines, and retry jitter are in place. Priority scheduling, cancellation, circuit breakers, byte limits, and broader provider capabilities remain open. |
| 18–23 Watchlist, screener, risk, alerts, journal, news | Open | These require separate functional delivery and tests. Portfolio risk and alerts depend on aligned histories and trustworthy quote eligibility. |
| 24–28 Workspaces and accessibility | Partial | Added recovery controls and risk metric observation hints. App-wide UI, keyboard, accessibility, and workspace expansions remain open. |
| 29–30 Architecture and API types | Open | Broad route extraction, consistent typed responses, generated TypeScript contracts, and static analysis remain open. |
| 31–32 SQLite and backup | Partial | Schema 11 adds cancellation identities with a pre-migration safety copy. Existing backup and restore coverage is exercised. Index profiling, retention, encryption, and worker coordination remain open. |
| 33–34 Security and observability | Partial | Reviewed historical files and strengthened Git tracking guards. Application-wide owner authentication, request bounds, and instrumentation remain open. |
| 35–36 Testing and delivery | Partial | Added targeted unit, integration, browser, and bridge coverage and Windows CI. Automated accessibility, performance gating, packaging, and full startup matrix remain open. |
| 37 Performance | Partial | Measured two backtest workloads. Full baseline and long-running tests remain open. |
| 38–41 Documentation and definition of completion | Partial | The current release changes and verification are documented. The master directive remains incomplete. |
