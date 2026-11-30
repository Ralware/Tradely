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
