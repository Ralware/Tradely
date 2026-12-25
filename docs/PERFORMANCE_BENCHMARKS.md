# Performance benchmarks

The Phase II report compares the current pipeline and production browser build against `09073565d0d2b678b7d3a6e7f23416e5f5d22143`. Its archive measurements include the one-time index build, repeated reads and disk footprint. [Phase II performance](verification/BACKTESTING_PHASE_II.md#performance)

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

## Backtest pipeline baseline and release

Each pipeline case used three repetitions on Windows, deterministic hourly observations, and disposable SQLite and gzip archives. The baseline was extracted from upstream main at the audited commit. The low-trade fixture uses a drifting oscillation. The higher-frequency fixture uses repeated price reversals with short configured lookbacks. The release removes the arbitrary minimum warm-up and normalized lot rounding, so the high-frequency fixture can produce a different sequence of trades. The benchmark checks accounting on both paths.

Each timing cell is median/P95 in milliseconds. Cold includes indicator computation, simulation and statistics plus insertion into the result cache. Warm measures an exact result-cache hit. The scripted cache hit rate was 1 of 2 per sample with zero provider requests. Peak working set is the process high-water mark observed by the end of each case. The [raw measurements](verification/BACKTESTING_BENCHMARKS.json) also include indicator, dataset encoding and response serialization measurements.

| Candles | Trade frequency | Cold baseline | Cold release | Warm baseline | Warm release |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1,000 | low | 171.59/190.18 | 161.54/210.65 | 1.41/2.78 | 0.01/0.28 |
| 1,000 | high | 131.11/150.68 | 169.90/179.76 | 1.90/2.33 | 0.00/0.01 |
| 5,000 | low | 729.82/731.35 | 769.87/776.51 | 10.75/13.30 | 0.00/0.01 |
| 5,000 | high | 715.77/770.63 | 736.96/765.84 | 13.81/14.64 | 0.00/0.01 |
| 10,000 | low | 1,105.04/1,127.11 | 1,287.22/1,419.65 | 17.37/22.01 | 0.00/0.01 |
| 10,000 | high | 1,331.67/1,651.00 | 1,606.15/1,625.09 | 32.39/40.22 | 0.01/0.01 |
| 25,000 | low | 2,666.68/2,703.28 | 3,868.02/4,443.89 | 54.55/54.93 | 0.01/0.01 |
| 25,000 | high | 2,960.20/3,313.09 | 2,842.27/2,974.44 | 74.56/76.38 | 0.01/0.01 |
| 50,000 | low | 5,181.30/7,537.51 | 5,752.15/6,711.78 | 96.60/195.82 | 0.00/0.01 |
| 50,000 | high | 7,262.84/7,855.99 | 5,734.02/6,549.84 | 195.29/310.16 | 0.00/0.00 |
| 100,000 | low | 11,200.10/12,800.27 | 12,698.75/13,099.44 | 176.93/222.82 | 0.00/0.01 |
| 100,000 | high | 12,456.65/12,703.93 | 10,416.09/10,775.32 | 318.32/331.07 | 0.01/0.01 |

### Retrieval, validation and archive stages

Each cell shows baseline → release. SQLite is the local historical data retrieval measurement. Archive measurements include immutable inputs and the complete simulation manifest.

| Candles | Fixture | SQLite | Coverage | Indicators | First archive | Repeated archive | Full reopen |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | low | 8.47/8.53 → 12.15/15.00 | 11.05/13.11 → 15.40/16.54 | 95.74/119.87 → 90.66/106.97 | 27.62/51.64 → 29.77/32.62 | 46.69/47.25 → 25.51/28.91 | 8.00/9.41 → 17.88/25.51 |
| 1,000 | high | 7.59/8.27 → 11.23/12.80 | 8.57/12.22 → 12.24/13.13 | 78.24/83.19 → 78.48/116.94 | 23.38/24.70 → 20.88/22.75 | 31.09/32.85 → 26.89/41.99 | 5.16/5.23 → 12.84/15.10 |
| 5,000 | low | 29.26/37.20 → 26.67/30.25 | 35.68/40.16 → 42.22/46.59 | 302.53/345.04 → 300.36/449.95 | 70.96/82.58 → 65.13/81.38 | 82.98/85.26 → 42.39/47.78 | 23.94/24.19 → 35.42/35.76 |
| 5,000 | high | 29.49/31.98 → 29.60/30.74 | 39.88/44.77 → 40.37/42.85 | 352.25/442.51 → 355.25/356.89 | 60.55/61.81 → 50.28/61.20 | 69.96/79.86 → 52.45/71.24 | 23.25/28.49 → 25.74/30.58 |
| 10,000 | low | 63.75/65.49 → 58.06/59.30 | 63.07/70.59 → 62.75/89.55 | 589.80/725.05 → 691.48/699.10 | 95.06/110.36 → 132.31/144.18 | 105.80/118.93 → 75.34/87.45 | 29.63/39.57 → 61.53/61.99 |
| 10,000 | high | 40.71/64.84 → 78.63/96.57 | 50.58/74.72 → 87.64/111.26 | 588.09/865.13 → 785.70/938.43 | 88.69/90.32 → 125.49/138.34 | 117.45/183.52 → 122.74/123.89 | 34.21/48.61 → 60.90/72.78 |
| 25,000 | low | 103.64/159.39 → 166.61/167.97 | 142.09/171.44 → 191.54/201.58 | 1,604.23/1,618.85 → 1,767.91/1,899.23 | 207.74/240.79 → 332.35/377.65 | 225.09/232.46 → 155.15/172.73 | 88.89/94.88 → 129.43/137.37 |
| 25,000 | high | 105.57/112.05 → 125.50/155.95 | 128.34/132.80 → 160.50/206.05 | 1,578.88/1,639.09 → 1,347.43/1,441.21 | 157.32/200.53 → 224.27/243.96 | 196.82/262.44 → 175.91/226.85 | 55.19/94.06 → 100.30/101.79 |
| 50,000 | low | 212.99/352.19 → 241.59/307.75 | 241.09/260.36 → 298.19/331.91 | 3,532.62/3,667.30 → 3,297.46/3,718.66 | 384.87/417.28 → 513.95/908.93 | 371.86/837.26 → 270.25/408.60 | 157.80/312.97 → 202.19/254.88 |
| 50,000 | high | 319.02/335.10 → 222.26/477.59 | 351.06/364.43 → 264.82/621.82 | 3,687.29/3,801.89 → 2,656.25/4,233.19 | 448.92/623.87 → 386.86/411.51 | 533.15/563.81 → 333.45/693.99 | 163.47/175.48 → 144.82/201.43 |
| 100,000 | low | 427.41/838.17 → 510.30/701.66 | 482.44/882.78 → 743.47/878.95 | 7,377.06/7,475.29 → 6,623.94/7,207.26 | 715.50/906.61 → 1,106.65/1,365.23 | 712.01/1,223.67 → 481.36/756.06 | 289.49/646.74 → 429.00/622.31 |
| 100,000 | high | 405.78/473.94 → 462.64/509.39 | 476.35/504.76 → 534.19/589.72 | 6,797.94/7,141.43 → 5,201.69/6,027.32 | 587.18/592.45 → 785.14/818.72 | 742.07/948.41 → 746.76/822.44 | 240.55/286.67 → 288.60/296.72 |

### Payload, storage and peak working set

Sizes are decimal MB. Baseline payloads are full results. Release browser payloads are compact. Release full payload sizes are in the raw measurements.

| Candles | Fixture | Trades baseline → release | Browser payload baseline → release | Archive baseline → release | Peak working set baseline → release |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1,000 | low | 0 → 0 | 0.048 → 0.093 | 0.043 → 0.052 | 89.702 → 98.365 |
| 1,000 | high | 17 → 21 | 0.074 → 0.095 | 0.021 → 0.029 | 90.776 → 98.955 |
| 5,000 | low | 0 → 0 | 0.280 → 0.103 | 0.225 → 0.279 | 102.633 → 110.293 |
| 5,000 | high | 100 → 104 | 0.433 → 0.112 | 0.096 → 0.123 | 103.449 → 112.984 |
| 10,000 | low | 0 → 0 | 0.570 → 0.111 | 0.442 → 0.553 | 119.796 → 125.104 |
| 10,000 | high | 205 → 209 | 0.884 → 0.122 | 0.187 → 0.240 | 120.431 → 127.943 |
| 25,000 | low | 0 → 0 | 1.440 → 0.140 | 1.091 → 1.370 | 170.291 → 182.837 |
| 25,000 | high | 517 → 521 | 2.265 → 0.126 | 0.441 → 0.590 | 173.867 → 186.446 |
| 50,000 | low | 0 → 0 | 2.890 → 0.141 | 2.164 → 2.724 | 253.436 → 262.095 |
| 50,000 | high | 733 → 1,042 | 5.065 → 0.140 | 0.780 → 1.175 | 262.951 → 271.426 |
| 100,000 | low | 0 → 0 | 5.790 → 0.144 | 4.311 → 5.433 | 416.174 → 422.810 |
| 100,000 | high | 733 → 2,083 | 11.303 → 0.205 | 1.395 → 2.331 | 447.279 → 440.877 |

### Browser result rendering

The Chromium harness serves the baseline and release builds locally with the same synthetic accounting output. It measures from the Run button click through chart attachment and two animation frames. The result excludes provider waits and simulation. A long task is a browser-reported main-thread task of at least 50 ms. JavaScript heap is a snapshot after rendering.

| Candles | Click to chart baseline median/P95 | Release median/P95 | Longest task baseline → release | Reported heap MB baseline → release |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 109.4/122.9 ms | 109.7/110.3 ms | 0 → 0 ms | 6.347 → 7.297 |
| 5,000 | 192.7/207.7 ms | 105.9/108.5 ms | 65 → 0 ms | 10.213 → 7.246 |
| 10,000 | 342.1/372.1 ms | 109.0/109.8 ms | 115 → 0 ms | 11.301 → 7.355 |
| 25,000 | 577.1/667.3 ms | 108.4/110.0 ms | 174 → 0 ms | 19.527 → 7.470 |
| 50,000 | 1143.1/1157.7 ms | 123.7/124.6 ms | 312 → 0 ms | 19.998 → 7.804 |
| 100,000 | 2459.5/2796.7 ms | 173.1/174.2 ms | 834 → 0 ms | 50.609 → 9.114 |

Four queued 10,000-candle requests with differing capital completed in 1.468 s through the local API. The worker reused the decision arrays on three of four simulations. An exact repeat completed in 0.196 s including coverage, persistence and polling. A nine-trial walk-forward study took 1.869 s, then replayed its verified checkpoints in 0.274 s.

Cold and full-archive paths retain more information and can take longer. Warm results reuse the simulation and decision arrays. Repeated archival calls reuse the dataset snapshot when its recorded observations and provenance are unchanged. Full release exports include benchmark marks and expanded execution evidence. Provider request latencies depend on network and service conditions. The individual live run times are in the [backtesting engineering report](verification/BACKTESTING_OVERHAUL.md#live-provider-probes).
