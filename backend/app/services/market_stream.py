from __future__ import annotations

import asyncio
import json
import logging
import random
import threading
import time
from typing import Any

import pandas as pd
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from app.core.candle_repository import COLUMNS, epoch
from app.core.timeframes import BINANCE_TIMEFRAMES, DEFAULT_PERSISTENT_INTERVALS, canonical_interval
from app.providers.base import ProviderError, normalize_candles
from app.providers.binance import STREAM_ORIGIN
from app.services.aggregation import aggregate_candles

logger = logging.getLogger(__name__)


class MarketStream:
    """Multiplex public Binance kline observations independently of browser sessions."""

    def __init__(self, db: Any, market: Any, analytics: Any, quotes: Any = None):
        self.db = db
        self.market = market
        self.analytics = analytics
        self.quotes = quotes
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._connected = self._events = self._errors = self._reconnects = 0
        self._last_event: str | None = None
        self._views: dict[str, tuple[dict, str, float]] = {}
        self._subscriptions = 0
        if self.analytics is not None:
            self.analytics.live_view_required = self._view_requires_interval

    def status(self) -> dict:
        with self._lock:
            return {"connections": self._connected, "events": self._events, "errors": self._errors,
                    "reconnects": self._reconnects, "last_event_at": self._last_event,
                    "subscriptions": self._subscriptions}

    def retain_view(self, viewer: str, instrument: dict, interval: str) -> None:
        with self._lock:
            self._views[viewer] = (instrument, canonical_interval(interval), time.monotonic() + 95)
            if len(self._views) > 128:
                self._views.pop(next(iter(self._views)))

    def release_view(self, viewer: str) -> None:
        with self._lock:
            self._views.pop(viewer, None)

    def _active_views(self) -> list[tuple[dict, str, float]]:
        with self._lock:
            now = time.monotonic()
            self._views = {key: view for key, view in self._views.items() if view[2] > now}
            return list(self._views.values())

    def _view_requires_interval(self, instrument_id: str, interval: str) -> bool:
        return any(row["instrument_id"] == instrument_id and (interval in {selected, "1d"}
                   or row["market"] == "crypto" and selected == "45m" and interval == "15m")
                   for row, selected, _ in self._active_views())

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=lambda: asyncio.run(self._serve()), name="market-stream", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join()
            self._thread = None

    async def _serve(self) -> None:
        signatures: dict[bool, tuple[str, ...]] = {False: (), True: ()}
        portfolio_revision = -1
        positions = []
        tasks: dict[bool, list[asyncio.Task]] = {False: [], True: []}
        last_refresh: dict[tuple[str, str], float] = {}
        try:
            while not self._stop.is_set():
                watchlist = await asyncio.to_thread(self.db.get_watchlist)
                watched = {row["instrument_id"] for row in watchlist}
                streams = {
                    f"{row['symbol'].lower()}@kline_{BINANCE_TIMEFRAMES[interval].upstream}": (row["symbol"], interval)
                    for row in watchlist if row["market"] == "crypto" and row.get("status") in {"active", "listed", None}
                    for interval in DEFAULT_PERSISTENT_INTERVALS
                }
                viewing: dict[str, tuple[str, str] | dict] = {}
                refresh = set()
                for row, selected, _ in self._active_views():
                    for interval in {selected, "1d", "1wk", "1mo"}:
                        if row["instrument_id"] in watched and interval in DEFAULT_PERSISTENT_INTERVALS:
                            continue
                        if interval in {selected, "1d"}:
                            refresh.add((row["instrument_id"], interval))
                        if row["market"] == "crypto":
                            capability = BINANCE_TIMEFRAMES[interval]
                            viewing[f"{row['symbol'].lower()}@kline_{capability.upstream}"] = (row["symbol"], capability.upstream if capability.kind == "DERIVED" else interval)
                    if self.quotes is not None and row["market"] == "crypto":
                        viewing[f"{row['symbol'].lower()}@aggTrade"] = row
                last_refresh = {key: stamp for key, stamp in last_refresh.items() if key in refresh}
                instant = time.monotonic()
                for identity in sorted(refresh):
                    cadence = 600 if identity[0].startswith("crypto:") else 60
                    if instant - last_refresh.get(identity, -cadence) >= cadence:
                        await asyncio.to_thread(self.analytics.enqueue, *identity, job_type="LIVE_REFRESH")
                        last_refresh[identity] = instant
                if self.quotes is not None and self.market.settings.portfolio_live_updates_enabled:
                    revision = await asyncio.to_thread(self.db.portfolio_revision)
                    if revision != portfolio_revision:
                        portfolio_revision, ledger, _ = await asyncio.to_thread(self.db.ledger_snapshot)
                        positions = [vars(account) for account in ledger.accounts.values()
                                     if account.market == "crypto" and account.is_open]
                    for row in (*watchlist, *positions):
                        if row["market"] == "crypto":
                            streams[f"{row['symbol'].lower()}@aggTrade"] = row
                viewing = {name: target for name, target in viewing.items() if name not in streams}
                with self._lock:
                    self._subscriptions = len(streams) + len(viewing)
                for temporary, group in ((False, streams), (True, viewing)):
                    desired = tuple(sorted(group))
                    if desired != signatures[temporary]:
                        await self._cancel(tasks[temporary])
                        signatures[temporary] = desired
                        tasks[temporary] = [asyncio.create_task(self._subscribe(
                            {name: group[name] for name in desired[offset:offset + 150]}, temporary=temporary,
                        )) for offset in range(0, len(desired), 150)]
                await asyncio.sleep(2)
        finally:
            await self._cancel([task for group in tasks.values() for task in group])

    @staticmethod
    async def _cancel(tasks: list[asyncio.Task]) -> None:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _subscribe(self, streams: dict, *, temporary: bool = False) -> None:
        retry = 1
        connected_before = False
        while not self._stop.is_set():
            try:
                async with connect(f"{STREAM_ORIGIN}?streams={'/'.join(streams)}",
                                   open_timeout=10, close_timeout=2, ping_interval=None, max_queue=64) as conn:
                    with self._lock:
                        self._connected += 1
                        self._reconnects += int(connected_before)
                    try:
                        if connected_before and self.market.settings.market_watchlist_sync_enabled:
                            # REST reconciliation uses the same series and retrieves only the missed tail.
                            for pair in streams.values():
                                if isinstance(pair, dict):
                                    continue
                                symbol, interval = pair
                                await asyncio.to_thread(self.analytics.enqueue, f"crypto:BINANCE:{symbol}", interval,
                                                        job_type="LIVE_REFRESH" if temporary else "WATCHLIST_REFRESH")
                        connected_before = True
                        while not self._stop.is_set():
                            message = json.loads(await asyncio.wait_for(conn.recv(), 45))
                            if not isinstance(message, dict) or not isinstance(message.get("stream"), str):
                                continue
                            target = streams.get(message["stream"])
                            data = message.get("data", {})
                            if not isinstance(data, dict):
                                continue
                            if isinstance(target, dict):
                                if self.ingest_trade(target, data):
                                    retry = 1
                            elif target and await asyncio.to_thread(self.ingest, target[0], target[1], data):
                                retry = 1
                    finally:
                        with self._lock:
                            self._connected -= 1
            except (OSError, TimeoutError, WebSocketException, ValueError) as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status in {403, 418, 429, 451}:
                    retry = 300
                with self._lock:
                    self._errors += 1
                logger.info("Binance candle stream reconnect scheduled (%s)", status or type(exc).__name__)
                await asyncio.sleep(retry + random.uniform(0, 1))
                retry = min(retry * 2, 300)

    def ingest_trade(self, instrument: dict, event: dict) -> bool:
        if self.quotes is None or event.get("s") != instrument["symbol"] or event.get("e") != "aggTrade":
            return False
        try:
            price = float(event["p"])
            if not 0 < price < float("inf"):
                return False
            observed = pd.Timestamp(event["T"], unit="ms", tz="UTC").isoformat()
        except (TypeError, ValueError, KeyError, OverflowError):
            return False
        return self.quotes.ingest_live_quote(instrument, {
            "price": price, "price_decimal": event["p"], "quote_time": observed,
            "quote_type": "real_time", "delay_status": "exchange_timestamp", "provider_session": "market",
            "is_tradable": True, "observation_timestamp_source": "Binance aggTrade.T",
            "adjustment_status": "unadjusted",
        }) is not None

    def ingest(self, symbol: str, interval: str, event: dict) -> bool:
        bar = event.get("k")
        if not isinstance(bar, dict) or event.get("s") != symbol or bar.get("s") != symbol:
            return False
        if bar.get("i") != BINANCE_TIMEFRAMES[interval].upstream or not isinstance(bar.get("x"), bool):
            return False
        try:
            opened = pd.Timestamp(bar["t"], unit="ms", tz="UTC")
            closed = pd.Timestamp(bar["T"] + 1, unit="ms", tz="UTC")
            observed = pd.Timestamp(event["E"], unit="ms", tz="UTC")
            now = pd.Timestamp.now(tz="UTC")
            if (closed <= opened or opened > observed or observed > now + pd.Timedelta(5, unit="s")
                    or bar["x"] and observed < closed - pd.Timedelta(1, unit="ms")):
                return False
            frame = normalize_candles(pd.DataFrame([[bar[key] for key in ("o", "h", "l", "c", "v")]],
                                                   columns=COLUMNS, index=[opened]))
        except (ValueError, KeyError, TypeError, ProviderError):
            return False
        frame.attrs.update(close_times={opened.isoformat(): closed.isoformat()}, observation_timestamp=epoch(observed))
        key = self.market.key(symbol, "crypto", "BINANCE", interval)
        if bar["x"]:
            series = self.market.repository.series(key)
            self.market.repository.merge(series["id"], frame, source=self.market.binance.name)
            self.market._forget_confirmed(key, opened.isoformat())
        else:
            self.market._partition(key, frame, observed, source="websocket", confirmed=False)
        if interval == "15m" and any(row["symbol"] == symbol and selected == "45m"
                                     for row, selected, _ in self._active_views()):
            self._update_45m(symbol, frame, observed, final=bar["x"])
        with self._lock:
            self._events += 1
            self._last_event = observed.isoformat()
        return True


    def _update_45m(self, symbol: str, event: pd.DataFrame, observed: pd.Timestamp, *, final: bool) -> None:
        source_key = self.market.key(symbol, "crypto", "BINANCE", "15m")
        target_key = self.market.key(symbol, "crypto", "BINANCE", "45m")
        source = self.market.repository.series(source_key)
        opened = event.index[0]
        bucket = opened.floor("45min")
        close = bucket + pd.Timedelta(45, unit="min")
        base = self.market.repository.read(source["id"], epoch(bucket), epoch(close))
        if not final and opened not in base.index:
            base = pd.concat([base, event]).sort_index()
        if base.empty:
            return
        aggregated = aggregate_candles(base, "crypto", "BINANCE", "15m", "45m")
        aggregated.attrs["observation_timestamp"] = epoch(observed)
        confirmed = final and observed >= close - pd.Timedelta(1, unit="ms") and not aggregated.attrs["incomplete_times"]
        if confirmed:
            series = self.market.repository.series(target_key)
            self.market.repository.merge(series["id"], aggregated, source=self.market.binance.name)
            self.market._forget_confirmed(target_key, bucket.isoformat())
        else:
            self.market._partition(target_key, aggregated, observed, source="websocket", confirmed=False)
