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

## Six default timeframes and startup recovery

The six-instrument watchlist on this machine contains three Binance listings and three Yahoo listings. The previous policy required 84 series for this watchlist. The new policy requires 36, a 57.1% reduction. For the same three crypto listings, permanent kline subscriptions fell from 45 possible native streams to 18. The benchmark measured klines without an attached trade quote hub, so this count excludes trade subscriptions.

| Live milestone | Ready | Elapsed | Binance HTTP | Yahoo HTTP | Confirmed bars | SQLite allocated bytes | Estimated frame cache |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fresh isolated database, six watchlist instruments | 36/36 | 173.2 s | 179 | 22 | 187,826 | 78,536,704 | 9,846,528 bytes |
| Explicitly re-queued all series on the populated database | 36/36 | 153.5 s | 22 | 32 | 187,826 | 79,679,488 | 10,008,576 bytes |

All cached snapshots were visible within the first five-second sample of the forced verification. Yahoo briefly returned empty data for two derived-series refreshes. The jobs eventually completed, with the confirmed candle count unchanged. Normal startup now checks last-attempt freshness before queuing. A replay of that check and the complete local progress query took 6.879 seconds with zero queued jobs and zero provider requests. The progress endpoint still reported the two retained refresh errors from the earlier forced run, while all 36 cached analytics snapshots remained available. The six-listing results and the earlier two-listing results used different watchlists and policies.

### Controlled watchlist scaling

`python scripts/benchmark_market_startup.py` uses a disposable SQLite database and a Binance fixture transport. The queue covers every required timeframe, while the timed data workload warms daily, 15-minute and derived 45-minute data. The timed warm replay repeats those same windows. Provider request counts are adapter calls to the fixture. No external provider receives this workload.

| Instruments | Jobs before / after | Registration before / after | Revised cold / warm data load | Revised cold / warm fixture calls | Revised SQLite bytes | Revised estimated frame cache |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 160 / 60 | 8.418 s / 0.037 s | 8.591 s / 2.307 s | 41 / 0 | 1,560,576 | 1,081,920 bytes |
| 25 | 400 / 150 | 22.619 s / 0.090 s | 15.580 s / 5.144 s | 101 / 0 | 3,584,000 | 1,560,480 bytes |
| 50 | 800 / 300 | 56.401 s / 0.035 s | 20.162 s / 5.640 s | 201 / 0 | 6,909,952 | 1,254,720 bytes |

Each registration time is a single run. Background processes and filesystem caching vary. The two fixture runs ended at different market-clock minutes, affecting one pagination boundary. The SQLite and frame-cache numbers are allocation estimates for this workload. The browser suite exercises warm timeframe switching, optional interval selection, shared quote updates and progress animation. The revised run did not repeat every historical browser latency measurement on an equivalent watchlist.

### Browser fixture measurements

The comparison journey measured elapsed time from injecting one shared Binance trade to the high label changing, and from the timeframe click to the new chart summary. These single runs include Playwright waiting overhead and occurred during the application regression tests. The isolated wave measurement copies the rendered SVG and its stylesheet into a separate page and records renderer main-thread task time over 2.2 seconds. It excludes compositor and GPU work. The wave fixture recorded zero network requests in both motion modes.

| Measurement | Chromium | Edge |
| --- | ---: | ---: |
| Shared trade to visible comparison update | 416.5 ms | 403.3 ms |
| Default chart switch | 1,019.9 ms | 1,001.9 ms |
| Opening a selected optional chart | 1,070.5 ms | 1,025.8 ms |
| Animated wave renderer task time | 2.9 ms | 3.5 ms |
| Reduced-motion wave renderer task time | 2.2 ms | 1.4 ms |
