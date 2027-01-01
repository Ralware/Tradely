import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pandas as pd
import pytest
from app.core.candle_finality import drop_incomplete_final_bar
from app.core.config import Settings
from app.providers.base import get_adjustment_status, normalize_candles
from app.services.market import MarketService


def _closed(frame):
    result = normalize_candles(frame)
    result.attrs["close_times"] = {
        ts.isoformat(): (ts + pd.Timedelta(20, unit="h")).isoformat() for ts in result.index
    }
    return result


def test_normalize_candles_keeps_the_full_requested_range():
    index = pd.date_range("2026-01-01", periods=2600, freq="min", tz="UTC")
    frame = pd.DataFrame({
        "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 10.0,
    }, index=index)
    normalized = normalize_candles(frame)
    assert len(normalized) == len(frame)
    assert normalized.index[0] == frame.index[0]
    assert normalized.index[-1] == frame.index[-1]


def test_normalize_candles_drops_invalid_rows_and_duplicates():
    index = pd.to_datetime(["2026-01-02", "2026-01-01", "2026-01-02"], utc=True)
    frame = pd.DataFrame({
        "open": [2.0, 1.0, 3.0],
        "high": [3.0, 2.0, 4.0],
        "low": [1.0, 0.5, 2.0],
        "close": [2.0, 1.0, 3.0],
        "volume": [20.0, 10.0, 30.0],
    }, index=index)
    normalized = normalize_candles(frame)
    assert normalized.index.is_monotonic_increasing
    assert not normalized.index.has_duplicates
    assert normalized.index.tolist() == [index[1]]
    assert normalized.attrs["invalid_rows"] == 1
    assert normalized.attrs["duplicate_rows"] == 1


def test_market_cache_normalizes_identity_and_returns_copies(monkeypatch, tmp_path):
    service = MarketService(Settings(database_path=str(tmp_path / "market.sqlite3"), _env_file=None))
    calls = []
    index = pd.to_datetime(["2025-01-02", "2025-01-01", "2025-01-02"], utc=True)
    source_frame = pd.DataFrame({
        "open": [2, 1, 3], "high": [3, 2, 4], "low": [1, 0.5, 2],
        "close": [2, 1, 3], "volume": [20, 10, 30],
    }, index=index)
    # Identical rows at a page boundary are safe to deduplicate.
    source_frame.iloc[0] = source_frame.iloc[2]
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
    index = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("D") - pd.Timedelta(2, unit="D"), periods=3, tz="UTC")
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
    with closing(service.repository.db.connect()) as connection, connection:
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
    frame = pd.DataFrame({"close": [100.]}, index=[pd.Timestamp(start, tz="UTC")])
    assert drop_incomplete_final_bar(frame, interval, "crypto", now=pd.Timestamp(before)).empty
    assert len(drop_incomplete_final_bar(frame, interval, "crypto", now=pd.Timestamp(after))) == 1


@pytest.mark.parametrize("interval,start,before,after", [
    ("1m", "2026-01-01T10:00Z", "2026-01-01T10:00:59Z", "2026-01-01T10:01:00Z"),
    ("1h", "2026-01-01T10:00Z", "2026-01-01T10:59:59Z", "2026-01-01T11:00:00Z"),
    ("1d", "2026-01-01T00:00Z", "2026-01-01T23:59:59Z", "2026-01-02T00:00:00Z"),
])
def test_intraday_finality_uses_the_interval_boundary(interval, start, before, after):
    frame = pd.DataFrame({"close": [100.]}, index=[pd.Timestamp(start, tz="UTC")])
    assert drop_incomplete_final_bar(frame, interval, "crypto", now=pd.Timestamp(before)).empty
    assert len(drop_incomplete_final_bar(frame, interval, "crypto", now=pd.Timestamp(after))) == 1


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
    right = epoch(index[-1] + pd.Timedelta(2, unit="D"))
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
    left, right = epoch(index[0]), epoch(index[0] + pd.Timedelta(2, unit="D"))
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
