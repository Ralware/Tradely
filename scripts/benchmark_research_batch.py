"""Measure actual and resumed trials with deterministic, disposable 1H candles."""
import argparse
import json
import tempfile
from itertools import islice
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from app.research.coverage import validate_history
from app.research.experiments import dataset, store
from app.research.study_requests import research_dataset_root
from run_research_batch import run


def measure(folder: Path, trials: int, workers: int) -> None:
    database = folder / "fixture.sqlite3"
    labels = pd.date_range("2025-01-01", periods=720, freq="h", tz="UTC")
    x = np.arange(len(labels))
    prices = 100 + (x % 96) * 0.5 - 40 * ((x % 96) >= 48)
    frame = pd.DataFrame({"open": prices, "high": prices + .3, "low": prices - .3, "close": prices,
                          "volume": 1000 + x % 123}, index=labels)
    frame, _ = validate_history(frame, "crypto", "BINANCE", "1h", None, labels[-1] + pd.Timedelta("1h"), 0, True)
    instrument = {"instrument_id": "crypto:BINANCE:BTCUSDT"}
    saved = dict(instrument=instrument, market="crypto", exchange="BINANCE", interval="1h", adjustment_mode="unadjusted",
                 dataset_revision="benchmark-fixture", execution_mode="normalized", direction_mode="long_short",
                 data_quality_policy="strict_verified", currency="USDT", execution_assumptions={"cost_bps_per_side": 0})
    snapshot = dataset(frame, saved)
    snapshot["registered"] = saved
    dataset_id = store(research_dataset_root(database), snapshot)
    manifest, ledger = folder / "plans.jsonl", folder / "batch.sqlite3"

    # Each plan reserves four training folds, three validation windows and one holdout.
    candidates = (
        dict(sma_fast_period=4, sma_slow_period=12, atr_period=4, min_adx=0, rsi_period=3, min_rvol=0,
             donchian_entry_period=entry, donchian_exit_period=exit_period, initial_stop_atr=stop)
        for stop in range(1, 21) for entry in range(3, 17) for exit_period in range(3, 17)
    )
    remaining = trials
    plans = []
    while remaining:
        count = min(49, remaining // 4 - 1)
        parameters = list(islice(candidates, count))
        if len(parameters) != count or not parameters:
            raise ValueError("Trial stage exceeds the fixture parameter space")
        plan = dict(datasets=[dataset_id], candidates=parameters, train_end="2025-01-16", holdout_start="2025-01-19",
                    step_days=1, trial_budget=4 * (count + 1), criterion="net_return_pct", minimum_trades=0)
        plans.append(plan)
        remaining -= plan["trial_budget"]
    for phase in ("sealed", "reveal", "resume"):
        manifest.write_text("".join(json.dumps({**plan, "reveal_holdout": phase != "sealed"}) + "\n"
                                    for plan in plans), encoding="utf-8")
        started = perf_counter()
        result = run(database, manifest, ledger, trials, workers)
        elapsed = perf_counter() - started
        size = sum(file.stat().st_size for file in folder.rglob("*") if file.is_file())
        print(json.dumps(dict(phase=phase, workers=workers, candles=len(frame), seconds=round(elapsed, 3),
                              bytes=size, **result)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", choices=(100, 1000, 10_000), default=100, type=int)
    parser.add_argument("--workers", choices=(1, 2, 3, 4), default=2, type=int)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="tradely-research-batch-") as folder:
        measure(Path(folder), args.trials, args.workers)


if __name__ == "__main__":
    main()
