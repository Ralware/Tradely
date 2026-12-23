"""Bar-closing rules shared by providers that infer finality from timestamps."""

from __future__ import annotations

import pandas as pd

from app.core.sessions import regular_session_schedule, uncertain_intraday_session
from app.core.timeframes import INTERVAL_SECONDS, interval_seconds


def publication_delay(provider: str | None) -> pd.Timedelta:
    return pd.Timedelta(20 if provider == "yahoo_finance" else 0, unit="min")


def session_close_times(index: pd.DatetimeIndex, market: str, exchange: str | None,
                      interval: str) -> tuple[dict[str, str], list[str]]:
    schedule = regular_session_schedule(market, exchange)
    if schedule is None:
        return {}, []
    closes: dict[str, str] = {}
    partial: list[str] = []
    if interval in {"1d", "1wk", "1mo"}:
        for stamp in index:
            day = stamp.tz_localize(None).normalize()
            last = day
            if interval == "1wk":
                last = day + pd.Timedelta(6 - day.weekday(), unit="D")
            elif interval == "1mo":
                last = day + pd.offsets.MonthEnd(0)
            sessions = schedule.loc[day:last]
            if not sessions.empty:
                closes[stamp.isoformat()] = sessions["close"].iloc[-1].isoformat()
        return closes, partial
    seconds = interval_seconds(interval)
    if not seconds or not len(index):
        return closes, partial
    window = pd.Timedelta(seconds, unit="s")
    for session in schedule.loc[(index[0] - pd.Timedelta(1, unit="D")).date():(index[-1] + pd.Timedelta(1, unit="D")).date()].itertuples():
        segments = [(session.open, session.close)]
        if pd.notna(session.break_start):
            segments = [(session.open, session.break_start), (session.break_end, session.close)]
        for opened, closed in segments:
            for stamp in index[index.searchsorted(opened):index.searchsorted(closed)]:
                closes[stamp.isoformat()] = min(closed, stamp + window).isoformat()
                if stamp + window > closed or uncertain_intraday_session(exchange, session.open):
                    partial.append(stamp.isoformat())
    return closes, partial

def final_bar_is_forming(
    frame: pd.DataFrame,
    interval: str,
    market: str,
    *,
    exchange: str | None = None,
    now: pd.Timestamp | None = None,
) -> bool:
    """Whether the newest bar's interval has not completed yet."""
    if frame.empty:
        return False
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    last = frame.index[-1]
    if market != "crypto":
        closes, _ = session_close_times(frame.index[-1:], market, exchange, interval)
        end = closes.get(last.isoformat())
        return end is None or now < pd.Timestamp(end)
    if interval == "1mo":
        return now < last + pd.offsets.MonthBegin(1)
    return now < last + pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")


def drop_incomplete_final_bar(
    frame: pd.DataFrame,
    interval: str,
    market: str,
    *,
    exchange: str | None = None,
    now: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Never expose a still-forming bar to signals, quotes or backtests."""
    if frame.empty:
        return frame
    return frame.iloc[:-1] if final_bar_is_forming(frame, interval, market, exchange=exchange, now=now) else frame
