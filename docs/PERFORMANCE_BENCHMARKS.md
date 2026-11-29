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
