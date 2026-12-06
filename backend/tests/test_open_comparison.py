from contextlib import closing
from types import SimpleNamespace

import pandas as pd
import pytest
from app.core.candle_repository import COLUMNS, epoch
from app.core.config import Settings
from app.core.database import Database
from app.core.models import WatchlistItem
from app.core.timeframes import DEFAULT_PERSISTENT_INTERVALS, crypto_close
from app.services.analytics_precompute import AnalyticsPrecompute
from app.services.market import MarketService
from app.services.market_stream import MarketStream
from app.services.price_ranges import PriceRanges


@pytest.fixture
def market(tmp_path):
    service = MarketService(Settings(database_path=str(tmp_path / "comparison.sqlite3"), _env_file=None))
    yield service
    service.close()


def forming(market, instrument, interval, start, now, prices):
    key = market.key(instrument.symbol, instrument.market, instrument.exchange, interval)
    open_, high, low, close = prices
    market._remember_forming(key, {"timestamp": start.isoformat(), "source": "websocket", "freshness": "live",
                                  "expected_close_at": crypto_close(start, interval).isoformat(),
                                  "observed_at": now.isoformat(), "provider_observation_at": now.isoformat(),
                                  "open": open_, "low": low, "high": high, "close": close})


def test_binance_periods_use_distinct_native_opens_and_roll_over(market):
    asset = market.repository.db.resolve_instrument("BTCUSDT", "crypto", exchange="BINANCE")
    now = pd.Timestamp("2026-11-30T10:00Z")
    day = now.normalize()
    forming(market, asset, "1d", day, now, (95, 110, 90, 105))
    forming(market, asset, "1wk", day, now, (100, 110, 80, 105))
    forming(market, asset, "1mo", day.replace(day=1), now, (115, 120, 50, 105))
    service = PriceRanges(market, SimpleNamespace(cached_quote=lambda _: None))
    state = service.open_comparison(asset.model_dump(), now)["periods"]
    assert state["daily"]["open_position"] == 0.25
    assert state["daily"]["percent_change_from_open"] == pytest.approx(1000 / 95)
    assert state["weekly"]["percent_change_from_open"] == 5
    assert state["monthly"]["direction"] == "below"
    next_day = service.open_comparison(asset.model_dump(), now + pd.Timedelta(days=1))["periods"]
    assert next_day["daily"]["open"] is None and next_day["monthly"]["open"] is None
    assert next_day["weekly"]["open"] == 100
    assert service.open_comparison(asset.model_dump(), now + pd.Timedelta(days=7))["periods"]["weekly"]["open"] is None
    assert market.binance.metrics()["requests"] == 0


def test_closed_equity_uses_actual_session_and_rejects_invalid_quote_and_basis(market):
    asset = market.repository.db.resolve_instrument("AAPL", "global", exchange="NASDAQ")
    key = market.key(asset.symbol, asset.market, asset.exchange, "1d")
    series = market.repository.series(key)
    label = pd.Timestamp("2026-11-27T00:00Z")
    frame = pd.DataFrame([[100, 110, 90, 106, 10]], index=[label], columns=COLUMNS)
    frame.attrs["close_times"] = {label.isoformat(): "2026-11-27T18:00:00+00:00"}
    market.repository.merge(series["id"], frame, source="Yahoo Finance")
    quote = {"quote_time": "2026-11-27T19:00:00Z", "provider": asset.provider, "provider_symbol": key.provider_symbol,
             "provider_session": "post", "currency": "USD", "price": 180, "freshness": "delayed"}
    service = PriceRanges(market, SimpleNamespace(cached_quote=lambda _: quote))
    saturday = pd.Timestamp("2026-11-28T10:00Z")
    payload = service.open_comparison(asset.model_dump(), saturday)
    assert payload["market_status"] == "closed"
    assert payload["periods"]["daily"]["period_start"] == "2026-11-27T14:30:00+00:00"
    assert payload["periods"]["daily"]["current_price"] == 106
    assert payload["periods"]["daily"]["high"] == 110
    market.repository.record_actions(asset.instrument_id, {label.isoformat(): {"stock_splits": 2}}, "America/New_York", True)
    assert service.open_comparison(asset.model_dump(), saturday)["periods"]["daily"]["open"] is None
    assert market.repository.bounds(series["id"])[0] == epoch(label)


def test_watchlist_required_scope_and_migration_keep_explicit_optional_jobs(market):
    db = market.repository.db
    engine = AnalyticsPrecompute(db, market)
    for index in range(6):
        asset = db.resolve_instrument(f"DEMO{index}USDT", "crypto", exchange="BINANCE")
        db.add_watchlist(WatchlistItem(instrument_id=asset.instrument_id))
    assert engine.enqueue_watchlist() == 36
    required = engine.manifest()["items"]
    assert len(required) == 36
    assert set(item["interval"] for item in required) == set(DEFAULT_PERSISTENT_INTERVALS)
    assert engine._claim()["interval"] == "1d"
    obsolete = engine.enqueue(asset.instrument_id, "1m", job_type="WATCHLIST_REFRESH")
    explicit = engine.enqueue(asset.instrument_id, "3m", job_type="SERIES_REFRESH")
    with closing(db.connect()) as conn, conn:
        conn.execute("PRAGMA user_version=15")
    migrated = Database(db.file_path)
    with closing(migrated.connect()) as conn:
        jobs = dict(conn.execute("SELECT job_id,status FROM analytics_jobs WHERE job_id IN (?,?)", (obsolete, explicit)))
    assert jobs == {obsolete: "CANCELLED", explicit: "QUEUED"}


def test_optional_live_lease_keeps_dependency_until_released(market):
    engine = AnalyticsPrecompute(market.repository.db, market)
    stream = MarketStream(market.repository.db, market, engine)
    asset = market.repository.db.resolve_instrument("BTCUSDT", "crypto", exchange="BINANCE").model_dump()
    stream.retain_view("browser-one", asset, "45m")
    assert stream._view_requires_interval(asset["instrument_id"], "15m")
    assert not stream._view_requires_interval(asset["instrument_id"], "5m")
    stream.release_view("browser-one")
    assert not stream._view_requires_interval(asset["instrument_id"], "45m")
