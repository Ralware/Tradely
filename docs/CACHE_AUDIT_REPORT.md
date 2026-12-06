# Cache audit report

The original in-process candle cache loaded different date ranges independently. Precomputed analytics wrote a separate candle copy to SQLite. Backtesting bypassed historical reads and the frontend treated refresh intent as a distinct cache entry.

The candle repository now owns confirmed OHLCV and successful retrieval windows. Different ranges share a series. Rapid overlapping requests coordinate at the instrument lock. SQLite writes use WAL and a transaction that includes identity, changed rows, coverage and revision. Provider errors retain a previous usable collection and expose the failure separately from the last successful scan.

The diagnostics endpoint reports actual HTTP counts from adapter transport, cache metrics, series revisions, count and bounds, queue state, SQLite size, and stream status. Queue market-call counts are identified separately. Browser cache metrics remain available through frontend instrumentation.
