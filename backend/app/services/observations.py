"""Align strategy observations with completed execution bars by opening time."""
import numpy as np
import pandas as pd

from app.core.binance_sessions import (
    REOPEN,
    SHUTDOWN_BAR,
    reopening_bucket,
    shutdown_close_recorded,
    shutdown_overlaps,
)
from app.core.timeframes import INTERVAL_SECONDS


class NoEvaluableSignals(ValueError):
    def __init__(self) -> None:
        super().__init__("No causally available strategy signals have an eligible evaluation open.")


def publication_schedule(opens: pd.DatetimeIndex, available: pd.DatetimeIndex,
                         first_bar: int, warmup: int) -> tuple[np.ndarray, np.ndarray]:
    """Return exclusive signal cursors at each open and the evaluation signal indices."""
    cursors = available.searchsorted(opens, side="right")
    first_signal = max(warmup - 1, cursors[first_bar - 1] if first_bar else 0)
    evaluated = np.arange(first_signal, cursors[-1], dtype=np.intp)
    return cursors, evaluated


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


def observations(frame: pd.DataFrame, interval: str, market: str, *, exchange: str | None = None):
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
    verified_partial = np.zeros(len(index), dtype=bool)
    if exchange == "BINANCE" and market == "crypto" and len(index) and shutdown_overlaps(interval, index[0], ends[-1]):
        halted = (index == SHUTDOWN_BAR) & shutdown_close_recorded(ends)
        reopened = reopening_bucket(index, width)
        if reopened.any():
            if "execution_open" not in execution:
                execution = execution.assign(execution_open=index.where(~reopened, REOPEN))
            elif not (pd.DatetimeIndex(execution.execution_open)[reopened] == REOPEN).all():
                raise ValueError("Invalid execution open during the Binance Spot reopening")
        verified_partial = halted | reopened
        full &= ~verified_partial
    if width < pd.Timedelta(1, unit="D"):
        full &= ~index.isin(pd.to_datetime(frame.attrs.get("partial_times", []), utc=True))
        if "is_partial_duration" in execution:
            full &= execution.is_partial_duration.eq(False).fillna(False).to_numpy(dtype=bool)
        if ((ends - index) > width).any():
            raise ValueError("Candle exceeds requested duration")
        full &= ends - index == width
        if market == "crypto" and not (full | verified_partial).all():
            raise ValueError("Shortened continuous-market candle")
    return execution, execution.loc[full] if not full.all() else execution, ends
