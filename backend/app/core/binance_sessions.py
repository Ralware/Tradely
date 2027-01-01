"""Verified exceptions to the Binance Spot UTC candle schedule."""
import pandas as pd

# Spot klines from multiple listings end within this minute before the shutdown.
# Binance announced the reopening at 10:00 UTC the following day.
SHUTDOWN_BAR = pd.Timestamp("2018-02-08T00:00:00Z")
SHUTDOWN_CLOSE_MIN = pd.Timestamp("2018-02-08T00:28:00Z")
SHUTDOWN_CLOSE_MAX = pd.Timestamp("2018-02-08T00:29:00Z")
REOPEN = pd.Timestamp("2018-02-09T10:00:00Z")
SHUTDOWN_INTERVALS = frozenset({"1h", "2h", "4h", "1d"})


def shutdown_overlaps(interval: str, left: pd.Timestamp, right: pd.Timestamp) -> bool:
    return interval in SHUTDOWN_INTERVALS and left < REOPEN and right >= SHUTDOWN_BAR


def reopening_bucket(labels: pd.DatetimeIndex, width: pd.Timedelta):
    return (labels < REOPEN) & (labels + width > REOPEN)


def shutdown_close_recorded(closes):
    return (closes >= SHUTDOWN_CLOSE_MIN) & (closes < SHUTDOWN_CLOSE_MAX)


def spot_windows(labels: pd.DatetimeIndex, width: pd.Timedelta, interval: str) -> pd.DataFrame:
    result = pd.DataFrame(dict(opened=labels, closed=labels + width, full=True), index=labels)
    if len(labels) and shutdown_overlaps(interval, labels[0], labels[-1] + width):
        # Keep provider bucket labels, including buckets that straddle reopening.
        result = result.loc[~((labels > SHUTDOWN_BAR) & (labels + width <= REOPEN))].copy()
        if SHUTDOWN_BAR in result.index:
            result.loc[SHUTDOWN_BAR, ["closed", "full"]] = SHUTDOWN_CLOSE_MAX, False
        result.loc[reopening_bucket(result.index, width), ["opened", "full"]] = REOPEN, False
    return result
