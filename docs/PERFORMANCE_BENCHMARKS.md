# Performance benchmarks

## Backtesting runtime

Measured on Windows with an Intel Core i7-1185G7 and Python 3.14.7. The baseline engine came from `b66d53a`. Both versions ran in the same environment using deterministic hourly crypto OHLCV frames. Each version was warmed once. The table gives the median of seven alternating calls per version, using the default strategy. The time includes indicator computation and simulation through result construction. It excludes network, HTTP serialization, and browser rendering.

| Dataset | Baseline | Revised |
|---|---:|---:|
| 5,000 hourly candles | 266.8 ms | 303.4 ms |
| 20,000 hourly candles | 742.4 ms | 760.4 ms |

The revised engine does additional daily sampling and ran slower in these samples. Other verification was active on the same machine, so these numbers measure this run rather than an isolated performance regression. No browser navigation, startup, memory stability, or provider latency target was established.

## Bridge capacity

The baseline queue admitted waiting requests without a maximum. The revised defaults admit three active operations and 48 waiting operations per process. The default wait deadline is ten seconds. Deterministic tests verify immediate rejection above capacity, removal of expired work, and continued queue progress after an upstream failure. These are capacity and behavior checks rather than provider-latency measurements.

With the current queue, one slot is reserved for quote work when concurrency is above one. At the default capacity, two long-running history or metadata operations can occupy slots while a quote starts immediately. Disconnected callers leave the direct quote and cache-bypassing history wait queues. An upstream operation that has already started may run until its provider timeout.

## Prepared analytics payload

The offline benchmark uses deterministic synthetic daily prices, disposable SQLite and gzip level three. On Windows 11 with an Intel Core i7-1185G7 and 16 GiB RAM, the 20,000-bar snapshot measured as follows.

| Retrieval scope | Uncompressed JSON | Gzip |
| --- | ---: | ---: |
| Complete snapshot with all series and metadata | 24,285,477 B | 5,638,125 B |
| Latest 500 candles | 79,486 B | Included below |
| Latest 500 rows of SMA(20) and RSI(14) | 42,439 B | Included below |
| The two 500-row responses combined | 121,925 B | 20,675 B |

The pages reduce the serialized scope for API clients. Each page still decodes the complete stored snapshot, and the normal chart requests the full bundle. Measured median full-snapshot read time was 590 ms. The latest offline daily backtest samples were 41 ms for 600 bars, 198 ms for 5,000, and 719 ms for 20,000, excluding retrieval. These runs overlapped other work on the machine.

Call `GET /api/analytics/precomputed/{instrument_id}/{interval}/page` with `section=candles` or `section=indicators`, a `limit` from 1 through 1,000, and optional repeated `indicator` field names. The first page contains the most recent rows in chronological order. Send the returned `snapshot_id` and `next_offset` on the next request. Restart with the current snapshot if the server returns HTTP 409.

Run `backend/benchmarks/benchmark_pipeline.py` and `backend/benchmarks/benchmark_financial.py` with `backend` on `PYTHONPATH` or in the installed package environment. Cached-navigation frame times, idle CPU, browser heap over extended sessions and live provider throughput remain unmeasured.

## Native chart engine

`scripts/benchmark_chart_engine.py --iterations 1000` ran Tradely's shared renderer in headless Edge 158 on Windows. It used deterministic in-memory OHLCV, a 1,200 × 700 chart, 50 trendlines, and 1,000 additional replay bars after each initial dataset. Cached render repeats with the input and modules already in memory. Paint waits for two animation frames. Replay timings cover prefix creation and native-series submission. Drawing timings cover hit testing and magnet coordinate conversion. Provider requests, React rendering and indicator calculations are outside these timing intervals.

| Initial bars | Initial ingest / paint | Cached ingest / paint | Replay step median / p95 | Rewind 1,000 bars | Drawing median / p95 | Six type switches and paint |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 47.1 / 141.8 ms | 12.2 / 38.2 ms | 0.1 / 0.3 ms | 2.7 ms | 0.5 / 1.3 ms | 85.1 ms |
| 10,000 | 74.5 / 113.2 ms | 80.3 / 115.3 ms | 0.4 / 1.3 ms | 1.8 ms | 0.5 / 0.9 ms | 373.2 ms |
| 50,000 | 347.4 / 462.5 ms | 550.1 / 648.9 ms | 2.6 / 4.1 ms | 5.2 ms | 0.1 / 0.3 ms | 2,051.9 ms |

The browser reported approximate used JavaScript heap before and after replay and chart-type switches of 6.5 / 16.3 MB, 33.5 / 58.5 MB, and 99.7 / 178.6 MB, respectively. These snapshots include pending garbage collection and do not measure retained heap. In each run, the chart finished with the same seven canvases it started with and removed all of them on disposal. The test covers sustained repeated interaction and cleanup, with multi-hour browser and live-provider stability still unmeasured.

The separate 10,000-bar indicator regression timed initialization at 353.2 ms, 200 forward steps at 378.9 ms total, and rewind with independent calculation at 105.2 ms in one run after the SMC completed-period optimization. Results from these runs are machine-specific observations.
