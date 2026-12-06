# Timeframe and cache architecture

The backend timeframe registry normalizes aliases before resolving series. In particular, `1m` means one minute and `1M` aliases one calendar month. Instrument capability responses tell the frontend which intervals are selectable. Daily is the default analytical interval.

The persistent watchlist policy selects the intersection of the instrument’s capabilities and `1h`, `2h`, `4h`, `1d`, `1wk`, `1mo`. The toolbar displays those six in order. Additional supported intervals are available through Add Interval and are loaded only when selected or when another explicit feature requests them. The browser remembers toolbar preferences locally. A selected-chart lease maintains live data and expires or releases when the interval is no longer viewed. Optional SQLite history accumulated by previous versions remains reusable.

SQLite keys a series by canonical instrument, provider, provider symbol, timeframe, adjustment, session policy, aggregation version and storage schema. The primary key on series and opening timestamp makes confirmed writes idempotent. Dataset revision changes when bar values or corporate actions change. Range reads use UTC epoch-millisecond bounds.

The browser uses bounded application memory and IndexedDB analytics. Hydration requires a matching instrument, provider, symbol, timeframe, adjustment, session, aggregation, dataset revision and analytics schema. When a new verified split revises a price basis, incompatible rows remain in SQLite for preservation and are excluded from reads. Analytics and backtesting invalidate results tied to the old basis. When the available provider data cannot complete the reconstruction, the API reports an incomplete basis.

The backend uses a bounded revision-keyed read cache over SQLite. Upstream requests fill uncovered intervals, schedule obtainable gaps for bounded repair, or refresh the recent correction overlap. An explicit rebuild retrieves the requested series without clearing stored history. Yahoo 2H and 4H reuse the same 1H source series. Binance’s optional 45-minute timeframe uses 15-minute source observations.

Derived equity candles group observations from individual regular session segments. The calendar determines the true segment end during early closes and breaks. Incomplete input buckets do not become confirmed bars. A session-complete shortened bar remains visible and cannot originate a backtest entry signal requiring a full bar.

Analytics uses short-lived, bounded validation observations for immediate reuse when the requested snapshot matches the observed dataset. Longer-lived IndexedDB snapshots require a backend identity check. The displayed series stays mounted during target preparation and switches candle, indicator and viewport state together. See [Chart transition architecture](CHART_TRANSITION_ARCHITECTURE.md).
