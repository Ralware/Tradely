from __future__ import annotations

import math
import random
import threading
import time
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pandas as pd
import yfinance as yf
from curl_cffi.requests import Session
from yfinance.exceptions import YFRateLimitError

from app.core.instruments import YAHOO_VENUES
from app.core.sessions import has_regular_session, regular_session_schedule
from app.core.timeframes import YAHOO_TIMEFRAMES, interval_seconds
from app.providers.base import (
    MarketDataProvider,
    ProviderError,
    ProviderInvalidInstrument,
    ProviderRateLimited,
    normalize_candles,
)


def currency_unit(value: str) -> tuple[str, float]:
    return {"GBp": ("GBP", 0.01), "GBX": ("GBP", 0.01), "ZAc": ("ZAR", 0.01)}.get(
        value, (value.upper(), 1.0)
    )


class _MeasuredSession(Session):
    def __init__(self):
        super().__init__(impersonate="chrome", timeout=10)
        self.lock = threading.Lock()
        self.requests = self.errors = self.limits = 0
        self.seconds = 0.0

    def request(self, *args, **kwargs):
        started = time.monotonic()
        status = 0
        try:
            response = super().request(*args, **kwargs)
            status = response.status_code
            return response
        finally:
            with self.lock:
                self.requests += 1
                self.errors += int(status == 0 or status >= 400)
                self.limits += int(status == 429)
                self.seconds += time.monotonic() - started


class YahooFinanceProvider(MarketDataProvider):
    name = "Yahoo Finance"
    adjustment_status = "adjusted"

    def __init__(self, *, ticker: Callable | None = None, concurrency: int = 2):
        self.session = _MeasuredSession() if ticker is None else None
        self._ticker = ticker or (lambda symbol: yf.Ticker(symbol, session=self.session))
        self._slots = threading.BoundedSemaphore(max(1, concurrency))
        self._stopping = threading.Event()
        self._lock = threading.Lock()
        self._retry_at = 0.0
        self._retries = 0
        self._metadata: dict[str, dict] = {}

    def _call(self, operation: Callable[[], Any]) -> Any:
        for attempt in range(2):
            with self._slots:
                if self._stopping.is_set():
                    raise ProviderError("Yahoo Finance provider is shutting down")
                with self._lock:
                    if time.monotonic() < self._retry_at:
                        raise ProviderRateLimited("Yahoo Finance is cooling down after throttling")
                try:
                    return operation()
                except YFRateLimitError as exc:
                    with self._lock:
                        self._retry_at = time.monotonic() + 90
                    raise ProviderRateLimited("Yahoo Finance rate limit. Retry after the cooldown.") from exc
                except ProviderError:
                    raise
                except Exception as exc:
                    if "possibly delisted" in str(exc).lower():
                        # Yahoo also emits this for transient and range failures.
                        raise ProviderError("Yahoo Finance returned no observations for this listing and range") from exc
                    if attempt:
                        raise ProviderError(f"Yahoo Finance request failed ({type(exc).__name__})") from exc
                    with self._lock:
                        self._retries += 1
            self._stopping.wait(0.3 + random.uniform(0, 0.2))

    def _remember_metadata(self, symbol: str, metadata: dict) -> None:
        with self._lock:
            self._metadata[symbol] = dict(metadata)
            if len(self._metadata) > 512:
                self._metadata.pop(next(iter(self._metadata)))

    def price_metadata(self, symbol: str) -> dict:
        with self._lock:
            metadata = self._metadata.get(symbol, {})
        hint = metadata.get("priceHint")
        if not isinstance(hint, int) or not 0 <= hint <= 12:
            return {}
        _, scale = currency_unit(metadata["currency"])
        decimals = min(12, hint + (2 if scale == 0.01 else 0))
        return {"price_precision": decimals, "source": "Yahoo Finance priceHint",
                "exchange_timezone": metadata.get("exchangeTimezoneName")}

    @staticmethod
    def _verify(symbol: str, market: str, exchange: str | None, metadata: dict) -> tuple[str, float]:
        venue = YAHOO_VENUES.get(exchange or "")
        if not venue or venue[0] != market or metadata.get("exchangeName") not in venue[3]:
            raise ProviderInvalidInstrument(f"Yahoo Finance did not verify {symbol} on {exchange}")
        if metadata.get("symbol") != symbol or metadata.get("instrumentType") not in {"EQUITY", "ETF"}:
            raise ProviderInvalidInstrument(f"Yahoo Finance did not return the exact equity listing {symbol}")
        currency = metadata.get("currency")
        if not isinstance(currency, str) or not currency:
            raise ProviderError(f"Yahoo Finance supplied no trading currency for {symbol}")
        return currency_unit(currency)

    def fetch_candles(
        self, symbol: str, *, market: str, exchange: str | None, interval: str,
        start: date | datetime | None, end: date | datetime | None, bypass_cache: bool = False,
        adjustment_mode: str = "split_adjusted",
    ) -> pd.DataFrame:
        capability = YAHOO_TIMEFRAMES.get(interval)
        if capability is None or capability.kind == "DERIVED":
            raise ProviderError(f"Yahoo Finance has no native {interval} candles")
        if adjustment_mode not in {"split_adjusted", "total_return"}:
            raise ValueError("Unknown Yahoo Finance adjustment mode")
        if YAHOO_VENUES.get(exchange or "", (None,))[0] != market:
            raise ProviderInvalidInstrument(f"Yahoo Finance does not support {market}/{exchange}")
        observed = pd.Timestamp.now(tz="UTC")
        left = pd.to_datetime(start, utc=True) if start is not None else None
        right = pd.to_datetime(end, utc=True) if end is not None else observed
        if capability.history_days:
            earliest = observed - pd.Timedelta(days=capability.history_days) + pd.Timedelta(minutes=1)
            left = max(left, earliest) if left is not None else earliest
        if left is not None and left >= right:
            raise ProviderError("Requested Yahoo Finance history is outside the available window")
        ticker = self._ticker(symbol)
        parts = []
        while True:
            # Yahoo limits each one-minute request to seven days.
            page_end = min(right, left + pd.Timedelta(days=7)) if interval == "1m" else right
            kwargs: dict = {"interval": capability.upstream, "prepost": False, "actions": True,
                            "auto_adjust": adjustment_mode == "total_return", "back_adjust": False,
                            "repair": False, "raise_errors": True, "timeout": 10}
            if left is None:
                kwargs["period"] = "max"
            else:
                if interval in {"1d", "1wk", "1mo"}:
                    # Daily and longer requests use exchange calendar date labels.
                    kwargs.update(start=left.date(), end=(page_end + pd.Timedelta(days=1)).date())
                else:
                    kwargs.update(start=left.to_pydatetime(), end=page_end.to_pydatetime())
            if interval != "1m" or has_regular_session(market, exchange, left, page_end):
                part = self._call(lambda: ticker.history(**kwargs))
                if not part.empty:
                    parts.append(part)
            if page_end == right:
                break
            left = page_end
        if not parts:
            raise ProviderError(f"Yahoo Finance returned no {interval} observations for {symbol}")
        metadata = self._call(ticker.get_history_metadata)
        currency, multiplier = self._verify(symbol, market, exchange, metadata)
        self._remember_metadata(symbol, metadata)
        converted = []
        actions: dict[str, dict] = {}
        for part in parts:
            if isinstance(part.columns, pd.MultiIndex):
                levels = [level for level in range(part.columns.nlevels)
                          if symbol in part.columns.get_level_values(level)]
                if len(levels) != 1:
                    raise ProviderError(f"Yahoo Finance response does not identify {symbol}")
                part = part.xs(symbol, axis=1, level=levels[0])
            part = part.rename(columns=lambda value: str(value).lower().replace(" ", "_")).copy()
            index = pd.DatetimeIndex(part.index)
            if index.tz is None:
                if not metadata.get("exchangeTimezoneName"):
                    raise ProviderError(f"Yahoo Finance supplied no exchange timezone for {symbol}")
                index = index.tz_localize(metadata["exchangeTimezoneName"], ambiguous="NaT", nonexistent="NaT")
            if interval in {"1d", "1wk", "1mo"}:
                index = index.tz_localize(None).normalize().tz_localize("UTC")
            else:
                index = index.tz_convert("UTC")
            part.index = index
            for column in ("open", "high", "low", "close"):
                if column in part:
                    part[column] = part[column] * multiplier
            for column, scale in (("dividends", multiplier), ("stock_splits", 1)):
                if column in part:
                    for stamp, amount in part[column].dropna().items():
                        if amount:
                            actions.setdefault(stamp.isoformat(), {})[column] = float(amount * scale)
            converted.append(part)
        frame = normalize_candles(pd.concat(converted))
        close_times, partial = yahoo_close_times(frame.index, market, exchange, interval)
        frame.attrs.update(
            source=self.name, adjustment_status=self.adjustment_status, adjustment_mode=adjustment_mode,
            currency=currency, exchange_timezone=metadata.get("exchangeTimezoneName"),
            observed_at=observed.isoformat(), close_times=close_times, partial_times=partial,
            corporate_actions=actions, provider_history_days=capability.history_days,
        )
        return frame

    def quote(self, symbol: str, exchange: str) -> dict:
        venue = YAHOO_VENUES[exchange]
        ticker = self._ticker(symbol)
        metadata = self._call(ticker.get_history_metadata)
        currency, scale = self._verify(symbol, venue[0], exchange, metadata)
        self._remember_metadata(symbol, metadata)
        price, timestamp = metadata.get("regularMarketPrice"), metadata.get("regularMarketTime")
        if price is None or not timestamp:
            raise ProviderError(f"Yahoo Finance supplied no timestamped regular-session quote for {symbol}")
        previous = metadata.get("regularMarketPreviousClose") or metadata.get("previousClose")
        exact_price = Decimal(str(price)) * Decimal(str(scale))
        price = float(exact_price)
        observed = pd.to_datetime(timestamp, unit="s", utc=True) if isinstance(timestamp, (int, float)) else pd.to_datetime(timestamp, utc=True)
        if previous is None:
            try:
                daily = self._call(lambda: ticker.history(period="5d", interval="1d", auto_adjust=False, timeout=8))
                zone = metadata.get("exchangeTimezoneName") or getattr(daily.index, "tz", None)
                if zone and not daily.empty and "Close" in daily:
                    dates = daily.index.tz_convert(zone) if daily.index.tz is not None else daily.index
                    closes = daily.loc[dates.date < observed.tz_convert(zone).date(), "Close"].dropna().sort_index()
                    if not closes.empty:
                        previous = closes.iloc[-1]
            except ProviderError:
                pass  # Keep the timestamped quote available without a prior close.
        previous = float(previous) * scale if previous is not None else None

        def market_stat(field: str, factor: float = 1.0) -> float | None:
            try:
                value = float(metadata[field]) * factor
            except (KeyError, TypeError, ValueError):
                return None
            return value if math.isfinite(value) and value >= 0 else None

        return {
            "provider": self.name, "provider_exchange": exchange, "currency": currency, "price": price,
            "price_decimal": str(exact_price), "quote_time": observed.isoformat(),
            "previous_close": previous, "quote_type": "delayed", "delay_status": "unknown",
            "day_high": market_stat("regularMarketDayHigh", scale), "day_low": market_stat("regularMarketDayLow", scale),
            "volume": market_stat("regularMarketVolume"),
            "high_52_week": market_stat("fiftyTwoWeekHigh", scale), "low_52_week": market_stat("fiftyTwoWeekLow", scale),
            "transport": "provider_rest", "provider_session": "regular", "is_tradable": None,
            "observation_timestamp_source": "Yahoo Finance regularMarketTime",
            "adjustment_status": "unadjusted",
        }

    def search(self, query: str, limit: int) -> list[dict]:
        result = self._call(lambda: yf.Search(
            query, max_results=limit, news_count=0, lists_count=0, enable_fuzzy_query=False,
            session=self.session, timeout=8, raise_errors=True,
        ).quotes)
        listings = []
        for row in result:
            if row.get("quoteType") != "EQUITY":
                continue
            for exchange, (_, suffix, _, codes) in YAHOO_VENUES.items():
                symbol = str(row.get("symbol") or "")
                if row.get("exchange") in codes and symbol and (not suffix or symbol.endswith(suffix)):
                    listings.append({"exchange": exchange, "symbol": symbol.removesuffix(suffix) if suffix else symbol,
                                     "description": row.get("longname") or row.get("shortname")})
        return listings

    def metrics(self) -> dict:
        if self.session is None:
            return {}
        with self.session.lock:
            return {"requests": self.session.requests, "errors": self.session.errors,
                    "rate_limits": self.session.limits, "request_seconds": self.session.seconds,
                    "retries": self._retries}

    def stop_requests(self) -> None:
        self._stopping.set()

    def close(self) -> None:
        if self.session is not None:
            self.session.close()


def yahoo_close_times(index: pd.DatetimeIndex, market: str, exchange: str | None,
                      interval: str) -> tuple[dict[str, str], list[str]]:
    schedule = regular_session_schedule(market, exchange)
    if schedule is None:
        return {}, []
    closes, partial = {}, []
    if interval in {"1d", "1wk", "1mo"}:
        for stamp in index:
            day = stamp.tz_localize(None).normalize()
            last = day
            if interval == "1wk":
                last = day + pd.Timedelta(days=6 - day.weekday())
            elif interval == "1mo":
                last = day + pd.offsets.MonthEnd(0)
            sessions = schedule.loc[day:last]
            if not sessions.empty:
                closes[stamp.isoformat()] = sessions["close"].iloc[-1].isoformat()
        return closes, partial
    seconds = interval_seconds(interval)
    if not seconds or not len(index):
        return closes, partial
    window = pd.Timedelta(seconds=seconds)
    for session in schedule.loc[(index[0] - pd.Timedelta(days=1)).date():(index[-1] + pd.Timedelta(days=1)).date()].itertuples():
        segments = [(session.open, session.close)]
        if pd.notna(session.break_start):
            segments = [(session.open, session.break_start), (session.break_end, session.close)]
        for opened, closed in segments:
            for stamp in index[index.searchsorted(opened):index.searchsorted(closed)]:
                closes[stamp.isoformat()] = min(closed, stamp + window).isoformat()
                if stamp + window > closed:
                    partial.append(stamp.isoformat())
    return closes, partial
