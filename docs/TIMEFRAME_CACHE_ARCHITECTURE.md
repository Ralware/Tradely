# Timeframe and cache architecture

The backend timeframe registry normalizes aliases before resolving series. In particular, `1m` means one minute and `1M` aliases one calendar month. Instrument capability responses tell the frontend which intervals are selectable. Daily is the default analytical interval.

SQLite keys a series by canonical instrument, provider, provider symbol, timeframe, adjustment, session policy, aggregation version and storage schema. The primary key on series and opening timestamp makes confirmed writes idempotent. Dataset revision changes when bar values or corporate actions change. Range reads use UTC epoch-millisecond bounds.

The browser uses bounded application memory and IndexedDB analytics. The backend uses a bounded revision-keyed read cache over SQLite. Upstream requests fill uncovered intervals or refresh the recent correction overlap. An explicit rebuild retrieves the requested series without clearing stored history. The SQLite database retains every accepted completed candle.

Derived equity candles group observations from individual regular session segments. The calendar determines the true segment end during early closes and breaks. Incomplete input buckets do not become confirmed bars. A session-complete shortened bar remains visible and cannot originate a backtest entry signal requiring a full bar.
