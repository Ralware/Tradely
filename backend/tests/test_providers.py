import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime

import pandas as pd
import pytest
from app.core.config import Settings
from app.core.instruments import TRADINGVIEW_PROVIDER
from app.providers.base import ProviderError, normalize_candles
from app.providers.tradingview import TradingViewArchiveSettings, TradingViewProvider
from app.services.market import MarketService


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self):
        return self._payload


def candle_row(timestamp, close=104.0, volume=1000):
    return {
        "time": int(pd.Timestamp(timestamp).timestamp()),
        "open": close - 4,
        "high": close + 1,
        "low": close - 5,
        "close": close,
        "volume": volume,
    }


def test_tradingview_candle_adapter_uses_exchange_symbol_and_split_adjustment(monkeypatch):
    captured = {}

    def fake_get(self, url, params=None, timeout=None):
        captured["url"] = url
        captured["params"] = params
        captured["timeout"] = timeout
        return FakeResponse({"candles": [candle_row("2026-11-10T00:00:00Z")]})

    monkeypatch.setattr("app.providers.tradingview.httpx.Client.get", fake_get)
    provider = TradingViewProvider(TradingViewArchiveSettings(_env_file=None))
    frame = provider.fetch_candles(
        "RELIANCE", market="india", exchange="NSE", interval="1d",
        start=date(2026, 1, 1), end=date(2026, 11, 10),
    )

    assert captured["url"].endswith("/candles")
    assert captured["params"]["symbol"] == "NSE:RELIANCE"
    assert captured["params"]["timeframe"] == "D"
    assert captured["params"]["adjustment"] == "splits"
    assert captured["params"]["from"] == int(pd.Timestamp("2026-01-01", tz="UTC").timestamp())
    assert captured["params"]["to"] == int(pd.Timestamp("2026-11-11", tz="UTC").timestamp()) - 1
    assert "count" not in captured["params"]
    assert frame.iloc[-1]["close"] == 104.0
    assert frame.attrs["is_adjusted"] is None
    assert frame.attrs["adjustment_status"] == "unknown"
    assert frame.attrs["provider_symbol"] == "NSE:RELIANCE"
    assert frame.attrs["source"] == TRADINGVIEW_PROVIDER


def test_tradingview_keeps_forming_intraday_bar_for_chart_without_adding_it_to_completed_bars(monkeypatch):
    current_hour = pd.Timestamp.now(tz="UTC").floor("h")
    completed_hour = current_hour - pd.Timedelta(hours=1)
    rows = [
        candle_row(completed_hour, close=100.0),
        candle_row(current_hour, close=101.0),
    ]

    def fake_get(self, _url, params=None, timeout=None):
        return FakeResponse({"candles": rows})

    monkeypatch.setattr("app.providers.tradingview.httpx.Client.get", fake_get)
    frame = TradingViewProvider(TradingViewArchiveSettings(_env_file=None)).fetch_candles(
        "BTCUSDT", market="crypto", exchange="BINANCE", interval="1h",
        start=current_hour.date(), end=current_hour.date(),
    )

    assert len(frame) == 1
    assert frame.index[-1] == completed_hour
    assert frame.attrs["forming_bar_excluded"] is True
    assert frame.attrs["forming_candle"]["timestamp"] == current_hour.isoformat()
    assert frame.attrs["forming_candle"]["close"] == 101.0


def test_tradingview_candle_adapter_bounds_history_request_when_no_range(monkeypatch):
    captured = {}

    def fake_get(self, url, params=None, timeout=None):
        captured["params"] = params
        return FakeResponse({"candles": [candle_row("2026-11-10T00:00:00Z")]})

    monkeypatch.setattr("app.providers.tradingview.httpx.Client.get", fake_get)
    frame = TradingViewProvider(
        TradingViewArchiveSettings(_env_file=None, tradingview_history_max_bars=20_000)
    ).fetch_candles(
        "AAPL", market="global", exchange="NASDAQ", interval="1d",
        start=None, end=None,
    )

    # The bridge pages in 5,000-bar batches; an unbounded count would run into
    # the request timeout, so the configured ceiling is always sent.
    assert captured["params"]["count"] == 20_000
    assert captured["params"]["maxCount"] == 20_000
    assert "from" not in captured["params"]
    assert "to" not in captured["params"]
    assert len(frame) == 1
    assert frame.attrs["history_truncated"] is False


def test_tradingview_candle_adapter_can_bypass_bridge_cache(monkeypatch):
    captured = {}

    def fake_get(self, _url, params=None, timeout=None):
        captured["params"] = params
        return FakeResponse({"candles": [candle_row("2026-11-10T00:00:00Z")]})

    monkeypatch.setattr("app.providers.tradingview.httpx.Client.get", fake_get)
    TradingViewProvider(TradingViewArchiveSettings(_env_file=None)).fetch_candles(
        "BTCUSDT", market="crypto", exchange="BINANCE", interval="4h",
        start=date(2026, 11, 1), end=date(2026, 11, 10), bypass_cache=True,
    )
    assert captured["params"]["bypass_cache"] == "true"


def test_tradingview_reports_truncation_when_provider_returns_a_full_batch(monkeypatch):
    rows = [
        candle_row(pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(days=offset))
        for offset in range(5)
    ]
    monkeypatch.setattr(
        "app.providers.tradingview.httpx.Client.get",
        lambda *a, **k: FakeResponse({"candles": rows}),
    )
    frame = TradingViewProvider(
        TradingViewArchiveSettings(_env_file=None, tradingview_history_max_bars=5)
    ).fetch_candles(
        "AAPL", market="global", exchange="NASDAQ", interval="1d",
        start=None, end=None,
    )
    assert frame.attrs["history_truncated"] is True
    assert frame.attrs["provider_rows"] == 5
    assert frame.attrs["requested_bars"] == 5


def test_price_metadata_translates_pricescale_to_display_precision():
    from app.providers.tradingview import price_metadata_from_symbol_info

    metadata = price_metadata_from_symbol_info(
        {"pricescale": 10000, "minmov": 5, "currency_code": "usd"}
    )
    assert metadata["price_precision"] == 4
    assert metadata["min_move"] == pytest.approx(0.0005)
    assert metadata["price_currency"] == "USD"
    assert price_metadata_from_symbol_info(None) == {}
    assert price_metadata_from_symbol_info({"pricescale": 0}) == {}


def test_tradingview_retries_rate_limited_requests(monkeypatch):
    calls = []

    def fake_get(self, url, params=None, timeout=None):
        calls.append(1)
        if len(calls) == 1:
            return FakeResponse({"error": "rate limited"}, status_code=429)
        return FakeResponse({"candles": [candle_row("2026-11-10T00:00:00Z")]})

    monkeypatch.setattr("app.providers.tradingview.httpx.Client.get", fake_get)
    monkeypatch.setattr("app.providers.tradingview.time.sleep", lambda *_: None)
    frame = TradingViewProvider(
        TradingViewArchiveSettings(
            _env_file=None,
            tradingview_request_retries=2,
            tradingview_retry_backoff_seconds=0,
        )
    ).fetch_candles(
        "AAPL", market="global", exchange="NASDAQ", interval="1d",
        start=None, end=None,
    )
    assert len(calls) == 2
    assert len(frame) == 1


def test_tradingview_rejects_unsupported_interval():
    provider = TradingViewProvider(TradingViewArchiveSettings(_env_file=None))
    with pytest.raises(ProviderError, match="Unsupported TradingView interval"):
        provider.fetch_candles(
            "AAPL", market="global", exchange="NASDAQ", interval="2d",
            start=None, end=None,
        )


def test_tradingview_requires_an_exchange():
    provider = TradingViewProvider(TradingViewArchiveSettings(_env_file=None))
    with pytest.raises(ProviderError, match="exchange-qualified"):
        provider.fetch_candles(
            "AAPL", market="global", exchange=None, interval="1d",
            start=None, end=None,
        )


def test_normalize_candles_keeps_the_full_requested_range():
    index = pd.date_range("2026-01-01", periods=2600, freq="min", tz="UTC")
    frame = pd.DataFrame({
        "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 10.0,
    }, index=index)
    normalized = normalize_candles(frame)
    assert len(normalized) == len(frame)
    assert normalized.index[0] == frame.index[0]
    assert normalized.index[-1] == frame.index[-1]


def test_tradingview_drops_the_still_forming_final_candle(monkeypatch):
    now = pd.Timestamp.now(tz="UTC").floor("min")
    rows = [
        candle_row(now - pd.Timedelta(minutes=2), close=100.0),
        candle_row(now - pd.Timedelta(minutes=1), close=101.0),
        candle_row(now, close=999.0),
    ]
    monkeypatch.setattr(
        "app.providers.tradingview.httpx.Client.get",
        lambda *a, **k: FakeResponse({"candles": rows}),
    )
    today = datetime.now(UTC).date()
    frame = TradingViewProvider(TradingViewArchiveSettings(_env_file=None)).fetch_candles(
        "BTCUSDT", market="crypto", exchange="BINANCE", interval="1m",
        start=today, end=today,
    )
    assert len(frame) == 2
    assert frame.iloc[-1]["close"] == 101.0


def test_tradingview_bridge_http_error_is_actionable(monkeypatch):
    monkeypatch.setattr(
        "app.providers.tradingview.httpx.Client.get",
        lambda *a, **k: FakeResponse({"error": {"message": "symbol not found"}}, status_code=404),
    )
    with pytest.raises(ProviderError, match="HTTP 404: symbol not found"):
        TradingViewProvider(TradingViewArchiveSettings(_env_file=None)).symbol_info("NASDAQ:MISSING")


def test_tradingview_symbol_metadata_and_search(monkeypatch):
    def fake_get(self, url, params=None, timeout=None):
        if url.endswith("/symbol"):
            assert params == {"symbol": "NSE:RELIANCE"}
            return FakeResponse({"info": {"pricescale": 100, "minmov": 1, "currency_code": "INR"}})
        if url.endswith("/search"):
            assert params == {"q": "RELIANCE", "limit": 5}
            return FakeResponse({"results": [{"symbol": "RELIANCE", "exchange": "NSE"}]})
        raise AssertionError(url)

    monkeypatch.setattr("app.providers.tradingview.httpx.Client.get", fake_get)
    provider = TradingViewProvider(TradingViewArchiveSettings(_env_file=None))
    info = provider.symbol_info("NSE:RELIANCE")
    results = provider.search("RELIANCE", limit=5)
    assert info["pricescale"] == 100
    assert results[0]["exchange"] == "NSE"


def _closed(frame):
    from app.providers.base import normalize_candles

    result = normalize_candles(frame)
    result.attrs["close_times"] = {
        ts.isoformat(): (ts + pd.Timedelta(hours=20)).isoformat() for ts in result.index
    }
    return result


def test_market_cache_normalizes_identity_and_returns_copies(monkeypatch, tmp_path):
    service = MarketService(Settings(database_path=str(tmp_path / "market.sqlite3"), _env_file=None))
    calls = []
    index = pd.to_datetime(["2025-01-02", "2025-01-01", "2025-01-02"], utc=True)
    source_frame = pd.DataFrame({
        "open": [2, 1, 3], "high": [3, 2, 4], "low": [1, 0.5, 2],
        "close": [2, 1, 3], "volume": [20, 10, 30],
    }, index=index)
    source_frame.attrs["is_adjusted"] = True

    def fetch(*args, **kwargs):
        calls.append(kwargs)
        return _closed(source_frame)

    monkeypatch.setattr(service.yahoo, "fetch_candles", fetch)
    first, source = service.candles("AAPL", market="global", exchange="NASDAQ")
    first.iloc[0, first.columns.get_loc("close")] = -1
    second, _ = service.candles(
        "aapl", market="global", exchange="nasdaq", provider="yahoo_finance"
    )
    assert len(calls) == 1
    assert source == "Yahoo Finance"
    assert second.index.is_monotonic_increasing
    assert not second.index.has_duplicates
    assert second.iloc[-1]["close"] == 3
    assert second.iloc[0]["close"] == 1
    assert second.attrs["is_adjusted"] is True


def test_explicit_unknown_adjustment_status_overrides_legacy_true_boolean():
    from app.providers.base import get_adjustment_status

    frame = pd.DataFrame({"close": [1.0]})
    frame.attrs.update({"adjustment_status": "unknown", "is_adjusted": True})
    assert get_adjustment_status(frame) == "unknown"


def test_market_cache_deduplicates_concurrent_provider_requests(monkeypatch, tmp_path):
    service = MarketService(Settings(database_path=str(tmp_path / "market.sqlite3"), _env_file=None))
    entered = threading.Event()
    release = threading.Event()
    calls = []
    index = pd.date_range("2025-01-01", periods=1, tz="UTC")
    frame = pd.DataFrame({
        "open": [1], "high": [2], "low": [0.5], "close": [1.5], "volume": [10],
    }, index=index)

    def fetch(*args, **kwargs):
        calls.append(1)
        entered.set()
        release.wait(timeout=2)
        return _closed(frame)

    monkeypatch.setattr(service.yahoo, "fetch_candles", fetch)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(service.candles, "AAPL", market="global")
        assert entered.wait(timeout=2)
        second = pool.submit(service.candles, "AAPL", market="global")
        time.sleep(0.05)
        release.set()
        assert len(first.result(timeout=2)[0]) == 1
        assert len(second.result(timeout=2)[0]) == 1
    assert len(calls) == 1


def test_market_cache_refreshes_only_the_tail_and_reports_metrics(monkeypatch, tmp_path):
    service = MarketService(Settings(database_path=str(tmp_path / "market.sqlite3"), _env_file=None))
    index = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("D") - pd.Timedelta(days=2), periods=3, tz="UTC")
    base = pd.DataFrame({
        "open": [1, 2, 3], "high": [2, 3, 4], "low": [0.5, 1, 2],
        "close": [1.5, 2.5, 3.5], "volume": [10, 20, 30],
    }, index=index)
    tail_index = pd.date_range(index[-1], periods=2, tz="UTC")
    tail = pd.DataFrame({
        "open": [3, 4], "high": [4, 5], "low": [2, 3],
        "close": [3.5, 4.5], "volume": [30, 40],
    }, index=tail_index)
    calls = []

    def fetch(*args, **kwargs):
        calls.append(kwargs)
        return _closed(base if len(calls) == 1 else tail)

    monkeypatch.setattr(service.yahoo, "fetch_candles", fetch)

    first, _ = service.candles(
        "AAPL", market="global", exchange="NASDAQ", interval="1d", full_history=False,
    )
    with service.repository.db.connect() as connection:
        connection.execute("UPDATE market_series SET last_success='2020-01-01T00:00:00+00:00'")
    second, _ = service.candles(
        "AAPL", market="global", exchange="NASDAQ", interval="1d", full_history=False,
    )

    assert len(first) == 3
    assert len(calls) == 2
    assert calls[1]["start"] is not None
    assert calls[1]["start"] > calls[0]["start"]
    assert len(second) == 4
    assert second.index.is_monotonic_increasing
    assert not second.index.has_duplicates
    metrics = service.metrics()
    assert metrics["candles"]["historical_downloads"] == 1
    assert metrics["candles"]["incremental_refreshes"] == 1


def test_market_memory_evicts_range_reads_without_deleting_history(tmp_path):
    from app.core.candle_repository import epoch

    service = MarketService(Settings(database_path=str(tmp_path / "eviction.sqlite3"), _env_file=None))
    key = service.key("AAPL", "global", "NASDAQ", "1d")
    series = service.repository.series(key)
    index = pd.date_range("2025-01-01", periods=2, tz="UTC")
    frame = _closed(pd.DataFrame({
        "open": [1, 2], "high": [2, 3], "low": [0.5, 1], "close": [1, 2], "volume": [10, 20],
    }, index=index))
    service.repository.merge(series["id"], frame, source="Yahoo Finance")
    series = service.repository.series(key)
    first = epoch(index[0])
    for offset in range(65):
        assert len(service._read(series, first - offset * 1000)) == 2
    assert service.metrics()["candles"]["memory_evictions"] == 1
    assert service.repository.diagnostics()[0]["candle_count"] == 2
    service.close()


def test_market_service_rejects_removed_provider_names(tmp_path):
    service = MarketService(Settings(database_path=str(tmp_path / "market.sqlite3"), _env_file=None))
    with pytest.raises(ValueError, match="use yahoo_finance or auto"):
        service.candles("RELIANCE", market="india", provider="yahoo")


def test_market_service_quote_dispatches_exact_yahoo_symbol(monkeypatch, tmp_path):
    service = MarketService(Settings(database_path=str(tmp_path / "market.sqlite3"), _env_file=None))
    monkeypatch.setattr(service.yahoo, "quote", lambda symbol, venue: {"symbol": symbol, "exchange": venue})
    assert service.quote({"symbol": "RELIANCE", "market": "india", "exchange": "NSE"}) == {
        "symbol": "RELIANCE.NS", "exchange": "NSE",
    }


@pytest.mark.parametrize("interval,start,before,after", [
    ("1wk", "2024-01-01", "2024-01-07T23:59Z", "2024-01-08T00:00Z"),
    ("1mo", "2024-01-01", "2024-01-31T23:59Z", "2024-02-01T00:00Z"),
])
def test_crypto_finality_uses_continuous_utc_sessions(interval, start, before, after):
    from app.providers.tradingview import _drop_incomplete_final_bar

    frame = pd.DataFrame({"close": [100.]}, index=[pd.Timestamp(start, tz="UTC")])
    assert _drop_incomplete_final_bar(frame, interval, "crypto", now=pd.Timestamp(before)).empty
    assert len(_drop_incomplete_final_bar(frame, interval, "crypto", now=pd.Timestamp(after))) == 1


def test_repository_correction_changes_only_the_observation_revision(tmp_path):
    from app.core.candle_repository import epoch

    service = MarketService(Settings(database_path=str(tmp_path / "revision.sqlite3"), _env_file=None))
    identity = service.key("AAPL", "global", "NASDAQ", "1d")
    repo = service.repository
    series = repo.series(identity)
    index = pd.date_range("2025-01-01", periods=2, tz="UTC")
    frame = _closed(pd.DataFrame({
        "open": [10, 10], "high": [15, 15], "low": [9, 9], "close": [11, 12], "volume": [100, 120],
    }, index=index))
    left = epoch(index[0])
    right = epoch(index[-1] + pd.Timedelta(days=2))
    for _ in range(2):
        repo.merge(series["id"], frame, source="Yahoo Finance", coverage=(left, right))
    assert repo.series(identity)["revision"] == 1
    corrected = frame.tail(1).copy()
    corrected.loc[index[-1], "close"] = 14
    repo.merge(series["id"], corrected, source="Yahoo Finance")
    assert repo.series(identity)["revision"] == 2
    assert repo.read(series["id"], left, right).close.tolist() == [11, 14]
    service.close()


def test_repository_failure_does_not_mutate_prior_revision_or_coverage(tmp_path):
    from app.core.candle_repository import epoch

    service = MarketService(Settings(database_path=str(tmp_path / "failure.sqlite3"), _env_file=None))
    identity = service.key("BTCUSDT", "crypto", "BINANCE", "1d")
    repo = service.repository
    series = repo.series(identity)
    index = pd.date_range("2025-01-01", periods=1, tz="UTC")
    left, right = epoch(index[0]), epoch(index[0] + pd.Timedelta(days=2))
    frame = _closed(pd.DataFrame({"open": [1], "high": [1], "low": [1], "close": [1], "volume": [10]}, index=index))
    repo.merge(series["id"], frame, source="Binance Spot", coverage=(left, right))
    prior = repo.series(identity)
    repo.attempt(series["id"], right, right + 1000, "provider down")
    state = repo.series(identity)
    assert state["last_error"] == "provider down"
    assert state["last_success"] == prior["last_success"]
    assert state["revision"] == prior["revision"]
    assert repo.coverage(series["id"]) == [(left, right)]
    assert len(repo.read(series["id"], left, right)) == 1
    service.close()
