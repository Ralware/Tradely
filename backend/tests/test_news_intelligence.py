import math
import time
from contextlib import closing
from datetime import UTC, datetime

import pandas as pd
import pytest
from app.core.config import Settings
from app.core.database import Database
from app.core.instruments import canonical_instrument
from app.main import create_http_app
from app.providers.base import ProviderError
from app.repositories.news_events import index_batch, read_events
from app.services.event_market_alignment import timeline
from app.services.event_market_reaction import calculate, direction
from app.services.event_studies import study
from app.services.event_worker import EventWorker
from app.services.market import MarketService
from app.services.news_events import classify
from conftest import loopback_client

T = int(datetime(2025, 1, 3, 12, tzinfo=UTC).timestamp())
ETH = "crypto:BINANCE:ETHUSDT"
BTC = "crypto:BINANCE:BTCUSDT"
ASSET = canonical_instrument("ETHUSDT", "crypto").model_dump()


def iso(at):
    return datetime.fromtimestamp(at, UTC).isoformat()


@pytest.mark.parametrize(
    "title,kind,status",
    [
        ("ETF approval expected", "crypto", "forecast"),
        ("Rumours of Ethereum token burn", "crypto", "rumour"),
        ("Why the network outage matters", "crypto", "commentary"),
        ("Opinion on earnings", "equity", "opinion"),
        ("Federal Reserve holds rates", "forex", "reported"),
        ("Apple reports quarterly earnings", "equity", "confirmed"),
        ("Could Apple announce a share buyback?", "equity", "forecast"),
    ],
)
def test_classification(title, kind, status):
    assert (
        classify(title, dict(asset_class=kind, related_entities=["Apple"]), "Apple")["confirmation"]
        == status
    )


def test_market_clock_and_causal_reference():
    asset = dict(market="global", exchange="NASDAQ")
    pub = datetime(2025, 7, 3, 22, tzinfo=UTC).timestamp()
    grid = timeline(asset, pub, "1m", [5, 60])
    assert iso(grid.closes[grid.anchor - 1]) == "2025-07-03T17:00:00+00:00"
    assert iso(grid.closes[grid.targets[5]]) == "2025-07-07T13:35:00+00:00"
    assert grid.comparable is not None
    g = timeline(ASSET, T + 30, "1m", [5, 15, 30])
    a = g.anchor
    bars = {i: (100, 201, 99, 100, 10) for i in range(a - 1, a + 16)}
    bars[a] = (100, 201, 99, 200, 10)
    bars[a + 5] = (100, 111, 100, 110, 10)
    del bars[a + 8]
    compare = {i: (100, 105, 100, 105 if i >= a else 100, 10) for i in bars}
    rows = calculate(
        g,
        bars,
        source="fixture",
        resolution="1m",
        now=T + 1000,
        threshold=0.1,
        unit="base",
        benchmark=compare,
    )["horizons"]
    assert rows[0]["reference_at"] == T and rows[0]["elapsed_seconds"] == 330
    assert rows[0]["return_pct"] == pytest.approx(10)
    assert rows[0]["adjusted_pct"] == pytest.approx(5)
    assert rows[1]["status"] == "partial"
    assert rows[2]["status"] == "pending" and rows[2]["return_pct"] is None
    assert direction(-0.1, 0.1) == "neutral"


def test_matched_windows():
    g = timeline(ASSET, T, "1m", [60])
    a = g.anchor
    bars = {i: (100, 101, 99, 100, 10 if i < a else 20) for i in range(a - 61, a + 60)}
    bars[a + 59] = (100, 111, 99, 110, 20)

    def metrics():
        return calculate(
            g, bars, source="fixture", resolution="1m", now=T + 3600, threshold=0.1, unit="base"
        )["metrics"]

    m = metrics()
    assert m["relative_volume"] == 2 and m["volume_change_pct"] == 100
    assert m["pre_volatility"] == 0 and m["expansion"] is None
    assert m["post_volatility"] == pytest.approx(math.log(1.1) * 100)
    assert m["pre_atr"] == 2 and m["post_atr"] == pytest.approx(130 / 60)
    assert m["up_pct"] == pytest.approx(11)
    bars[a] = (100, 101, 99, 100, float("nan"))
    assert metrics()["volume_unit"] == "unavailable"


def test_study():
    def event(i, start):
        row = dict(
            minutes=60,
            reference_at=start,
            observed_at=start + 3600,
            return_pct=i,
            adjusted_pct=i - 1,
            completeness=1,
            status="complete",
        )
        return dict(
            published_at=start,
            event_id=str(i),
            instrument_id=ETH,
            title="Example",
            reaction=dict(horizons=[row]),
        )

    events = [event(i, T + 3600 * i) for i in range(20)]
    events.extend([events[0], event(99, T + 100)])
    assert study(events[:3], 60, 1)["statistics"] is None
    result = study(events, 60, 1)
    assert result["overlaps"] == 1 and result["effective_n"] == 20
    assert result["statistics"]["mean"] == 9.5 and result["statistics"]["mean_adjusted"] == 8.5
    assert result["statistics"]["positive_pct"] == 95
    assert result == study(events, 60, 1)


def save(db, iid=ETH, aid="a", stamp=T, title="Ethereum surges after protocol upgrade"):
    article = dict(
        article_url="https://wire.example/" + aid,
        article_id=aid,
        canonical_url="https://wire.example/" + aid,
        title=title,
        publisher=aid,
        published_at=iso(stamp) if stamp else None,
        analysis=dict(
            providers=["Wire"],
            direct=True,
            asset_class="crypto",
            related_entities=["Ethereum"],
            relevance_score=91,
            sentiment="bullish" if iid == ETH else "bearish",
        ),
    )
    db.save_news_refresh(
        instrument_id=iid,
        symbol=iid.split(":")[-1],
        articles=[article],
        attempted_at=iso(time.time()),
        expires_at=iso(time.time() + 300),
    )


@pytest.fixture
def engine(tmp_path):
    db = Database(tmp_path / "e.sqlite3")
    db.upsert_instrument(canonical_instrument("ETHUSDT", "crypto"))
    config = Settings(event_download_days=0, event_horizons=[5, 60])
    service = MarketService(config, db)
    yield db, service, EventWorker(db, service, config)
    service.close()


def merge(service, symbol, price):
    series = service.repository.series(service.key(symbol, "crypto", "BINANCE", "1m"))
    frame = pd.DataFrame(
        [(100, 120, 98, price if i >= 0 else 100, 10) for i in range(-61, 61)],
        index=pd.date_range(iso(T - 61 * 60), periods=122, freq="min"),
        columns=["open", "high", "low", "close", "volume"],
    )
    frame.attrs["close_times"] = {
        x.isoformat(): (x + pd.Timedelta(60, unit="s")).isoformat() for x in frame.index
    }
    service.repository.merge(series["id"], frame, source="fixture")


def test_index_replay_and_api(engine):
    db, service, worker = engine
    save(db)
    save(db)
    assert index_batch(db) == 1
    original = read_events(db, {})[0][0]
    cutoff = time.time()
    time.sleep(0.01)
    save(db, aid="b", stamp=T - 60, title="Ethereum protocol upgrade sends prices up")
    save(db, BTC)
    index_batch(db)
    items, count = read_events(db, {})
    assert count == 2 and len({r["event_id"] for r in items}) == 1
    assert {r["direction"] for r in items} == {"bullish", "bearish"}
    assert items[0]["source_count"] == 2
    assert read_events(db, {"as_of": cutoff})[0] == [original]
    assert not read_events(db, {"as_of": T})[0]
    app = create_http_app()
    app.state.db = db
    app.state.event_worker = worker
    client = loopback_client(app)
    path = "/api/news/events/" + original["event_id"]
    assert client.get(path).status_code == 409
    assert client.get(path, params={"instrument_id": ETH}).json()["published_at"] == T - 60
    assert (
        client.get(path + "/reaction", params={"instrument_id": ETH}).json()["status"] == "pending"
    )
    assert client.get(path + "/similar", params={"instrument_id": ETH}).json()["count"] == 0
    assert client.get("/api/news/events?min_relevance=101").status_code == 422
    assert client.get("/api/news/events?page_size=1&category=Crypto").json()["count"] == 2
    assert client.get("/api/news/intelligence/status").json()["events"] == 1
    assert client.post(path + "/refresh", params={"instrument_id": ETH}).status_code == 200
    assert client.get("/api/news/event-studies").json()["status"] == "pending"
    worker.index()
    assert client.get("/api/news/event-studies").json()["status"] == "ready"


def test_restart_corrections_and_snapshot(engine):
    db, service, worker = engine
    save(db)
    index_batch(db)
    merge(service, "ETHUSDT", 110)
    merge(service, "BTCUSDT", 104)
    recovered = EventWorker(Database(db.file_path), service, worker.settings)
    assert recovered.run_one()

    def latest(params):
        return read_events(db, params, detail=True)[0][0]["reaction"]

    assert latest({})["horizons"][0]["adjusted_pct"] == pytest.approx(6)
    cutoff = time.time()
    time.sleep(0.01)
    merge(service, "ETHUSDT", 110)
    assert not recovered.run_one()
    merge(service, "ETHUSDT", 112)
    assert recovered.run_one()
    assert latest({})["horizons"][0]["return_pct"] == pytest.approx(12)
    assert read_events(db, {"divergent": True})[1] == 0
    merge(service, "ETHUSDT", 99)
    assert recovered.run_one()
    assert read_events(db, {"divergent": True})[0][0]["divergent_minutes"] == [5, 60]
    assert latest({"as_of": cutoff})["horizons"][0]["return_pct"] == pytest.approx(10)
    save(db, stamp=T - 60)
    index_batch(db)
    assert latest({})["status"] == "pending"
    with closing(db.connect()) as c, c:
        c.execute("DELETE FROM news_articles")
    assert len(read_events(db, {}, detail=True)[0][0]["articles"]) == 1


def test_provider_failure(engine, monkeypatch):
    db, service, worker = engine
    worker.settings.event_download_days = 1
    save(db, stamp=int(time.time()) - 7200)
    index_batch(db)

    def offline(*args, **kwargs):
        raise ProviderError("offline")

    monkeypatch.setattr(service, "candles", offline)
    assert worker.run_one()
    assert read_events(db, {})[0][0]["reaction"]["status"] == "provider_unavailable"
    assert not worker.run_one()


def test_missing_times_perpetual_and_reclassification(engine):
    db, service, worker = engine
    save(db, stamp=None)
    index_batch(db)
    worker.run_one()
    item = read_events(db, {})[0][0]
    assert item["timestamp_quality"] == "missing"
    assert item["reaction"]["status"] == "insufficient_data"
    previous = time.time()
    time.sleep(0.01)
    save(db, title="Ethereum markets today")
    index_batch(db)
    assert read_events(db, {})[1] == 0
    assert read_events(db, {"as_of": previous})[1] == 1
    save(db, iid="news:BINANCE:ETHUSDT.P", aid="contract")
    index_batch(db)
    assert worker.run_one()
    assert read_events(db, {})[0][0]["reaction"]["status"] == "unsupported"
    assert service.metrics()["candles"].get("historical_downloads", 0) == 0


def test_fallback_feed_and_split_invalidation(engine):
    db, service, worker = engine
    save(db)
    index_batch(db)
    key = service.key("ETHUSDT", "crypto", "BINANCE", "5m")
    sid = service.repository.series(key)["id"]
    frame = pd.DataFrame(
        [(100, 102, 99, 100, 10)] * 25,
        index=pd.date_range(iso(T - 65 * 60), periods=25, freq="5min"),
        columns=["open", "high", "low", "close", "volume"],
    )
    frame.attrs["close_times"] = {
        x.isoformat(): (x + pd.Timedelta(300, unit="s")).isoformat() for x in frame.index
    }
    service.repository.merge(sid, frame, source="fixture")
    assert worker.run_one()
    batch = [{"id": "a"}]
    db.article_events(batch, ETH)
    r = batch[0]["events"][0]["reaction"]
    assert r["resolution"] == "5m" and r["reduced_precision"]
    assert r["horizons"][0]["return_pct"] == 0 and r["horizons"][0]["adjusted_pct"] is None
    assert not worker.run_one()
    service.repository.quarantine(sid, 1)
    assert worker.run_one()
    assert read_events(db, {})[0][0]["reaction"]["horizons"][0]["return_pct"] is None


def test_no_substitution_and_pending_recovery(engine):
    db, service, worker = engine
    worker.settings.event_benchmarks = {"crypto": "global:NYSEARCA:SPY"}
    assert worker.benchmark(ASSET) is None
    save(db, stamp=int(time.time()) - 15)
    index_batch(db)
    assert worker.run_one()
    assert all(r["status"] == "pending" for r in read_events(db, {})[0][0]["reaction"]["horizons"])
    with closing(db.connect()) as c:
        assert c.execute("SELECT due FROM event_instruments").fetchone()[0] > time.time()
    assert not EventWorker(Database(db.file_path), service, worker.settings).run_one()


def test_forecasts_do_not_move_the_report_time(engine):
    db, _, _ = engine
    save(db, stamp=T - 60, title="Ethereum protocol upgrade expected")
    save(db, aid="b", title="Ethereum protocol upgrade completes")
    index_batch(db)
    assert read_events(db, {"confirmation": "reported"})[0][0]["published_at"] == T
    assert read_events(db, {"page_size": 1, "page": 3}) == ([], 2)


def test_retired_interval_stays_hidden_after_reactivation(engine):
    db, _, worker = engine
    save(db)
    assert read_events(db, {"as_of": T - 1})[1] == 0
    before_index = time.time()
    index_batch(db)
    assert read_events(db, {"as_of": before_index})[1] == 0
    indexed = time.time()
    assert worker.run_one()
    assert read_events(db, {"as_of": indexed})[0][0]["reaction"]["status"] == "pending"
    save(db, title="Ethereum markets today")
    index_batch(db)
    gap = time.time()
    assert read_events(db, {})[1] == 0
    save(db)
    index_batch(db)
    assert read_events(db, {})[1] == 1
    assert read_events(db, {"as_of": gap})[1] == 0
    assert read_events(db, {"as_of": indexed})[1] == 1


def test_article_limit_is_per_instrument(engine):
    db, _, worker = engine
    assert worker.settings.news_links_per_instrument == 500
    save(db, BTC)
    save(db)
    save(db, aid="b")
    db.save_news_refresh(
        instrument_id=ETH,
        symbol="ETHUSDT",
        articles=[],
        link_limit=1,
        attempted_at=iso(T),
        expires_at=iso(T + 300),
    )
    with closing(db.connect()) as c:
        assert dict(
            c.execute(
                "SELECT instrument_id,count(*) FROM news_article_symbols GROUP BY instrument_id"
            )
        ) == {BTC: 1, ETH: 1}


def test_worker_lifecycle_and_retention(engine):
    db, _, worker = engine
    save(db)
    index_batch(db)
    assert worker.run_one()
    with closing(db.connect()) as c, c:
        c.execute("UPDATE news_events SET created=0")
        c.executemany(
            "INSERT INTO news_events VALUES(?, 'fixture', ?)",
            ((str(i), time.time() - i) for i in range(5001)),
        )
    worker.index()
    with closing(Database(db.file_path).connect()) as c:
        assert c.execute("SELECT count(*) FROM news_events").fetchone()[0] == 5000
        assert not c.execute("SELECT 1 FROM news_events WHERE id='5000'").fetchone()
        for table in ("event_versions", "event_reactions", "event_instruments", "event_articles"):
            assert not c.execute(f"SELECT 1 FROM {table}").fetchone()
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    for _ in range(2):
        worker.start()
        try:
            threads = list(worker.threads)
            worker.start()
            assert len(threads) == 2 and worker.threads == threads
            assert all(t.is_alive() for t in threads)
        finally:
            worker.close()
        assert not any(t.is_alive() for t in threads)
