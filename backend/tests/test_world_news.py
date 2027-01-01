import json
from datetime import UTC, datetime, timedelta
from time import time

import httpx
import pytest
from app.core.config import Settings
from app.core.database import Database
from app.core.instruments import canonical_instrument
from app.instruments.resolver import InstrumentResolver
from app.main import create_http_app
from app.providers.world_news import CoolingDown, WorldProvider, parse_doc, parse_official
from app.repositories.news_events import index_batch, read_events
from app.services.news import NewsService
from app.services.news_analysis import analyze, deduplicate
from app.services.news_ranking import FACTORS, PROFILES, rank, score
from app.services.world_news import TOPICS, discovery
from conftest import loopback_client
from pydantic import ValidationError

NOW = datetime.now(UTC) - timedelta(hours=4)


def candidate(title, number=1, source="Google News"):
    return dict(
        title=title,
        article_url=f"https://wire.example/{number}?utm_source=news",
        publisher=f"Wire {number}",
        published_at=NOW.isoformat(),
        source=source,
    )


def topic(scope="world"):
    return dict(
        instrument_id="topic:" + scope,
        topic=scope,
        asset_class=scope,
        entity=TOPICS[scope],
        symbol="",
    )


@pytest.mark.parametrize(
    ("scope", "headline", "expected"),
    [
        ("politics", "Parliament votes after election results in Kenya", "Politics"),
        ("conflict", "Humanitarian ceasefire allows aid convoys into Gaza", "Wars and conflicts"),
        ("world", "Earthquake disrupts railway infrastructure in Japan", "Disasters"),
        ("economics", "Central bank raises interest rates", "Economics"),
        ("finance", "Bond yields and stocks fall", "Financial markets"),
        ("geopolitics", "Sanctions block Iran petroleum exports", "Geopolitics"),
        ("world", "New vaccine targets epidemic in India", "Public health"),
        ("world", "Cyberattack disrupts hospital software", "Cybersecurity"),
    ],
)
def test_world_without_instrument(scope, headline, expected):
    a = analyze(candidate(headline), topic(scope), NOW)["analysis"]
    assert expected in a["categories"] and not a["direct"] and a["sentiment"] == "unclassified"
    assert 0 < a["classification_confidence"] <= 1 and a["occurred_at"] is None
    assert discovery(scope, 1) != discovery(scope, 2)


def test_context_and_claims():
    a = analyze(candidate("Correction: Iran denies sanctions on petroleum exports"), topic(), NOW)[
        "analysis"
    ]
    assert {"Geopolitics", "Energy", "Economics", "Commodities"} <= set(a["categories"])
    assert "Crude oil" in a["research_hypotheses"] and a["countries"] == ["Iran"]
    assert set(a["evidence"]) == {"correction", "disputed"}
    assert not analyze(candidate("Trade war prompts tariffs"), topic("conflict"), NOW)
    assert not analyze(candidate("ONE LINK NEAR the Apple orchard"), topic(), NOW)
    for word, label in [
        ("Opinion", "opinion"),
        ("Unverified", "unverified"),
        ("Alleged", "allegation"),
    ]:
        assert (
            label
            in analyze(candidate(word + ": election interference"), topic(), NOW)["analysis"][
                "evidence"
            ]
        )


def test_timestamp_url_and_limits():
    article = dict(
        title="Iran sanctions on oil",
        domain="example.org",
        url="https://example.org/1",
        seendate="20260711T111200Z",
        sourcecountry="Canada",
        language="English",
    )
    doc = json.dumps(
        {"articles": [article, {**article, "url": "http://localhost/"}, None]}
    ).encode()
    (row,) = parse_doc(doc)
    assert row["published_at"] is None and row["provider_seen_at"] == "2026-07-11T11:12:00+00:00"
    a = analyze(row, topic(), NOW)["analysis"]
    assert a["countries"] == ["Iran"] and a["publisher_country"] == "Canada"
    calls = []

    def respond(req):
        calls.append(req)
        return httpx.Response(200, content=doc)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        provider = WorldProvider(1, client)
        assert provider.fetch("GDELT", "a") == provider.fetch("GDELT", "a") == [row]
        with pytest.raises(CoolingDown):
            provider.fetch("GDELT", "b")
        assert len(calls) == 1
    with pytest.raises(ValueError):
        parse_doc(b'{"articles":{}}')
    xml = b"<rss><channel><item><title>Policy statement</title><link>https://www.ecb.europa.eu/x</link></item><item><title>Fake</title><link>https://example.com/</link></item></channel></rss>"
    (release,) = parse_official("European Central Bank", xml)
    assert analyze(release, topic(), NOW)["analysis"]["evidence"] == ["official statement"]


def test_ranking_and_clusters():
    rows = []
    for i, t in enumerate(
        [
            "Iran petroleum exports halted by sanctions",
            "Iran petroleum exports halted by sanctions!",
            "Iran petroleum exports resume despite new sanctions",
            "Japan earthquake disrupts energy grid",
            "Correction: Iran petroleum exports halted by sanctions",
        ]
    ):
        row = analyze(candidate(t, i), topic(), NOW)
        rows.append(
            {
                **row,
                **row["analysis"],
                "id": str(i),
                "related_symbols": [],
                "published_at_us": int(NOW.timestamp() * 1e6),
            }
        )
    stories = deduplicate(rows)
    assert (
        len(stories) == 4 and len(next(x for x in stories if x["id"] == "0")["attributions"]) == 2
    )
    result = rank(stories, "world", NOW, {}, "relevance")
    assert len({x["cluster_id"] for x in result}) == 2
    assert all(x["distinct_reports"] <= 2 for x in result)
    assert all(0 <= f <= 1 for r in result for f in r["ranking_factors"].values())
    assert all(0 <= r["ranking_score"] <= 100 for r in result)
    old = result[0]["ranking_factors"]["recency"]
    rank(stories, "world", NOW + timedelta(days=2), {}, "relevance")
    assert result[0]["ranking_factors"]["recency"] < old
    assert len({score(dict.fromkeys(FACTORS, 0) | {"recency": 1}, k, {}) for k in PROFILES}) > 3
    with pytest.raises(ValidationError):
        Settings(news_rank_weights={"world": {"novelty": -1}})


def test_discovery_cache_partial_failure_and_market_link(tmp_path, monkeypatch):
    db = Database(tmp_path / "world.sqlite")
    db.upsert_instrument(canonical_instrument("ETHUSDT", "crypto"))
    settings = Settings(_env_file=None, news_official_enabled=False)
    n = NewsService(db, InstrumentResolver(settings, db), settings)
    app = create_http_app()
    app.state.news_service = n
    app.state.db = db
    client = loopback_client(app)
    calls = []

    def google(*args, **kwargs):
        calls.append(args)
        return [
            candidate("Ethereum ETF approval boosts crypto markets"),
            candidate("Earthquake shakes Japan", 2),
        ]

    def fail(*args):
        response = httpx.Response(
            429, headers={"Retry-After": "600"}, request=httpx.Request("GET", "https://example.org")
        )
        response.raise_for_status()

    monkeypatch.setattr(n.google, "fetch", google)
    monkeypatch.setattr(n.world, "fetch", fail)
    try:
        assert not db.get_watchlist()
        assert "GDELT" in n.refresh_status()["providers"]
        assert (
            "GDELT"
            not in n.refresh_status({"instrument_id": "crypto:BINANCE:ETHUSDT"})["providers"]
        )
        n._refresh_one(topic())
        before = time()
        assert index_batch(db) == 2
        assert not read_events(db, {"as_of": before})[0]
        events, count = read_events(db, {"news_scope": "world"})
        assert count == 1 and events[0]["direction"] == "unclassified"
        assert events[0]["hypotheses"] == ["Ethereum"]
        assert not read_events(db, {"news_scope": "politics"})[0]
        page = client.get("/api/news?scope=world&page_size=1").json()
        assert page["count"] == 2 and len(page["items"]) == 1 and page["stale"]
        assert page["provider_status"] == "partial" and len(calls) == 1
        assert client.get("/api/news?scope=world&category=Disasters").json()["count"] == 1
        assert client.get("/api/news?scope=watchlist").json()["count"] == 0
        assert client.get("/api/news?scope=missing").status_code == 422
        assert client.get("/api/news/events?news_scope=world").json()["count"] == 1
        assert n._blocked["GDELT"] > datetime.now(UTC).isoformat()
    finally:
        n.close()


def test_revision_provenance_and_recurrence(tmp_path):
    db = Database(tmp_path / "revision.db")
    title = "Iran sanctions on petroleum exports"
    for i, version in enumerate([title, "Correction: " + title, "Correction: " + title]):
        article = analyze(candidate(version), topic(), NOW)
        observed = NOW + timedelta(minutes=i)
        db.save_news_refresh(
            instrument_id="topic:world",
            symbol="",
            articles=[article],
            attempted_at=observed.isoformat(),
            expires_at=(observed + timedelta(hours=1)).isoformat(),
        )
    (row,) = db.ranked_candidates("topic:world", None, None)
    assert row["update_status"] == "correction"
    assert len(row["revisions"]) == 1 and row["revisions"][0]["title"] == title
    assert row["observed_headline"]["observed_at"] == (NOW + timedelta(minutes=1)).isoformat()
    assert row["first_seen_at"] == NOW.isoformat()
    later = {
        **row,
        "canonical_url": "https://wire.example/other",
        "published_at_us": row["published_at_us"] + 4 * 86400 * 1000000,
    }
    assert len(deduplicate([row, later])) == 2


def test_separate_discoveries_keep_wire_credits_and_stable_pagination():
    rows = []
    for i, title in enumerate(
        [
            "Japan earthquake damages railway bridges in Tokyo",
            "Japan earthquake damages railway bridges in Tokyo!",
            "Japan earthquake disrupts railway and closes bridges",
            "Japan election results confirmed in Tokyo",
        ]
    ):
        row = analyze(candidate(title, i), topic(), NOW)
        rows.append(
            {
                **row,
                **row["analysis"],
                "id": str(i),
                "related_symbols": [],
                "published_at_us": int(NOW.timestamp() * 1e6),
                "summary": "Reporting by Reuters",
            }
        )
    grouped = deduplicate(rows)
    assert len(grouped) == 3
    one = rank(grouped, "world", NOW, {}, "relevance")
    two = rank(list(reversed(grouped)), "world", NOW, {}, "relevance")
    assert [r["id"] for r in one] == [r["id"] for r in two]
    assert all(r["ranking_factors"]["corroboration"] == 0 for r in one)
    assert len({r["cluster_id"] for r in one}) == 2


@pytest.mark.parametrize(
    ("headline", "labels"),
    [
        ("Iran faces new sanctions", {"Politics", "Economics", "Geopolitics"}),
        ("RBI cuts interest rates", {"Economics", "Financial markets"}),
        ("Ceasefire talks in Gaza", {"Politics", "Geopolitics", "Wars and conflicts"}),
        ("Oil supply disruption", {"Commodities", "Geopolitics", "Economics"}),
        ("Security summit opens in Japan", {"Geopolitics"}),
        ("Forced displacement in Sudan", {"Wars and conflicts"}),
    ],
)
def test_international_signals(headline, labels):
    result = analyze(candidate(headline), topic(), NOW)["analysis"]
    assert labels <= set(result["classification_signals"])
    assert labels <= set(result["categories"])
    assert result["primary_category"] in result["categories"]


@pytest.mark.parametrize(
    ("scope", "headline"),
    [
        ("geopolitics", "Summit County animal shelter announces cuts"),
        ("geopolitics", "Climbers approach the summit"),
        ("geopolitics", "Denver Summit FC announces schedule"),
        ("geopolitics", "Students receive diplomas"),
        ("conflict", "Electric vehicle price war deepens"),
        ("conflict", "Trade war raises costs"),
        ("conflict", "Former athlete remembered as a great humanitarian"),
        ("conflict", "Fighting inflation with rate hikes"),
    ],
)
def test_ambiguous_terms_do_not_create_international_events(scope, headline):
    assert analyze(candidate(headline), topic(scope), NOW) is None


def test_combined_news_dates_diagnostics_and_pagination(tmp_path, monkeypatch):
    db = Database(tmp_path / "combined.sqlite")
    settings = Settings(_env_file=None, news_official_enabled=False, news_gdelt_enabled=False)
    n = NewsService(db, InstrumentResolver(settings, db), settings)
    seen = (NOW + timedelta(minutes=1)).isoformat()
    articles = [
        candidate("Election results in Japan"),
        {
            **candidate("Iran sanctions announced", 2),
            "published_at": None,
            "provider_seen_at": seen,
        },
        candidate("Summit FC match", 3),
        candidate("Election results in Japan", 4),
    ]
    monkeypatch.setattr(n.google, "fetch", lambda *a, **kw: articles)
    try:
        n._refresh_one(topic())
        status = n.refresh_status()["items"][0]["providers"]["Google News"]
        assert status["retrieved"] == status["parsed"] == 4
        assert status["classified"] == status["persisted"] == 3
        assert status["rejections"]["off_topic_or_invalid"] == 1
        assert status["category_counts"]["Politics"] == 3
        # Read the persisted snapshot without scheduling other providers.
        monkeypatch.setattr(n, "request_refresh", lambda *_: False)
        assert not db.get_watchlist()
        first = n.general_feed(scope="all", sort="newest", page_size=1)
        second = n.general_feed(scope="all", sort="newest", page_size=1, page=2)
        assert first["count"] == 2
        assert first["items"][0]["provider_seen_at"] == seen
        assert not first["items"][0]["published_at"]
        assert second["items"][0]["published_at"] == NOW.isoformat()
        assert n.general_feed(scope="all", date_from=NOW.isoformat())["count"] == 1
        assert n.general_feed(scope="all", geography="Japan", query="election")["count"] == 1
        assert n.general_feed(scope="all", geography="Japan", query="sanctions")["count"] == 0
        assert n.general_feed(scope="all", sort="importance")["count"] == 2
        assert n.general_feed(scope="all", publisher="Wire 4")["items"][0]["publisher"] == "Wire 4"
    finally:
        n.close()


def test_official_event_time_and_doc_window():
    feature = {
        "properties": {
            "type": "earthquake",
            "time": 1783701200000,
            "updated": 1783701205000,
            "title": "M 6.0 - Japan",
            "url": "https://earthquake.usgs.gov/earthquakes/eventpage/test",
        }
    }
    payload = {"type": "FeatureCollection", "features": [feature]}
    (quake,) = parse_official("U.S. Geological Survey", json.dumps(payload).encode())
    assert quake["occurred_at"] and quake["published_at"] is None

    def respond(req):
        assert req.url.params["timespan"] == "3d"
        assert req.url.params["query"] == discovery("politics", 3)[1]
        return httpx.Response(200, json={"articles": []})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        provider = WorldProvider(1, client, days=3)
        assert not provider.fetch("GDELT", discovery("politics", 3)[1])


def test_official_and_discovery_copy_merge_without_merging_claims():
    title = "NASA announces satellite launch"
    stories = []
    for index, official in enumerate([False, True]):
        row = analyze({**candidate(title, index), "official": official}, topic(), NOW)
        stories.append({**row, **row["analysis"], "id": str(index), "related_symbols": []})
    (story,) = deduplicate(stories)
    assert len(story["attributions"]) == 2
    assert story["evidence"] == ["official statement"]


def test_network_outage_stops_queued_requests(tmp_path):
    from app.services.news import CircuitOpen

    db = Database(tmp_path / "queue.sqlite")
    settings = Settings(_env_file=None)
    service = NewsService(db, InstrumentResolver(settings, db), settings)
    attempts = []

    def fail():
        attempts.append(1)
        raise httpx.ConnectTimeout("example")

    try:
        for _ in range(2):
            service._next_request.clear()
            with pytest.raises(httpx.ConnectTimeout):
                service._measure_fetch("GDELT", fail, {})
        with pytest.raises(CircuitOpen):
            service._measure_fetch("GDELT", fail, {})
        assert len(attempts) == 2
        assert not service._measure_fetch("Google News", lambda: [], {"retrieved": 0})
    finally:
        service.close()
