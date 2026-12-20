from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import pandas as pd
import pytest
from app.core.candle_repository import COLUMNS, epoch
from app.core.config import Settings
from app.core.models import WatchlistItem
from app.core.timeframes import DEFAULT_PERSISTENT_INTERVALS
from app.providers.base import ProviderError, ProviderRateLimited
from app.providers.binance import BinanceProvider
from app.providers.yahoo_finance import YahooFinanceProvider
from app.services.aggregation import aggregate_candles
from app.services.analytics_precompute import AnalyticsPrecompute
from app.services.market import MarketService
from app.services.market_stream import MarketStream
from app.services.price_ranges import PriceRanges, range_distances
from app.services.tv_technical_rating import _rating_ma


def _binance_fixture():
    requests = []
    now = pd.Timestamp.now(tz="UTC")

    def respond(request):
        requests.append(request)
        endpoint = request.url.path.rsplit("/", 1)[-1]
        params = request.url.params
        if endpoint == "time":
            return httpx.Response(200, json={"serverTime": epoch(now)})
        if endpoint == "exchangeInfo":
            symbol = params["symbol"]
            if symbol == "INVALIDUSDT":
                return httpx.Response(400, json={"code": -1121})
            return httpx.Response(200, json={"symbols": [{
                "symbol": symbol, "status": "TRADING", "isSpotTradingAllowed": True,
                "baseAsset": symbol.removesuffix("USDT"), "quoteAsset": "USDT",
            }]})
        if endpoint == "klines":
            step = 60_000 if params["interval"] == "1m" else 86_400_000
            left = int(params["startTime"])
            right = int(params["endTime"])
            first = ((left + step - 1) // step) * step
            return httpx.Response(200, json=[
                [opening, "100", "104", "98", "103", "120", opening + step - 1]
                for opening in range(first, min(right + 1, first + 1000 * step), step)
            ])
        if endpoint == "aggTrades":
            return httpx.Response(200, json=[{"p": "103.50", "T": epoch(now)}])
        if endpoint == "ticker/24hr":
            return httpx.Response(200, json={"openPrice": "100", "volume": "120"})
        return httpx.Response(500)

    return BinanceProvider(httpx.Client(base_url="https://example.test", transport=httpx.MockTransport(respond))), requests


def test_binance_paginated_history_and_trade_timestamp():
    adapter, calls = _binance_fixture()
    end = pd.Timestamp.now(tz="UTC").floor("min")
    frame = adapter.fetch_candles("BTCUSDT", market="crypto", exchange="BINANCE", interval="1m",
                                  start=end - pd.Timedelta(1005, unit="min"), end=end)
    assert len(frame) == 1005
    assert not frame.index.has_duplicates
    assert len([request for request in calls if request.url.path.endswith("/klines")]) == 2
    quote = adapter.quote("BTCUSDT", "BINANCE")
    assert quote["price_decimal"] == "103.50"
    assert quote["observation_timestamp_source"] == "Binance aggTrade.T"
    assert pd.Timestamp(quote["quote_time"]) < pd.Timestamp.now(tz="UTC")
    with pytest.raises(ProviderError, match="Unknown Binance Spot"):
        adapter.symbol_info("INVALIDUSDT")
    assert adapter.metrics()["requests"] == len(calls)
    adapter.close()


def test_binance_rate_limit_blocks_additional_http_requests():
    adapter = BinanceProvider(httpx.Client(base_url="https://example.test", transport=httpx.MockTransport(
        lambda _: httpx.Response(429, headers={"Retry-After": "60"}, json={"code": -1003}),
    )))
    for _ in range(2):
        with pytest.raises(ProviderRateLimited):
            adapter.server_time()
    assert adapter.metrics()["requests"] == 1
    assert adapter.metrics()["rate_limits"] == 1
    adapter.close()


def test_series_reuses_history_across_ranges_concurrency_restart_and_failure(tmp_path):
    settings = Settings(database_path=str(tmp_path / "series.sqlite3"), _env_file=None)
    adapter, requests = _binance_fixture()
    service = MarketService(settings, binance=adapter)
    identity = dict(market="crypto", exchange="BINANCE", interval="1D", full_history=False)
    with ThreadPoolExecutor(2) as pool:
        concurrent = list(pool.map(lambda _: service.candles("BTCUSDT", days=30, **identity), range(2)))
    assert len(concurrent[0][0]) == len(concurrent[1][0]) == 30
    first_count = len(requests)
    service.candles("BTCUSDT", days=15, **identity)
    assert len(requests) == first_count
    extended, _ = service.candles("BTCUSDT", days=60, **identity)
    assert len(extended) == 60
    assert len(requests) == first_count + 1
    last_call = requests[-1]
    assert pd.to_datetime(int(last_call.url.params["endTime"]), unit="ms", utc=True).date() == (
        pd.Timestamp.now(tz="UTC").date() - timedelta(days=31)
    )
    service.close()
    unavailable = BinanceProvider(httpx.Client(base_url="https://example.test", transport=httpx.MockTransport(
        lambda _: httpx.Response(429, headers={"Retry-After": "30"}),
    )))
    restarted = MarketService(settings, binance=unavailable)
    warm, _ = restarted.candles("BTCUSDT", days=60, **identity)
    assert unavailable.metrics()["requests"] == 0
    pd.testing.assert_frame_equal(warm, extended)
    with closing(restarted.repository.db.connect()) as connection, connection:
        connection.execute("UPDATE market_series SET last_success='2000-01-01T00:00:00+00:00'")
    preserved, _ = restarted.candles("BTCUSDT", days=60, refresh_latest=True, **identity)
    assert unavailable.metrics()["requests"] == 1
    assert preserved.attrs["sync_error"]
    assert len(preserved) == 60
    assert restarted.repository.diagnostics()[0]["candle_count"] == 60
    restarted.close()


def test_yahoo_exact_venue_unit_adjustment_and_corporate_actions():
    class Listing:
        def history(self, **options):
            assert options["prepost"] is options["back_adjust"] is options["repair"] is False
            assert options["actions"] is True
            value = 4500 if options["auto_adjust"] else 5000
            return pd.DataFrame({
                "Open": [value], "High": [value + 100], "Low": [value - 100], "Close": [value],
                "Dividends": [25], "Stock Splits": [2],
            }, index=pd.DatetimeIndex(["2025-11-28"]), columns=["Open", "High", "Low", "Close", "Dividends", "Stock Splits"])

        def get_history_metadata(self):
            return {"symbol": "SHEL.L", "exchangeName": "LSE", "instrumentType": "EQUITY",
                    "exchangeTimezoneName": "Europe/London", "currency": "GBp", "regularMarketPrice": 5123,
                    "regularMarketTime": 1764347400}

    yahoo = YahooFinanceProvider(ticker=lambda _: Listing())
    kwargs = dict(market="global", exchange="LSE", interval="1d", start=date(2025, 11, 25), end=date(2025, 12, 1))
    stock = yahoo.fetch_candles("SHEL.L", **kwargs)
    total_return = yahoo.fetch_candles("SHEL.L", adjustment_mode="total_return", **kwargs)
    assert stock.close.iloc[0] == 50
    assert total_return.close.iloc[0] == 45
    assert pd.isna(stock.volume.iloc[0])
    assert stock.attrs["corporate_actions"]["2025-11-28T00:00:00+00:00"] == {"dividends": .25, "stock_splits": 2}
    quote = yahoo.quote("SHEL.L", "LSE")
    assert quote["currency"] == "GBP"
    assert quote["price"] == 51.23
    assert quote["quote_type"] == "delayed"
    with pytest.raises(ProviderError, match="verify"):
        yahoo.fetch_candles("SHEL.L", **{**kwargs, "exchange": "NASDAQ"})


def test_session_aggregation_detects_shortened_and_missing_source_bars():
    # NYSE opened at 14:30 UTC and closed at 18:00 UTC on this session.
    index = pd.date_range("2025-11-28 14:30Z", periods=4, freq="h")
    candles = pd.DataFrame([[100 + i, 105 + i, 98 + i, 103 + i, 10] for i in range(4)],
                           columns=COLUMNS, index=index)
    complete = aggregate_candles(candles, "global", "NYSE", "1h", "2h")
    assert complete.iloc[0].to_dict() == {"open": 100, "high": 106, "low": 98, "close": 104, "volume": 20}
    assert complete.attrs["close_times"][complete.index[-1].isoformat()] == "2025-11-28T18:00:00+00:00"
    assert complete.attrs["partial_times"] == [complete.index[-1].isoformat()]
    assert complete.attrs["incomplete_times"] == []
    incomplete = aggregate_candles(candles.drop(index[1]), "global", "NYSE", "1h", "2h")
    assert incomplete.attrs["incomplete_times"] == [incomplete.index[0].isoformat()]


def test_stream_updates_cumulative_volume_and_only_persists_confirmed_bars(tmp_path):
    service = MarketService(Settings(database_path=str(tmp_path / "stream.sqlite3"), _env_file=None))
    stream = MarketStream(service.repository.db, service, None)
    now = pd.Timestamp.now(tz="UTC").floor("s")
    opened = now.floor("min") - pd.Timedelta(1, unit="min")
    closed = opened + pd.Timedelta(1, unit="min")
    key = service.key("BTCUSDT", "crypto", "BINANCE", "1m")

    def event(seconds, *, final=False, close="102", volume="15"):
        return {"s": "BTCUSDT", "E": epoch(opened + pd.Timedelta(seconds, unit="s")),
                "k": {"s": "BTCUSDT", "i": "1m", "t": epoch(opened), "T": epoch(closed) - 1, "x": final,
                      "o": "100", "h": "109", "l": "96", "c": close, "v": volume}}

    assert stream.ingest("BTCUSDT", "1m", event(15))
    assert stream.ingest("BTCUSDT", "1m", event(25, close="108", volume="22"))
    stream.ingest("BTCUSDT", "1m", event(20, close="101"))
    assert service.forming(key)["close"] == 108
    assert service.forming(key)["volume"] == 22
    with closing(service.repository.db.connect()) as connection, connection:
        assert connection.execute("SELECT count(*) FROM market_candles").fetchone()[0] == 0
    assert not stream.ingest("BTCUSDT", "1m", event(30, final=True))
    for _ in range(2):
        assert stream.ingest("BTCUSDT", "1m", event(60, final=True, close="107", volume="42"))
    assert service.forming(key) is None
    summary = service.repository.diagnostics()[0]
    assert summary["candle_count"] == summary["revision"] == 1
    assert service.repository.read(summary["id"], 0, 2**62).volume.iloc[0] == 42
    service.close()


def test_watchlist_enqueues_default_series_only_and_retains_removed_history(tmp_path):
    service = MarketService(Settings(database_path=str(tmp_path / "watchlist.sqlite3"), _env_file=None))
    db = service.repository.db
    btc = db.resolve_instrument("BTCUSDT", "crypto", exchange="BINANCE")
    stock = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    for item in (btc, stock):
        db.add_watchlist(WatchlistItem(instrument_id=item.instrument_id))
    queue = AnalyticsPrecompute(db, service)
    expected = 2 * len(DEFAULT_PERSISTENT_INTERVALS)
    assert queue.enqueue_watchlist() == expected
    queue.enqueue_watchlist()
    assert queue.status()["jobs"] == {"QUEUED": expected}
    first = queue._claim()
    assert first["interval"] == "1d"
    assert db.remove_watchlist_instrument(btc.instrument_id)
    assert queue.cancel_watchlist_jobs(btc.instrument_id)
    assert any(series["instrument_id"] == btc.instrument_id for series in service.repository.diagnostics())
    service.close()


def test_ranges_reuse_confirmed_daily_history_and_forming_extremes():
    labels = pd.date_range("2025-01-01", "2026-01-10", freq="D", tz="UTC")
    frame = pd.DataFrame([[100, 105, 95, 100, 10]] * len(labels), index=labels, columns=COLUMNS)
    frame.loc["2025-10-05", "high"] = 120
    frame.attrs.update(data_revision=1, forming_candle={"timestamp": "2026-01-11T00:00:00Z",
                                                        "low": 92, "high": 110, "open": 100, "close": 100})

    class Market:
        key = MarketService.key

        def candles(self, *args, **kwargs):
            return frame, "Binance Spot"

    class Quotes:
        def quote_for(self, instrument):
            return {"price": 100, "quote_time": "2026-01-11T03:00:00Z", "freshness": "live"}

    service = PriceRanges(Market(), Quotes())
    instrument = {"symbol": "BTCUSDT", "market": "crypto", "exchange": "BINANCE", "currency": "USDT"}
    now = pd.Timestamp("2026-01-11T03:00:00Z")
    output = service.get(instrument, now)["ranges"]
    assert output["daily"]["high"] == output["month_to_date"]["high"] == 110
    assert output["trailing_52_weeks"]["high"] == 120
    assert output["trailing_52_weeks"]["absolute_distance_from_high"] == 20
    assert output["trailing_52_weeks"]["percent_below_high"] == pytest.approx(100 / 6)
    assert output["trailing_52_weeks"]["percent_move_to_high"] == 20
    service.get(instrument, now)
    assert service.cache_hits == 1
    assert range_distances(100, 100, 100)["flat"] is True
    assert range_distances(121, 92, 120)["range_position_percent"] > 100


def test_moving_average_rating_neutralizes_only_float_noise():
    next_value = float.fromhex("0x1.0000000000001p+0")
    assert _rating_ma(pd.Series([next_value, 1.001]), pd.Series([1.0, 1.0])).tolist() == [0, -1]


def test_backtest_parameter_changes_and_fixed_windows_reuse_sqlite(tmp_path, monkeypatch):
    from app.main import app
    from conftest import loopback_client

    adapter, requests = _binance_fixture()
    settings = Settings(database_path=str(tmp_path / "backtest.sqlite3"), _env_file=None)
    market = MarketService(settings, binance=adapter)
    monkeypatch.setitem(app.state._state, "market_service", market)
    client = loopback_client(app)
    endpoint = "/api/backtests/trend-breakout"
    current = {"instrument_id": "crypto:BINANCE:BTCUSDT", "days": 240}
    cold = client.post(endpoint, json=current)
    assert cold.status_code == 200, cold.text
    requests_after_cold = len(requests)
    repeated = client.post(endpoint, json=current)
    assert repeated.status_code == 200 and repeated.json()["cache_hit"] is True
    recalculate = client.post(endpoint, json={**current, "initial_capital": 2300})
    assert recalculate.status_code == 200 and recalculate.json()["cache_hit"] is False
    historical_end = (pd.Timestamp.now(tz="UTC").date() - timedelta(days=15)).isoformat()
    historical = client.post(endpoint, json={**current, "evaluation_end": historical_end, "days": 240})
    assert historical.status_code == 200, historical.text
    assert historical.json()["requested_evaluation_end"] == historical_end
    # The fixed window reaches earlier for warm-up. Repeating it needs no additional HTTP requests.
    assert len(requests) == requests_after_cold + 1
    historical_calls = len(requests)
    assert client.post(endpoint, json={**current, "evaluation_end": historical_end}).json()["cache_hit"] is True
    assert len(requests) == historical_calls
    market.close()


def test_provisional_rating_never_enters_confirmed_history(tmp_path, monkeypatch):
    from app.main import app
    from conftest import loopback_client

    adapter, requests = _binance_fixture()
    market = MarketService(Settings(database_path=str(tmp_path / "provisional.sqlite3"), _env_file=None),
                           binance=adapter)
    monkeypatch.setitem(app.state._state, "market_service", market)
    frame, _ = market.candles("BTCUSDT", market="crypto", exchange="BINANCE", days=250, full_history=False)
    series = market.repository.diagnostics()[0]
    before = len(requests)
    client = loopback_client(app)
    params = {"instrument_id": "crypto:BINANCE:BTCUSDT"}
    provisional = client.get("/api/market/provisional-rating", params=params).json()
    assert provisional["status"] == "ready"
    assert provisional["provisional"] is True
    assert provisional["confirmed_candle_count"] == len(frame)
    assert provisional["summary"]["overall"]["available"] > 0
    live = client.get("/api/market/live-candle", params=params).json()
    assert live["forming_candle"] is not None
    assert all(pd.Timestamp(row["expected_close_at"]) > pd.Timestamp(row["timestamp"])
               for row in live["candles"])
    ceiling = frame.index[-12] + pd.Timedelta(12, unit="h")
    historical = client.get("/api/market/candles", params={**params, "days": 20, "end_at": ceiling.isoformat()})
    assert historical.status_code == 200, historical.text
    payload = historical.json()
    assert payload["forming_candle"] is None
    assert payload["candles"] and all(pd.Timestamp(row["expected_close_at"]) <= ceiling for row in payload["candles"])
    assert len(requests) == before
    assert market.repository.diagnostics()[0]["revision"] == series["revision"]
    assert market.repository.diagnostics()[0]["candle_count"] == series["candle_count"]
    market.close()


def test_market_gap_is_recorded_without_filling_the_missing_observations(tmp_path):
    service = MarketService(Settings(database_path=str(tmp_path / "gaps.sqlite3"), _env_file=None))
    key = service.key("BTCUSDT", "crypto", "BINANCE", "1d")
    index = pd.DatetimeIndex(["2025-11-26", "2025-11-28"], tz="UTC")
    frame = pd.DataFrame([[100, 104, 96, 102, 10]] * 2, columns=COLUMNS, index=index)
    frame.attrs["close_times"] = {ts.isoformat(): (ts + pd.Timedelta(1, unit="D")).isoformat() for ts in index}
    record = service.repository.series(key)
    left, right = epoch(index[0]), epoch(index[-1] + pd.Timedelta(2, unit="D"))
    issues = service._coverage_issues(frame, frame, "crypto", "BINANCE", "1d", left, right)
    service.repository.merge(record["id"], frame, source="Binance Spot", coverage=(left, right), issues=issues)
    assert service.repository.quality(record["id"], left, right) == {"missing_observations": 1}
    assert len(service.repository.read(record["id"], left, right)) == 2
    service.close()


def test_worker_repairs_durable_gap_only_after_observation_is_returned(tmp_path, monkeypatch):
    path = tmp_path / "repair.sqlite3"
    service = MarketService(Settings(database_path=str(path), _env_file=None))
    key = service.key("BTCUSDT", "crypto", "BINANCE", "1d")
    now = pd.Timestamp.now(tz="UTC")
    index = pd.date_range(now.floor("D") - pd.Timedelta(3, unit="D"), periods=3, freq="D")
    original = pd.DataFrame([[100, 105, 90, 103, 10]] * 3, columns=COLUMNS, index=index)
    original.attrs["close_times"] = {ts.isoformat(): (ts + pd.Timedelta(1, unit="D")).isoformat() for ts in index}
    series = service.repository.series(key)
    left, right = epoch(index[0]), epoch(now)
    gap = (epoch(index[1]), epoch(index[2]), "missing_observations", 1)
    service.repository.merge(series["id"], original.drop(index[1]), source="Binance Spot",
                             coverage=(left, right), issues=(gap,))
    service.close()
    service = MarketService(Settings(database_path=str(path), _env_file=None))
    assert service.repository.repair_status(series["id"]) == {"pending": 1}
    responses = iter((original.iloc[:0], original.iloc[1:2]))
    monkeypatch.setattr(service.binance, "fetch_candles", lambda *_, **__: next(responses))
    for expected in ({"pending": 1}, {"repaired": 1}):
        with closing(service.repository.db.connect()) as con, con:
            con.execute("UPDATE market_gap_repairs SET retry_at=0")
        _, _ = service.candles("BTCUSDT", market="crypto", exchange="BINANCE", days=3,
                               full_history=False, refresh_latest=True)
        assert service.repository.repair_status(series["id"]) == expected
    assert len(service.repository.read(series["id"], left, right)) == 3
    service.close()


def test_expired_yahoo_gap_is_retired_and_holiday_is_not_missing(tmp_path):
    service = MarketService(Settings(database_path=str(tmp_path / "holiday.sqlite3"), _env_file=None))
    key = service.key("AAPL", "global", "NASDAQ", "5m")
    series = service.repository.series(key)
    labels = pd.DatetimeIndex(["2025-11-26", "2025-11-28"], tz="UTC")
    frame = pd.DataFrame([[100, 105, 90, 103, 10]] * 2, columns=COLUMNS, index=labels)
    left, right = epoch(labels[0]), epoch(labels[-1] + pd.Timedelta(1, unit="D"))
    assert not service._coverage_issues(frame, frame, "global", "NASDAQ", "1d", left, right,
                                         pd.Timestamp("2025-11-29T00:00:00Z"))
    service.repository.merge(series["id"], frame.iloc[:0], source="Yahoo Finance", coverage=(left, right),
                             issues=((left, left + 300_000, "missing_observations", 1),))
    # Use a gap outside the represented rows so the ingest cannot repair it immediately.
    with closing(service.repository.db.connect()) as con, con:
        con.execute("UPDATE market_gap_repairs SET status='pending'")
    assert not service.repository.due_repairs(series["id"], left, right, right + 200_000, left + 300_000)
    assert service.repository.repair_status(series["id"]) == {"unavailable": 1}
    service.close()


def test_range_coverage_distinguishes_open_delay_and_missing_closed_session():
    frame = pd.DataFrame([[100, 105, 95, 101, 10]], columns=COLUMNS,
                         index=pd.DatetimeIndex(["2026-11-23"], tz="UTC"))
    frame.attrs["data_revision"] = 1
    class RangeMarket:
        key = MarketService.key

        def candles(self, *args, **kwargs):
            return frame, "Yahoo Finance"

    market = RangeMarket()
    ranges = PriceRanges(market, SimpleNamespace(quote_for=lambda _: {"price": 103}))
    instrument = {"symbol": "AAPL", "market": "global", "exchange": "NASDAQ", "currency": "USD"}
    opened = ranges.get(instrument, pd.Timestamp("2026-11-24T14:35Z"))["ranges"]
    assert opened["daily"]["coverage_status"] == "pending" and opened["daily"]["missing_sessions"] == 0
    cooling = ranges.get(instrument, pd.Timestamp("2026-11-24T21:05Z"))["ranges"]
    assert cooling["daily"]["awaiting_confirmation"]
    missing = ranges.get(instrument, pd.Timestamp("2026-11-24T21:30Z"))["ranges"]
    assert missing["daily"]["missing_sessions"] == 1
    assert missing["month_to_date"]["coverage_status"] == "partial"
    assert missing["year_to_date"]["coverage_status"] == "partial"


def test_api_lifespan_starts_the_watchlist_worker_without_chart_requests(tmp_path, monkeypatch):
    from app import main
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    settings = Settings(database_path=str(tmp_path / "startup.sqlite3"), _env_file=None,
                        market_stream_enabled=False, backup_on_startup=False, backup_on_shutdown=False,
                        analytics_snapshot_retention_enabled=False)
    monkeypatch.setattr(main, "settings", settings)
    adapter, _ = _binance_fixture()
    market = MarketService(settings, binance=adapter)
    db = market.repository.db
    instrument = db.resolve_instrument("BTCUSDT", "crypto", exchange="BINANCE")
    db.add_watchlist(WatchlistItem(instrument_id=instrument.instrument_id))
    queue = AnalyticsPrecompute(db, market)
    api = FastAPI(lifespan=main.lifespan)
    api.state.db = db
    api.state.market_service = market
    api.state.analytics_precompute = queue
    api.state.market_stream = SimpleNamespace(stop=lambda: None)
    api.state.news_service = SimpleNamespace(start=lambda: None, close=lambda: None)
    api.state.quote_service = SimpleNamespace(shutdown=lambda: None)
    with TestClient(api):
        status = queue.status()
        assert status["scheduler_running"]
        assert sum(status["jobs"].values()) == len(DEFAULT_PERSISTENT_INTERVALS)
        assert len(market.repository.diagnostics()) == len(DEFAULT_PERSISTENT_INTERVALS)
    assert not queue.status()["scheduler_running"]


def test_yahoo_split_revision_refreshes_older_daily_prices_without_double_adjusting(tmp_path, monkeypatch):
    from app.core.sessions import regular_session_schedule
    from app.providers.yahoo_finance import yahoo_close_times

    settings = Settings(database_path=str(tmp_path / "split.sqlite3"), _env_file=None)
    service = MarketService(settings)
    now = pd.Timestamp.now(tz="UTC")
    schedule = regular_session_schedule("global", "NASDAQ")
    index = schedule.loc[(now - pd.Timedelta(40, unit="D")).date():(now - pd.Timedelta(1, unit="D")).date()]
    labels = index.index.tz_localize("UTC")
    split_session = labels[-1]
    split = False
    requests = []

    def fetch(symbol, **kwargs):
        requests.append(kwargs)
        selected = labels[(labels >= kwargs["start"]) & (labels < kwargs["end"])]
        price = 50 if split else 100
        frame = pd.DataFrame([[price, price + 1, price - 1, price, 50]] * len(selected),
                             index=selected, columns=COLUMNS)
        closed, partial = yahoo_close_times(frame.index, "global", "NASDAQ", "1d")
        actions = {split_session.isoformat(): {"stock_splits": 2}} if split and split_session in selected else {}
        frame.attrs.update(close_times=closed, partial_times=partial, corporate_actions=actions,
                           observed_at=now.isoformat())
        return frame

    monkeypatch.setattr(service.yahoo, "fetch_candles", fetch)
    kwargs = {"market": "global", "exchange": "NASDAQ", "days": 30, "full_history": False}
    before, _ = service.candles("AAPL", **kwargs)
    assert before.close.iloc[0] == 100
    split = True
    with closing(service.repository.db.connect()) as connection, connection:
        connection.execute(
            """UPDATE market_series SET last_success='2000-01-01T00:00:00+00:00',
               availability_start=NULL""",
        )
        series = service.repository.diagnostics()[0]
        # Simulate the scheduled tail overlap beginning immediately before the split session.
        connection.execute("UPDATE market_coverage SET end=? WHERE series_id=?",
                           (epoch(split_session) + 60_000, series["id"]))
    after, _ = service.candles("AAPL", refresh_latest=True, **kwargs)
    assert [call["start"] for call in requests][1] > before.index[0]
    assert requests[-1]["start"] == before.index[0]
    assert len(requests) == 3
    assert after.close.eq(50).all()
    assert after.attrs["data_revision"] > before.attrs["data_revision"]
    assert after.attrs["action_basis_revision"] > before.attrs["action_basis_revision"]
    assert after.attrs["price_basis_status"] == "verified"
    service.close()


def test_intraday_split_hides_expired_prices_in_native_and_derived_series(tmp_path, monkeypatch):
    from app.core.sessions import regular_session_schedule

    service = MarketService(Settings(database_path=str(tmp_path / "intraday-basis.sqlite3"), _env_file=None))
    repo = service.repository
    now = pd.Timestamp.now(tz="UTC")
    schedule = regular_session_schedule("global", "NASDAQ")
    recent_session = schedule[schedule.close < now - pd.Timedelta(1, unit="h")].iloc[-1]
    old_open = recent_session.open - pd.Timedelta(100, unit="D")
    old = pd.DataFrame([[100, 103, 99, 102, 10]], columns=COLUMNS, index=pd.DatetimeIndex([old_open]))
    old.attrs["close_times"] = {old_open.isoformat(): (old_open + pd.Timedelta(45, unit="min")).isoformat()}
    keys = [service.key("AAPL", "global", "NASDAQ", interval) for interval in ("15m", "45m")]
    for key in keys:
        row = repo.series(key)
        repo.merge(row["id"], old, source="Yahoo Finance", coverage=(epoch(old_open), epoch(now)))
    repo.record_actions(keys[0].instrument_id, {recent_session.open.isoformat(): {"stock_splits": 2}},
                        "America/New_York", False)
    assert service.dataset_identity(keys[1])["price_basis_status"] == "pending"

    index = pd.date_range(recent_session.open, periods=6, freq="15min")
    new = pd.DataFrame([[50, 52, 49, 51, 10]] * 6, columns=COLUMNS, index=index)
    new.attrs.update(observed_at=now.isoformat(),
                     close_times={ts.isoformat(): (ts + pd.Timedelta(15, unit="min")).isoformat() for ts in index})
    monkeypatch.setattr(service.yahoo, "fetch_candles", lambda *_, **__: new.copy())
    derived, _ = service.candles("AAPL", market="global", exchange="NASDAQ", interval="45m", days=60,
                                 full_history=False, refresh_latest=True)
    assert len(derived) == 2 and derived.close.eq(51).all()
    assert derived.attrs["price_basis_status"] == "incomplete"
    for key in keys:
        row = repo.series(key)
        assert repo.bounds(row["id"])[0] == epoch(old_open)
        assert old_open not in repo.read(row["id"], epoch(old_open), epoch(now)).index
        assert service.dataset_identity(key)["action_basis_revision"] == derived.attrs["action_basis_revision"]
    service.close()


def test_explicit_history_extension_persists_one_target_without_downloading_in_the_request(tmp_path, monkeypatch):
    from app.main import app
    from conftest import loopback_client

    adapter, requests = _binance_fixture()
    market = MarketService(Settings(database_path=str(tmp_path / "history-target.sqlite3"), _env_file=None),
                           binance=adapter)
    db = market.repository.db
    engine = AnalyticsPrecompute(db, market)
    monkeypatch.setitem(app.state._state, "market_service", market)
    monkeypatch.setitem(app.state._state, "analytics_precompute", engine)
    client = loopback_client(app)
    params = {"instrument_id": "crypto:BINANCE:BTCUSDT", "interval": "1m", "days": 45}
    first = client.post("/api/market/synchronization", params=params)
    second = client.post("/api/market/synchronization", params={**params, "days": 91})
    assert first.status_code == second.status_code == 200
    assert first.json()["job_id"] == second.json()["job_id"]
    assert engine.status()["jobs"] == {"QUEUED": 1}
    series = market.repository.series(market.key("BTCUSDT", "crypto", "BINANCE", "1m"))
    assert market.repository.requested_history(series["id"]) == 91
    assert not requests
    market.close()


def test_refresh_windows_merge_overlaps_and_touching_repairs_without_bridging_gaps():
    from app.services.market import _merge_windows

    windows = [(40, 45), (5, 10), (8, 15), (10, 12), (15, 20), (40, 45)]
    assert _merge_windows(windows) == [(5, 20), (40, 45)]
    assert _merge_windows([]) == []


def test_stream_45m_requires_three_closed_source_bars(tmp_path):
    service = MarketService(Settings(database_path=str(tmp_path / "aggregate.sqlite3"), _env_file=None))
    try:
        stream = MarketStream(service.repository.db, service, None)
        stream.retain_view("chart", {"symbol": "BTCUSDT"}, "45m")
        key = service.key("BTCUSDT", "crypto", "BINANCE", "45m")
        series = service.repository.series(key)
        bucket = pd.Timestamp("2025-01-01T00:00:00Z")
        for index in range(3):
            opened = bucket + pd.Timedelta(15 * index, unit="min")
            closed = opened + pd.Timedelta(15, unit="min")
            bar = {"s": "BTCUSDT", "i": "15m", "t": epoch(opened), "T": epoch(closed) - 1,
                   "o": "100", "h": "109", "l": "96", "c": str(100 + index), "v": "10"}
            for final in (False, True):
                event = {"s": "BTCUSDT", "E": epoch(closed if final else opened), "k": {**bar, "x": final}}
                assert stream.ingest("BTCUSDT", "15m", event)
                stored = service.repository.read(series["id"], 0, 2**62)
                if not final or index < 2:
                    assert stored.empty
                else:
                    assert list(stored.index) == [bucket]
                    assert stored.iloc[0]["volume"] == 30 and stored.iloc[0]["close"] == 102
                    assert service.forming(key) is None
    finally:
        service.close()
