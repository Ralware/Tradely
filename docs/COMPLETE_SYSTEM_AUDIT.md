# Tradely system audit

The audited checkout started at `383f5e9262dbc28f50e8ecae5c54fb31667770a9` with a clean tracked tree. The isolated Windows baseline completed 324 backend tests and 168 frontend tests. The technical rating constituent regression passes on Windows. The reported macOS result from run 46639130093 could not be reproduced locally. The GitHub Actions API request returned HTTP 403 and there is no local macOS host.

## Findings and disposition

| Findings | Root cause | Changes and evidence |
| --- | --- | --- |
| C-01, C-04, C-06 | The candle cache was keyed by requested dates and SQLite bars were written as a side effect of analytics | Canonical series and chronological coverage in `candle_repository.py` and `market.py`. Range extension and restart use the persistent store. |
| C-02 | Backtest requests bypassed the market cache before checking the calculation cache | Removed the bypass in `routes.py`. Prepared OHLCV and parameter-specific results have independent cache lifecycles. |
| C-03, C-11 | Legacy startup overwrote current instrument and financial provider metadata. Snapshot uniqueness omitted provider identity. | Schema 14 scopes snapshots by provider and adjustment and preserves ledger and historical quote fields. IndexedDB upgrades its analytics schema. |
| C-05, C-08 | Refresh intent fragmented candle caches and stronger snapshot requests could join weaker requests | Shared historical cache identity and separate in-flight refresh intent. |
| C-07, C-09 | Upstream failure and missing history could be presented as a recent cache refresh | Attempt, success and error fields are separate. Yahoo availability and stale fallback are surfaced. |
| C-10, C-12 | Equity interval support and refreshes depended on the bridge and chart navigation | Session aggregation and startup watchlist jobs implement background coverage. |
| C-13, C-14 | Chart polling lacked provider finality events and a synchronized close boundary | Binance kline ingestion, separated forming state and local countdown. |
| C-15, C-16 | No period range service or UI | Daily series extrema cache, three range cards, configurable periods and overlays. |
| C-17 | Floating-point noise can flip nominally equal price and moving average votes | Treat differences within four representable floating-point steps as ties. Keep the original regression and verify a one-ULP tie and a material difference. |
| C-18 | Verified quote policy matched the retired Binance fallback signature, and stock delays could otherwise prevent manual entry | Validate the timestamped Binance adapter contract and separate Yahoo display valuation from transaction eligibility. Signed manual-price entry preserves ledger checks. |

## Audit scope

Reviewed provider adapters and symbol resolution, FastAPI routes, quote and portfolio services, local access middleware, schema migration, ledger and backup paths, technical analysis and strategy calculations, analytics jobs, React chart updates, browser caches and watchlist integration, news, launch scripts, dependency locks, CI, and automated test fixtures.

See [final verification](FINAL_VERIFICATION_REPORT.md) for remaining gaps and test evidence.
