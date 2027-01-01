from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import numpy as np
import pandas as pd
import pytest
from app.core.config import Settings
from app.core.database import Database
from app.core.models import WatchlistItem
from app.services.analytics_precompute import AnalyticsPrecompute
from app.services.snapshot_codec import decode_snapshot, encode_snapshot


class NoMarketCalls:
    def candles(self, *args, **kwargs):
        raise AssertionError("Queue-only tests must not call a market provider")


class FrameMarket:
    def __init__(self, frame):
        self.frame = frame
        self.kwargs = None
        self.calls = 0

    def candles(self, *args, **kwargs):
        self.calls += 1
        self.kwargs = kwargs
        return self.frame.copy(), "Mock provider"


def test_migration_creates_additive_analytics_tables(tmp_path):
    db = Database(tmp_path / "tradely.sqlite3")
    with closing(db.connect()) as connection, connection:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        indexes = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        version = connection.execute("PRAGMA user_version").fetchone()[0]
    assert {"market_bars", "market_analytics_snapshots", "analytics_jobs"} <= tables
    assert "idx_analytics_latest" in indexes
    assert version >= 4
    assert db.get_watchlist() == []


def test_job_enqueue_is_idempotent_for_an_active_identity(tmp_path):
    engine = AnalyticsPrecompute(Database(tmp_path / "queue.sqlite3"), NoMarketCalls())
    first = engine.enqueue("global:NASDAQ:MSFT", "1d", job_type="INITIAL_COMPUTATION")
    second = engine.enqueue("global:NASDAQ:MSFT", "1d", job_type="INITIAL_COMPUTATION")
    assert first == second
    with closing(engine.db.connect()) as connection, connection:
        assert connection.execute("SELECT COUNT(*) FROM analytics_jobs").fetchone()[0] == 1


def test_active_jobs_deduplicate_across_job_types(tmp_path):
    engine = AnalyticsPrecompute(Database(tmp_path / "cross-type.sqlite3"), NoMarketCalls())
    first = engine.enqueue("global:NASDAQ:MSFT", "1d", job_type="WATCHLIST_PREFETCH")
    second = engine.enqueue("global:NASDAQ:MSFT", "1d", job_type="FULL_REFRESH")
    assert first == second
    with closing(engine.db.connect()) as connection, connection:
        assert connection.execute("SELECT COUNT(*) FROM analytics_jobs").fetchone()[0] == 1


def test_explicit_refresh_promotes_an_active_prefetch_without_duplicating_it(tmp_path):
    engine = AnalyticsPrecompute(Database(tmp_path / "promote.sqlite3"), NoMarketCalls())
    first = engine.enqueue("global:NASDAQ:MSFT", "1d", job_type="WATCHLIST_PREFETCH")
    second = engine.enqueue("global:NASDAQ:MSFT", "1d", priority=100, job_type="FULL_REFRESH")
    assert first == second
    with closing(engine.db.connect()) as connection, connection:
        row = connection.execute(
            "SELECT job_type,priority FROM analytics_jobs WHERE job_id=?", (first,)
        ).fetchone()
        assert connection.execute("SELECT COUNT(*) FROM analytics_jobs").fetchone()[0] == 1
    assert row["job_type"] == "FULL_REFRESH"
    assert row["priority"] == 100


def test_explicit_refresh_returns_existing_full_refresh_after_promotion_conflict(tmp_path):
    engine = AnalyticsPrecompute(Database(tmp_path / "promotion-conflict.sqlite3"), NoMarketCalls())
    ordinary_id = engine.enqueue("global:NASDAQ:MSFT", "1d", job_type="WATCHLIST_PREFETCH")
    full_refresh_id = "existing-full-refresh"
    with closing(engine.db.connect()) as connection, connection:
        connection.execute(
            "UPDATE analytics_jobs SET created_at=? WHERE job_id=?",
            ("2000-01-01T00:00:00+00:00", ordinary_id),
        )
        connection.execute(
            """INSERT INTO analytics_jobs
               (job_id,instrument_id,interval,job_type,priority,status,
                scheduled_at,created_at,updated_at)
               VALUES(?,?,?,'FULL_REFRESH',0,'QUEUED',?,?,?)""",
            (full_refresh_id, "global:NASDAQ:MSFT", "1d", "2001-01-01", "2001-01-01", "2001-01-01"),
        )

    returned_id = engine.enqueue(
        "global:NASDAQ:MSFT", "1d", priority=100, job_type="FULL_REFRESH"
    )

    assert returned_id == full_refresh_id
    with closing(engine.db.connect()) as connection, connection:
        rows = connection.execute(
            "SELECT job_id,job_type FROM analytics_jobs ORDER BY created_at"
        ).fetchall()
    assert [(row["job_id"], row["job_type"]) for row in rows] == [
        (ordinary_id, "WATCHLIST_PREFETCH"),
        (full_refresh_id, "FULL_REFRESH"),
    ]


def test_explicit_refresh_still_runs_when_an_ordinary_job_is_already_running(tmp_path):
    engine = AnalyticsPrecompute(Database(tmp_path / "running-promote.sqlite3"), NoMarketCalls())
    engine.enqueue("global:NASDAQ:MSFT", "1d", job_type="WATCHLIST_PREFETCH")
    claimed = engine._claim("worker-0")
    assert claimed is not None and claimed["job_type"] == "WATCHLIST_PREFETCH"

    refresh_id = engine.enqueue(
        "global:NASDAQ:MSFT", "1d", priority=100, job_type="FULL_REFRESH"
    )

    with closing(engine.db.connect()) as connection, connection:
        rows = connection.execute(
            "SELECT job_id,job_type,status FROM analytics_jobs ORDER BY created_at"
        ).fetchall()
    assert [row["status"] for row in rows] == ["RUNNING", "QUEUED"]
    assert rows[1]["job_id"] == refresh_id
    assert rows[1]["job_type"] == "FULL_REFRESH"


def test_two_workers_cannot_claim_the_same_identity(tmp_path):
    engine = AnalyticsPrecompute(Database(tmp_path / "claims.sqlite3"), NoMarketCalls())
    engine.enqueue("global:NASDAQ:MSFT", "1d")
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(lambda index: engine._claim(f"worker-{index}"), range(2)))
    assert sum(claim is not None for claim in claims) == 1


def test_worker_pool_starts_configured_concurrency_and_stops_cleanly(tmp_path):
    market = FrameMarket(_valid_frame())
    market.settings = Settings(
        _env_file=None,
        analytics_worker_concurrency=2,
        analytics_worker_poll_seconds=0.05,
    )
    engine = AnalyticsPrecompute(Database(tmp_path / "workers.sqlite3"), market)
    engine.start()
    try:
        assert len(engine._threads) == 2
        assert engine.status()["worker_concurrency"] == 2
        assert engine.status()["scheduler_running"] is True
    finally:
        engine.stop()
    assert engine.status()["scheduler_running"] is False


def test_expired_worker_lease_is_reclaimed(tmp_path):
    engine = AnalyticsPrecompute(Database(tmp_path / "lease.sqlite3"), NoMarketCalls())
    job_id = engine.enqueue("global:NASDAQ:MSFT", "1d")
    first = engine._claim()
    assert first and first["job_id"] == job_id
    with closing(engine.db.connect()) as connection, connection:
        connection.execute("UPDATE analytics_jobs SET lease_until='2000-01-01T00:00:00+00:00' WHERE job_id=?", (job_id,))
    second = engine._claim()
    assert second and second["job_id"] == job_id
    with closing(engine.db.connect()) as connection, connection:
        row = connection.execute("SELECT status,attempts FROM analytics_jobs WHERE job_id=?", (job_id,)).fetchone()
    assert row["status"] == "RUNNING"
    assert row["attempts"] == 2


def test_compressed_snapshot_round_trip_and_checksum_rejection():
    source = {"schema_version": 1, "candles": [{"close": 12.5}], "nested": {"ready": True}}
    payload, checksum = encode_snapshot(source)
    assert decode_snapshot(payload, checksum) == source
    with pytest.raises(ValueError, match="checksum"):
        decode_snapshot(payload, "invalid")


def test_worker_publishes_coherent_market_indicators_and_ratings(tmp_path):
    db = Database(tmp_path / "pipeline.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    db.add_watchlist(WatchlistItem(instrument_id=instrument.instrument_id))
    index = pd.date_range("2024-01-01", periods=260, freq="D", tz="UTC")
    close = pd.Series(100 + np.arange(260) * 0.2 + np.sin(np.arange(260) / 5), index=index)
    frame = pd.DataFrame({"open": close - .1, "high": close + 1, "low": close - 1,
                          "close": close, "volume": 1000 + np.arange(260)}, index=index)
    frame.attrs["is_adjusted"] = True
    frame.attrs["last_bar_confirmed"] = True
    market = FrameMarket(frame)
    engine = AnalyticsPrecompute(db, market)

    engine._compute_and_publish(instrument.instrument_id, "1d")
    snapshot = engine.get_snapshot(instrument.instrument_id, "1d")

    assert market.kwargs["full_history"] is False
    assert market.kwargs["days"] <= 3650
    assert snapshot["fingerprint"] == snapshot["analysis"]["fingerprint"]
    assert len(snapshot["analysis"]["candles"]) == 260
    assert snapshot["indicator_series"]["fingerprint"] == snapshot["technical_ratings"]["fingerprint"] == snapshot["fingerprint"]
    with closing(db.connect()) as connection, connection:
        assert connection.execute("SELECT COUNT(*) FROM market_bars").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM market_analytics_snapshots WHERE status='READY'").fetchone()[0] == 1


def test_background_refresh_reuses_cached_history_but_full_refresh_bypasses_it(tmp_path):
    db = Database(tmp_path / "refresh-modes.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    db.add_watchlist(WatchlistItem(instrument_id=instrument.instrument_id))
    market = FrameMarket(_valid_frame())
    engine = AnalyticsPrecompute(db, market)

    engine.enqueue(instrument.instrument_id, "1d", job_type="WATCHLIST_REFRESH")
    assert engine.run_one() is True
    assert market.kwargs["bypass_cache"] is False

    engine.enqueue(instrument.instrument_id, "1d", priority=100, job_type="FULL_REFRESH")
    assert engine.run_one() is True
    assert market.kwargs["bypass_cache"] is True
    assert market.calls == 2


def test_prepared_read_reuses_published_technicals_without_recalculation(tmp_path):
    db = Database(tmp_path / "prepared-signal.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    market = FrameMarket(_valid_frame())
    engine = AnalyticsPrecompute(db, market)
    engine._compute_and_publish(instrument.instrument_id, "1d")
    calls_after_compute = market.calls

    prepared = engine.get_snapshot(instrument.instrument_id, "1d")

    assert prepared is not None
    assert prepared["fingerprint"]
    assert prepared["analysis"]["latest"]["close"] == market.frame.iloc[-1]["close"]
    assert prepared["adjustment_status"] == "adjusted"
    assert prepared["technical_ratings"]["summary"]["overall"]["available"] > 0
    assert market.calls == calls_after_compute


def _valid_frame(periods=260):
    index = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("D"), periods=periods, freq="D")
    close = pd.Series(100 + np.arange(periods) * 0.2 + np.sin(np.arange(periods) / 5), index=index)
    frame = pd.DataFrame({"open": close - .1, "high": close + 1, "low": close - 1,
                          "close": close, "volume": 1000 + np.arange(periods)}, index=index)
    frame.attrs.update({"is_adjusted": True, "last_bar_confirmed": True})
    return frame


def test_manifest_uses_snapshot_metadata_without_full_payload_validation(tmp_path, monkeypatch):
    db = Database(tmp_path / "manifest.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    db.add_watchlist(WatchlistItem(instrument_id=instrument.instrument_id))
    engine = AnalyticsPrecompute(db, FrameMarket(_valid_frame()))
    engine._compute_and_publish(instrument.instrument_id, "1d")

    def reject_full_validation(*_args, **_kwargs):
        pytest.fail("The manifest must not decode every historical snapshot")

    monkeypatch.setattr(engine, "get_snapshot", reject_full_validation)
    item = next(row for row in engine.manifest()["items"] if row["interval"] == "1d")

    assert item["status"] == "READY"
    assert item["snapshot_id"]
    assert item["fingerprint"]


def test_search_miss_is_computed_persisted_and_reused_without_a_second_fetch(tmp_path):
    db = Database(tmp_path / "on-demand.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    market = FrameMarket(_valid_frame())
    engine = AnalyticsPrecompute(db, market)

    first = engine.get_or_compute_snapshot(instrument.instrument_id, "1d")
    second = engine.get_or_compute_snapshot(instrument.instrument_id, "1d")

    assert first["fingerprint"] == second["fingerprint"]
    assert first["technical_ratings"] == second["technical_ratings"]
    assert market.calls == 1
    assert db.get_watchlist() == []
    assert engine.get_snapshot(instrument.instrument_id, "1d") is not None
    with closing(db.connect()) as connection, connection:
        assert connection.execute("SELECT COUNT(*) FROM market_analytics_snapshots").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM analytics_jobs").fetchone()[0] == 0


def test_selected_snapshot_forces_incremental_latest_candle_refresh(tmp_path):
    db = Database(tmp_path / "latest-tail.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    market = FrameMarket(_valid_frame())
    engine = AnalyticsPrecompute(db, market)

    initial = engine.get_or_compute_snapshot(instrument.instrument_id, "1d")
    refreshed = engine.get_or_compute_snapshot(
        instrument.instrument_id, "1d", refresh_latest=True
    )

    assert initial["fingerprint"] == refreshed["fingerprint"]
    assert market.calls == 2
    assert market.kwargs["refresh_latest"] is True
    assert market.kwargs["bypass_cache"] is False


def test_concurrent_search_cache_misses_coalesce_to_one_calculation(tmp_path):
    db = Database(tmp_path / "concurrent-load.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    market = FrameMarket(_valid_frame())
    engine = AnalyticsPrecompute(db, market)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(
            lambda _: engine.get_or_compute_snapshot(instrument.instrument_id, "1d"),
            range(4),
        ))
    assert len({result["fingerprint"] for result in results}) == 1
    assert market.calls == 1


def test_live_cache_miss_racing_watchlist_worker_uses_one_calculation(tmp_path):
    db = Database(tmp_path / "worker-race.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    db.add_watchlist(WatchlistItem(instrument_id=instrument.instrument_id))
    market = FrameMarket(_valid_frame())
    engine = AnalyticsPrecompute(db, market)
    engine.enqueue(instrument.instrument_id, "1d", job_type="WATCHLIST_PREFETCH")

    with ThreadPoolExecutor(max_workers=2) as pool:
        worker = pool.submit(engine.run_one)
        request = pool.submit(engine.get_or_compute_snapshot, instrument.instrument_id, "1d")
        assert worker.result()
        snapshot = request.result()

    assert snapshot["fingerprint"]
    assert market.calls == 1


def test_watchlist_promotion_reuses_valid_data_and_restart_reconciles_only_missing_work(tmp_path, monkeypatch):
    from functools import partial

    from app.services import analytics_precompute
    from app.services.freshness import is_candle_stale

    # Compare every synthetic interval against the same open-session clock.
    latest = pd.Timestamp("2025-01-15T15:00Z")
    monkeypatch.setattr(analytics_precompute, "is_candle_stale",
                        partial(is_candle_stale, now=latest + pd.Timedelta(1, unit="min")))
    db = Database(tmp_path / "promotion.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    frame = _valid_frame()
    frame.index = pd.date_range(end=latest, periods=len(frame), freq="D")
    market = FrameMarket(frame)
    engine = AnalyticsPrecompute(db, market)
    engine._compute_and_publish(instrument.instrument_id, "1d")
    db.add_watchlist(WatchlistItem(instrument_id=instrument.instrument_id))

    registration = engine.register_watchlist_instrument(instrument.instrument_id)
    duplicate = engine.register_watchlist_instrument(instrument.instrument_id)
    with closing(db.connect()) as connection, connection:
        jobs = connection.execute(
            "SELECT interval,status FROM analytics_jobs WHERE instrument_id=?",
            (instrument.instrument_id,),
        ).fetchall()
    assert registration["reused"] == 1
    assert registration["queued"] > 0
    assert duplicate["reused"] == 1
    assert len(jobs) == len({row["interval"] for row in jobs})
    assert all(row["interval"] != "1d" for row in jobs)

    while engine.run_one():
        pass
    restarted = AnalyticsPrecompute(db, market)
    assert restarted.enqueue_watchlist() == 0
    assert market.calls == len(jobs) + 1

    monkeypatch.setattr(analytics_precompute, "is_candle_stale",
                        partial(is_candle_stale, now=latest + pd.Timedelta(5, unit="h")))
    assert 0 < restarted.enqueue_watchlist() < len(jobs)


def test_removing_watchlist_cancels_queued_prefetch_but_retains_snapshot(tmp_path):
    db = Database(tmp_path / "remove.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    db.add_watchlist(WatchlistItem(instrument_id=instrument.instrument_id))
    engine = AnalyticsPrecompute(db, NoMarketCalls())
    engine.register_watchlist_instrument(instrument.instrument_id)
    engine.market_service = FrameMarket(_valid_frame())
    engine._compute_and_publish(instrument.instrument_id, "1d")
    assert db.remove_watchlist_instrument(instrument.instrument_id)
    cancelled = engine.cancel_watchlist_jobs(instrument.instrument_id)
    assert cancelled > 0
    assert engine.get_snapshot(instrument.instrument_id, "1d") is not None
    with closing(db.connect()) as connection, connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM analytics_jobs WHERE status='QUEUED' AND instrument_id=?",
            (instrument.instrument_id,),
        ).fetchone()[0] == 0


def test_incomplete_snapshot_is_not_ready_and_failed_refresh_preserves_last_good(tmp_path):
    db = Database(tmp_path / "last-good.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    market = FrameMarket(_valid_frame())
    engine = AnalyticsPrecompute(db, market)
    engine._compute_and_publish(instrument.instrument_id, "1d")
    good = engine.get_snapshot(instrument.instrument_id, "1d")
    assert good is not None

    with closing(db.connect()) as connection, connection:
        incomplete = dict(good)
        incomplete["indicator_series"] = {**good["indicator_series"], "fingerprint": "other-series"}
        blob, checksum = encode_snapshot(incomplete)
        connection.execute("UPDATE market_analytics_snapshots SET payload=?,payload_checksum=?", (blob, checksum))
    assert engine.get_snapshot(instrument.instrument_id, "1d") is None
    engine._compute_and_publish(instrument.instrument_id, "1d")

    market.frame = _valid_frame()
    market.frame.loc[market.frame.index[-1], "close"] = np.nan
    with pytest.raises(ValueError, match="missing values"):
        engine._compute_and_publish(instrument.instrument_id, "1d")
    with closing(db.connect()) as connection, connection:
        assert connection.execute("SELECT COUNT(*) FROM market_analytics_snapshots WHERE status='READY'").fetchone()[0] == 1


def test_failed_stale_refresh_returns_reference_only_copy_without_mutating_persisted_analytics(tmp_path, monkeypatch):
    db = Database(tmp_path / "stale-fallback.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    engine = AnalyticsPrecompute(db, FrameMarket(_valid_frame()))
    engine._compute_and_publish(instrument.instrument_id, "1d")
    before = engine.get_snapshot(instrument.instrument_id, "1d")
    monkeypatch.setattr(engine, "_snapshot_is_stale", lambda _payload: True)

    class FailingMarket:
        def candles(self, *args, **kwargs):
            raise RuntimeError("provider unavailable")

    engine.market_service = FailingMarket()
    stale = engine.get_or_compute_snapshot(instrument.instrument_id, "1d")

    assert stale["analysis"]["is_stale"] is True
    assert stale["technical_ratings"]["is_stale"] is True
    assert stale["indicator_series"]["is_stale"] is True
    assert any("retained for reference only" in item for item in stale["analysis"]["warnings"])
    assert stale["fingerprint"] == before["fingerprint"]
    assert engine.get_snapshot(instrument.instrument_id, "1d") == before


def test_stale_reference_refresh_recovers_after_a_later_successful_fetch(tmp_path, monkeypatch):
    db = Database(tmp_path / "stale-recovery.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    market = FrameMarket(_valid_frame())
    engine = AnalyticsPrecompute(db, market)
    engine._compute_and_publish(instrument.instrument_id, "1d")
    monkeypatch.setattr(engine, "_snapshot_is_stale", lambda _payload: True)

    class FailingMarket:
        def candles(self, *args, **kwargs):
            raise RuntimeError("provider unavailable")

    engine.market_service = FailingMarket()
    fallback = engine.get_or_compute_snapshot(instrument.instrument_id, "1d")
    assert fallback["analysis"]["is_stale"] is True

    engine.market_service = market
    refreshed = engine.get_or_compute_snapshot(instrument.instrument_id, "1d")
    assert refreshed["analysis"]["is_stale"] is False
    assert refreshed["provenance"]["data_freshness"] == "fresh"
    assert refreshed["technical_ratings"]["is_stale"] is False


def test_explicit_unknown_adjustment_status_is_not_promoted_by_legacy_boolean(tmp_path):
    db = Database(tmp_path / "unknown-adjustment.sqlite3")
    instrument = db.resolve_instrument("RELIANCE", "india", exchange="NSE")
    frame = _valid_frame()
    frame.attrs.update({"adjustment_status": "unknown", "is_adjusted": True})
    engine = AnalyticsPrecompute(db, FrameMarket(frame))

    engine._compute_and_publish(instrument.instrument_id, "1d")
    snapshot = engine.get_snapshot(instrument.instrument_id, "1d")

    assert snapshot["adjustment_status"] == "unknown"
    assert snapshot["is_adjusted"] is None
    assert any("could not be verified" in warning for warning in snapshot["analysis"]["warnings"])
    assert snapshot["provenance"]["adjustment_status"] == "unknown"


def test_snapshot_republication_is_idempotent_and_preserves_price_basis(tmp_path):
    db = Database(tmp_path / "revision.sqlite3")
    instrument = db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    market = FrameMarket(_valid_frame())
    engine = AnalyticsPrecompute(db, market)
    engine._compute_and_publish(instrument.instrument_id, "1d")
    original = engine.get_snapshot(instrument.instrument_id, "1d")
    engine._compute_and_publish(instrument.instrument_id, "1d")
    with closing(db.connect()) as conn, conn:
        assert conn.execute("SELECT COUNT(*) FROM market_analytics_snapshots").fetchone()[0] == 1
    market.frame.attrs["adjustment_status"] = "unknown"
    engine._compute_and_publish(instrument.instrument_id, "1d")
    updated = engine.get_snapshot(instrument.instrument_id, "1d")
    assert updated["fingerprint"] == original["fingerprint"]
    assert updated["adjustment_status"] == "unknown"
    assert updated["snapshot_id"] != original["snapshot_id"]


def test_truncated_latest_snapshot_falls_back_to_previous_complete_revision(tmp_path):
    db = Database(tmp_path / "truncated.sqlite3")
    identity = db.resolve_instrument("MSFT", "global", exchange="NASDAQ").instrument_id
    market = FrameMarket(_valid_frame())
    engine = AnalyticsPrecompute(db, market)
    engine._compute_and_publish(identity, "1d")
    previous = engine.get_snapshot(identity, "1d")
    market.frame.loc[market.frame.index[-1], "volume"] += 10
    engine._compute_and_publish(identity, "1d")
    latest = engine.get_snapshot(identity, "1d")
    assert latest["snapshot_id"] != previous["snapshot_id"]
    with closing(db.connect()) as conn, conn:
        conn.execute("UPDATE market_analytics_snapshots SET payload=substr(payload,1,30) "
                     "WHERE snapshot_id=?", (latest["snapshot_id"],))
    assert engine.get_snapshot(identity, "1d") == previous


@pytest.mark.parametrize("damage", ["truncated", "missing-indicators"])
def test_refresh_rebuilds_damaged_snapshot_for_unchanged_candles(tmp_path, monkeypatch, damage):
    from app.services.market import MarketService

    path = tmp_path / "damaged-cache.sqlite3"
    db = Database(path)
    identity = db.resolve_instrument("MSFT", "global", exchange="NASDAQ").instrument_id
    market = MarketService(Settings(database_path=str(path), _env_file=None), db)
    frame = _valid_frame()
    monkeypatch.setattr(market, "candles", lambda *args, **kwargs: (frame.copy(), "provider fixture"))
    engine = AnalyticsPrecompute(db, market)
    try:
        engine._compute_and_publish(identity, "1d")
        initial = engine.get_snapshot(identity, "1d")
        with closing(db.connect()) as conn, conn:
            if damage == "truncated":
                conn.execute("UPDATE market_analytics_snapshots SET payload=substr(payload,1,30)")
            else:
                incomplete = dict(initial)
                del incomplete["indicator_series"]
                conn.execute("UPDATE market_analytics_snapshots SET payload=?,payload_checksum=?", encode_snapshot(incomplete))
        assert engine.get_snapshot(identity, "1d") is None
        engine._compute_and_publish(identity, "1d")
        recovered = engine.get_snapshot(identity, "1d")
        assert recovered is not None
        assert recovered["fingerprint"] == initial["fingerprint"]
        assert recovered["indicator_series"] == initial["indicator_series"]
    finally:
        market.close()


def test_snapshot_size_limit_applies_to_cached_and_new_snapshots(monkeypatch):
    from app.services import snapshot_codec

    data = {"instrument": "BTCUSDT", "candles": [100.0, 110.0]}
    payload, checksum = encode_snapshot(data)
    monkeypatch.setattr(snapshot_codec, "MAX_SNAPSHOT_JSON_BYTES", 20)
    with pytest.raises(ValueError, match="size limit"):
        encode_snapshot(data)
    with pytest.raises(ValueError, match="size limit"):
        decode_snapshot(payload, checksum)
