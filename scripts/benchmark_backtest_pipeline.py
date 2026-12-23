"""Benchmark deterministic local research with isolated SQLite and archives."""
import argparse
import json
import statistics
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd


def peak_process_bytes() -> int:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class MemoryCounters(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (field, ctypes.c_size_t) for field in (
                    "peak_working_set", "working_set", "peak_paged", "paged", "peak_nonpaged",
                    "nonpaged", "pagefile", "peak_pagefile",
                )
            ]

        info = MemoryCounters()
        info.size = ctypes.sizeof(info)
        current = ctypes.windll.kernel32.GetCurrentProcess
        current.restype = wintypes.HANDLE
        memory = ctypes.windll.psapi.GetProcessMemoryInfo
        memory.argtypes = (wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD)
        return int(info.peak_working_set) if memory(current(), ctypes.byref(info), info.size) else 0
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak if sys.platform == "darwin" else peak * 1024)


def benchmark(args):
    sys.path.insert(0, str(args.source.resolve()))
    from app.core.candle_repository import CandleRepository, SeriesKey, epoch
    from app.core.database import Database
    from app.research import experiments
    from app.research.coverage import validate_history
    from app.services.backtest import run_trend_breakout_backtest
    from app.services.indicators import trend_indicators
    from app.services.strategy_config import StrategyConfig
    from app.services.technical_rating_cache import SnapshotCalculationCache
    from app.services.tv_technical_rating import ohlcv_fingerprint

    def timed(name, work):
        start = perf_counter()
        output = work()
        samples.setdefault(name, []).append(1000 * (perf_counter() - start))
        return output

    for size in args.sizes:
        for frequency in ("low", "high"):
            x = np.arange(size)
            price = 100 + np.sin(x / 10) + x / 1000
            config = StrategyConfig()
            if frequency == "high":
                price = 100 + (x % 96) * 0.5 - 40 * ((x % 96) >= 48)
                config = StrategyConfig(sma_fast_period=4, sma_slow_period=12, atr_period=4, min_adx=0,
                                        rsi_period=3, donchian_entry_period=3, donchian_exit_period=3, min_rvol=0)
            index = pd.date_range(end=pd.Timestamp("2026-01-01", tz="UTC"), periods=size, freq="h")
            closes = index + pd.Timedelta(1, unit="h")
            frame = pd.DataFrame(dict(open=price, high=price + 0.3, low=price - 0.3,
                                      close=price, volume=1000 + x % 123), index=index)
            frame.attrs["close_times"] = dict(zip(index.map(pd.Timestamp.isoformat), closes.map(pd.Timestamp.isoformat), strict=True))
            with tempfile.TemporaryDirectory(prefix="tradely-backtest-benchmark-") as folder:
                path = Path(folder) / "benchmark.db"
                database = Database(path)
                database.initialize()
                repo = CandleRepository(database)
                key = SeriesKey("crypto:BINANCE:BTCUSDT", "binance", "BTCUSDT", "1h", "unadjusted", "utc", "native")
                series = repo.series(key)["id"]
                left, right = epoch(index[0]), epoch(closes[-1])
                repo.merge(series, frame, source="fixture", coverage=(left, right))
                fingerprint = ohlcv_fingerprint(frame)
                samples = {}
                for _ in range(args.repeats):
                    loaded = timed("sqlite", lambda: repo.read(series, left, right))
                    prepared, _ = timed("coverage", lambda: validate_history(
                        loaded, "crypto", "BINANCE", "1h", None, closes[-1], 220, True))
                    timed("indicators", lambda: trend_indicators(prepared, strategy_config=config))
                    optimized = hasattr(experiments, "summary")
                    cache = SnapshotCalculationCache(max_entries=1, **({"clone": dict} if optimized else {}))
                    kwargs = dict(market="crypto", interval="1h", direction_mode="long_short", strategy_config=config)

                    def execute():
                        return cache.get_or_compute(key=(size, frequency), scope="fixture", ttl_seconds=60,
                                                    compute=lambda: run_trend_breakout_backtest(prepared, **kwargs))

                    result, _ = timed("cold_simulation_cache", execute)
                    _, hit = timed("warm_simulation_cache", execute)
                    assert hit and np.isclose(result["initial_capital"] + result["net_pnl"], result["final_equity"])
                    raw = timed("full_serialization", lambda: experiments.encode(result))
                    compact = timed("compact_serialization", lambda: experiments.encode(
                        experiments.summary(result))) if optimized else raw
                    inputs = timed("dataset_serialization", lambda: experiments.dataset(prepared, result))
                    timed("dataset_encoding", lambda: experiments.encode(inputs))
                    with tempfile.TemporaryDirectory(dir=folder) as archive_dir:
                        archive_path = Path(archive_dir) / "trial.db"
                        record = dict(result, fingerprint=fingerprint, availability_digest=f"{left}/{right}/1h")
                        identity = timed("archive", lambda: experiments.archive(archive_path, dict(record),
                                                                                {"interval": "1h"}, prepared))
                        timed("repeated_archive", lambda: experiments.archive(archive_path, dict(record),
                                                                               {"interval": "1h"}, prepared))
                        timed("reopen", lambda: experiments.reopen(archive_path, identity))
                        archive_bytes = sum(file.stat().st_size for file in Path(archive_dir).rglob("*.gz"))
                print(json.dumps({
                    "candles": size, "fixture": frequency, "trades": result["trade_count"],
                    "full_bytes": len(raw), "compact_bytes": len(compact), "archive_bytes": archive_bytes,
                    "cache_hits": 1, "cache_requests": 2, "provider_requests": 0,
                    "process_peak_bytes": peak_process_bytes(),
                    "median_p95_ms": {stage: [round(statistics.median(times), 2), round(float(np.percentile(times, 95)), 2)]
                                      for stage, times in samples.items()},
                }), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("backend"))
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 5000, 10000, 25000, 50000, 100000])
    parser.add_argument("--repeats", type=int, default=3)
    options = parser.parse_args()
    if not 2 <= options.repeats <= 20 or any(not 240 <= size <= 100000 for size in options.sizes):
        parser.error("Use 2 to 20 repetitions and 240 to 100000 candles")
    benchmark(options)
