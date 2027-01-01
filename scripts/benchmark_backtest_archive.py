"""Compare repeated full-archive reads with the local SQLite index."""
import json
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from app.research import experiments, read_index
from app.research.coverage import validate_history
from app.services.backtest import run_trend_breakout_backtest
from app.services.strategy_config import StrategyConfig


def main():
    bars = np.arange(100_000)
    price = 100 + (bars % 96) * .5 - 40 * ((bars % 96) >= 48)
    labels = pd.date_range("2014", periods=len(bars), freq="h", tz="UTC")
    frame = pd.DataFrame(dict(open=price, high=price + .3, low=price - .3, close=price, volume=1000 + bars % 123),
                         index=labels)
    frame, _ = validate_history(frame, "crypto", None, "1h", None, labels[-1] + pd.Timedelta(hours=1), 220, True)
    config = StrategyConfig(sma_fast_period=4, sma_slow_period=12, atr_period=4, min_adx=0, rsi_period=3,
                            donchian_entry_period=3, donchian_exit_period=3, min_rvol=0)
    result = run_trend_breakout_backtest(frame, market="crypto", interval="1h", direction_mode="long_short",
                                         strategy_config=config)
    samples: dict[str, list[float]] = {}

    def timed(name, call):
        started = perf_counter()
        value = call()
        samples.setdefault(name, []).append((perf_counter() - started) * 1000)
        return value

    with tempfile.TemporaryDirectory(prefix="tradely-archive-bench-") as folder:
        database = Path(folder) / "test.db"
        identity = experiments.archive(database, result, {}, frame)
        root = experiments.directory(database)

        def legacy_trades(offset):
            saved = experiments.reopen(database, identity, verify_inputs=False)
            return sorted(saved["trades"], key=lambda trade: trade["net_pnl"], reverse=True)[offset:offset + 100]

        def indexed_trades(offset):
            return read_index.trade_page(database, identity, offset=offset, limit=100, direction=None, outcome=None,
                                         reason=None, start=None, end=None, exit_start=None, exit_end=None,
                                         search="", sort="net_pnl", descending=True)["trades"]

        def legacy_window(anchor):
            saved = experiments.load(root, identity)
            snapshot = experiments.load(root / "datasets", saved["dataset_id"])
            left = min(max(0, np.searchsorted(snapshot["labels"], anchor.value) - 256), len(labels) - 512)
            fields = snapshot["columns"]
            return [dict(timestamp=pd.Timestamp(labels[i]).isoformat(), **{
                column: fields[column][i] for column in ("open", "high", "low", "close", "volume")
            }) for i in range(left, left + 512)]

        def legacy_compact():
            return experiments.summary(experiments.reopen(database, identity, verify_inputs=False))

        timed("cold_index_trades", lambda: indexed_trades(0))
        timed("cold_index_prices", lambda: read_index.price_window(database, identity, labels[900], 512))
        for i in range(12):
            offset = i * 100
            anchor = labels[120 + 8333 * i]
            assert timed("legacy_trades", lambda: legacy_trades(offset)) == timed(
                "indexed_trades", lambda: indexed_trades(offset))
            assert timed("legacy_prices", lambda: legacy_window(anchor)) == timed(
                "indexed_prices", lambda: read_index.price_window(database, identity, anchor, 512))
            assert timed("legacy_compact", legacy_compact) == timed(
                "indexed_compact", lambda: read_index.compact_experiment(database, identity))
        print(json.dumps({
            "candles": len(labels), "trades": result["trade_count"],
            "archive_bytes": sum(file.stat().st_size for file in root.rglob("*.gz")),
            "index_bytes": (root / ".read-cache" / "index.sqlite3").stat().st_size,
            "median_p95_ms": {name: [round(statistics.median(times), 3), round(float(np.percentile(times, 95)), 3)]
                              for name, times in samples.items()},
        }))


if __name__ == "__main__":
    main()
