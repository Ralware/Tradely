from __future__ import annotations

import json
import logging
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, TypeVar
from urllib.error import URLError
from urllib.request import Request as UrlRequest
from urllib.request import urlopen

from pydantic import BaseModel

from app.core.config import Settings
from app.core.instruments import (
    TRADINGVIEW_PROVIDER,
    canonical_instrument,
)
from app.core.models import Instrument, TradingRules
from app.core.sessions import daily_close_times
from app.core.sessions import session_status as market_status_for
from app.core.trading_rules import (
    default_trading_rules,
    tradingview_rules_from_symbol_info,
)
from app.providers.base import get_adjustment_status

CRYPTO_STALE_SECONDS = 300
LIVE_VALUATION_SECONDS = 60
MAX_QUOTE_CLOCK_SKEW = timedelta(seconds=5)
EQUITY_STALE_HOURS = 168
HISTORICAL_QUOTE_AFTER = timedelta(minutes=10)
MAX_QUOTE_CACHE_ENTRIES = 1024
_CacheValue = TypeVar("_CacheValue")


def _remember(cache: OrderedDict[str, _CacheValue], key: str, value: _CacheValue) -> None:
    cache[key] = value
    cache.move_to_end(key)
    if len(cache) > MAX_QUOTE_CACHE_ENTRIES:
        cache.popitem(last=False)


class QuoteError(RuntimeError):
    """A provider quote could not be obtained."""


class QuoteRateLimited(QuoteError):
    """The provider asked us to slow down."""


class QuoteInvalidInstrument(QuoteError):
    """The exact instrument is not supported by the provider."""


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def _iso_from_unix(value: Any) -> str | None:
    if value in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(float(value), tz=UTC).isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def verified_no_delay(quote: dict[str, Any]) -> bool:
    """Require explicit zero-delay, a provider streaming marker, or a trusted exchange timestamp."""
    delay = quote.get("delay_seconds")
    delay_status = str(quote.get("delay_status") or "").strip().lower()
    update_mode = str(quote.get("update_mode") or "").strip().lower()
    if delay is not None:
        try:
            return float(delay) == 0 and delay_status != "unknown"
        except (TypeError, ValueError):
            return False
    if delay_status == "streaming" and update_mode == "streaming":
        return True
    return (
        delay_status == "exchange_timestamp"
        and update_mode == "rest_trade_snapshot"
        and quote.get("provider") == "Binance public Spot REST"
        and str(quote.get("provider_exchange") or "").upper() == "BINANCE"
        and quote.get("observation_timestamp_source") == "Binance aggTrade.T"
    )


def _parse_time(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    try:
        return parsed.astimezone(UTC)
    except OverflowError:
        return None


def observation_time(quote: dict[str, Any]) -> datetime | None:
    return _parse_time(quote.get("quote_time"))


def live_quote_price(
    quote: dict[str, Any] | None,
    instrument: dict[str, Any],
    *,
    now: datetime,
    max_age_seconds: int = LIVE_VALUATION_SECONDS,
) -> tuple[Decimal | None, str | None]:
    """Validate both live valuation marks and transaction reference prices."""
    if not quote or quote.get("price") is None:
        return None, "Market price unavailable"
    if not instrument.get("instrument_id") or quote.get("instrument_id") != instrument["instrument_id"]:
        return None, "Quote identity does not match the selected instrument"
    for field, label in (("provider_symbol", "Provider quote symbol"), ("exchange", "Quote exchange")):
        if quote.get(field) and quote[field] != instrument.get(field):
            return None, f"{label} does not match the selected instrument"
    expected_currency = str(instrument.get("currency") or "").upper()
    if expected_currency not in {"INR", "USD", "USDT"} or str(quote.get("currency") or "").upper() != expected_currency:
        return None, f"Quote currency does not match native {expected_currency}"
    if quote.get("market_status") not in {"open", "24/7", "24/7 market"}:
        return None, "Market is closed or outside its current session"
    if quote.get("is_tradable") is False:
        return None, "Provider marks this instrument as not tradable"
    session = str(quote.get("provider_session") or "").strip().lower()
    if session in {"out_of_session", "closed", "close", "pre", "post", "pre_market", "post_market"}:
        return None, "Provider reports a closed or extended session"
    if not verified_no_delay(quote) or "delay" in str(quote.get("update_mode") or "").lower():
        return None, "Provider delay status cannot be verified as real-time"
    observed = observation_time(quote)
    if (
        quote.get("freshness") != "live" or quote.get("quote_type") != "real_time"
        or observed is None
        or not -MAX_QUOTE_CLOCK_SKEW <= now - observed < timedelta(seconds=min(max_age_seconds, LIVE_VALUATION_SECONDS))
    ):
        return None, "A fresh, verified real-time provider observation is required"
    try:
        display = Decimal(str(quote["price"]))
        exact = quote.get("price_decimal")
        price = display if exact in (None, "") else Decimal(str(exact))
        if display.is_finite() and display > 0 and price.is_finite() and price > 0:
            return price, None
    except (InvalidOperation, ValueError):
        pass
    return None, "Provider quote price must be finite and positive"


def _as_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def _present_quote(raw: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Recompute age, freshness and market status without inventing prices."""
    now = now or datetime.now(UTC)
    quote = dict(raw)
    quote_type = quote.get("quote_type") or "unavailable"
    price = _as_float(quote.get("price"))
    quote_time = observation_time(quote)
    age_seconds = (now - quote_time).total_seconds() if quote_time else None

    if price is None or price <= 0:
        freshness = "unavailable"
        quote_type = "unavailable"
        price = None
    elif quote_type == "real_time":
        if age_seconds is None or age_seconds > CRYPTO_STALE_SECONDS:
            freshness = "stale"
            quote_type = "stale"
        elif age_seconds < -MAX_QUOTE_CLOCK_SKEW.total_seconds():
            freshness = "unavailable"
            quote_type = "unavailable"
            price = None
        elif age_seconds < LIVE_VALUATION_SECONDS and verified_no_delay(quote) and "delay" not in str(quote.get("update_mode") or "").lower():
            freshness = "live"
        else:
            freshness = "delayed"
            quote_type = "delayed"
    elif quote_type == "historical":
        freshness = "historical"
    elif quote_type in {"end_of_day", "last_available", "delayed", "previous_close"}:
        max_age = EQUITY_STALE_HOURS * 3600
        if age_seconds is not None and age_seconds > max_age:
            freshness = "stale"
            quote_type = "stale"
        elif quote_type == "end_of_day":
            freshness = "eod"
        else:
            freshness = "delayed"
    elif quote_type == "stale":
        freshness = "stale"
    elif quote_type == "cached":
        max_age = CRYPTO_STALE_SECONDS if quote.get("market") == "crypto" else EQUITY_STALE_HOURS * 3600
        if age_seconds is not None and age_seconds > max_age:
            freshness = "stale"
            quote_type = "stale"
        else:
            freshness = "cached"
            quote_type = "cached"
    else:
        freshness = "unavailable"
        quote_type = "unavailable"

    quote.update({
        "price": price,
        "quote_type": quote_type,
        "freshness": freshness,
        "is_stale": freshness == "stale",
        "age_seconds": round(age_seconds, 3) if age_seconds is not None else None,
        "market_status": market_status_for(str(quote.get("market") or ""), now, quote.get("exchange")),
        "retrieved_at": quote.get("retrieved_at") or _iso(now),
    })
    session = str(quote.get("provider_session") or "").strip().lower()
    if session in {"out_of_session", "closed", "close"}:
        quote["market_status"] = "closed"
    elif session in {"market", "open", "regular"}:
        quote["market_status"] = "open"
    elif session in {"pre", "pre_market", "post", "post_market"}:
        quote["market_status"] = "extended"
    status = quote.get("adjustment_status")
    if status not in {"adjusted", "unadjusted", "unknown"}:
        # Previously persisted booleans cannot prove the provider's adjustment behavior.
        status = "unknown"
    quote["adjustment_status"] = status
    quote["is_adjusted"] = True if status == "adjusted" else False if status == "unadjusted" else None
    return quote


def _instrument_payload(instrument: Instrument | dict[str, Any]) -> dict[str, Any]:
    if isinstance(instrument, BaseModel):
        return instrument.model_dump()
    instrument_id = instrument.get("instrument_id") or ""
    if not instrument_id:
        resolved = canonical_instrument(
            instrument.get("symbol", ""), instrument.get("market", "india"),
            exchange=instrument.get("exchange"), name=instrument.get("instrument_name"),
            currency=instrument.get("currency"), provider=instrument.get("provider"),
            provider_symbol=instrument.get("provider_symbol"),
        )
        return resolved.model_dump()
    exchange = instrument.get("exchange") or ""
    symbol = instrument.get("symbol") or instrument_id.split(":")[-1]
    provider_symbol = instrument.get("provider_symbol") or instrument.get("instrument_provider_symbol")
    if not provider_symbol or ":" not in str(provider_symbol):
        provider_symbol = f"{exchange}:{symbol}" if exchange else symbol
    return {
        "instrument_id": instrument_id,
        "symbol": symbol,
        "name": instrument.get("name") or instrument.get("instrument_name") or symbol,
        "market": instrument.get("market") or instrument_id.split(":")[0],
        "exchange": exchange,
        "currency": instrument.get("currency") or instrument.get("instrument_currency") or "",
        "asset_type": instrument.get("asset_type") or (
            "crypto" if str(instrument.get("market")) == "crypto" else "equity"
        ),
        "provider": instrument.get("provider") or instrument.get("instrument_provider")
        or TRADINGVIEW_PROVIDER,
        "provider_symbol": provider_symbol,
    }


@dataclass
class _CacheEntry:
    quote: dict[str, Any]
    expires_at: float
    stored_at: float


@dataclass
class _FailureState:
    failures: int
    retry_at: float
    message: str
    rate_limited: bool


class QuoteService:
    """Centralised quote cache, refresh policy and provider failure handling.

    All portfolio, watchlist and analysis quotes pass through this service so a
    single TradingView batch response is reused and stale responses cannot
    overwrite a newer timestamp.
    """

    def __init__(self, settings: Settings, market_service: Any, db: Any):
        self.settings = settings
        self.market_service = market_service
        self.db = db
        self._cache: OrderedDict[str, _CacheEntry] = OrderedDict()
        self._failures: OrderedDict[str, _FailureState] = OrderedDict()
        self._inflight: dict[str, Future[dict[str, Any]]] = {}
        self._rules: OrderedDict[str, tuple[float, TradingRules]] = OrderedDict()
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def quote_for(
        self, instrument: Instrument | dict[str, Any], *, force: bool = False, active: bool = False,
    ) -> dict[str, Any]:
        return self.quotes_for([instrument], force=force, active=active)[0]

    def quotes_for(
        self,
        instruments: list[Instrument | dict[str, Any]],
        *,
        force: bool = False,
        active: bool = False,
    ) -> list[dict[str, Any]]:
        payloads: list[dict[str, Any]] = []
        seen: set[str] = set()
        for instrument in instruments:
            payload = _instrument_payload(instrument)
            if payload["instrument_id"] in seen:
                continue
            seen.add(payload["instrument_id"])
            payloads.append(payload)

        output: dict[str, dict[str, Any]] = {}
        due: list[dict[str, Any]] = []
        now_monotonic = time.monotonic()
        waiting: dict[str, Future[dict[str, Any]]] = {}
        for payload in payloads:
            instrument_id = payload["instrument_id"]
            with self._lock:
                entry = self._cache.get(instrument_id)
                failure = self._failures.get(instrument_id)
                active_ttl = max(1, int(getattr(self.settings, "quote_active_ttl_seconds", 10)))
                active_fresh = active and entry and now_monotonic - entry.stored_at < active_ttl
                if entry and not force and (
                    active_fresh or (not active and entry.expires_at > now_monotonic)
                ):
                    self._cache.move_to_end(instrument_id)
                    output[instrument_id] = _present_quote(entry.quote)
                    continue
                if failure and now_monotonic < failure.retry_at and (
                    failure.rate_limited or not force
                ):
                    self._failures.move_to_end(instrument_id)
                    output[instrument_id] = self._fallback(payload, failure.message)
                    continue
                pending = self._inflight.get(instrument_id)
                if pending is None:
                    pending = Future()
                    self._inflight[instrument_id] = pending
                    due.append(payload)
                waiting[instrument_id] = pending

        if due:
            try:
                fetched = self._fetch_batch(due)
            except BaseException as exc:
                for payload in due:
                    waiting[payload["instrument_id"]].set_exception(exc)
                raise
            else:
                for instrument_id, quote in fetched.items():
                    waiting[instrument_id].set_result(quote)
            finally:
                with self._lock:
                    for payload in due:
                        self._inflight.pop(payload["instrument_id"], None)
        output.update((key, pending.result()) for key, pending in waiting.items())
        return [output[payload["instrument_id"]] for payload in payloads]

    def ingest_live_quote(self, instrument: dict[str, Any], raw: dict[str, Any]) -> dict[str, Any] | None:
        payload = _instrument_payload(instrument)
        evaluated_at = datetime.now(UTC)
        try:
            quote = _present_quote(self._quote_from_tradingview(payload, raw), evaluated_at)
        except QuoteInvalidInstrument:
            return None
        observed = _parse_time(quote["quote_time"])
        if not observed or observed - evaluated_at > MAX_QUOTE_CLOCK_SKEW or quote["price"] is None:
            return None
        if quote["currency"] != payload["currency"]:
            return None
        quote["transport"] = "bridge_websocket"
        key = payload["instrument_id"]
        with self._lock:
            previous = self._cache.get(key)
            previous_time = _parse_time(previous.quote.get("quote_time")) if previous else None
            if previous_time and observed < previous_time:
                return None
            if previous and observed == previous_time and all(
                quote.get(field) == previous.quote.get(field)
                for field in ("price", "delay_status", "delay_seconds", "update_mode", "provider_session", "transport")
            ):
                return _present_quote(previous.quote)
            now = time.monotonic()
            _remember(self._cache, key, _CacheEntry(quote, now + self._ttl(payload["market"]), now))
        return quote

    def _fetch_batch(self, due: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        output: dict[str, dict[str, Any]] = {}
        exchange_marks = {}
        remaining = []
        for payload in due:
            if (getattr(self.settings, "binance_rest_quote_fallback_enabled", True)
                    and payload["market"] == "crypto" and payload["exchange"].upper() == "BINANCE"):
                mark = self._binance_spot_quote(payload)
                if mark is not None:
                    mark = _present_quote(mark)
                    if mark["freshness"] == "live" or mark.get("day_change") is not None:
                        output[payload["instrument_id"]] = self._store(payload, mark)
                        continue
                    exchange_marks[payload["instrument_id"]] = mark
            remaining.append(payload)
        if not remaining:
            return output
        raw_quotes: dict[str, dict[str, Any]] = {}
        errors: dict[str, str] = {}
        batch_error: Exception | None = None
        try:
            raw_quotes, errors = self.market_service.quotes(
                [payload["provider_symbol"] for payload in remaining]
            )
        except Exception as exc:  # bridge/network/provider failure
            batch_error = exc
        for payload in remaining:
            provider_symbol = payload["provider_symbol"]
            raw = raw_quotes.get(provider_symbol)
            error_message = errors.get(provider_symbol)
            quote = None
            if raw is not None:
                try:
                    quote = _present_quote(self._quote_from_tradingview(payload, raw))
                except Exception as exc:
                    error_message = str(exc)
            exchange_mark = exchange_marks.get(payload["instrument_id"])
            if exchange_mark:
                bridge_time = _parse_time(quote.get("quote_time")) if quote else None
                exchange_time = _parse_time(exchange_mark.get("quote_time"))
                if exchange_time and (bridge_time is None or exchange_time > bridge_time):
                    quote = exchange_mark
            if quote is None:
                message = error_message or str(batch_error or f"TradingView returned no quote for {provider_symbol}")
                self._record_failure(payload, QuoteError(message))
                output[payload["instrument_id"]] = self._fallback(payload, message)
                continue
            output[payload["instrument_id"]] = self._store(payload, quote)

        return output

    def _binance_spot_quote(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """Fetch Binance's latest timestamped spot trade; never use HTTP time as quote time."""
        symbol = str(payload.get("symbol") or "").upper()
        if not symbol.isalnum() or not 5 <= len(symbol) <= 20:
            return None
        url = f"https://api.binance.com/api/v3/aggTrades?symbol={symbol}&limit=1"
        try:
            request = UrlRequest(url, headers={"Accept": "application/json", "User-Agent": "Tradely/1.0"})
            with urlopen(request, timeout=2.5) as response:
                body = response.read(8192)
            data = json.loads(body)
            if not isinstance(data, list) or not data or not isinstance(data[-1], dict):
                return None
            trade = data[-1]
            price = _as_float(trade.get("p"))
            timestamp_ms = int(trade.get("T"))
            observed = datetime.fromtimestamp(timestamp_ms / 1000, tz=UTC)
            now = datetime.now(UTC)
            if price is None or price <= 0 or (now - observed).total_seconds() < -5:
                return None
        except (URLError, TimeoutError, OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            return None
        # aggTrades supplies the execution timestamp. The rolling ticker supplies
        # the 24-hour comparison and volume, even when the last trade was quiet.
        ticker = {}
        try:
            request = UrlRequest(f"https://api.binance.com/api/v3/ticker/24hr?symbol={symbol}",
                                 headers={"Accept": "application/json", "User-Agent": "Tradely/1.0"})
            with urlopen(request, timeout=2.5) as response:
                stats = json.loads(response.read(8192))
            if isinstance(stats, dict) and stats.get("symbol") == symbol:
                end = datetime.fromtimestamp(int(stats["closeTime"]) / 1000, tz=UTC)
                if -5 <= (now - end).total_seconds() <= 60:
                    ticker = stats
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            pass
        opening = _as_float(ticker.get("openPrice"))
        change = price - opening if opening and opening > 0 else None
        return {
            **payload,
            "provider": "Binance public Spot REST",
            "provider_exchange": "Binance",
            "price": price,
            "price_decimal": str(trade["p"]),
            "previous_close": opening,
            "day_change": change,
            "day_change_pct": change * 100 / opening if change is not None else None,
            "day_high": _as_float(ticker.get("highPrice")),
            "day_low": _as_float(ticker.get("lowPrice")),
            "volume": _as_float(ticker.get("volume")),
            "quote_time": _iso(observed),
            "retrieved_at": _iso(now),
            "quote_type": "real_time",
            "freshness": "live",
            "transport": "exchange_rest",
            "delay_seconds": None,
            "delay_status": "exchange_timestamp",
            "update_mode": "rest_trade_snapshot",
            "provider_session": "market",
            "is_tradable": True,
            "observation_timestamp_source": "Binance aggTrade.T",
            "provider_freshness": "Timestamped last trade from Binance public spot API",
            "error": None,
        }

    def quote_for_transaction(
        self,
        instrument: Instrument | dict[str, Any],
        trade_time: datetime,
        *,
        now: datetime | None = None,
        force: bool = True,
    ) -> dict[str, Any]:
        """Acquire the quote that may be used for a transaction.

        Recent entries use a freshly refreshed provider quote. Previews pass
        ``force=False`` so typing in the amount field does not bypass the
        provider TTL cache; recording a transaction always forces a refresh.
        Backdated entries use provider history and are explicitly marked
        ``historical``; the current quote is never substituted for a historical
        transaction.
        """
        now = now or datetime.now(UTC)
        if trade_time.tzinfo is None:
            trade_time = trade_time.replace(tzinfo=UTC)
        trade_time = trade_time.astimezone(UTC)
        if trade_time > now + timedelta(minutes=1):
            raise QuoteError("Transaction time cannot be in the future")
        if now - trade_time <= HISTORICAL_QUOTE_AFTER:
            quote = self.quote_for(instrument, force=force)
            observed = _parse_time(quote.get("quote_time"))
            if observed is not None and observed <= trade_time:
                return quote
        return self.historical_quote_for(instrument, trade_time, now=now)

    def trading_rules_for(self, instrument: Instrument | dict[str, Any]) -> TradingRules:
        """Return the instrument quantity/notional rules used for derivation."""
        payload = _instrument_payload(instrument)
        if payload["market"] != "crypto":
            return default_trading_rules(payload)
        instrument_id = payload["instrument_id"]
        now_monotonic = time.monotonic()
        with self._lock:
            cached = self._rules.get(instrument_id)
            if cached and cached[0] > now_monotonic:
                self._rules.move_to_end(instrument_id)
                return cached[1]
        try:
            info = self.market_service.symbol_info(payload["provider_symbol"])
            rules = tradingview_rules_from_symbol_info(info, payload["provider_symbol"])
        except Exception:
            return default_trading_rules(payload)
        with self._lock:
            _remember(self._rules, instrument_id, (
                now_monotonic + max(60, self.settings.market_cache_seconds),
                rules,
            ))
        return rules

    def historical_quote_for(
        self,
        instrument: Instrument | dict[str, Any],
        trade_time: datetime,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Fetch a provider price at or before a backdated transaction time."""
        payload = _instrument_payload(instrument)
        now = now or datetime.now(UTC)
        trade_time = trade_time.astimezone(UTC)
        age = now - trade_time
        market = payload["market"]
        interval = "1d"
        if market == "crypto":
            if age <= timedelta(days=7):
                interval = "1m"
            elif age <= timedelta(days=180):
                interval = "1h"
        days = max(2, min(3650, age.days + 3))
        try:
            frame, source = self.market_service.candles(
                payload["symbol"], market=market, exchange=payload["exchange"],
                interval=interval, days=days, provider="auto", full_history=False,
            )
        except Exception as exc:
            raise QuoteError(f"Historical price unavailable: {exc}") from exc
        if frame is None or frame.empty:
            raise QuoteError("Historical price unavailable: provider returned no candles")

        # TradingView indexes bars by their opening time. Daily UTC-midnight
        # labels identify the trading date even on exchanges west of UTC.
        if interval == "1d" and market != "crypto":
            closes = daily_close_times(frame.index, market, payload["exchange"])
        else:
            duration = {"1m": timedelta(minutes=1), "1h": timedelta(hours=1),
                        "1d": timedelta(days=1)}[interval]
            closes = frame.index + duration
        completed = closes <= trade_time
        eligible = frame.loc[completed]

        if eligible.empty:
            raise QuoteError(
                "Historical price unavailable for the selected transaction time; "
                "the current price will not be substituted"
            )
        row = eligible.iloc[-1]
        previous = eligible.iloc[-2] if len(eligible) > 1 else None
        price = _as_float(row.get("close"))
        if price is None:
            raise QuoteError("Historical provider row has no usable close")
        previous_close = _as_float(previous.get("close")) if previous is not None else None
        change = price - previous_close if previous_close is not None else None
        change_pct = (change / previous_close * 100) if change is not None and previous_close else None
        return {
            **payload,
            "provider": source,
            "price": price,
            "previous_close": previous_close,
            "day_change": change,
            "day_change_pct": change_pct,
            "day_high": _as_float(row.get("high")),
            "day_low": _as_float(row.get("low")),
            "volume": _as_float(row.get("volume")),
            "quote_time": _iso(closes[completed][-1].to_pydatetime()),
            "retrieved_at": _iso(now),
            "quote_type": "historical",
            "freshness": "historical",
            "is_stale": False,
            "age_seconds": round(age.total_seconds(), 3),
            "market_status": market_status_for(market, now, payload["exchange"]),
            "transport": "historical",
            "is_adjusted": True if get_adjustment_status(frame) == "adjusted" else False if get_adjustment_status(frame) == "unadjusted" else None,
            "adjustment_status": get_adjustment_status(frame),
            "provider_freshness": frame.attrs.get("freshness"),
            "historical_interval": interval,
            "reference_basis": "completed_candle_close",
            "error": None,
        }

    def invalidate(self, instrument_id: str) -> None:
        with self._lock:
            self._cache.pop(instrument_id, None)

    def shutdown(self) -> None:
        """Kept for the application lifespan; the bridge owns network resources."""

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _ttl(self, market: str) -> int:
        if market == "crypto":
            return self.settings.quote_crypto_ttl_seconds
        if market == "india":
            return self.settings.quote_india_ttl_seconds
        return self.settings.quote_global_ttl_seconds

    def _store(
        self,
        payload: dict[str, Any],
        quote: dict[str, Any],
        *,
        ttl_seconds: int | None = None,
    ) -> dict[str, Any]:
        ttl = ttl_seconds if ttl_seconds is not None else self._ttl(payload["market"])
        with self._lock:
            existing = self._cache.get(payload["instrument_id"])
            if existing:
                old_time = _parse_time(existing.quote.get("quote_time"))
                new_time = _parse_time(quote.get("quote_time"))
                if old_time and (new_time is None or new_time < old_time):
                    return _present_quote(existing.quote)
            _remember(self._cache, payload["instrument_id"], _CacheEntry(
                quote=quote, expires_at=time.monotonic() + max(1, ttl), stored_at=time.monotonic()
            ))
            self._failures.pop(payload["instrument_id"], None)
        try:
            self.db.save_quote_snapshot(payload["instrument_id"], quote)
        except Exception:
            logging.getLogger(__name__).warning("Failed to persist quote snapshot")
        return quote

    def _record_failure(self, payload: dict[str, Any], exc: Exception) -> None:
        instrument_id = payload["instrument_id"]
        message = str(exc) or exc.__class__.__name__
        with self._lock:
            previous = self._failures.get(instrument_id)
            failures = (previous.failures if previous else 0) + 1
            base = max(1, self.settings.quote_backoff_base_seconds)
            maximum = max(base, self.settings.quote_backoff_max_seconds)
            delay = min(maximum, base * (2 ** min(failures - 1, 8)))
            rate_limited = (
                isinstance(exc, QuoteRateLimited)
                or getattr(exc, "status_code", None) in {418, 429}
                or "rate limit" in message.lower()
            )
            if rate_limited:
                delay = max(delay, 60)
            _remember(self._failures, instrument_id, _FailureState(
                failures=failures,
                retry_at=time.monotonic() + delay,
                message=message,
                rate_limited=rate_limited,
            ))

    def _fallback(self, payload: dict[str, Any], error: str) -> dict[str, Any]:
        raw: dict[str, Any] | None = None
        with self._lock:
            entry = self._cache.get(payload["instrument_id"])
            if entry:
                raw = dict(entry.quote)
        if raw is None:
            try:
                raw = self.db.get_quote_snapshot(payload["instrument_id"])
            except Exception:
                raw = None
        if raw and raw.get("price") is not None:
            raw = dict(raw)
            raw["quote_type"] = "cached"
            raw["retrieved_at"] = raw.get("retrieved_at") or _iso(datetime.now(UTC))
            raw["error"] = error
            quote = _present_quote(raw)
            if quote["freshness"] not in {"stale", "unavailable"}:
                quote["quote_type"] = "cached"
            return quote
        return {
            **payload,
            "price": None,
            "previous_close": None,
            "day_change": None,
            "day_change_pct": None,
            "day_high": None,
            "day_low": None,
            "volume": None,
            "quote_time": None,
            "retrieved_at": _iso(datetime.now(UTC)),
            "quote_type": "unavailable",
            "freshness": "unavailable",
            "is_stale": False,
            "age_seconds": None,
            "market_status": market_status_for(payload["market"], exchange=payload["exchange"]),
            "is_adjusted": None,
            "adjustment_status": "unknown",
            "error": error,
        }

    # ------------------------------------------------------------------
    # TradingView bridge response mapping
    # ------------------------------------------------------------------
    def _quote_from_tradingview(
        self, payload: dict[str, Any], raw: dict[str, Any]
    ) -> dict[str, Any]:
        provider_symbol = payload["provider_symbol"]
        price = _as_float(raw.get("lp"))
        if price is None:
            raise QuoteInvalidInstrument(
                f"TradingView did not supply a last price for {provider_symbol}"
            )
        previous_close = _as_float(raw.get("prev_close_price"))
        day_change = _as_float(raw.get("ch"))
        if day_change is None and previous_close is not None:
            day_change = price - previous_close
        day_change_pct = _as_float(raw.get("chp"))
        if day_change_pct is None and day_change is not None and previous_close:
            day_change_pct = (day_change / previous_close) * 100
        delay = _as_float(raw.get("delay"))
        update_mode = str(raw.get("update_mode") or "")
        streaming = update_mode.strip().lower() == "streaming"
        delayed = (
            (delay is None and not streaming)
            or (delay is not None and delay > 0)
            or "delay" in update_mode.lower()
        )
        currency = str(
            raw.get("currency_code") or payload.get("currency") or ""
        ).strip().upper() or None
        quote_time = _iso_from_unix(raw.get("lp_time"))
        return {
            **payload,
            "provider": TRADINGVIEW_PROVIDER,
            "price": price,
            "price_decimal": str(raw.get("lp")),
            "previous_close": previous_close,
            "day_change": day_change,
            "day_change_pct": day_change_pct,
            "day_high": _as_float(raw.get("high_price")),
            "day_low": _as_float(raw.get("low_price")),
            "volume": _as_float(raw.get("volume")),
            "quote_time": quote_time,
            "retrieved_at": _iso(datetime.now(UTC)),
            "quote_type": "delayed" if delayed else "real_time",
            "transport": "bridge",
            "is_adjusted": None,
            "adjustment_status": "unknown",
            "currency": currency,
            "delay_seconds": delay,
            "delay_status": (
                "verified" if delay is not None else "streaming" if streaming else "unknown"
            ),
            "update_mode": update_mode or None,
            "provider_session": raw.get("current_session") or raw.get("session"),
            "is_tradable": raw.get("is_tradable") if isinstance(raw.get("is_tradable"), bool) else None,
            "observation_timestamp_source": "TradingView lp_time" if quote_time else None,
            "provider_exchange": raw.get("exchange") or raw.get("exchange_name"),
            "provider_freshness": (
                f"TradingView update_mode={update_mode or 'unknown'}; "
                f"delay={int(delay)}s" if delay is not None else
                f"TradingView update_mode={update_mode or 'unknown'}; delay=unknown"
            ),
            "error": None,
        }
