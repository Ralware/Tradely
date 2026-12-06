# Cache performance benchmarks

Windows local environment used an Intel Core i7-1185G7 with four physical cores, eight logical threads and approximately 16 GiB RAM. The controlled comparison generated the same daily OHLCV fixture for both revisions and injected a 15 ms response delay per instrumented HTTP request. The baseline used the TradingView bridge HTTP contract through a mock transport. Its count excludes any network calls the bridge would have made upstream. The revised measurement counted Binance adapter HTTP calls through a mock transport.

| Operation | Baseline | Revised | Baseline / revised HTTP calls |
| --- | ---: | ---: | ---: |
| Cold 90-day load | 103.90 ms | 138.49 ms | 1 / 3 |
| Warm 90-day load | 0.21 ms | 8.57 ms | 0 / 0 |
| Overlapping 30-day load | 61.12 ms | 13.22 ms | 1 / 0 |
| Extend to 180 days | 109.63 ms | 105.94 ms | 1 / 1 |
| Restart and reload 180 days | 76.79 ms | 28.32 ms | 1 / 0 |
| SQLite allocated storage in this workload | 0 bytes | 262,144 bytes | — |

The cold Binance path verified the pair and sampled its server clock. The revised warm result includes SQLite series and coverage queries. The 180-day extension retrieved only the older uncovered interval. The baseline fetched the whole range.

The Chromium portfolio fixture recorded three visible mark updates in 349 ms after injecting one Binance trade into the real local SSE path. Chromium timing used the same 320-bar fixture, warmed daily and hourly views, a 1280 × 850 viewport and six alternating switches. Time was measured from clicking the timeframe tab to seeing its chart summary. The reload starts from a warmed browser session.

| Browser or API operation | Baseline | Revised |
| --- | ---: | ---: |
| Median warm timeframe navigation | 116.8 ms | 84.8 ms |
| Browser reload to daily chart | 330.4 ms | 171.5 ms |
| Repeated backtest API response with a cached result | 23.3 ms | 13.2 ms |

The isolated live startup prepared 28 of 28 series and stored 363,953 bars in 272.3 seconds. This has no baseline equivalent because the baseline did not prepare the same persistent series. A second revised cache benchmark under parallel test load measured 33.63 ms for the warm read and zero HTTP requests. Live rendering, memory consumption and price-range calculation before-and-after measurements remain open.
