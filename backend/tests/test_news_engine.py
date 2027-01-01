"""News-only identity, provider and ranking contracts. All I/O is local."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event

import httpx
import pytest
from app.core.config import Settings
from app.core.database import Database
from app.instruments.resolver import InstrumentResolver
from app.providers.google_news import GoogleNewsProvider, parse_rss
from app.providers.yahoo_news import MAX_RESPONSE_BYTES, safe_http_url
from app.services.news import NewsService
from app.services.news_analysis import analyze, deduplicate
from app.services.news_identity import identity, queries

NOW = datetime.now(UTC)


@pytest.fixture
def service(tmp_path):
    db = Database(tmp_path / "news.sqlite3")
    settings = Settings(_env_file=None, market_discovery_enabled=False)
    engine = NewsService(db, InstrumentResolver(settings, db), settings)
    try:
        yield engine
    finally:
        engine.close()


def story(title, **fields):
    return {
        "title": title,
        "article_url": "https://wire.example/story?utm_source=feed",
        "publisher": "Reuters",
        "published_at": NOW.isoformat(),
        **fields,
    }


@pytest.mark.parametrize(
    ("symbol", "entity", "yahoo"),
    [
        ("BINANCE:BTCUSDT.P", "Bitcoin", "BTC-USD"),
        ("BINANCE:ETHUSDT.P", "Ethereum", "ETH-USD"),
        ("BINANCE:SOLUSDT", "Solana", "SOL-USD"),
        ("BINANCE:LINKUSDT", "Chainlink", "LINK-USD"),
        ("BINANCE:NEARUSDT", "NEAR Protocol", "NEAR-USD"),
        ("BINANCE:OPUSDT", "Optimism", "OP-USD"),
        ("BINANCE:ONEUSDT", "Harmony", "ONE-USD"),
        ("NSE:RELIANCE", "Reliance Industries", "RELIANCE.NS"),
        ("NSE:TCS", "Tata Consultancy Services", "TCS.NS"),
        ("NASDAQ:AAPL", "Apple Inc.", "AAPL"),
        ("NASDAQ:NVDA", "NVIDIA Corporation", "NVDA"),
        ("OANDA:XAUUSD", "Gold", None),
        ("FX:EURUSD", "Euro / US Dollar", "EURUSD=X"),
        ("NSE:NIFTY", "NIFTY 50", "^NSEI"),
        ("LSE:SHEL", "Shell plc", "SHEL.L"),
    ],
)
def test_identity(service, symbol, entity, yahoo):
    row = service.resolve_instrument(symbol)
    target = identity(row)
    assert (target["tradingview_symbol"], target["entity"], target["yahoo_symbol"]) == (
        symbol,
        entity,
        yahoo,
    )
    assert target["symbol"] == symbol.split(":")[1]
    assert all(".P" not in term and "USDT" not in term for term in queries(target))
    assert service.search_instruments(symbol)["items"][0]["instrument_id"] == row["instrument_id"]
    assert service.resolve_instrument(instrument_id=row["instrument_id"]) == row


def test_discovery_and_templates(service, monkeypatch):
    def lookup(query):
        return [
            {
                "yahoo_symbol": query,
                "name": "Example Tracker",
                "quote_type": "ETF",
                "exchange_code": "PCX",
            }
        ]

    monkeypatch.setattr(service.provider, "search_instruments", lookup)
    row = service.search_instruments("NYSEARCA:TEST")["items"][0]
    assert row["asset_class"] == "etf"
    assert queries(row, {"etf": ["{name} {ticker} holdings"]}) == ["Example Tracker TEST holdings"]
    assert service.resolve_instrument(instrument_id=row["instrument_id"])["name"] == row["name"]
    assert not service.search_instruments("NYSE:TEST")["items"]
    with pytest.raises(ValueError):
        service.resolve_instrument("FX:INVALID")


@pytest.mark.parametrize(
    ("symbol", "irrelevant", "relevant"),
    [
        (
            "SOL",
            "SOL foundation awards students with scholarships",
            "Solana SOL token gains after network upgrade",
        ),
        (
            "LINK",
            "Follow the LINK to the Bitcoin market guide",
            "Chainlink LINK token launches a new blockchain protocol",
        ),
        (
            "NEAR",
            "Bitcoin trades NEAR a market high",
            "NEAR Protocol blockchain upgrade attracts developers",
        ),
        (
            "OP",
            "OP says markets are optimistic",
            "Optimism OP token price falls after security breach",
        ),
        (
            "ONE",
            "ONE crypto market to watch today",
            "Harmony ONE token rallies on exchange listing",
        ),
        (
            "OP",
            "Optimism returns to the crypto market",
            "Optimism network launches blockchain upgrade",
        ),
    ],
)
def test_ambiguous_tickers(service, symbol, irrelevant, relevant):
    target = identity(service.resolve_instrument(f"BINANCE:{symbol}USDT"))
    assert analyze(story(irrelevant), target, NOW) is None
    assert analyze(story(relevant), target, NOW)["analysis"]["relevance_score"] >= 60
    assert analyze(story(symbol), target, NOW) is None


def test_scoring_and_entity_relative_sentiment(service):
    apple = identity(service.resolve_instrument("NASDAQ:AAPL"))
    gold = identity(service.resolve_instrument("OANDA:XAUUSD"))
    assert analyze(story("Apple orchard fruit prices rise"), apple, NOW) is None
    assert analyze(story("Gold jewellery prices cut for wedding season"), gold, NOW) is None
    assert (
        analyze(story("Gold price steady as interest rates rise"), gold, NOW)["analysis"][
            "sentiment"
        ]
        == "unclassified"
    )
    fx = identity(service.resolve_instrument("FX:EURUSD"))
    indirect = analyze(story("Federal Reserve holds interest rates steady"), fx, NOW)["analysis"]
    assert not indirect["direct"] and 40 <= indirect["relevance_score"] < 60
    assert "Monetary policy" in indirect["categories"]
    title = "Apple shares rise after AAPL earnings, NVIDIA shares fall"
    score = analyze(story(title), apple, NOW)["analysis"]
    assert 80 <= score["relevance_score"] <= 100 and score["sentiment"] == "bullish"
    assert (
        analyze(story(title), identity(service.resolve_instrument("NASDAQ:NVDA")), NOW)["analysis"][
            "sentiment"
        ]
        == "bearish"
    )
    assert (
        analyze(story("Apple stock flat after earnings"), apple, NOW)["analysis"]["sentiment"]
        == "neutral"
    )
    assert (
        analyze(story("AAPL shares rise then Apple shares fall"), apple, NOW)["analysis"][
            "sentiment"
        ]
        == "mixed"
    )
    assert (
        analyze(story(title, publisher=None, published_at=None), apple, NOW)["analysis"][
            "relevance_score"
        ]
        == 100
    )
    assert (
        analyze(story(title), apple, NOW, {"finance": 0, "entity": 100})["analysis"][
            "relevance_score"
        ]
        >= 90
    )
    assert (
        analyze(story(title, publisher="Wire"), apple, NOW)["analysis"]["relevance_score"]
        < score["relevance_score"]
    )


def test_rss_security_metadata_and_search():
    rss = b"""<rss><channel><item><title>Gold prices rise - Wire</title><source>Wire</source>
        <link>https://news.google.com/rss/articles/example</link><description>&lt;b&gt;Gold futures&lt;/b&gt;</description>
        </item><item><title>Unsafe</title><link>javascript:alert(1)</link></item></channel></rss>"""
    (row,) = parse_rss(rss)
    assert row["title"] == "Gold prices rise" and row["publisher"] == "Wire"
    assert row["summary"] == "Gold futures" and row["published_at"] is None
    for raw in [
        b"<rss>",
        b"<html/>",
        b"<!DOCTYPE x><rss/>",
        b"x" * (MAX_RESPONSE_BYTES + 1),
        '<!DOCTYPE x [<!ENTITY test "danger">]><rss/>'.encode("utf-16"),
    ]:
        with pytest.raises(ValueError):
            parse_rss(raw)
    for unsafe in [
        "https://127.0.0.1/x",
        "http://localhost/",
        "file:///secret",
        "http://[::1]/",
        "https://169.254.169.254/",
        "https://user@wire.example/x",
        "https://wire.example\\@local/",
    ]:
        assert not safe_http_url(unsafe)

    def respond(request):
        if request.url.host == "news.google.com":
            assert "Gold & rates" in request.url.params["q"]
            assert "x-goog-api-key" not in request.headers
            return httpx.Response(200, content=rss)
        assert request.headers["x-goog-api-key"] == "test-only"
        assert "test-only" not in str(request.url)
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "title": "Gold prices",
                        "link": "https://wire.example/a",
                        "pagemap": {
                            "metatags": [
                                {"og:site_name": "Wire", "article:published_time": NOW.isoformat()}
                            ]
                        },
                    }
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        provider = GoogleNewsProvider(
            Settings(news_google_search_key="test-only", news_google_search_engine="fixture"),
            client,
        )
        assert provider.fetch(["Gold & rates"]) == [row]
        assert provider.fetch(["Gold"], search=True)[0]["publisher"] == "Wire"


@pytest.mark.parametrize("status", [302, 429, 503])
def test_google_rejects_redirect_and_errors(status):
    called = []

    def respond(request):
        called.append(request.url.host)
        return httpx.Response(status, headers={"Location": "http://127.0.0.1/"})

    with httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True) as client:
        with pytest.raises(httpx.HTTPStatusError):
            GoogleNewsProvider(Settings(), client).fetch(["test"])
    assert called == ["news.google.com"]


def test_parallel_coalescing_filtering_expiry_and_failure_isolation(service, monkeypatch):
    target = service.resolve_instrument("NASDAQ:AAPL")
    started = Barrier(3, timeout=5)
    release = Event()
    title = "Apple shares rise after AAPL reports quarterly earnings"
    calls = []

    def yahoo(*args):
        calls.append("yahoo")
        started.wait()
        release.wait(5)
        return [
            story(title),
            story(
                "Apple stock falls after new regulatory lawsuit",
                publisher="Wire",
                article_url="https://wire.example/lawsuit",
            ),
        ]

    def google(*args):
        calls.append("google")
        started.wait()
        release.wait(5)
        return [
            story(
                title + "!",
                source="Google News",
                article_url="https://news.google.com/rss/articles/1",
            )
        ]

    monkeypatch.setattr(service.provider, "get_symbol_articles", yahoo)
    monkeypatch.setattr(service.google, "fetch", google)
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(pool.map(service.request_refresh, [target] * 12)) == 1
    started.wait()
    future = service._futures[target["instrument_id"]]
    release.set()
    future.result(timeout=10)
    feed = service.symbol_feed(target)
    assert feed["count"] == 2 and len(calls) == 2
    (item,) = service.symbol_feed(
        target, publisher="Reuters", category="Earnings", sentiment="bullish"
    )["items"]
    assert set(item["providers"]) == {"Yahoo Finance", "Google News"}
    assert item["article_url"].startswith("https://wire.example")
    assert not service.symbol_feed(target, sentiment="mixed")["items"]
    assert not service.request_refresh(target)
    monkeypatch.setattr("app.services.news._now", lambda: NOW + timedelta(minutes=15))
    monkeypatch.setattr(
        service.google, "fetch", lambda *args: (_ for _ in ()).throw(httpx.ReadTimeout("offline"))
    )
    monkeypatch.setattr(
        service.provider,
        "get_symbol_articles",
        lambda *args: [
            story("Apple shares fall on weak earnings", article_url="https://other.example/report")
        ],
    )
    assert service.request_refresh(target)
    service._executor.submit(lambda: None).result()
    for future in list(service._futures.values()):
        future.result(timeout=10)
    result = service.symbol_feed(target, sort="newest")
    assert result["provider_status"] == "partial" and result["count"] == 3
    assert result["providers"] == {"Yahoo Finance": "available", "Google News": "unavailable"}


def test_syndication(service):
    target = identity(service.resolve_instrument("NASDAQ:AAPL"))
    rows = []
    for i, title in enumerate(
        [
            "Apple shares rise after quarterly earnings beat analyst estimates",
            "Apple shares rise after quarterly earnings beat analysts estimates",
        ]
    ):
        item = analyze(story(title, article_url=f"https://wire.example/{i}"), target, NOW)
        rows.append({**item, **item["analysis"], "related_symbols": ["AAPL"]})
    assert len(deduplicate(rows)) == 1


def wait_for_jobs(service):
    with service._guard:
        jobs = list(service._futures.values())
    for job in jobs:
        job.result(timeout=10)


def test_watchlist_isolation_and_cache_restart(service, monkeypatch):
    from app.core.models import WatchlistItem

    calls = []

    def yahoo(symbol, name):
        calls.append(name)
        return [story("Apple shares rise as NVIDIA shares fall after earnings")]

    monkeypatch.setattr(service.provider, "get_symbol_articles", yahoo)
    monkeypatch.setattr(service.google, "fetch", lambda *a: [])
    assert not service.general_feed()["items"] and not calls
    for symbol in ("AAPL", "NVDA"):
        target = service.resolve_instrument(f"NASDAQ:{symbol}")
        service.db.add_watchlist(WatchlistItem(instrument_id=target["instrument_id"]))
    assert service.refresh_watchlist() == 2
    wait_for_jobs(service)
    (item,) = service.general_feed()["items"]
    assert item["related_symbols"] == ["AAPL", "NVDA"]
    restarted = NewsService(service.db, service.resolver, service.settings)
    try:
        for symbol, sentiment in [("AAPL", "bullish"), ("NVDA", "bearish")]:
            instrument = restarted.resolve_instrument(f"NASDAQ:{symbol}")
            assert restarted.symbol_feed(instrument)["items"][0]["sentiment"] == sentiment
            assert service.db.remove_watchlist(symbol, "global", "NASDAQ")
        assert not restarted.general_feed()["items"]
        assert len(calls) == 2
    finally:
        restarted.close()


def test_rate_limit_is_shared_but_healthy_sources_keep_their_ttl(service, monkeypatch):
    clock = [NOW]
    calls = []

    def google(*args):
        calls.append("google")
        response = httpx.Response(
            429,
            headers={"Retry-After": "120"},
            request=httpx.Request("GET", "https://news.google.com"),
        )
        response.raise_for_status()

    monkeypatch.setattr("app.services.news._now", lambda: clock[0])
    monkeypatch.setattr(service.google, "fetch", google)
    monkeypatch.setattr(
        service.provider, "get_symbol_articles", lambda *args: calls.append("yahoo") or []
    )
    target = service.resolve_instrument("NASDAQ:AAPL")
    service.symbol_feed(target)
    wait_for_jobs(service)
    service.symbol_feed(service.resolve_instrument("NASDAQ:NVDA"))
    wait_for_jobs(service)
    clock[0] += timedelta(seconds=65)
    assert not service.request_refresh(target)
    clock[0] += timedelta(seconds=60)
    assert service.request_refresh(target)
    wait_for_jobs(service)
    assert calls.count("google") == calls.count("yahoo") == 2


def test_topic_filters_and_provider_outage(service, monkeypatch):
    def unavailable(*args):
        raise httpx.ReadTimeout("offline")

    monkeypatch.setattr(service.provider, "discover", unavailable)
    monkeypatch.setattr(
        service.google,
        "fetch",
        lambda *a: [
            story("Federal Reserve interest rates drive forex markets", source="Google News"),
            story("Market update", source="Google News", article_url="https://wire.example/two"),
        ],
    )
    service.general_feed(scope="forex")
    wait_for_jobs(service)
    topic = service.general_feed(scope="forex", category="Monetary policy")
    assert topic["provider_status"] == "partial"
    assert topic["count"] == 1 and topic["items"][0]["sentiment"] == "unclassified"
    assert not service.general_feed()["items"]


def test_publisher_metadata_is_opt_in_pinned_and_robots_aware(monkeypatch):
    from app.providers.publisher_metadata import enrich

    requests = []
    policy = ["User-agent: *\nAllow: /"]

    def respond(request):
        assert request.url.host == "93.184.216.34"
        assert request.headers["host"] == request.extensions["sni_hostname"] == "wire.example"
        requests.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=policy[0])
        return httpx.Response(
            200,
            html='<head><meta property="og:description" content="Short summary">'
            '<link rel="canonical" href="https://other.example/rewrite"></head><body>Ignored</body>',
        )

    address = ["127.0.0.1"]
    monkeypatch.setattr("socket.getaddrinfo", lambda *a, **kw: [(0, 0, 0, "", (address[0], 443))])
    row = story("Apple shares rise")
    allowed = ["wire.example"]
    transport = httpx.MockTransport(respond)
    assert enrich(row, allowed, transport=transport) == row
    address[0] = "93.184.216.34"
    assert enrich(row, [], transport=transport) == row
    assert not requests
    result = enrich(row, allowed, transport=transport)
    assert result["summary"] == "Short summary" and "canonical_url" not in result
    policy[0] = "User-agent: *\nDisallow: /story"
    assert enrich(row, allowed, transport=transport) == row
    assert requests == ["/robots.txt", "/story", "/robots.txt"]


def test_external_etf_cache_survives_discovery_outage(service, monkeypatch):
    def search(query):
        return [
            {
                "yahoo_symbol": "TEST",
                "name": "Example Tracker",
                "quote_type": "ETF",
                "exchange_code": "PCX",
            }
        ]

    monkeypatch.setattr(service.provider, "search_instruments", search)
    monkeypatch.setattr(service.provider, "get_symbol_articles", lambda *a: [])
    monkeypatch.setattr(
        service.google,
        "fetch",
        lambda *a: [story("Example Tracker TEST ETF sees record fund flows", source="Google News")],
    )
    instrument = service.resolve_instrument("NYSEARCA:TEST")
    service.symbol_feed(instrument)
    wait_for_jobs(service)
    restarted = NewsService(service.db, service.resolver, service.settings)
    try:
        monkeypatch.setattr(
            restarted.provider, "search_instruments", lambda *a: pytest.fail("Unexpected discovery")
        )
        listing = restarted.resolve_instrument(instrument_id=instrument["instrument_id"])
        (item,) = restarted.symbol_feed(listing)["items"]
        assert listing == instrument and item["relevance_band"] == "highly_relevant"
    finally:
        restarted.close()


@pytest.mark.parametrize(
    "pair,headline",
    [
        ("XRP", "XRP price climbs on fresh ETF inflows"),
        ("XRP", "XRP Ledger upgrade goes live"),
        ("ALGO", "Algorand gains after mainnet upgrade"),
        ("SOL", "SOL price drops after exchange listing"),
        ("ONE", "Harmony announces token swap on December 15th"),
    ],
)
def test_crypto_market_context_without_generic_crypto_word(service, pair, headline):
    target = identity(service.resolve_instrument(f"BINANCE:{pair}USDT"))
    result = analyze(story(headline), target, NOW)
    assert result and result["analysis"]["direct"]
    assert analyze(story("Market prices climb after ETF inflows"), target, NOW) is None
