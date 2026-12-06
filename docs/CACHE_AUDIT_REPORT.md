# Cache audit report

The original in-process candle cache loaded different date ranges independently. Precomputed analytics wrote a separate candle copy to SQLite. Backtesting bypassed historical reads and the frontend treated refresh intent as a distinct cache entry.

The candle repository now owns confirmed OHLCV and successful retrieval windows. Different ranges share a series. Rapid overlapping requests coordinate at the instrument lock. SQLite writes use WAL and a transaction that includes identity, changed rows, coverage and revision. Provider errors retain a previous usable collection and expose the failure separately from the last successful scan.

The diagnostics endpoint reports actual HTTP counts from adapter transport, cache metrics, series revisions, count and bounds, queue state, SQLite size, and stream status. Queue market-call counts are identified separately. Browser cache metrics remain available through frontend instrumentation.

Requested windows, scanned ranges and confirmed observations have separate meanings. The candle endpoint reports the original request, the saved scan windows, provider availability and the verified available first and last observations with a count. A scan can contain holes. Expected exchange closures stay outside the repair queue. A reported gap stays pending across successful partial retries and restarts until the expected observations are present on the active price basis. Bounded retries can exhaust an obtainable gap, while gaps outside Yahoo’s retention become unavailable.

The price basis revision tracks verified split revisions. Older incompatible observations and current comparable observations have distinct read eligibility, and derived series retain the source revision. The browser requires the full dataset identity to hydrate or reuse analytics. The six-interval watchlist policy reduces mandatory scheduling, while existing optional history and independently requested backtest data remain available.
