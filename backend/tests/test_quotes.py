from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest
from app.core.config import Settings
from app.core.instruments import BINANCE_PROVIDER, YAHOO_PROVIDER
from app.providers.base import ProviderError
from app.services.quotes import (
    QuoteError,
    QuoteService,
    _present_quote,
    market_status_for,
)

NOW = datetime.now(UTC).replace(microsecond=0)

CRYPTO = {
    "instrument_id": "crypto:BINANCE:BTCUSDT",
    "symbol": "BTCUSDT",
    "name": "BTCUSDT",
    "market": "crypto",
    "exchange": "BINANCE",
    "currency": "USDT",
    "asset_type": "crypto",
    "provider": BINANCE_PROVIDER,
    "provider_symbol": "BTCUSDT",
}

INDIA = {
    "instrument_id": "india:NSE:RELIANCE",
    "symbol": "RELIANCE",
    "name": "RELIANCE",
    "market": "india",
    "exchange": "NSE",
    "currency": "INR",
    "asset_type": "equity",
    "provider": YAHOO_PROVIDER,
    "provider_symbol": "RELIANCE.NS",
}


class FakeDb:
    def __init__(self):
        self.snapshots: dict[str, dict] = {}

    def save_quote_snapshot(self, instrument_id, quote):
        self.snapshots[instrument_id] = dict(quote)

    def get_quote_snapshot(self, instrument_id):
        snapshot = self.snapshots.get(instrument_id)
        return dict(snapshot) if snapshot else None


class FakeMarket:
    def __init__(self, quote_map=None, *, error=None, info=None, frame=None):
        self.quote_map = quote_map or {}
        self.error = error
        self.info = info or {}
        self.frame = frame
        self.quote_calls: list[list[str]] = []
        self.candle_calls = 0

    def quote(self, instrument):
        symbol = instrument["provider_symbol"]
        self.quote_calls.append([symbol])
        if self.error:
            raise self.error
        if symbol not in self.quote_map:
            raise ProviderError(f"No fixture quote for {symbol}")
        return self.quote_map[symbol]

    def symbol_info(self, symbol):
        if isinstance(self.info, Exception):
            raise self.info
        return self.info

    def candles(self, symbol, **kwargs):
        self.candle_calls += 1
        if isinstance(self.frame, Exception):
            raise self.frame
        return self.frame, YAHOO_PROVIDER


def build_service(*, market=None, db=None, **overrides):
    options = {
        "quote_crypto_ttl_seconds": 10,
        "quote_global_ttl_seconds": 300,
        "quote_india_ttl_seconds": 600,
        "quote_backoff_base_seconds": 5,
        "quote_backoff_max_seconds": 300,
    }
    options.update(overrides)
    settings = Settings(_env_file=None, **options)
    return QuoteService(settings, market or FakeMarket(), db or FakeDb())



def test_missing_equity_previous_close_is_recovered_from_daily_candles():
    market = FakeMarket(
        quote_map={"RELIANCE.NS": {
            **provider_quote(price=1341.6, currency="INR"),
            "previous_close": None, "day_change": None, "day_change_pct": None,
            "quote_type": "delayed", "provider_session": "regular",
        }},
        frame=candle_frame(price=1341.6, previous=1335.7),
    )
    service = build_service(market=market)
    result = service.quotes_for([INDIA], force=True)[0]
    assert result["previous_close"] == pytest.approx(1335.7)
    assert result["day_change"] == pytest.approx(5.9)
    assert result["day_change_pct"] == pytest.approx(5.9 / 1335.7 * 100)
    assert market.candle_calls == 1


def test_missing_crypto_day_change_is_recovered_from_closed_hourly_candles():
    market = FakeMarket(
        quote_map={"BTCUSDT": {
            **provider_quote(price=100.5, previous_close=95),
            "day_change": None, "day_change_pct": None,
            "quote_type": "real_time", "currency": "USDT",
        }},
        frame=pd.DataFrame(
            {"close": [90.0, 92.0]},
            index=pd.DatetimeIndex([NOW - timedelta(hours=25), NOW - timedelta(hours=24)]),
        ),
    )
    service = build_service(market=market)
    result = service.quote_for(CRYPTO, force=True)
    assert result["previous_close"] == pytest.approx(90.0)
    assert result["day_change"] == pytest.approx(10.5)
    assert result["day_change_pct"] == pytest.approx(10.5 / 90.0 * 100)
    assert market.candle_calls == 1

def provider_quote(
    price=100.5,
    *,
    delay=0,
    update_mode="streaming",
    time=None,
    currency="USDT",
    previous_close=95.0,
):
    delayed = bool(delay) or update_mode == "unknown" or update_mode == "delayed"
    return {
        "price": price,
        "previous_close": previous_close,
        "day_change": price - previous_close,
        "day_change_pct": (price - previous_close) / previous_close * 100,
        "day_high": price + 2, "day_low": price - 2,
        "volume": 1234,
        "quote_time": (time or datetime.now(UTC)).replace(microsecond=0).isoformat(),
        "delay_seconds": delay,
        "update_mode": update_mode,
        "quote_type": "delayed" if delayed else "real_time",
        "delay_status": "verified" if delay is not None else "streaming" if update_mode == "streaming" else "unknown",
        "currency": currency,
    }


def candle_frame(price=2500.0, previous=2450.0, adjusted=True):
    index = pd.DatetimeIndex([NOW - timedelta(days=1), NOW], tz="UTC")
    frame = pd.DataFrame(
        {
            "open": [previous, price],
            "high": [previous + 10, price + 10],
            "low": [previous - 10, price - 10],
            "close": [previous, price],
            "volume": [1000, 1200],
        },
        index=index,
    )
    frame.attrs["is_adjusted"] = adjusted
    frame.attrs["freshness"] = "provider-dependent"
    return frame


def test_crypto_quote_success_and_ttl_deduplicates_calls():
    market = FakeMarket({"BTCUSDT": provider_quote()})
    service = build_service(market=market)

    first = service.quote_for(CRYPTO)
    second = service.quote_for(CRYPTO)

    assert first["price"] == 100.5
    assert first["quote_type"] == "real_time"
    assert first["freshness"] == "live"
    assert first["provider"] == BINANCE_PROVIDER
    assert first["delay_seconds"] == 0
    assert second["price"] == 100.5
    assert len(market.quote_calls) == 1


def test_streaming_crypto_quote_gets_rolling_change_without_replacing_live_price():
    market = FakeMarket({"BTCUSDT": provider_quote(price=100, previous_close=95)})
    service = build_service(market=market)
    observed = datetime.now(UTC).isoformat()
    trade = {"price": 110, "quote_time": observed, "quote_type": "real_time"}
    service.ingest_live_quote(CRYPTO, trade)
    enriched = service.quote_for(CRYPTO, active=True)
    assert enriched["price"] == 110
    assert enriched["quote_time"] == observed
    assert enriched["day_change"] == 15
    next_trade = service.ingest_live_quote(CRYPTO, {**trade, "price": 90})
    assert next_trade["day_change"] == -5
    assert next_trade["day_change_pct"] == pytest.approx(-5 / 95 * 100)
    assert service.quote_for(CRYPTO, active=True)["day_change"] == -5
    assert len(market.quote_calls) == 1


def test_quotes_for_deduplicates_instrument_identity():
    market = FakeMarket({"BTCUSDT": provider_quote()})
    service = build_service(market=market)
    quotes = service.quotes_for([CRYPTO, dict(CRYPTO), CRYPTO])
    assert len(quotes) == 1
    assert len(market.quote_calls) == 1
    assert market.quote_calls[0] == ["BTCUSDT"]


def test_provider_failure_returns_unavailable_without_losing_cached_snapshot():
    market = FakeMarket(error=ProviderError("bridge offline"))
    service = build_service(market=market)
    # A long suite can outlive the crypto freshness window after collection.
    observed = datetime.now(UTC).replace(microsecond=0).isoformat()
    service.db.snapshots[CRYPTO["instrument_id"]] = {
        **CRYPTO,
        "price": 99.0,
        "quote_type": "real_time",
        "quote_time": observed,
        "retrieved_at": observed,
    }

    quote = service.quote_for(CRYPTO)
    assert quote["price"] == 99.0
    assert quote["quote_type"] == "cached"
    assert quote["error"]
    assert quote["freshness"] in {"cached", "live", "delayed", "stale"}


def test_failed_provider_is_not_retried_during_backoff():
    market = FakeMarket(error=ProviderError("bridge offline"))
    service = build_service(market=market)

    first = service.quote_for(CRYPTO)
    second = service.quote_for(CRYPTO)

    assert first["price"] is None
    assert second["price"] is None
    assert len(market.quote_calls) == 1
    assert service._failures[CRYPTO["instrument_id"]].failures == 1


def test_rate_limit_uses_extended_backoff():
    service = build_service(market=FakeMarket(error=ProviderError("rate limit exceeded")))
    quote = service.quote_for(CRYPTO)
    assert quote["price"] is None
    state = service._failures[CRYPTO["instrument_id"]]
    assert state.rate_limited is True
    assert state.message


def test_invalid_crypto_symbol_reports_provider_rejection():
    service = build_service(market=FakeMarket({}))
    quote = service.quote_for(CRYPTO)
    assert quote["price"] is None
    assert "BTCUSDT" in quote["error"]


def test_indian_equity_quote_is_delayed_never_real_time():
    market = FakeMarket({
        "RELIANCE.NS": provider_quote(
            price=2500.0, delay=900, update_mode="delayed", currency="INR",
            previous_close=2450.0,
        )
    })
    market.quote_map["RELIANCE.NS"].pop("day_change")
    market.quote_map["RELIANCE.NS"].pop("day_change_pct")
    service = build_service(market=market)
    quote = service.quote_for(INDIA)
    assert quote["price"] == 2500.0
    assert quote["quote_type"] == "delayed"
    assert quote["freshness"] == "delayed"
    assert quote["previous_close"] == 2450.0
    assert quote["day_change"] == 50.0
    assert quote["day_change_pct"] == pytest.approx(50 / 2450 * 100)
    assert quote["delay_seconds"] == 900
    assert quote["currency"] == "INR"


def test_realtime_quote_within_delay_is_labelled_live():
    service = build_service(
        market=FakeMarket({
            "BTCUSDT": provider_quote(update_mode="streaming", delay=0)
        })
    )
    quote = service.quote_for(CRYPTO)
    assert quote["freshness"] == "live"
    assert quote["quote_type"] == "real_time"


def test_explicit_streaming_quote_without_numeric_delay_is_live_but_not_zero_filled():
    service = build_service(
        market=FakeMarket({
            "BTCUSDT": provider_quote(update_mode="streaming", delay=None)
        })
    )
    quote = service.quote_for(CRYPTO)
    assert quote["freshness"] == "live"
    assert quote["quote_type"] == "real_time"
    assert quote["delay_seconds"] is None
    assert quote["delay_status"] == "streaming"


def test_missing_delay_without_explicit_streaming_stays_unverified():
    service = build_service(
        market=FakeMarket({
            "BTCUSDT": provider_quote(update_mode="unknown", delay=None)
        })
    )
    quote = service.quote_for(CRYPTO)
    assert quote["freshness"] == "delayed"
    assert quote["delay_status"] == "unknown"


def test_provider_failure_does_not_reuse_retired_provider_snapshot():
    service = build_service(market=FakeMarket(error=ProviderError("unavailable")))
    service.db.snapshots[CRYPTO["instrument_id"]] = {
        **CRYPTO, "provider": "TradingView (unofficial)", "price": 101.0, "quote_time": NOW.isoformat(),
    }
    quote = service.quote_for(CRYPTO)
    assert quote["price"] is None
    assert quote["provider"] == BINANCE_PROVIDER


def test_stale_live_quote_is_downgraded_to_stale():
    stale = _present_quote(
        {
            **CRYPTO,
            "price": 100,
            "quote_type": "real_time",
            "quote_time": (NOW - timedelta(minutes=10)).isoformat(),
        },
        now=NOW,
    )
    assert stale["freshness"] == "stale"
    assert stale["is_stale"] is True
    assert stale["quote_type"] == "stale"


def test_newer_quote_is_not_overwritten_by_older_quote():
    service = build_service()
    newer = {
        **CRYPTO,
        "price": 101,
        "quote_time": (NOW + timedelta(seconds=10)).isoformat(),
        "previous_close": 95,
        "day_change": 6,
        "day_change_pct": 6.3,
    }
    older = {
        **CRYPTO,
        "price": 99,
        "quote_time": (NOW - timedelta(seconds=10)).isoformat(),
        "previous_close": 95,
        "day_change": 4,
        "day_change_pct": 4.2,
    }
    service._store(CRYPTO, newer)
    service._store(CRYPTO, older)
    assert service._fallback(CRYPTO, "test")["price"] == 101


def test_quotes_for_refreshes_each_due_instrument(monkeypatch):
    market = FakeMarket({
        "RELIANCE.NS": provider_quote(price=2500.0, currency="INR", delay=900),
    })
    service = build_service(market=market)
    quotes = service.quotes_for([INDIA, CRYPTO])
    assert len(quotes) == 2
    assert quotes[0]["price"] == 2500.0
    assert quotes[1]["price"] is None
    assert market.quote_calls == [["RELIANCE.NS"], ["BTCUSDT"]]


def test_market_status_distinguishes_sessions():
    assert market_status_for("crypto", NOW) == "24/7"
    india_open = datetime(2026, 1, 5, 4, 0, tzinfo=UTC)  # 09:30 IST
    india_closed = datetime(2026, 1, 5, 14, 0, tzinfo=UTC)  # 19:30 IST
    assert market_status_for("india", india_open) == "open"
    assert market_status_for("india", india_closed) == "closed"


def historical_frame():
    first = datetime(2026, 1, 5, tzinfo=UTC)
    second = first + timedelta(days=1)
    index = pd.DatetimeIndex([first, second], tz="UTC")
    frame = pd.DataFrame(
        {
            "open": [95, 195],
            "high": [105, 205],
            "low": [94, 194],
            "close": [100, 200],
            "volume": [1000, 1200],
        },
        index=index,
    )
    frame.attrs["is_adjusted"] = True
    return frame, second


def test_historical_transaction_quote_uses_provider_history_not_current_price():
    frame, trade_day = historical_frame()
    service = build_service(market=FakeMarket(frame=frame))
    # 17:30 IST, after the Indian cash close, so the same-day close is final.
    trade_time = trade_day.replace(hour=12)
    quote = service.quote_for_transaction(INDIA, trade_time, now=NOW)
    assert quote["price"] == 200
    assert quote["quote_type"] == "historical"
    assert quote["freshness"] == "historical"
    assert quote["quote_time"] is not None


def test_historical_intraday_equity_does_not_use_same_day_close_before_session_end():
    frame, trade_day = historical_frame()
    service = build_service(market=FakeMarket(frame=frame))
    # 10:30 IST, before the Indian cash close, so the same-day close is not yet
    # knowable. The provider's previous completed close must be used.
    trade_time = trade_day.replace(hour=5)
    quote = service.quote_for_transaction(INDIA, trade_time, now=NOW)
    assert quote["price"] == 100
    assert quote["quote_type"] == "historical"


def test_recent_transaction_quote_uses_live_quote_path():
    service = build_service(market=FakeMarket({
        "RELIANCE.NS": provider_quote(price=2500.0, currency="INR", delay=900, time=NOW-timedelta(minutes=15)),
    }))
    quote = service.quote_for_transaction(INDIA, NOW - timedelta(minutes=1), now=NOW)
    assert quote["price"] == 2500.0
    assert quote["quote_type"] == "delayed"


def test_trading_rules_use_binance_filters():
    service = build_service(market=FakeMarket(info={
        "filters": [{"filterType": "PRICE_FILTER", "tickSize": "0.01"},
                    {"filterType": "LOT_SIZE", "stepSize": "0.0001", "minQty": "0.0002", "maxQty": "120"},
                    {"filterType": "NOTIONAL", "minNotional": "5"}],
    }))
    rules = service.trading_rules_for(CRYPTO)
    assert rules.quantity_step == 0.0001
    assert rules.is_fallback is False
    assert rules.min_quantity == 0.0002
    assert rules.min_notional == 5
    assert "LOT_SIZE" in rules.source


def test_trading_rules_fallback_is_explicit():
    service = build_service(
        market=FakeMarket(info=ProviderError("symbol metadata unavailable"))
    )
    rules = service.trading_rules_for(CRYPTO)
    assert rules.is_fallback is True
    assert "fallback" in rules.source


def test_historical_quote_error_is_raised_when_no_candle_is_eligible():
    frame = candle_frame()
    service = build_service(market=FakeMarket(frame=frame))
    with pytest.raises(QuoteError, match="Historical price unavailable"):
        service.historical_quote_for(INDIA, NOW - timedelta(days=10), now=NOW)

@pytest.mark.parametrize(("offset_seconds", "expected_price"), [(0, 100), (30, 100), (60, 200), (61, 200)])
def test_historical_crypto_waits_for_minute_close(offset_seconds, expected_price):
    frame, _ = historical_frame()
    opening = NOW.replace(second=0) - timedelta(hours=1)
    frame.index = pd.DatetimeIndex([opening - timedelta(minutes=1), opening])
    trade_time = opening + timedelta(seconds=offset_seconds)
    quote = build_service(market=FakeMarket(frame=frame)).historical_quote_for(CRYPTO, trade_time, now=NOW)
    assert quote["price"] == expected_price
    assert datetime.fromisoformat(quote["quote_time"]) <= trade_time


def test_us_session_holiday_early_close_and_dst():
    assert market_status_for("global", datetime(2025, 11, 27, 16, tzinfo=UTC), "NYSE") == "closed"
    assert market_status_for("global", datetime(2025, 11, 28, 17, 59, tzinfo=UTC), "NYSE") == "open"
    assert market_status_for("global", datetime(2025, 11, 28, 18, tzinfo=UTC), "NYSE") == "closed"
    assert market_status_for("global", datetime(2025, 3, 10, 13, 30, tzinfo=UTC), "NASDAQ") == "open"
    assert market_status_for("global", NOW, "UNMAPPED") == "unknown"


def test_overlapping_forced_batches_share_one_request_per_instrument():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    entered, second_batch = Event(), Event()
    market = FakeMarket({"BTCUSDT": provider_quote(), "RELIANCE.NS": provider_quote(currency="INR")})
    original = market.quote

    def fetch(instrument):
        if instrument["provider_symbol"] == "BTCUSDT":
            entered.set()
            assert second_batch.wait(5)
        else:
            second_batch.set()
        return original(instrument)

    market.quote = fetch
    service = build_service(market=market)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(service.quote_for, CRYPTO, force=True)
        assert entered.wait(5)
        both = pool.submit(service.quotes_for, [INDIA, CRYPTO], force=True)
        assert both.result(timeout=10)[1] == first.result(timeout=10)
    assert sorted(market.quote_calls) == [["BTCUSDT"], ["RELIANCE.NS"]]
