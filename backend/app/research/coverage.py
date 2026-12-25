"""Session-aware research input contract. Cutoffs are exclusive for opens."""
import numpy as np
import pandas as pd

from app.core.binance_sessions import (
    SHUTDOWN_BAR,
    SHUTDOWN_INTERVALS,
    shutdown_close_recorded,
    spot_windows,
)
from app.core.candle_finality import publication_delay
from app.core.sessions import (
    calendar_estimated,
    calendar_name,
    regular_session_schedule,
    uncertain_intraday_session,
)
from app.core.timeframes import INTERVAL_SECONDS
from app.research.registry import volume_issue
from app.services.observations import execution_prices, observations, publication_schedule


def windows(market, exchange, interval, left, cutoff):
    width = pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")
    if market == "crypto":
        first = left.floor(width) if interval != "1wk" else left.normalize() - pd.Timedelta(left.weekday(), unit="D")
        labels = pd.date_range(first, cutoff, freq=width)
        if exchange == "BINANCE":
            return spot_windows(labels, width, interval)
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
                full = start + width <= stop and not uncertain_intraday_session(exchange, row.open)
                rows.append((start, min(start + width, stop), full))
                start += width
    return pd.DataFrame(rows, columns=["opened", "closed", "full"]).set_index("opened", drop=False)


def validate_history(frame, market, exchange, interval, start, cutoff, warmup, strict, *,
                     require_volume=True, now=None):
    if (frame.empty or not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None or frame.index.hasnans
            or not frame.index.is_unique or not frame.index.is_monotonic_increasing):
        raise ValueError("Expected ordered, unique timezone-aware candles")
    lag = publication_delay(frame.attrs.get("provider_id"))
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    cutoff = min(cutoff, now - lag)
    left = min(frame.index[0], start) if start is not None else frame.index[0]
    problems = []
    first_trade = frame.attrs.get("provider_first_trade")
    if first_trade and left < pd.Timestamp(first_trade) <= frame.index[0]:
        left = pd.Timestamp(first_trade)
        problems.append("evaluation starts before the provider's first trade")
    try:
        expected = windows(market, exchange, interval, left, cutoff)
    except ValueError:
        if strict:
            raise
        problems.append("unknown calendar")
        expected = None
    source = pd.DataFrame(frame, copy=False)
    source.attrs.update(frame.attrs)
    if expected is not None and market != "crypto":
        aligned = expected.reindex(source.index)
        if "execution_open" not in source:
            source["execution_open"] = aligned.opened.where(aligned.opened.notna(), source.index.to_series())
        if not ("expected_close_at" in source or source.attrs.get("closed_epochs") or source.attrs.get("close_times")):
            inferred = source.index.to_series() + pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")
            source["expected_close_at"] = aligned.closed.fillna(inferred)
    execution, signals, ends = observations(source, interval, market, exchange=exchange)
    available_at = (ends + lag).as_unit("ns").asi8
    provider_observed = frame.attrs.get("provider_observed_epochs")
    if provider_observed:
        raw = np.fromiter((provider_observed.get(label, 0) * 1_000_000 for label in execution.index.as_unit("ns").asi8),
                          dtype=np.int64, count=len(execution))
        available_at = np.maximum.accumulate(np.maximum(available_at, raw))
    if "signal_available_at" in execution:
        recorded = pd.DatetimeIndex(execution.signal_available_at).as_unit("ns")
        if recorded.hasnans or (recorded < ends).any() or not recorded.is_monotonic_increasing:
            raise ValueError("Invalid historical observation availability")
        available_at = np.maximum(available_at, recorded.asi8)
    provisional = execution.index[available_at > now.value]
    keep = (ends <= cutoff) & (available_at <= now.value)
    policy = {key: value for key, value in frame.attrs.items()
              if key not in {"closed_epochs", "provider_observed_epochs", "close_times", "partial_times", "incomplete_times"}}
    execution, ends = pd.DataFrame(execution, copy=False).loc[keep].copy(), ends[keep]
    execution.attrs.update(policy)
    if execution.empty:
        raise ValueError("No completed evaluation observations")
    execution_prices(execution)
    signals = signals.loc[signals.index.isin(execution.index)]
    missing = pd.DatetimeIndex([], tz="UTC")
    ranges = []
    irregular_ranges = []
    if expected is not None:
        if (market == "crypto" and exchange == "BINANCE" and interval in SHUTDOWN_INTERVALS
                and SHUTDOWN_BAR in execution.index and SHUTDOWN_BAR in expected.index):
            close = ends[execution.index.get_loc(SHUTDOWN_BAR)]
            if shutdown_close_recorded(close):
                expected.loc[SHUTDOWN_BAR, "closed"] = close
        expected = expected.loc[(expected.index >= left) & (expected.closed <= cutoff)]
        missing = expected.index.difference(execution.index.union(provisional))
        if len(missing):
            problems.append("missing observations")
            positions = expected.index.get_indexer(missing)
            for group in np.split(positions, np.flatnonzero(np.diff(positions) > 1) + 1):
                ranges.append([expected.index[group[0]].isoformat(), expected.closed.iloc[group[-1]].isoformat()])
        actual = expected.reindex(execution.index)
        irregular = actual.opened.isna().to_numpy() | ~(actual.closed.array == ends)
        if irregular.any():
            problems.append("off-calendar observation or close")
            irregular_ranges = [[label.isoformat(), close.isoformat()] for label, close in
                                zip(execution.index[irregular][:10], ends[irregular][:10], strict=True)]
        if "execution_open" in execution and not (actual.opened.array == pd.DatetimeIndex(execution.execution_open)).all():
            problems.append("off-calendar execution open")
        if not (actual.full.eq(True).to_numpy() == execution.index.isin(signals.index)).all():
            problems.append("unexpected signal duration")
    available = int((signals.index < start).sum()) if start is not None else min(len(signals), warmup)
    if available < warmup:
        problems.append("insufficient warm-up")
    after_warmup = execution.index[execution.index > signals.index[warmup - 1]] if warmup and len(signals) >= warmup else execution.index
    if after_warmup.empty:
        problems.append("no evaluation history after warm-up")
    if start is not None and execution.index[-1] < start:
        problems.append("no evaluation history")
    quality = frame.attrs.get("coverage_quality") or {}
    if any(quality.get(key) for key in ("missing_observations", "unavailable_observations",
                                       "incomplete_aggregation", "invalid_observations")):
        problems.append("unresolved provider gaps or invalid observations")
    if frame.attrs.get("history_truncated") and start is None:
        problems.append("truncated full history")
    if calendar_estimated(exchange, left, cutoff):
        problems.append("estimated calendar")
    volume_problem = volume_issue(signals, require_volume)
    if volume_problem:
        problems.append(volume_problem)
    execution["expected_close_at"] = ends
    execution["signal_available_at"] = pd.to_datetime(available_at[keep], unit="ns", utc=True)
    execution["is_partial_duration"] = ~execution.index.isin(signals.index)
    execution["is_final"] = True
    evaluated = None
    if warmup and len(signals) >= warmup:
        first = int(execution.index.searchsorted(signals.index[warmup - 1], side="right"))
        if start is not None:
            first = max(first, int(execution.index.searchsorted(start)))
        if first < len(execution):
            opens = pd.DatetimeIndex(execution.get("execution_open", execution.index))
            _, eligible = publication_schedule(
                opens, pd.DatetimeIndex(execution.loc[~execution.is_partial_duration, "signal_available_at"]),
                first, warmup,
            )
            evaluated = len(eligible)
            if not evaluated:
                problems.append("no causally available evaluation signals")
    report = dict(status="verified" if strict else "exploratory", issues=problems,
                  calendar=calendar_name(market, exchange) or ("UTC" if market == "crypto" else None),
                  calendar_estimated=calendar_estimated(exchange, left, cutoff),
                  cutoff=cutoff.isoformat(), missing_count=len(missing), missing_ranges=ranges,
                  off_calendar_observations=irregular_ranges,
                  partial_count=len(execution)-len(signals), required_warmup=warmup, available_warmup=available,
                  evaluated_signal_bars=evaluated,
                  warmup_start=execution.index[0].isoformat(), last_close=ends[-1].isoformat(),
                  provider_limits=quality, truncated=bool(frame.attrs.get("history_truncated")),
                  provider_first_trade=first_trade,
                  provider_retention_start=(pd.Timestamp(boundary, unit="ms", tz="UTC").isoformat()
                                            if (boundary := frame.attrs.get("provider_available_since")) is not None else None),
                  available_evaluation_start=(after_warmup[0].isoformat() if len(after_warmup) and len(signals) >= warmup else None))
    if (strict and problems) or volume_problem or evaluated == 0 or len(signals) < warmup or after_warmup.empty or (
        start is not None and execution.index[-1] < start
    ):
        raise CoverageError(report)
    return execution, report


class CoverageError(ValueError):
    def __init__(self, report: dict):
        self.report = {**report, "status": "rejected"}
        super().__init__("Research coverage rejected: " + ", ".join(report["issues"])
                         + f" ({report['missing_count']} missing)")
