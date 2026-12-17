"""Cash-session schedules for the equity venues in the bundled catalogue."""
from datetime import UTC, datetime
from functools import lru_cache

import pandas as pd


@lru_cache(maxsize=16)
def _calendar(name: str):
    from exchange_calendars import get_calendar

    return get_calendar(name)


def calendar_name(market: str, exchange: str | None) -> str | None:
    # XBOM provides the Indian regular cash-session schedule. NSE exceptional
    # sessions require venue confirmation and are identified as estimates.
    venues = {"BSE": "XBOM", "NSE": "XBOM", "NASDAQ": "XNYS", "NYSE": "XNYS", "AMEX": "XNYS", "NYSEARCA": "XNYS",
              "LSE": "XLON", "TSX": "XTSE", "XETRA": "XETR", "TSE": "XTKS", "HKEX": "XHKG", "ASX": "XASX"}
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
    return ("open" if row["open"] <= timestamp < row["close"]
            and not (row["break_start"] <= timestamp < row["break_end"]) else "closed")


def daily_close_times(index: pd.DatetimeIndex, market: str, exchange: str | None) -> pd.DatetimeIndex:
    labels = index.tz_convert("UTC").normalize().tz_localize(None)
    name = calendar_name(market, exchange)
    if not name:
        return pd.DatetimeIndex([pd.NaT] * len(labels), tz="UTC")
    return pd.DatetimeIndex(_calendar(name).schedule["close"].reindex(labels))


def regular_session_schedule(market: str, exchange: str | None) -> pd.DataFrame | None:
    name = calendar_name(market, exchange)
    return _calendar(name).schedule if name else None


def regular_session_windows(market: str, exchange: str, start: int, end: int) -> dict:
    """Return UTC regular-session windows over a requested interval, including real breaks."""
    name = calendar_name(market, exchange)
    if name is None:
        return {"calendar": None, "status": "continuous" if market == "crypto" else "unavailable", "windows": []}
    calendar = _calendar(name)
    timezone = calendar.tz
    left, right = (pd.Timestamp(value, unit="s", tz="UTC").tz_convert(timezone) for value in (start, end))
    first, last = (value.normalize().tz_localize(None) for value in (left, right))
    schedule = calendar.schedule.loc[first:last]
    status = ("partial" if first < calendar.first_session - pd.Timedelta(3, unit="D")
              or last > calendar.last_session + pd.Timedelta(3, unit="D") else "available")
    windows = []
    for _, row in schedule.iterrows():
        bounds = ((row["open"], row["break_start"]), (row["break_end"], row["close"])) if pd.notna(row["break_start"]) else (
            (row["open"], row["close"]),)
        for opened, closed in bounds:
            if opened <= right and closed > left:
                windows.append({"start": int(opened.timestamp()), "end": int(closed.timestamp())})
    return {"calendar": name, "status": status, "windows": windows}


def exchange_timezone(market: str, exchange: str | None) -> str:
    name = calendar_name(market, exchange)
    return str(_calendar(name).tz) if name else "UTC"


def has_regular_session(market: str, exchange: str | None, start: pd.Timestamp, end: pd.Timestamp) -> bool:
    name = calendar_name(market, exchange)
    if not name:
        return True
    calendar = _calendar(name)
    left = start.tz_convert(calendar.tz).tz_localize(None).normalize()
    right = end.tz_convert(calendar.tz).tz_localize(None).normalize()
    if left < calendar.first_session.normalize() - pd.Timedelta(7, unit="D") or right > calendar.last_session + pd.Timedelta(7, unit="D"):
        return True
    window = calendar.schedule.loc[left:right]
    active = window[(window.open < end) & (window.close > start)]
    during_break = (active.break_start <= start) & (active.break_end >= end)
    return bool((~during_break).any())
