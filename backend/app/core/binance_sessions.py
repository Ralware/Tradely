"""Verified exceptions to the Binance Spot UTC candle schedule."""
import pandas as pd

from app.core.timeframes import INTERVAL_SECONDS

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


# Binance Spot removal and reopening notices, verified against the adjacent daily klines.
# https://www.binance.com/en/support/announcement/detail/e62f703604a94538a1f1bc803b2d579f
# https://www.binance.com/en/support/announcement/detail/0f1a3f8a7af640b6bd296752ec3d0ada
USDC_STOP = pd.Timestamp("2022-09-29T03:00:00Z")
USDC_RETURN = pd.Timestamp("2023-03-12T06:30:00Z")


def verified_breaks(frame: pd.DataFrame, symbol: str, interval: str) -> list[dict[str, int]]:
    """Certify only exact adjacent labels with the recorded early provider close.

    No candles are removed, filled or retimed. The consumer checks these same
    boundaries before discounting any reported missing slots.
    """
    if interval not in SHUTDOWN_INTERVALS or frame.empty:
        return []
    width = pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")
    breaks = []
    windows = [(SHUTDOWN_BAR, REOPEN)]
    if interval == "1d" and symbol in {"BTCUSDC", "ETHUSDC"}:
        windows.append((USDC_STOP.normalize(), USDC_RETURN))
    for start, reopen in windows:
        before = reopen.floor(width)
        if start not in frame.index or before not in frame.index:
            continue
        if frame.index.get_loc(before) != frame.index.get_loc(start) + 1:
            continue
        end = frame.attrs.get("closed_epochs", {}).get(start.value)
        if end is None:
            continue
        close = pd.Timestamp(end, unit="ms", tz="UTC")
        if not (shutdown_close_recorded(close) if start == SHUTDOWN_BAR else close == USDC_STOP):
            continue
        breaks.append({"opened": start.value // 1_000_000, "closed": int(end),
                       "next": before.value // 1_000_000, "slots": int((before - start) // width) - 1})
    return breaks
