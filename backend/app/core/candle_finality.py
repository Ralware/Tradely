"""Bar-closing rules shared by providers that infer finality from timestamps."""

from __future__ import annotations

import calendar
from datetime import timedelta
from zoneinfo import ZoneInfo

import pandas as pd

# Canonical Tradely interval -> duration in seconds.
INTERVAL_SECONDS: dict[str, int] = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "15m": 900,
    "30m": 1_800,
    "45m": 2_700,
    "1h": 3_600,
    "2h": 7_200,
    "4h": 14_400,
    "6h": 21_600,
    "8h": 28_800,
    "12h": 43_200,
    "1d": 86_400,
    "3d": 259_200,
    "1wk": 604_800,
    "1mo": 2_592_000,
}


def final_bar_is_forming(
    frame: pd.DataFrame,
    interval: str,
    market: str,
    *,
    now: pd.Timestamp | None = None,
) -> bool:
    """Whether the newest bar's interval has not completed yet."""
    if frame.empty:
        return False
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    last = frame.index[-1]
    seconds = INTERVAL_SECONDS.get(interval)

    if market == "crypto" and interval in ("1wk", "1mo"):
        end = last + (pd.DateOffset(weeks=1) if interval == "1wk" else pd.offsets.MonthBegin(1))
        return now < end

    if interval == "1d":
        if market in {"india", "global"}:
            zone = ZoneInfo("Asia/Kolkata" if market == "india" else "America/New_York")
            close_hour, close_minute = (15, 45) if market == "india" else (16, 5)
            last_local = last.tz_convert(zone)
            now_local = now.tz_convert(zone)
            return last_local.date() == now_local.date() and (
                now_local.hour, now_local.minute
            ) < (close_hour, close_minute)
        return last + pd.Timedelta(days=1) > now
    if interval == "3d":
        return last + pd.Timedelta(days=3) > now
    if interval == "1wk":
        zone = ZoneInfo("Asia/Kolkata" if market == "india" else "America/New_York")
        last_local = last.tz_convert(zone)
        now_local = now.tz_convert(zone)
        last_week = last_local.date() - timedelta(days=last_local.weekday())
        current_week = now_local.date() - timedelta(days=now_local.weekday())
        close_time = (15, 45) if market == "india" else (16, 5)
        week_complete = now_local.weekday() > 4 or (
            now_local.weekday() == 4 and (now_local.hour, now_local.minute) >= close_time
        )
        return last_week == current_week and not week_complete
    if interval == "1mo":
        zone = ZoneInfo("Asia/Kolkata" if market == "india" else "America/New_York")
        last_local = last.tz_convert(zone)
        now_local = now.tz_convert(zone)
        month_end = calendar.monthrange(now_local.year, now_local.month)[1]
        close_time = (15, 45) if market == "india" else (16, 5)
        month_complete = now_local.day == month_end and (
            now_local.hour, now_local.minute
        ) >= close_time
        return (
            (last_local.year, last_local.month) == (now_local.year, now_local.month)
            and not month_complete
        )
    if seconds is not None:
        return last + pd.Timedelta(seconds=seconds) > now
    return False


def drop_incomplete_final_bar(
    frame: pd.DataFrame,
    interval: str,
    market: str,
    *,
    now: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Never expose a still-forming bar to signals, quotes or backtests."""
    if frame.empty:
        return frame
    return frame.iloc[:-1] if final_bar_is_forming(frame, interval, market, now=now) else frame
