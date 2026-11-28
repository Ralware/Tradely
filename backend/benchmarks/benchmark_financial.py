"""Offline FIFO and backtest timings. Run with PYTHONPATH=backend."""
from contextlib import closing
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import pandas as pd

from app.core.database import Database
from app.services.backtest import run_trend_breakout_backtest
from app.services.portfolio import build_ledger


def milliseconds(operation, repeats):
    samples = []
    for _ in range(repeats):
        start = perf_counter()
        operation()
        samples.append((perf_counter() - start) * 1000)
    return round(median(samples), 3)


def main():
    with TemporaryDirectory(prefix="tradely-financial-bench-") as temp:
        for count in (100, 1000, 10000):
            db = Database(Path(temp) / f"{count}.db")
            with closing(db.connect()) as conn, conn:
                conn.executemany("""INSERT INTO holding_transactions
                    (symbol,market,side,intent,quantity,price,trade_time,currency,instrument_id)
                    VALUES('AAPL','global','BUY','BUY',1,10,'2025-01-01','USD','global:NASDAQ:AAPL')""",
                    [()] * count)
            replay = milliseconds(lambda: build_ledger(db.list_transactions()), 7)
            db.ledger_snapshot()
            warm = milliseconds(db.ledger_snapshot, 7)
            print(f"{count} ledger rows: full read/replay {replay} ms; revision cache {warm} ms")
            # Release any cyclic sqlite cursor references owned by legacy paths.
            import gc
            gc.collect()

    for size in (600, 5000, 20000):
        i = np.arange(size)
        close = 100 + i * .02 + np.sin(i / 7)
        frame = pd.DataFrame({"open": close - .1, "high": close + 1, "low": close - 1,
                              "close": close, "volume": 1000 + i},
                             index=pd.date_range("2000-01-01", periods=size, tz="UTC"))
        elapsed = milliseconds(lambda: run_trend_breakout_backtest(frame), 3)
        print(f"{size} daily candles: uncached backtest {elapsed} ms")


if __name__ == "__main__":
    main()
