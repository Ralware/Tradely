"""Run from the repository root with the backend package installed."""

import os
import statistics
import time

import numpy as np
import pandas as pd
from app.services.backtest import run_trend_breakout_backtest as run
from app.services.indicators import compute_indicators

runs = int(os.getenv("TRADELY_BENCH_RUNS", "3"))
if runs < 2:
    raise ValueError("At least two timed samples required")

for n in (10000, 20000, 50000):
    x = np.arange(n)
    p = 100 + np.sin(x / 10) + x / 1000
    f = pd.DataFrame(
        dict(open=p, close=p, high=p + 1, low=p - 1, volume=1000 + x % 123),
        index=pd.date_range("2019", periods=n, freq="1h", tz="UTC"),
    )
    for func in (
        compute_indicators,
        lambda f: run(f, market="crypto", interval="1h", cost_bps_per_side=0),
    ):
        times = []
        for i in range(runs + 1):
            start = time.perf_counter()
            func(f)
            times.append(time.perf_counter() - start)
        print(
            n,
            "indicators" if func is compute_indicators else "backtest",
            "median/p95/sample SD (ms)",
            round(statistics.median(times[1:]) * 1000, 2),
            round(float(np.percentile(times[1:], 95)) * 1000, 2),
            round(statistics.stdev(times[1:]) * 1000, 2),
        )
