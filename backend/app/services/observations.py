"""Align strategy observations with completed execution bars by opening time."""
import numpy as np
import pandas as pd

from app.core.timeframes import INTERVAL_SECONDS


def execution_prices(frame: pd.DataFrame) -> np.ndarray:
    columns = ["open", "high", "low", "close"]
    if not set(columns).issubset(frame.columns):
        raise ValueError("Backtest requires all four OHLC price fields")
    prices = frame[columns].to_numpy(dtype=float)
    if not np.isfinite(prices).all() or (prices <= 0).any():
        raise ValueError("Backtest requires finite positive OHLC prices")
    if (prices[:, 1] < prices.max(axis=1)).any() or (prices[:, 2] > prices.min(axis=1)).any():
        raise ValueError("Inconsistent execution OHLC range")
    return prices


def observations(frame: pd.DataFrame, interval: str, market: str):
    valid = ~frame.index.isin(pd.to_datetime(frame.attrs.get("incomplete_times", []), utc=True))
    if "is_final" in frame:
        valid &= frame.is_final.eq(True).fillna(False).to_numpy(dtype=bool)
    execution = frame.loc[valid] if not valid.all() else frame
    index = execution.index
    full = np.ones(len(index), dtype=bool)
    width = pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")
    epochs = frame.attrs.get("closed_epochs")
    times = frame.attrs.get("close_times")
    if "expected_close_at" in execution:
        ends = pd.DatetimeIndex(pd.to_datetime(execution.expected_close_at, utc=True))
    elif epochs:
        ends = pd.to_datetime([epochs.get(t.value) for t in index], unit="ms", utc=True)
    elif times:
        ends = pd.to_datetime([times.get(t.isoformat()) for t in index], utc=True)
    elif interval == "1mo":
        ends = index + pd.offsets.MonthBegin(1)
    else:
        ends = index + width
    if ends.hasnans or (ends <= index).any() or (ends[:-1] > index[1:]).any():
        raise ValueError("Missing or overlapping candle close timestamps")
    if width < pd.Timedelta(1, unit="D"):
        full &= ~index.isin(pd.to_datetime(frame.attrs.get("partial_times", []), utc=True))
        if "is_partial_duration" in execution:
            full &= execution.is_partial_duration.eq(False).fillna(False).to_numpy(dtype=bool)
        if ((ends - index) > width).any():
            raise ValueError("Candle exceeds requested duration")
        full &= ends - index == width
        if market == "crypto" and not full.all():
            raise ValueError("Shortened continuous-market candle")
    return execution, execution.loc[full] if not full.all() else execution, ends
