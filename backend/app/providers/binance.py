from __future__ import annotations

import random
import threading
import time
from datetime import UTC, date, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
import pandas as pd

from app.core.timeframes import BINANCE_TIMEFRAMES
from app.providers.base import (
    MarketDataProvider,
    ProviderAccessDenied,
    ProviderError,
    ProviderInvalidInstrument,
    ProviderRateLimited,
    normalize_candles,
)
from app.research.jobs import check_cancelled

REST_ORIGIN = "https://data-api.binance.vision"
STREAM_ORIGIN = "wss://data-stream.binance.vision/stream"
OHLCV = ["open", "high", "low", "close", "volume"]


class BinanceProvider(MarketDataProvider):
    name = "Binance Spot"
    adjustment_status = "unadjusted"

    def __init__(self, client: httpx.Client | None = None, *, concurrency: int = 3):
        self.client = client or httpx.Client(base_url=REST_ORIGIN, timeout=10, follow_redirects=False)
        self._slots = threading.BoundedSemaphore(max(1, concurrency))
        self._stopping = threading.Event()
        self._lock = threading.Lock()
        self._requests = self._errors = self._limits = self._retries = self._weight = 0
        self._elapsed = self._blocked_until = 0.0
        self._blocked_status = 429
        self._clock = (0.0, 0.0)
        self._listings: dict[str, tuple[float, dict]] = {}

    def _get(self, endpoint: str, **params: Any) -> Any:
        for attempt in range(3):
            with self._slots:
                if self._stopping.is_set():
                    raise ProviderError("Binance provider is shutting down")
                with self._lock:
                    if time.monotonic() < self._blocked_until:
                        if self._blocked_status in {403, 451}:
                            raise ProviderAccessDenied("Binance refused access. Check regional availability.")
                        raise ProviderRateLimited("Binance request budget is cooling down")
                    self._requests += 1
                started = time.monotonic()
                status = 0
                try:
                    response = self.client.get(f"/api/v3/{endpoint}", params=params)
                    status = response.status_code
                    weight = response.headers.get("x-mbx-used-weight-1m", "")
                    with self._lock:
                        if weight.isdecimal():
                            self._weight = int(weight)
                        if status in {418, 429, 403, 451} or self._weight >= 5500:
                            self._blocked_status = status
                            self._blocked_until = max(
                                self._blocked_until, time.monotonic() + self._retry_after(response)
                            )
                            self._limits += int(status in {418, 429} or self._weight >= 5500)
                            self._weight = min(self._weight, 5499)
                    if status in {418, 429}:
                        raise ProviderRateLimited(f"Binance rate limit (HTTP {status})")
                    if status in {403, 451}:
                        raise ProviderAccessDenied(f"Binance refused access (HTTP {status}). Check regional availability.")
                    response.raise_for_status()
                    return response.json()
                except (httpx.TransportError, httpx.HTTPStatusError, ValueError, ProviderError) as exc:
                    with self._lock:
                        self._errors += 1
                    if isinstance(exc, ProviderError):
                        raise
                    if status == 400 and "symbol" in params and response.json().get("code") == -1121:
                        raise ProviderInvalidInstrument(f"Unknown Binance Spot pair {params['symbol']}") from exc
                    if attempt == 2 or (status and status < 500):
                        raise ProviderError(f"Binance {endpoint} failed ({status or type(exc).__name__})") from exc
                    with self._lock:
                        self._retries += 1
                finally:
                    with self._lock:
                        self._elapsed += time.monotonic() - started
            self._stopping.wait(0.25 * 2**attempt + random.uniform(0, 0.15))

    @staticmethod
    def _retry_after(response: httpx.Response) -> float:
        value = response.headers.get("Retry-After", "")
        if value.isdecimal():
            return max(1, int(value))
        if value:
            try:
                return max(1, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
            except (TypeError, ValueError):
                pass
        return 300 if response.status_code in {418, 403, 451} else 60

    def metrics(self) -> dict:
        with self._lock:
            return {"requests": self._requests, "errors": self._errors, "rate_limits": self._limits,
                    "retries": self._retries, "request_seconds": self._elapsed, "weight_1m": self._weight}

    def server_time(self) -> pd.Timestamp:
        now = time.monotonic()
        with self._lock:
            anchor, epoch = self._clock
        if now - anchor > 60 or not epoch:
            epoch = int(self._get("time")["serverTime"]) / 1000
            anchor = time.monotonic()
            with self._lock:
                self._clock = (anchor, epoch)
        return pd.Timestamp(epoch + time.monotonic() - anchor, unit="s", tz="UTC")

    def cached_status(self, symbol: str) -> str | None:
        """Read the exchangeInfo already requested for pricing or candles."""
        with self._lock:
            entry = self._listings.get(symbol.upper())
            if not entry or entry[0] <= time.monotonic():
                return None
            return str(entry[1]["status"]) if entry[1].get("status") else None

    def retry_after_seconds(self) -> int:
        with self._lock:
            return max(0, int(self._blocked_until - time.monotonic() + 0.999))

    def symbol_info(self, symbol: str, *, require_active: bool = True) -> dict:
        symbol = symbol.upper()
        now = time.monotonic()
        with self._lock:
            cached = self._listings.get(symbol)
        if not cached or cached[0] <= now:
            rows = self._get("exchangeInfo", symbol=symbol).get("symbols", [])
            info = next((row for row in rows if row.get("symbol") == symbol), None)
            if not info or not info.get("isSpotTradingAllowed"):
                raise ProviderInvalidInstrument(f"{symbol} is not a verified Binance Spot listing")
            with self._lock:
                self._listings[symbol] = (now + 3600, info)
                if len(self._listings) > 1024:
                    self._listings.pop(next(iter(self._listings)))
        else:
            info = cached[1]
        if require_active and info.get("status") != "TRADING":
            raise ProviderInvalidInstrument(f"Binance Spot listing {symbol} is {info.get('status')}")
        return info

    def fetch_candles(
        self, symbol: str, *, market: str, exchange: str | None, interval: str,
        start: date | datetime | None, end: date | datetime | None, bypass_cache: bool = False,
    ) -> pd.DataFrame:
        if market != "crypto" or exchange not in {None, "BINANCE"}:
            raise ProviderInvalidInstrument("Binance candles require a Binance Spot pair")
        self.symbol_info(symbol, require_active=False)
        capability = BINANCE_TIMEFRAMES.get(interval)
        if capability is None or capability.kind != "NATIVE":
            raise ProviderError(f"Binance has no native {interval} candles")
        observed = self.server_time()
        start_ms = int(pd.to_datetime(start, utc=True).timestamp() * 1000) if start else None
        end_ms = int(pd.to_datetime(end, utc=True).timestamp() * 1000) - 1 if end else None
        rows: list[list] = []
        while True:
            check_cancelled()
            params: dict[str, Any] = {"symbol": symbol, "interval": capability.upstream, "limit": 1000}
            if start_ms is not None:
                params["startTime"] = start_ms
            if end_ms is not None:
                params["endTime"] = end_ms
            batch = self._get("klines", **params)
            if not isinstance(batch, list) or any(not isinstance(row, list) or len(row) < 7 for row in batch):
                raise ProviderError("Invalid Binance kline response")
            rows.extend(batch)
            if start_ms is None or len(batch) < 1000:
                break
            next_start = int(batch[-1][6]) + 1
            if next_start <= start_ms:
                raise ProviderError("Binance kline pagination did not advance")
            if next_start > min(end_ms or float("inf"), int(observed.timestamp() * 1000)):
                break
            start_ms = next_start
        opened = pd.to_datetime([row[0] for row in rows], unit="ms", utc=True)
        frame = normalize_candles(pd.DataFrame([row[1:6] for row in rows], index=opened, columns=OHLCV))
        frame.attrs.update(
            source=self.name, adjustment_status=self.adjustment_status, observed_at=observed.isoformat(),
            close_times={stamp.isoformat(): pd.Timestamp(int(row[6]) + 1, unit="ms", tz="UTC").isoformat()
                         for stamp, row in zip(opened, rows, strict=True)},
        )
        return frame

    def rolling_ticker(self, symbol: str) -> dict:
        self.symbol_info(symbol)
        ticker = self._get("ticker/24hr", symbol=symbol)
        if not isinstance(ticker, dict) or ticker.get("symbol") != symbol:
            raise ProviderError("Binance returned mismatched rolling statistics")
        return ticker

    def quote(self, symbol: str, exchange: str) -> dict:
        info = self.symbol_info(symbol)
        trade = self._get("aggTrades", symbol=symbol, limit=1)[-1]
        observed = pd.Timestamp(trade["T"], unit="ms", tz="UTC")
        ticker = {}
        try:
            ticker = self._get("ticker/24hr", symbol=symbol)
        except ProviderError:
            pass  # The last trade remains usable without rolling statistics.
        price = Decimal(trade["p"])
        opening = Decimal(ticker["openPrice"]) if ticker.get("openPrice") else None
        change = price - opening if opening else None
        return {
            "provider": self.name, "provider_exchange": exchange, "currency": info["quoteAsset"],
            "price": float(price), "price_decimal": str(price), "quote_time": observed.isoformat(),
            "previous_close": None, "day_change": float(change) if change is not None else None,
            "day_change_pct": float(100 * change / opening) if opening and change is not None else None,
            "volume": float(ticker["volume"]) if ticker.get("volume") else None,
            "quote_type": "real_time", "transport": "exchange_rest", "delay_status": "exchange_timestamp",
            "provider_session": "market", "is_tradable": True, "adjustment_status": "unadjusted",
            "observation_timestamp_source": "Binance aggTrade.T",
        }

    def stop_requests(self) -> None:
        self._stopping.set()

    def close(self) -> None:
        self.client.close()
