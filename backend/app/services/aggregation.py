"""Aggregate only source observations aligned to the expected market session."""

import pandas as pd

from app.core.candle_repository import COLUMNS
from app.core.sessions import regular_session_schedule
from app.core.timeframes import INTERVAL_SECONDS

AGGREGATION_VERSION = "session-v1"


def aggregate_candles(frame: pd.DataFrame, market: str, exchange: str, source_interval: str,
                      interval: str) -> pd.DataFrame:
    width = pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")
    source_width = pd.Timedelta(INTERVAL_SECONDS[source_interval], unit="s")
    if frame.empty:
        return frame.copy()
    index = frame.index
    if index.tz is None or not index.is_unique or not index.is_monotonic_increasing or width % source_width:
        raise ValueError("Invalid aggregation order, timezone or interval")
    if market == "crypto":
        segments = [(index[0].floor(width), index[-1].floor(width) + width)]
    else:
        schedule = regular_session_schedule(market, exchange)
        if schedule is None:
            raise ValueError(f"No regular trading calendar for {exchange}")
        segments = []
        for session in schedule.loc[(index[0] - pd.Timedelta(1, unit="D")).date():
                                    (index[-1] + pd.Timedelta(1, unit="D")).date()].itertuples():
            if pd.isna(session.break_start):
                segments.append((session.open, session.close))
            else:
                segments.extend(((session.open, session.break_start), (session.break_end, session.close)))
    rows, openings, closes, partial, incomplete = [], [], {}, [], []
    invalid = pd.to_datetime(frame.attrs.get("incomplete_times", []), utc=True)
    for segment_open, segment_close in segments:
        selected = frame.iloc[index.searchsorted(segment_open):index.searchsorted(segment_close)]
        if selected.empty:
            continue
        buckets = (selected.index - segment_open) // width
        for bucket, source in selected.groupby(buckets, sort=True):
            opened = segment_open + int(bucket) * width
            closed = min(opened + width, segment_close)
            expected = pd.date_range(opened, closed, freq=source_width, inclusive="left")
            if (not source.index.equals(expected)
                    or ("is_final" in source and not source.is_final.eq(True).fillna(False).all())
                    or source.index.isin(invalid).any()):
                incomplete.append(opened.isoformat())
            if closed - opened < width:
                partial.append(opened.isoformat())
            closes[opened.isoformat()] = closed.isoformat()
            openings.append(opened)
            rows.append((source.open.iloc[0], source.high.max(), source.low.min(), source.close.iloc[-1],
                         source.volume.sum(min_count=len(source))))
    result = pd.DataFrame(rows, columns=COLUMNS, index=pd.DatetimeIndex(openings, tz="UTC"))
    result.attrs.update(close_times=closes, partial_times=partial, incomplete_times=incomplete)
    return result
