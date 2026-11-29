"""Cash-session schedules for the equity venues in the bundled catalogue."""
from datetime import UTC, datetime
from functools import lru_cache

import pandas as pd


@lru_cache(maxsize=4)
def _calendar(name: str):
    from exchange_calendars import get_calendar

    return get_calendar(name)


def calendar_name(market: str, exchange: str | None) -> str | None:
    # XBOM provides the Indian regular cash-session schedule. NSE exceptional
    # sessions require venue confirmation and are identified as estimates.
    venues = {"BSE": "XBOM", "NSE": "XBOM", "NASDAQ": "XNYS", "NYSE": "XNYS", "AMEX": "XNYS"}
    if exchange is None:
        return {"india": "XBOM", "global": "XNYS"}.get(market)
    return venues.get(exchange.upper())


def session_status(market: str, now: datetime | None = None, exchange: str | None = None) -> str:
    if market == "crypto":
        return "24/7"
    name = calendar_name(market, exchange)
    if not name:
        return "unknown"
    calendar = _calendar(name)
    timestamp = pd.Timestamp(now or datetime.now(UTC))
    day = timestamp.tz_convert(calendar.tz).normalize().tz_localize(None)
    if day < calendar.first_session or day > calendar.last_session:
        return "unknown"
    if day not in calendar.schedule.index:
        return "closed"
    row = calendar.schedule.loc[day]
    return "open" if row["open"] <= timestamp < row["close"] else "closed"


def daily_close_times(index: pd.DatetimeIndex, market: str, exchange: str | None) -> pd.DatetimeIndex:
    labels = index.tz_convert("UTC").normalize().tz_localize(None)
    name = calendar_name(market, exchange)
    if not name:
        return pd.DatetimeIndex([pd.NaT] * len(labels), tz="UTC")
    return pd.DatetimeIndex(_calendar(name).schedule["close"].reindex(labels))


def regular_session_schedule(market: str, exchange: str | None) -> pd.DataFrame | None:
    name = calendar_name(market, exchange)
    return _calendar(name).schedule if name else None
