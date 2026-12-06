from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, TypeVar

from pydantic import BaseModel

from app.core.config import Settings
from app.core.instruments import (
    BINANCE_PROVIDER,
    YAHOO_PROVIDER,
    canonical_instrument,
    provider_for,
    provider_symbol_for,
)
from app.core.models import Instrument, TradingRules
from app.core.sessions import daily_close_times
from app.core.sessions import session_status as market_status_for
from app.core.trading_rules import (
    binance_rules_from_symbol_info,
    default_trading_rules,
)
from app.providers.base import ProviderError, ProviderRateLimited, get_adjustment_status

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
        and quote.get("transport") in {"exchange_rest", "exchange_websocket"}
        and quote.get("provider") == BINANCE_PROVIDER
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
    current_symbol = instrument.get("provider_symbol")
    if instrument.get("provider") != quote.get("provider") and instrument.get("symbol") and instrument.get("exchange"):
        current_symbol = provider_symbol_for(instrument["symbol"], instrument["market"], instrument["exchange"])
    for field, expected, label in (("provider_symbol", current_symbol, "Provider quote symbol"),
                                   ("exchange", instrument.get("exchange"), "Quote exchange")):
        if quote.get(field) and quote[field] != expected:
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


def valuation_quote_price(
    quote: dict[str, Any] | None, instrument: dict[str, Any], *, now: datetime,
) -> tuple[Decimal | None, str | None]:
    if not quote or quote.get("provider") != YAHOO_PROVIDER or quote.get("quote_type") == "real_time":
        return live_quote_price(quote, instrument, now=now)
    symbol = provider_symbol_for(instrument["symbol"], instrument["market"], instrument["exchange"])
    timestamp = observation_time(quote)
    if (quote.get("instrument_id") != instrument.get("instrument_id") or quote.get("provider_symbol") != symbol
            or quote.get("exchange") != instrument.get("exchange") or quote.get("currency") != instrument.get("currency")
            or quote.get("provider_session") != "regular" or quote.get("freshness") != "delayed"
            or quote.get("error") or timestamp is None
            or not timedelta(0) <= now - timestamp < timedelta(hours=EQUITY_STALE_HOURS)):
        return None, "A timestamped regular-session Yahoo Finance quote is unavailable"
    try:
        value = Decimal(str(quote.get("price_decimal") or quote["price"]))
        if value.is_finite() and value > 0:
            return value, None
    except (InvalidOperation, KeyError):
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
    previous_close = _as_float(quote.get("previous_close"))
    if quote.get("market") in {"india", "global"} and price is not None and previous_close and previous_close > 0:
        change = price - previous_close
        quote.update(day_change=change, day_change_pct=change / previous_close * 100)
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
    market = instrument.get("market") or instrument_id.split(":")[0]
    exchange = exchange or instrument_id.split(":")[1]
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
        "provider": provider_for(market, exchange),
        "provider_symbol": provider_symbol_for(symbol, market, exchange),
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
    single provider observation is reused and stale responses cannot
    overwrite a newer timestamp.
    """

    def __init__(self, settings: Settings, market_service: Any, db: Any):
        self.settings = settings
        self.market_service = market_service
        self.db = db
        self._cache: OrderedDict[str, _CacheEntry] = OrderedDict()
        self._rolling: OrderedDict[str, tuple[float | None, float]] = OrderedDict()
        self._failures: OrderedDict[str, _FailureState] = OrderedDict()
        self._inflight: dict[str, Future[dict[str, Any]]] = {}
        self._rules: OrderedDict[str, tuple[float, TradingRules]] = OrderedDict()
        self._lock = threading.RLock()
        self._updates = threading.Condition(self._lock)
        self._sequence = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def cached_quote(self, instrument_id: str) -> dict[str, Any] | None:
        with self._lock:
            entry = self._cache.get(instrument_id)
            return _present_quote(entry.quote) if entry else None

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
                rolling_fresh = (entry is None or payload["market"] != "crypto"
                                 or entry.quote.get("transport") != "exchange_websocket"
                                 or self._rolling.get(instrument_id, (None, 0))[1] > now_monotonic)
                if entry and not force and rolling_fresh and (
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
        quote = _present_quote({**payload, **raw, "retrieved_at": _iso(evaluated_at),
                                "provider_exchange": payload["exchange"], "transport": "exchange_websocket"}, evaluated_at)
        observed = _parse_time(quote["quote_time"])
        if not observed or observed - evaluated_at > MAX_QUOTE_CLOCK_SKEW or quote["price"] is None:
            return None
        if quote["currency"] != payload["currency"]:
            return None
        quote["transport"] = "exchange_websocket"
        key = payload["instrument_id"]
        with self._lock:
            previous = self._cache.get(key)
            previous_time = _parse_time(previous.quote.get("quote_time")) if previous else None
            if previous_time and observed < previous_time:
                return None
            self._apply_rolling_change(key, quote)
            if previous and observed == previous_time and all(
                quote.get(field) == previous.quote.get(field)
                for field in ("price", "delay_status", "delay_seconds", "update_mode", "provider_session", "transport")
            ):
                return _present_quote(previous.quote)
            now = time.monotonic()
            _remember(self._cache, key, _CacheEntry(quote, now + self._ttl(payload["market"]), now))
            self._sequence += 1
            self._updates.notify_all()
        return quote

    def update_sequence(self) -> int:
        with self._lock:
            return self._sequence

    def wait_for_update(self, sequence: int, seconds: float) -> int:
        with self._updates:
            self._updates.wait_for(lambda: self._sequence != sequence, timeout=seconds)
            return self._sequence

    def _fetch_batch(self, due: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        output: dict[str, dict[str, Any]] = {}
        for payload in due:
            key = payload["instrument_id"]
            try:
                raw = self.market_service.quote(payload)
                market = payload["market"]
                needs_equity_close = (
                    market in {"india", "global"}
                    and _as_float(raw.get("previous_close")) is None
                )
                needs_crypto_change = (
                    market == "crypto"
                    and (
                        _as_float(raw.get("day_change")) is None
                        or _as_float(raw.get("day_change_pct")) is None
                    )
                )
                if needs_equity_close or needs_crypto_change:
                    try:
                        interval = "1h" if market == "crypto" else "1d"
                        frame, _ = self.market_service.candles(
                            payload["symbol"], market=market,
                            exchange=payload["exchange"], interval=interval, days=7,
                            provider="auto", full_history=False,
                        )
                        observed_at = _parse_time(raw.get("quote_time"))
                        if observed_at is not None and frame is not None and not frame.empty:
                            closes = frame["close"].dropna()
                            if market == "crypto":
                                # Hourly timestamps identify candle opens. Only use a
                                # closed candle at or before the 24-hour lookback point.
                                cutoff = observed_at - timedelta(hours=24)
                                eligible = closes.loc[
                                    frame.index + timedelta(hours=1) <= cutoff
                                ]
                                previous_close = _as_float(eligible.iloc[-1]) if not eligible.empty else None
                            else:
                                eligible = closes.loc[
                                    frame.index.date <= observed_at.date()
                                ]
                                previous_close = _as_float(eligible.iloc[-2]) if len(eligible) >= 2 else None
                            current_price = _as_float(raw.get("price"))
                            if (
                                previous_close is not None
                                and previous_close > 0
                                and current_price is not None
                            ):
                                change = current_price - previous_close
                                raw = {
                                    **raw,
                                    "previous_close": previous_close,
                                    "day_change": change,
                                    "day_change_pct": change / previous_close * 100,
                                }
                    except (ProviderError, ValueError, KeyError, TypeError, AttributeError):
                        # Keep a usable current quote even if historical close recovery fails.
                        pass
                price = _as_float(raw.get("price"))
                observed = _parse_time(raw.get("quote_time"))
                now = datetime.now(UTC)
                if (price is None or price <= 0 or observed is None or observed - now > MAX_QUOTE_CLOCK_SKEW
                        or raw.get("currency") != payload["currency"]):
                    raise QuoteInvalidInstrument("Provider returned an invalid timestamp, price or trading currency")
                quote = _present_quote({**payload, **raw, "retrieved_at": _iso(now)}, now)
                output[key] = self._store(payload, quote)
            except (ProviderError, QuoteError, ValueError, KeyError, TypeError) as exc:
                failure = QuoteRateLimited(str(exc)) if isinstance(exc, ProviderRateLimited) else exc
                self._record_failure(payload, failure)
                output[key] = self._fallback(payload, str(exc))
        return output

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
            rules = binance_rules_from_symbol_info(info)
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

        # Daily equity labels identify the exchange trading date.
        # Only a candle closed at or before the transaction is eligible.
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
            self._rolling.pop(instrument_id, None)

    def shutdown(self) -> None:
        with self._updates:
            self._sequence += 1
            self._updates.notify_all()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _ttl(self, market: str) -> int:
        if market == "crypto":
            return self.settings.quote_crypto_ttl_seconds
        if market == "india":
            return self.settings.quote_india_ttl_seconds
        return self.settings.quote_global_ttl_seconds

    def _apply_rolling_change(self, key: str, quote: dict[str, Any]) -> None:
        opening, expires_at = self._rolling.get(key, (None, 0))
        if opening is not None and expires_at > time.monotonic():
            change = quote["price"] - opening
            quote.update(day_change=change, day_change_pct=change / opening * 100)

    def _store(
        self,
        payload: dict[str, Any],
        quote: dict[str, Any],
        *,
        ttl_seconds: int | None = None,
    ) -> dict[str, Any]:
        ttl = ttl_seconds if ttl_seconds is not None else self._ttl(payload["market"])
        with self._lock:
            key = payload["instrument_id"]
            existing = self._cache.get(key)
            if payload["market"] == "crypto":
                change = _as_float(quote.get("day_change"))
                opening = quote["price"] - change if change is not None else None
                if opening is not None and opening <= 0:
                    opening = None
                _remember(self._rolling, key, (opening, time.monotonic() + max(60, ttl)))
            if existing:
                old_time = _parse_time(existing.quote.get("quote_time"))
                new_time = _parse_time(quote.get("quote_time"))
                if old_time and (new_time is None or new_time < old_time):
                    if payload["market"] != "crypto" or existing.quote.get("transport") != "exchange_websocket":
                        return _present_quote(existing.quote)
                    quote = {**existing.quote, "retrieved_at": quote["retrieved_at"],
                             "day_change": None, "day_change_pct": None}
                    self._apply_rolling_change(key, quote)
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
        if raw and raw.get("price") is not None and raw.get("provider") == payload["provider"]:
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
