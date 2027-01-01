"""Interval-aware market-data freshness rules.

One module owns the definition of a "stale" candle so the REST routes, the
analytics precompute engine and the frontend mirror use the same windows.
A daily threshold of 48/120 hours is correct for daily bars but silently
accepts hours-old intraday data; freshness therefore scales with the interval
and accounts for equity market closures.
"""

from __future__ import annotations

from datetime import timedelta

import pandas as pd

from app.core.sessions import session_status as market_status_for
from app.core.timeframes import INTERVAL_SECONDS, canonical_interval
from app.core.timeframes import interval_seconds as interval_seconds

_EQUITY_MARKETS = {"india", "global"}

# Equity intraday data is allowed to be older while the exchange is closed
# (weekends, holidays and overnight gaps). Four days covers a long weekend and
# a holiday without accepting a genuinely missing week of bars.
_CLOSED_MARKET_GRACE = timedelta(days=4)


def freshness_window(
    market: str,
    interval: str,
    *,
    now: pd.Timestamp | None = None,
) -> timedelta:
    """Maximum age of the newest candle before it is treated as stale."""
    interval = canonical_interval(interval)
    seconds = INTERVAL_SECONDS.get(interval)

    if interval == "1wk":
        return timedelta(days=14)
    if interval == "1mo":
        return timedelta(days=62)
    if interval in {"1d", "3d"}:
        # Crypto trades continuously, so a daily bar must advance every day.
        # Equities need room for weekends and exchange holidays.
        return timedelta(hours=26 if market == "crypto" else 120)
    if seconds is None:
        return timedelta(hours=48 if market == "crypto" else 120)

    base = timedelta(seconds=max(seconds * 2, 60))
    if market not in _EQUITY_MARKETS:
        return base

    reference = now if now is not None else pd.Timestamp.now(tz="UTC")
    status = market_status_for(market, reference.to_pydatetime())
    if status == "closed":
        return max(base, _CLOSED_MARKET_GRACE)
    # A live equity feed can still be delayed; ten minutes avoids flagging a
    # normal provider delay while catching hours-old intraday history.
    return max(base, timedelta(minutes=10))


def last_candle_age(
    frame: pd.DataFrame,
    *,
    now: pd.Timestamp | None = None,
) -> timedelta | None:
    if frame is None or frame.empty:
        return None
    reference = now if now is not None else pd.Timestamp.now(tz="UTC")
    latest = pd.Timestamp(frame.index[-1])
    if latest.tzinfo is None:
        latest = latest.tz_localize("UTC")
    else:
        latest = latest.tz_convert("UTC")
    return reference - latest


def is_candle_stale(
    frame: pd.DataFrame,
    market: str,
    interval: str = "1d",
    *,
    now: pd.Timestamp | None = None,
) -> bool:
    """True when the newest candle is older than its interval-aware window."""
    if frame is None or frame.empty:
        return True
    if market == "crypto" and interval == "1d" and frame.attrs.get("last_bar_confirmed") is True:
        # UTC daily OHLCV bars are timestamped at their open. Yesterday is the
        # latest possible completed bar throughout the current trading day.
        reference = now if now is not None else pd.Timestamp.now(tz="UTC")
        latest = pd.Timestamp(frame.index[-1])
        latest = latest.tz_localize("UTC") if latest.tzinfo is None else latest.tz_convert("UTC")
        return latest < reference.floor("D") - pd.Timedelta(1, unit="D")
    age = last_candle_age(frame, now=now)
    if age is None:
        return True
    return age > freshness_window(market, interval, now=now)
