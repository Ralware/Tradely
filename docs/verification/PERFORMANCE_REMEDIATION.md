# Measured performance

Windows, Intel Core i7-1185G7, Python 3.13.5, uv 0.11.9, Node 24.20.0. Locked packages. An isolated f892007 source export and the revised backend used the same interpreter. CPU load varied during concurrent tests. Measurements are descriptive.

## Research

Use scripts/benchmark_research.py with TRADELY_BENCH_SIZES set to 1000,10000,50000,100000. For the baseline, use the same driver with the original backend on PYTHONPATH. Deterministic hourly UTC sinusoid with linear drift and periodic volume. One warm-up and three timed samples per operation. Values are median / interpolated p95 in milliseconds. With three samples the tail estimate is weak.

| Rows | Indicators before | Indicators after | Simulation before | Simulation after |
|---:|---:|---:|---:|---:|
| 1,000 | 45.36 / 48.39 | 30.50 / 36.36 | 57.04 / 57.76 | 27.56 / 36.05 |
| 10,000 | 103.90 / 105.79 | 100.27 / 101.07 | 246.74 / 257.32 | 129.00 / 169.31 |
| 50,000 | 295.01 / 298.39 | 300.68 / 322.07 | 910.84 / 1092.54 | 667.04 / 679.91 |
| 100,000 | 490.66 / 491.08 | 589.17 / 604.50 | 1801.17 / 1903.86 | 1226.27 / 1301.53 |

The trend path computes only its required columns and iterates open and close pairs together. All workloads had zero trades, 1,000 final equity, zero reconciliation error and N − 219 equity points. Separate active-trade tests check settlement. Full indicators were slower at larger scales. The ordinary CI script also showed variability, with a 10,000-row baseline of 250.07 ms and a loaded rerun at 323.76 ms. The subsequent quieter run measured 86.82 ms for the same 10,000 rows. These timings exclude API coverage, provider I/O and archival.

## Storage and chart workloads

The financial benchmark measured full FIFO read and replay medians of 13.72, 75.45 and 668.17 ms for 100, 1,000 and 10,000 rows. Cached medians were 2.31, 2.91 and 1.86 ms. The offline startup script measured 50 instruments and 65,550 candles, 22.78 seconds cold, 3.20 seconds warm, 151 then zero fixture requests, 6,762,496 SQLite bytes and 3,835,488 estimated frame cache bytes.

Edge 159.0.4402.55 at 1280×800, native Vite chart benchmark, 200 steps. Initial paints at 1k, 10k and 50k took 53.5, 47.9 and 165.6 ms. Step median / p95 was 0.1 / 0.2, 0.2 / 0.4 and 0.9 / 1.3 ms. The 50k cached paint took 229.9 ms and switching with paint took 702.1 ms. Heap rose from 107.3 to 301.6 MB during the largest case. Canvas cleanup passed. A separate disposable Chromium SuperView test with 10k rows measured 1,256 ms cold, 460 ms cached return and 11,854 ms playback. Heap was 22.3 MiB initially, 83.1 before GC and 24.4 retained.

Large chart switches, provider warming and full ledger replay remain expensive. No longitudinal memory conclusion follows from these samples. Comparable pre-change browser data, backup throughput, full endpoint percentiles and a multi-hour soak were not measured.

## Final paired repeat

After the browser workloads ended, the revised benchmark driver was run against each backend sequentially, baseline first. Reconciliation checks ran outside each timed section. The cadence and synthetic data match the earlier table. The quieter run shows why absolute wall times should be compared within a pair.

| Rows | Indicators before | Indicators after | Simulation before | Simulation after |
|---:|---:|---:|---:|---:|
| 1,000 | 32.55 / 34.82 | 23.23 / 24.71 | 47.19 / 56.02 | 22.16 / 23.52 |
| 10,000 | 81.86 / 82.30 | 50.72 / 51.46 | 133.09 / 140.25 | 82.93 / 87.20 |
| 50,000 | 192.07 / 208.96 | 193.87 / 231.02 | 552.30 / 577.77 | 375.50 / 382.85 |
| 100,000 | 336.43 / 342.05 | 347.25 / 362.14 | 1105.41 / 1107.42 | 715.48 / 723.61 |

The last high-load run during other checks took 1,242.76 ms at 50,000 rows. All individual results are machine and load dependent.
