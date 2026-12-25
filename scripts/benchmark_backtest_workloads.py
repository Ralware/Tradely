"""Measure direction modes, component reuse, statistics and bounded job execution."""
import json
import statistics
from time import perf_counter, sleep
from unittest.mock import patch

import numpy as np
import pandas as pd
from app.research.jobs import ResearchJobs
from app.services import backtest
from app.services.indicators import indicator_cache
from app.services.strategy_config import StrategyConfig


def main():
    bars = np.arange(25_000)
    price = 100 + (bars % 96) * .5 - 40 * ((bars % 96) >= 48)
    labels = pd.date_range("2014", periods=len(bars), freq="h", tz="UTC")
    history = pd.DataFrame(dict(open=price, high=price + .3, low=price - .3, close=price, volume=1000 + bars % 123),
                           index=labels)
    bearish = history.assign(open=200 - history.open, high=200 - history.low,
                             low=200 - history.high, close=200 - history.close)
    alternating = pd.concat((history.iloc[:len(history)//2], bearish.iloc[len(history)//2:]))
    base = dict(sma_fast_period=4, sma_slow_period=12, atr_period=4, min_adx=0, rsi_period=3,
                donchian_entry_period=3, donchian_exit_period=3, min_rvol=0)
    statistics_samples = []
    calculate_statistics = backtest.performance_metrics

    def metrics(**options):
        started = perf_counter()
        result = calculate_statistics(**options)
        statistics_samples.append(1000 * (perf_counter() - started))
        return result

    def sample(call):
        elapsed, trades = [], []
        for _ in range(3):
            started = perf_counter()
            result = call()
            elapsed.append(1000 * (perf_counter() - started))
            trades.append(result["trade_count"])
        return {"median_ms": round(statistics.median(elapsed), 2),
                "p95_ms": round(float(np.percentile(elapsed, 95)), 2), "trades": trades}

    def simulation(frame, *, scope=None, config=None, direction="long_short"):
        return backtest.run_trend_breakout_backtest(frame, market="crypto", interval="1h", direction_mode=direction,
                                                    strategy_config=StrategyConfig(**(config or base)), cache_scope=scope)

    as_measured = {}
    with patch.object(backtest, "performance_metrics", metrics):
        for direction, frame in (("long_only", history), ("short_only", bearish), ("long_short", alternating)):
            as_measured[direction] = sample(lambda: simulation(frame, direction=direction))
        flat = history.assign(open=100., high=101., low=99., close=100.)
        as_measured["no_trade"] = sample(lambda: simulation(flat))
        for reuse in (False, True):
            scope = "cached-sweep" if reuse else "cold-sweep"
            started = perf_counter()
            before = indicator_cache.info()
            trials = []
            for window in (3, 4, 5, 6, 7, 8):
                if not reuse:
                    indicator_cache.invalidate(scope)
                    backtest.decision_cache.invalidate(scope)
                trials.append(simulation(history, scope=scope, config={**base, "donchian_entry_period": window}))
            as_measured["cached_sweep" if reuse else "cold_sweep"] = {
                "ms": round(1000 * (perf_counter() - started), 2),
                "indicator_hits": indicator_cache.info()["hits"] - before["hits"],
                "trades": [t["trade_count"] for t in trials],
            }
        as_measured["statistics"] = {"median_ms": round(statistics.median(statistics_samples), 2),
                                     "p95_ms": round(float(np.percentile(statistics_samples, 95)), 2)}
        jobs = ResearchJobs()
        try:
            started = perf_counter()
            batch = [jobs.start(str(i), f"benchmark {i}", lambda: simulation(history)) for i in range(4)]
            while jobs.active():
                sleep(.005)
            elapsed_ms = 1000 * (perf_counter() - started)
            assert all(jobs.get(job["id"])["stage"] == "completed" for job in batch)
            as_measured["four_concurrent_submissions"] = {"batch_ms": round(elapsed_ms, 2), "worker_limit": 1}
        finally:
            jobs.close()
    print(json.dumps({"candles": len(bars), **as_measured}))


if __name__ == "__main__":
    main()
