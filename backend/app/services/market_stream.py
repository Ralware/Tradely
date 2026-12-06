from __future__ import annotations

import asyncio
import json
import logging
import random
import threading
from typing import Any

import pandas as pd
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from app.core.candle_repository import COLUMNS, epoch
from app.core.timeframes import BINANCE_TIMEFRAMES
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

    def status(self) -> dict:
        with self._lock:
            return {"connections": self._connected, "events": self._events, "errors": self._errors,
                    "reconnects": self._reconnects, "last_event_at": self._last_event}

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
        signature: tuple[str, ...] = ()
        portfolio_revision = -1
        positions = []
        tasks: list[asyncio.Task] = []
        try:
            while not self._stop.is_set():
                watchlist = await asyncio.to_thread(self.db.get_watchlist)
                streams = {
                    f"{row['symbol'].lower()}@kline_{capability.upstream}": (row["symbol"], interval)
                    for row in watchlist if row["market"] == "crypto" and row.get("status") in {"active", "listed", None}
                    for interval, capability in BINANCE_TIMEFRAMES.items() if capability.kind == "NATIVE"
                }
                if self.quotes is not None and self.market.settings.portfolio_live_updates_enabled:
                    revision = await asyncio.to_thread(self.db.portfolio_revision)
                    if revision != portfolio_revision:
                        portfolio_revision, ledger, _ = await asyncio.to_thread(self.db.ledger_snapshot)
                        positions = [vars(account) for account in ledger.accounts.values()
                                     if account.market == "crypto" and account.is_open]
                    for row in (*watchlist, *positions):
                        if row["market"] == "crypto":
                            streams[f"{row['symbol'].lower()}@aggTrade"] = row
                desired = tuple(sorted(streams))
                if desired != signature:
                    await self._cancel(tasks)
                    signature = desired
                    tasks = [
                        asyncio.create_task(self._subscribe({name: streams[name] for name in desired[offset:offset + 150]}))
                        for offset in range(0, len(desired), 150)
                    ]
                await asyncio.sleep(2)
        finally:
            await self._cancel(tasks)

    @staticmethod
    async def _cancel(tasks: list[asyncio.Task]) -> None:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _subscribe(self, streams: dict) -> None:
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
                                                        job_type="WATCHLIST_REFRESH")
                        connected_before = True
                        while not self._stop.is_set():
                            message = json.loads(await asyncio.wait_for(conn.recv(), 45))
                            target = streams.get(message.get("stream"))
                            data = message.get("data", {})
                            if isinstance(target, dict):
                                if self.ingest_trade(target, data):
                                    retry = 1
                            elif target and await asyncio.to_thread(self.ingest, *target, data):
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
            if (closed <= opened or opened > observed or observed > now + pd.Timedelta(seconds=5)
                    or bar["x"] and observed < closed - pd.Timedelta(milliseconds=1)):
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
        if interval == "15m":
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
        close = bucket + pd.Timedelta(minutes=45)
        base = self.market.repository.read(source["id"], epoch(bucket), epoch(close))
        if not final and opened not in base.index:
            base = pd.concat([base, event]).sort_index()
        if base.empty:
            return
        aggregated = aggregate_candles(base, "crypto", "BINANCE", "15m", "45m")
        aggregated.attrs["observation_timestamp"] = epoch(observed)
        confirmed = final and observed >= close - pd.Timedelta(milliseconds=1) and not aggregated.attrs["incomplete_times"]
        if confirmed:
            series = self.market.repository.series(target_key)
            self.market.repository.merge(series["id"], aggregated, source=self.market.binance.name)
            self.market._forget_confirmed(target_key, bucket.isoformat())
        else:
            self.market._partition(target_key, aggregated, observed, source="websocket", confirmed=False)
