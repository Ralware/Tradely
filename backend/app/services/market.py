from __future__ import annotations

import threading
from collections import Counter, OrderedDict
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

import pandas as pd

from app.core.binance_sessions import shutdown_overlaps, spot_windows
from app.core.candle_finality import publication_delay
from app.core.candle_repository import COLUMNS, CandleRepository, SeriesKey, epoch, stamp
from app.core.config import Settings
from app.core.database import Database
from app.core.instruments import (
    YAHOO_VENUES,
    instrument_id_for,
    normalize_symbol,
    provider_symbol_for,
    resolve_exchange,
)
from app.core.models import Market
from app.core.sessions import (
    exchange_timezone,
    has_regular_session,
    regular_session_schedule,
    session_status,
)
from app.core.timeframes import (
    BINANCE_TIMEFRAMES,
    HISTORY_DAYS,
    INTERVAL_SECONDS,
    YAHOO_TIMEFRAMES,
    canonical_interval,
    retention_start,
)
from app.instruments.provider_mapping import provider_key_for
from app.providers.base import (
    ProviderError,
)
from app.providers.binance import BinanceProvider
from app.providers.yahoo_finance import YahooFinanceProvider
from app.research.jobs import check_cancelled
from app.services.aggregation import AGGREGATION_VERSION, aggregate_candles


def _merge_windows(windows: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Coalesce touching refresh and repair windows before requesting provider data."""
    merged_windows: list[tuple[int, int]] = []
    for start, stop in sorted(windows):
        if merged_windows and start <= merged_windows[-1][1]:
            merged_windows[-1] = (merged_windows[-1][0], max(stop, merged_windows[-1][1]))
        else:
            merged_windows.append((start, stop))
    return merged_windows


class MarketService:
    """Share one persistent source across chart, analytics and historical replay."""

    def __init__(self, settings: Settings, db: Database | None = None, *,
                 binance: BinanceProvider | None = None, yahoo: YahooFinanceProvider | None = None):
        self.settings = settings
        self.repository = CandleRepository(db or Database(settings.database_file))
        self.binance = binance or BinanceProvider(concurrency=settings.market_provider_max_concurrency)
        self.yahoo = yahoo or YahooFinanceProvider(concurrency=2)
        self.providers: dict[str, BinanceProvider | YahooFinanceProvider] = {"binance": self.binance, "yahoo_finance": self.yahoo}
        self._guard = threading.Lock()
        self._locks = [threading.RLock() for _ in range(127)]
        self._forming: OrderedDict[SeriesKey, dict] = OrderedDict()
        self._frames: OrderedDict[tuple, pd.DataFrame] = OrderedDict()
        self._frame_bytes = 0
        self._metrics: Counter = Counter()

    def _record(self, name: str, count: int = 1) -> None:
        with self._guard:
            self._metrics[name] += count

    def metrics(self) -> dict[str, Any]:
        with self._guard:
            metrics = dict(self._metrics)
            metrics.update(memory_bytes=self._frame_bytes, forming_series=len(self._forming))
        return {"candles": metrics, "providers": {key: adapter.metrics() for key, adapter in self.providers.items()}}

    def key(self, symbol: str, market: Market, exchange: str | None, interval: str,
            provider: str = "auto", adjustment_mode: str | None = None) -> SeriesKey:
        exchange = resolve_exchange(market, exchange)
        symbol = normalize_symbol(symbol, market)
        selected = provider_key_for({"market": market})
        if provider not in {"auto", selected}:
            raise ValueError(f"{provider} cannot serve {market}; use {selected} or auto")
        table = BINANCE_TIMEFRAMES if market == "crypto" else YAHOO_TIMEFRAMES
        interval = canonical_interval(interval)
        if interval not in table:
            raise ValueError(f"{selected} does not support {interval}")
        adjustments = {"unadjusted"} if market == "crypto" else {"split_adjusted", "total_return"}
        mode = adjustment_mode or ("unadjusted" if market == "crypto" else "split_adjusted")
        if mode not in adjustments:
            raise ValueError(f"Unsupported adjustment mode {mode} for {selected}")
        return SeriesKey(
            instrument_id_for(symbol, market, exchange), selected, provider_symbol_for(symbol, market, exchange),
            interval, mode, "utc" if market == "crypto" else f"regular:{exchange}",
            AGGREGATION_VERSION if table[interval].kind == "DERIVED" else "native",
        )

    def _fetch_window(
        self, key: SeriesKey, market: Market, exchange: str, start: int, stop: int,
    ) -> pd.DataFrame:
        if market == "crypto":
            return self.binance.fetch_candles(
                key.provider_symbol, market=market, exchange=exchange, interval=key.timeframe,
                start=stamp(start), end=stamp(stop),
            )
        return self.yahoo.fetch_candles(
            key.provider_symbol, market=market, exchange=exchange, interval=key.timeframe,
            start=stamp(start), end=stamp(stop), adjustment_mode=key.adjustment_mode,
        )

    def _repair_hourly_observation(self, key: SeriesKey, market: Market, exchange: str,
                                   start: int, stop: int) -> pd.DataFrame:
        """Rebuild one missing hourly observation from complete native 15-minute bars."""
        source = self.key(key.provider_symbol, market, exchange, "15m",
                          key.provider_id, key.adjustment_mode)
        candles = self._fetch_window(source, market, exchange, start, stop)
        result = aggregate_candles(candles, market, exchange, "15m", "1h")
        label = stamp(start)
        if (list(result.index) != [label] or result.attrs["incomplete_times"]
                or result.attrs["close_times"].get(label.isoformat()) != stamp(stop).isoformat()
                or candles.attrs.get("invalid_rows")):
            raise ProviderError("No complete lower-timeframe coverage for the missing hourly bar")
        result.attrs.update({k: candles.attrs[k] for k in ("observed_at", "corporate_actions") if k in candles.attrs})
        self._record("verified_lower_timeframe_repairs")
        return result

    def _retry_exhausted_hourly(self, key: SeriesKey, market: Market, exchange: str,
                                left: int, right: int, now: pd.Timestamp) -> bool:
        series, basis = self.series_state(key)
        if basis[1] != "verified":
            return False
        retained = retention_start(now, YAHOO_TIMEFRAMES["15m"])
        assert retained is not None
        changed = False
        for gap in self.repository.exhausted_hourly_repairs(series["id"], max(left, epoch(retained)), right):
            check_cancelled("repairing_history")
            if not self.repository.claim_alternate_repair(gap):
                continue
            start, stop = gap["start"], gap["end"]
            try:
                raw = self._repair_hourly_observation(key, market, exchange, start, stop)
                self.repository.record_actions(key.instrument_id, raw.attrs.get("corporate_actions", {}),
                                               exchange_timezone(market, exchange), False)
                _, current_basis = self.series_state(key)
                if current_basis != basis:
                    return True
                final = self._partition(key, raw, pd.Timestamp(raw.attrs.get("observed_at") or now), source="rest")
                if final.empty:
                    raise ProviderError("Lower-timeframe repair is awaiting publication")
                # This gap is already inside a scanned window. Keep the latest-refresh clock
                # tied to regular history downloads so fixing an old bar cannot delay the tail.
                self.repository.merge(series["id"], final, source=self.yahoo.name, action_basis=basis[0])
                changed = True
            except (ProviderError, ValueError) as exc:
                self.repository.repair_failure(gap, f"15-minute recovery failed: {exc}")
        return changed

    def series_state(self, key: SeriesKey) -> tuple[dict, tuple[int, str, str | None]]:
        series = self.repository.series(key)
        basis = self.repository.basis(series["id"])
        if key.provider_id == "yahoo_finance":
            action, _ = self.repository.latest_split(key.instrument_id)
            if action > basis[0]:
                self.repository.quarantine(series["id"], action)
                with self._guard:
                    self._forming.pop(key, None)
                series = self.repository.series(key)
                basis = self.repository.basis(series["id"])
        return series, basis

    def dataset_identity(self, key: SeriesKey) -> dict:
        series, basis = self.series_state(key)
        return self._dataset_identity(key, series, basis)

    @staticmethod
    def _dataset_identity(key: SeriesKey, series: dict, basis: tuple) -> dict:
        return {
            "provider_id": key.provider_id, "provider_symbol": key.provider_symbol,
            "adjustment_mode": key.adjustment_mode, "session_policy": key.session_policy,
            "aggregation_version": key.aggregation_version, "dataset_revision": series["revision"],
            "action_basis_revision": basis[0], "price_basis_status": basis[1],
        }

    def _remember_forming(self, key: SeriesKey, item: dict) -> None:
        with self._guard:
            previous = self._forming.get(key)
            if previous:
                if (item["timestamp"], item["observed_at"]) <= (previous["timestamp"], previous["observed_at"]):
                    return
                if (previous["source"] == "websocket" and item["source"] != "websocket"
                        and previous["timestamp"] == item["timestamp"]
                        and pd.Timestamp(item["observed_at"]) - pd.Timestamp(previous["observed_at"]) < pd.Timedelta(15, unit="s")):
                    return
            self._forming[key] = item
            self._forming.move_to_end(key)
            if len(self._forming) > 4096:
                self._forming.popitem(last=False)

    def forming(self, key: SeriesKey) -> dict | None:
        with self._guard:
            value = self._forming.get(key)
            return dict(value) if value else None

    def _forget_confirmed(self, key: SeriesKey, latest: str) -> None:
        with self._guard:
            item = self._forming.get(key)
            if item and item["timestamp"] <= latest:
                self._forming.pop(key, None)

    def _partition(self, key: SeriesKey, frame: pd.DataFrame, observed: pd.Timestamp,
                   *, source: str, confirmed: bool | None = None) -> pd.DataFrame:
        closes = frame.attrs["close_times"]
        incomplete = set(frame.attrs.get("incomplete_times", ()))
        final, provisional = [], []
        # Allow Yahoo an explicit publication buffer, and require a later observation for same-session
        # intraday bars unless a subsequent refresh occurs beyond the publication buffer.
        lag = publication_delay(key.provider_id)
        for ts in frame.index:
            label = ts.isoformat()
            end = closes.get(label)
            if not end or ts > observed:
                continue
            if (confirmed is True or (confirmed is None and pd.Timestamp(end) + lag <= observed)) and label not in incomplete:
                final.append(ts)
            elif pd.Timestamp(end) + lag > observed or confirmed is False:
                provisional.append(ts)
        if final:
            self._forget_confirmed(key, final[-1].isoformat())
        if provisional:
            ts = provisional[-1]
            row = frame.loc[ts]
            self._remember_forming(key, {
                "timestamp": ts.isoformat(), "expected_close_at": closes[ts.isoformat()],
                "observed_at": observed.isoformat(), "provider_observation_at": (
                    observed.isoformat() if source == "websocket" else None),
                "retrieved_at": pd.Timestamp.now(tz="UTC").isoformat(), "source": source,
                "freshness": "live" if source == "websocket" else
                    "delayed" if key.provider_id == "yahoo_finance" else "provider-dependent",
                "is_final": False, "is_partial_duration": ts.isoformat() in frame.attrs.get("partial_times", ()),
                **{name: None if pd.isna(value) else float(value) for name, value in row.items()},
            })
        if len(final) == len(frame):
            return frame
        return frame.loc[final]

    def _read(self, series: dict, left: int, right: int = 2**62) -> pd.DataFrame:
        key = (series["id"], series["revision"], left, right)
        with self._guard:
            frame = self._frames.get(key)
            if frame is not None:
                self._frames.move_to_end(key)
                self._metrics["memory_hits"] += 1
                return frame.copy()
            self._metrics["memory_misses"] += 1
        frame = self.repository.read(series["id"], left, right)
        self._record("sqlite_misses" if frame.empty else "sqlite_hits")
        closed_epochs = frame.attrs.get("closed_epochs", {})
        observed_epochs = frame.attrs.get("provider_observed_epochs", {})
        size = len(frame) * 48 + sum(data.__sizeof__() + len(data) * 64 for data in (closed_epochs, observed_epochs))
        if frame.empty or size > 40_000_000:
            return frame
        with self._guard:
            if key not in self._frames:
                self._frames[key] = frame
                self._frame_bytes += size
            while self._frame_bytes > 80_000_000 or len(self._frames) > 64:
                _, old = self._frames.popitem(last=False)
                old_closes = old.attrs.get("closed_epochs", {})
                old_observed = old.attrs.get("provider_observed_epochs", {})
                self._frame_bytes -= len(old) * 48 + sum(
                    data.__sizeof__() + len(data) * 64 for data in (old_closes, old_observed))
                self._metrics["memory_evictions"] += 1
        return frame.copy()

    @staticmethod
    def _coverage_issues(raw: pd.DataFrame, final: pd.DataFrame, market: str, exchange: str,
                         interval: str, left: int, right: int, observed: pd.Timestamp | None = None,
                         first_verified: int | None = None) -> tuple:
        issues = []
        if invalid := raw.attrs.get("invalid_rows"):
            issues.append((left, right, "invalid_observations", int(invalid)))
        if final.empty and (first_verified is None or observed is None):
            return tuple(issues)
        width = pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")
        anchor = stamp(first_verified) if first_verified is not None else final.index[0]
        first = max(stamp(left), min(anchor, final.index[0])) if len(final) else max(stamp(left), anchor)
        last = final.index[-1] if len(final) else first - width
        stop = stamp(right)
        settled = min(stop, observed) if observed is not None else last + width
        if market == "crypto" and interval == "1mo":
            start = first.normalize().replace(day=1)
            if start < first:
                start += pd.offsets.MonthBegin(1)
            while (close := start + pd.offsets.MonthBegin(1)) <= settled:
                if start not in final.index:
                    issues.append((epoch(start), epoch(close), "missing_observations", 1))
                start = close
        elif market == "crypto" and exchange == "BINANCE" and shutdown_overlaps(interval, first, settled):
            labels = pd.date_range(first.ceil(width), settled, freq=width)
            expected = spot_windows(labels, width, interval)
            for row in expected.loc[(expected.closed <= settled) & ~expected.index.isin(final.index)].itertuples():
                issues.append((epoch(row.Index), epoch(row.closed), "missing_observations", 1))
        elif market == "crypto":
            # A valid scan may omit completed candles at the right edge. Use the
            # verified exchange interval and never count the still-forming bar.
            first_bucket = anchor - ((anchor - first) // width) * width
            boundary = anchor + ((settled - anchor) // width) * width
            dates = pd.DatetimeIndex([first_bucket - width]).append(final.index).append(
                pd.DatetimeIndex([max(last + width, boundary)]))
            differences = dates[1:] - dates[:-1]
            for index in (differences > width).nonzero()[0]:
                start, end = dates[index] + width, dates[index + 1]
                # Separate very large blocks so a changing retention boundary
                # can retire old segments while later ones remain obtainable.
                for offset in range(0, int((end - start) // width), 1000):
                    block_start = start + offset * width
                    block_end = min(end, block_start + 1000 * width)
                    issues.append((epoch(block_start), epoch(block_end), "missing_observations",
                                   int((block_end - block_start) // width)))
        elif market != "crypto" and (interval == "1d" or INTERVAL_SECONDS[interval] < 86_400):
            schedule = regular_session_schedule(market, exchange)
            lag_cutoff = observed - publication_delay("yahoo_finance") if observed is not None else settled
            cutoff = min(stop, lag_cutoff)
            if schedule is not None:
                for session in schedule.loc[(first - pd.Timedelta(1, unit="D")).date():settled.date()].itertuples():
                    if interval == "1d":
                        buckets: Iterable[tuple[pd.Timestamp, pd.Timestamp]] = [(pd.Timestamp(session.Index).tz_localize("UTC"), session.close)]
                    else:
                        segments = [(session.open, session.close)] if pd.isna(session.break_start) else [
                            (session.open, session.break_start), (session.break_end, session.close),
                        ]
                        buckets = ((opened, min(opened + width, segment_end))
                                   for segment_start, segment_end in segments
                                   for opened in pd.date_range(segment_start, segment_end, freq=width, inclusive="left")
                                   .difference(final.index))
                    for opened, closed in buckets:
                        if first <= opened < stop and closed <= cutoff and (interval != "1d" or opened not in final.index):
                            issues.append((epoch(opened), epoch(closed), "missing_observations", 1))
        return tuple(issues)

    def candles(
        self, symbol: str, *, market: Market, exchange: str | None = None, interval: str = "1d",
        days: int = 365, provider: str = "auto", full_history: bool = True, bypass_cache: bool = False,
        refresh_latest: bool = False, adjustment_mode: str | None = None, end_at: pd.Timestamp | None = None,
        start_at: pd.Timestamp | None = None, repair_history: bool = False, available_history: bool = False,
    ) -> tuple[pd.DataFrame, str]:
        if not 1 <= days <= 3650:
            raise ValueError("days must be between 1 and 3650")
        exchange = resolve_exchange(market, exchange)
        key = self.key(symbol, market, exchange, interval, provider, adjustment_mode)
        interval = key.timeframe
        adapter = self.providers[key.provider_id]
        table = BINANCE_TIMEFRAMES if market == "crypto" else YAHOO_TIMEFRAMES
        capability = table[interval]
        now = pd.Timestamp.now(tz="UTC")
        end = min(end_at, now) if end_at is not None else now
        left = start_at if start_at is not None else end.normalize() - pd.Timedelta(
            HISTORY_DAYS[interval] if full_history else days, unit="D")
        if interval == "1mo":
            left = left.replace(day=1)
        elif interval == "1wk":
            left -= pd.Timedelta(left.weekday(), unit="D")
        wanted = epoch(left)
        boundary = retention_start(now, capability)
        available = epoch(boundary) if boundary is not None else wanted
        obtainable = max(wanted, available)
        # Derived and native series for an instrument share one reentrant lock. A derivation can
        # request its source without lock inversion, while different instruments can progress.
        lock = self._locks[hash(key.instrument_id) % len(self._locks)]
        if not lock.acquire(blocking=False):
            self._record("coalesced")
            while not lock.acquire(timeout=0.2):
                check_cancelled()
        try:
            check_cancelled()
            series, basis = self.series_state(key)
            if available_history:
                retained, _ = self.repository.bounds(series["id"])
                if boundary is not None:
                    wanted = min(retained, available) if retained is not None else available
                if retained is not None:
                    wanted = min(wanted, retained)
                obtainable = max(wanted, available) if boundary is not None else wanted
                left = stamp(wanted)
            action_revision, basis_status, basis_reason = basis
            if basis_status == "pending":
                basis_reason = None
            covered = self.repository.coverage(series["id"])
            right = epoch(end)
            if repair_history and key.provider_id == "yahoo_finance" and (interval == "1h" or capability.upstream == "1h"):
                source_key = key if interval == "1h" else self.key(symbol, market, exchange, "1h", provider, key.adjustment_mode)
                changed = self._retry_exhausted_hourly(source_key, market, exchange, obtainable, right, now)
                if changed and interval == "1h":
                    series, basis = self.series_state(key)
                    covered = self.repository.coverage(series["id"])
                    action_revision, basis_status, basis_reason = basis
            latest_scan = max((stop for _, stop in covered), default=0)
            old_attempt = pd.Timestamp(series["last_attempt"]) if series["last_attempt"] else None
            old_success = pd.Timestamp(series["last_success"]) if series["last_success"] else None
            recent_failure = bool(series["last_error"] and old_attempt is not None
                                  and (now - old_attempt).total_seconds() < 30)
            windows = []
            if right > obtainable:
                cursor = obtainable
                history_end = min(latest_scan, right)
                for start, stop in covered:
                    if stop <= cursor or start >= history_end:
                        continue
                    if start > cursor:
                        windows.append((cursor, min(start, history_end)))
                    cursor = max(cursor, stop)
                if cursor < history_end:
                    windows.append((cursor, history_end))
                # Query closed equities infrequently, while allowing the close publication window
                # and at least one recovery attempt when the service has been stopped.
                if market == "crypto":
                    wait = max(self.settings.market_latest_refresh_seconds, min(120, INTERVAL_SECONDS[interval] // 4))
                else:
                    wait = 60 if session_status(market, now.to_pydatetime(), exchange) == "open" else 900
                elapsed = (now - old_success).total_seconds() if old_success is not None else float("inf")
                if latest_scan == 0:
                    windows.append((obtainable, right))
                elif right > latest_scan and elapsed >= (min(wait, 20) if refresh_latest else wait):
                    overlap = max(INTERVAL_SECONDS[interval] * 2000, 25 * 60_000 if market != "crypto" else 0)
                    windows.append((max(obtainable, latest_scan - overlap), right))
                elif end_at is not None and right > latest_scan + 60_000:
                    windows.append((max(obtainable, latest_scan), right))
                if capability.kind == "DERIVED" and latest_scan:
                    source_key = self.key(symbol, market, exchange, capability.upstream, provider, key.adjustment_mode)
                    source_series = self.repository.series(source_key)
                    changed_start, changed_end = self.repository.changed_source_range(series["id"], source_series["id"], obtainable)
                    if changed_start is not None and changed_end is not None and changed_start < min(right, latest_scan):
                        padding = INTERVAL_SECONDS[interval] * 1000
                        windows.append((max(obtainable, changed_start - padding), min(right, changed_end + padding)))
                if bypass_cache:
                    windows = [(obtainable, right)]
            def basis_window(start: int, stop: int) -> tuple[int, int, str | None]:
                earliest, _ = self.repository.bounds(series["id"])
                if earliest is None or earliest >= start:
                    return start, stop, None
                rebuild = max(earliest, available) if capability.history_days else earliest
                warning = ("Older intraday prices were preserved separately because Yahoo Finance no longer "
                           "supplies their revised split basis.") if rebuild > earliest else None
                return rebuild, epoch(now), warning

            if basis_status == "pending":
                start, stop, basis_reason = basis_window(obtainable, right)
                windows = [(start, stop)]
            due = self.repository.due_repairs(series["id"], obtainable, right, epoch(now),
                                              available if capability.history_days else None) if refresh_latest or repair_history else []
            windows.extend((gap["start"], gap["end"]) for gap in due)
            merged_windows = _merge_windows(windows)
            error = series["last_error"] if recent_failure else None
            for start, stop in merged_windows:
                if (recent_failure and not bypass_cache and series["requested_start"] is not None
                        and start < series["requested_end"] and stop > series["requested_start"]):
                    continue
                check_cancelled("repairing_history" if any(start <= gap["start"] < stop for gap in due) else "fetching_history")
                repairs = [gap for gap in due if start <= gap["start"] and gap["end"] <= stop]
                for gap in repairs:
                    self.repository.attempt_repair(gap, epoch(now))
                self.repository.attempt(series["id"], start, stop)
                self._record("historical_downloads" if start < latest_scan - 2 * INTERVAL_SECONDS[interval] * 1000
                             or not latest_scan else "incremental_refreshes")
                try:
                    dependency = None
                    if (market != "crypto" and INTERVAL_SECONDS[interval] < 86_400
                            and not has_regular_session(market, exchange, stamp(start), stamp(stop))):
                        empty = pd.DataFrame(columns=COLUMNS, index=pd.DatetimeIndex([], tz="UTC"))
                        self.repository.merge(series["id"], empty, source=adapter.name, coverage=(start, stop),
                                              available_start=available if capability.history_days else None,
                                              issues=((start, stop, "expected_closure", 1),))
                        error = None
                        continue
                    if capability.kind == "DERIVED":
                        def load_source(left, right):
                            return self.candles(
                                symbol, market=market, exchange=exchange, interval=capability.upstream,
                                days=min(3650, max(1, (stamp(right) - stamp(left)).days + 2)),
                                provider=provider, full_history=False, refresh_latest=refresh_latest,
                                adjustment_mode=key.adjustment_mode, start_at=stamp(left), end_at=stamp(right),
                                repair_history=repair_history,
                            )[0]

                        source = load_source(start, stop)
                        source_key = self.key(symbol, market, exchange, capability.upstream, provider, key.adjustment_mode)
                        source_identity, source_basis = self.series_state(source_key)
                        if source_basis[0] > action_revision:
                            series, basis = self.series_state(key)
                            action_revision = basis[0]
                            rebuilt_start, rebuilt_stop, basis_reason = basis_window(start, stop)
                            if (rebuilt_start, rebuilt_stop) != (start, stop):
                                start, stop = rebuilt_start, rebuilt_stop
                                source = load_source(start, stop)
                                source_identity, source_basis = self.series_state(source_key)
                        dependency = (source_identity["id"], source_identity["revision"])
                        if source_basis[1] == "incomplete":
                            basis_reason = source_basis[2]
                        forming = self.forming(source_key)
                        provisional_source = None
                        invalid_source = source.attrs.get("coverage_quality", {}).get("invalid_observations")
                        if forming and pd.Timestamp(forming["timestamp"]) < stamp(stop):
                            provisional_source = pd.Timestamp(forming["timestamp"])
                            tail = pd.DataFrame([{column: forming[column] for column in ("open","high","low","close","volume")}],
                                                index=[pd.Timestamp(forming["timestamp"])])
                            source = pd.concat([source.loc[source.index < tail.index[0]], tail])
                        raw = aggregate_candles(source, market, exchange, capability.upstream, interval)
                        raw = raw[(raw.index >= stamp(start)) & (raw.index < stamp(stop))]
                        if provisional_source is not None:
                            for ts, closed in raw.attrs.get("close_times", {}).items():
                                if pd.Timestamp(ts) <= provisional_source < pd.Timestamp(closed):
                                    raw.attrs["incomplete_times"].append(ts)
                        if invalid_source:
                            raw.attrs["invalid_rows"] = invalid_source
                        observed = pd.Timestamp(source.attrs.get("retrieval_clock") or now)
                    else:
                        try:
                            raw = self._fetch_window(key, market, exchange, start, stop)
                        except ProviderError:
                            if (key.provider_id != "yahoo_finance" or interval != "1h"
                                    or not 0 < stop - start <= 3_600_000 or not repairs):
                                raise
                            raw = self._repair_hourly_observation(key, market, exchange, start, stop)
                        if market != "crypto":
                            actions = raw.attrs.get("corporate_actions", {})
                            self.repository.record_actions(
                                key.instrument_id, actions, exchange_timezone(market, exchange),
                                interval in {"1d", "1wk", "1mo"},
                            )
                            new_revision, _ = self.repository.latest_split(key.instrument_id)
                            if new_revision > action_revision:
                                series, basis = self.series_state(key)
                                action_revision = basis[0]
                                rebuilt_start, rebuilt_stop, basis_reason = basis_window(start, stop)
                                if (rebuilt_start, rebuilt_stop) != (start, stop):
                                    start, stop = rebuilt_start, rebuilt_stop
                                    raw = self._fetch_window(key, market, exchange, start, stop)
                        observed = pd.Timestamp(raw.attrs.get("observed_at") or now)
                    raw = raw[(raw.index >= stamp(start)) & (raw.index < stamp(stop))]
                    final = self._partition(key, raw, observed, source="rest")
                    first_verified, _ = self.repository.bounds(series["id"])
                    self.repository.merge(series["id"], final, source=adapter.name, coverage=(start, stop),
                                          available_start=available if capability.history_days else None,
                                          dependency=dependency, action_basis=action_revision, basis_reason=basis_reason,
                                          issues=self._coverage_issues(raw, final, market, exchange, interval, start, stop,
                                                                       observed, first_verified),
                                          repair_immediately=repair_history)
                    if capability.kind != "DERIVED":
                        self._record("downloaded_observations", len(final))
                    error = None
                except (ProviderError, ValueError, KeyError) as exc:
                    error = str(exc)
                    self.repository.attempt(series["id"], start, stop, error)
                    for gap in repairs:
                        self.repository.repair_failure(gap, error)
                    if not covered and self.repository.bounds(series["id"])[0] is None:
                        raise ProviderError(error) from exc
            series, basis = self.series_state(key)
            if repair_history and self.repository.due_repairs(
                series["id"], obtainable, right, epoch(pd.Timestamp.now(tz="UTC")),
                available if boundary is not None else None,
            ):
                check_cancelled("repairing_history")
                repaired, source = self.candles(
                    symbol, market=market, exchange=exchange, interval=interval, days=days,
                    provider=provider, full_history=full_history, refresh_latest=True,
                    adjustment_mode=adjustment_mode, end_at=end_at, start_at=start_at,
                    available_history=available_history,
                )
                repaired.attrs["research_request_started_at"] = now.isoformat()
                return repaired, source
            frame = self._read(series, wanted, right if end_at is not None else 2**62)
            live = self.forming(key)
            if frame.empty:
                raise ProviderError(error or f"No completed {interval} candles available for {key.provider_symbol}")
            truncated = wanted < obtainable and frame.index[0] > left
            first_trade = self.yahoo.first_trade_at(key.provider_symbol, interval) if key.provider_id == "yahoo_finance" else None
            frame.attrs.update(
                series_id=series["id"], source=adapter.name, provider_id=key.provider_id, provider_symbol=key.provider_symbol,
                adjustment_mode=key.adjustment_mode, session_policy=key.session_policy,
                aggregation_version=key.aggregation_version, data_revision=series["revision"],
                adjustment_status=adapter.adjustment_status, is_adjusted=adapter.is_adjusted,
                history_truncated=truncated, coverage=self.repository.coverage(series["id"]),
                provider_first_trade=first_trade.isoformat() if first_trade is not None else None,
                requested_coverage=(wanted, right), provider_available_since=available if capability.history_days else None,
                coverage_quality=self.repository.quality(series["id"], wanted, right),
                gap_repair_status=self.repository.repair_status(series["id"]),
                action_basis_revision=basis[0], price_basis_status=basis[1], price_basis_warning=basis[2],
                sync_error=error or series["last_error"], last_bar_confirmed=True,
                freshness="stale" if error or series["last_error"] else "confirmed",
                forming_candle=live, forming_bar_excluded=live is not None,
                retrieval_clock=(pd.Timestamp.now(tz="UTC").isoformat()),
                research_request_started_at=now.isoformat(),
            )
            return frame, adapter.name
        finally:
            lock.release()

    def live_candle(self, instrument: dict, interval: str) -> dict:
        market, exchange = instrument["market"], instrument["exchange"]
        key = self.key(instrument["symbol"], market, exchange, interval)
        series, basis = self.series_state(key)
        now = pd.Timestamp.now(tz="UTC")
        frame = self.repository.recent(series["id"], 4)
        item = self.forming(key) if basis[1] != "pending" else None
        if item and not frame.empty and pd.Timestamp(item["timestamp"]) <= frame.index[-1]:
            item = None
        status = session_status(market, now.to_pydatetime(), exchange)
        if item:
            item["freshness"] = (
                "awaiting_confirmation" if pd.Timestamp(item["expected_close_at"]) <= now else
                "reconnecting" if item["source"] == "websocket" and now - pd.Timestamp(item["observed_at"]) > pd.Timedelta(15, unit="s")
                else item["freshness"]
            )
        return {
            "instrument_id": key.instrument_id, "interval": key.timeframe, "server_time": now.isoformat(),
            "dataset_identity": self._dataset_identity(key, series, basis),
            "daily_revision": series["revision"] if key.timeframe == "1d" else self.series_state(
                self.key(instrument["symbol"], market, exchange, "1d"))[0]["revision"],
            "exchange_timezone": exchange_timezone(market, exchange), "market_status": status,
            "forming_candle": item, "forming_bar_excluded": item is not None,
            "candles": [{"timestamp": ts.isoformat(),
                         "expected_close_at": stamp(frame.attrs["closed_epochs"][ts.value]).isoformat(),
                         **{k: None if pd.isna(v) else v for k, v in row.items()}}
                        for ts, row in frame.iterrows()],
        }

    def quote(self, instrument: dict) -> dict:
        key = self.key(instrument["symbol"], instrument["market"], instrument["exchange"], "1d")
        return self.providers[key.provider_id].quote(key.provider_symbol, instrument["exchange"])

    def symbol_info(self, provider_symbol: str) -> dict:
        return self.binance.symbol_info(provider_symbol)

    def price_metadata(self, symbol: str, exchange: str | None) -> dict[str, Any]:
        if exchange in YAHOO_VENUES:
            market = YAHOO_VENUES[exchange][0]
            return self.yahoo.price_metadata(provider_symbol_for(symbol, market, exchange))
        if exchange != "BINANCE":
            return {}
        try:
            info = self.binance.symbol_info(symbol)
            tick = next(item["tickSize"] for item in info["filters"] if item["filterType"] == "PRICE_FILTER")
            step = Decimal(tick).normalize()
            if not step.is_finite() or step <= 0:
                return {}
            precision = max(0, -int(step.as_tuple().exponent))
            return {"min_move": float(step), "price_precision": precision,
                    "price_scale": 10 ** precision, "source": "Binance PRICE_FILTER"}
        except (ProviderError, KeyError, StopIteration):
            return {}

    def stop_requests(self) -> None:
        for provider in self.providers.values():
            if stop := getattr(provider, "stop_requests", None):
                stop()

    def close(self) -> None:
        for provider in self.providers.values():
            provider.close()
