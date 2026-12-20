"""Session-aware research input contract. Cutoffs are exclusive for opens."""
import numpy as np
import pandas as pd

from app.core.sessions import calendar_name, regular_session_schedule
from app.core.timeframes import INTERVAL_SECONDS
from app.services.observations import observations


def windows(market, exchange, interval, left, cutoff):
    width = pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")
    if market == "crypto":
        first = left.floor(width) if interval != "1wk" else left.normalize() - pd.Timedelta(left.weekday(), unit="D")
        labels = pd.date_range(first, cutoff, freq=width)
        return pd.DataFrame(dict(opened=labels, closed=labels + width, full=True), index=labels)
    schedule = regular_session_schedule(market, exchange)
    if schedule is None or left.date() < schedule.index[0].date() - pd.Timedelta(7, unit="D") or (
        cutoff.date() > schedule.index[-1].date() + pd.Timedelta(3, unit="D")
    ):
        raise ValueError("Session calendar unavailable for requested history")
    sessions = schedule.loc[(left - pd.Timedelta(7, unit="D")).date():(cutoff + pd.Timedelta(7, unit="D")).date()]
    if interval in ("1d", "1wk"):
        if interval == "1wk":
            sessions = sessions.resample("W-MON", closed="left", label="left").agg(
                {"open": "first", "close": "last"}).dropna()
        return pd.DataFrame(dict(opened=sessions.open.array, closed=sessions.close.array, full=True),
                            index=sessions.index.tz_localize("UTC"))
    rows = []
    for row in sessions.itertuples():
        segments = [(row.open, row.close)] if pd.isna(row.break_start) else [
            (row.open, row.break_start), (row.break_end, row.close)]
        for start, stop in segments:
            while start < stop:
                rows.append((start, min(start + width, stop), start + width <= stop))
                start += width
    return pd.DataFrame(rows, columns=["opened", "closed", "full"]).set_index("opened", drop=False)


def validate_history(frame, market, exchange, interval, start, cutoff, warmup, strict):
    if (frame.empty or frame.index.tz is None or frame.index.hasnans
            or not frame.index.is_unique or not frame.index.is_monotonic_increasing):
        raise ValueError("Expected ordered, unique timezone-aware candles")
    left = min(frame.index[0], start) if start is not None else frame.index[0]
    problems = []
    try:
        expected = windows(market, exchange, interval, left, cutoff)
    except ValueError:
        if strict:
            raise
        problems.append("unknown calendar")
        expected = None
    source = frame.copy()
    if expected is not None and market != "crypto":
        aligned = expected.reindex(source.index)
        source["execution_open"] = aligned.opened.where(aligned.opened.notna(), source.index.to_series())
        if not ("expected_close_at" in source or source.attrs.get("closed_epochs") or source.attrs.get("close_times")):
            inferred = source.index.to_series() + pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")
            source["expected_close_at"] = aligned.closed.fillna(inferred)
    execution, signals, ends = observations(source, interval, market)
    keep = ends <= cutoff
    execution, ends = execution.loc[keep].copy(), ends[keep]
    if execution.empty:
        raise ValueError("No completed evaluation observations")
    signals = signals.loc[signals.index.isin(execution.index)]
    missing = pd.DatetimeIndex([], tz="UTC")
    ranges = []
    if expected is not None:
        expected = expected.loc[(expected.index >= left) & (expected.closed <= cutoff)]
        missing = expected.index.difference(execution.index)
        if len(missing):
            problems.append("missing observations")
            positions = expected.index.get_indexer(missing)
            for group in np.split(positions, np.flatnonzero(np.diff(positions) > 1) + 1):
                ranges.append([expected.index[group[0]].isoformat(), expected.closed.iloc[group[-1]].isoformat()])
        actual = expected.reindex(execution.index)
        if actual.opened.isna().any() or not (actual.closed.array == ends).all():
            problems.append("off-calendar observation or close")
        if not (actual.full.eq(True).to_numpy() == execution.index.isin(signals.index)).all():
            problems.append("unexpected signal duration")
    available = int((signals.index < start).sum()) if start is not None else min(len(signals), warmup)
    if available < warmup:
        problems.append("insufficient warm-up")
    if start is not None and execution.index[-1] < start:
        problems.append("no evaluation history")
    quality = frame.attrs.get("coverage_quality") or {}
    if any(quality.get(k) for k in ("missing_observations", "unavailable_observations", "incomplete_aggregation", "invalid_observations")):
        problems.append("unresolved provider gaps")
    if frame.attrs.get("history_truncated") and start is None:
        problems.append("truncated full history")
    if exchange == "NSE":
        problems.append("estimated calendar")
    if "volume" not in execution or execution.volume.isna().any():
        problems.append("missing volume for relative volume signals")
    execution["expected_close_at"] = ends
    execution["is_partial_duration"] = ~execution.index.isin(signals.index)
    execution["is_final"] = True
    report = dict(status="verified" if strict else "exploratory", issues=problems,
                  calendar=calendar_name(market, exchange) or ("UTC" if market == "crypto" else None),
                  cutoff=cutoff.isoformat(), missing_count=len(missing), missing_ranges=ranges,
                  partial_count=len(execution)-len(signals), required_warmup=warmup, available_warmup=available,
                  warmup_start=execution.index[0].isoformat(), last_close=ends[-1].isoformat(),
                  provider_limits=quality, truncated=bool(frame.attrs.get("history_truncated")))
    if strict and problems:
        raise CoverageError(report)
    return execution, report


class CoverageError(ValueError):
    def __init__(self, report: dict):
        self.report = {**report, "status": "rejected"}
        super().__init__("Research coverage rejected: " + ", ".join(report["issues"])
                         + f" ({report['missing_count']} missing)")
