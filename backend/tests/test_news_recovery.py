"""Provider recovery and symbol isolation, with no live traffic."""
from concurrent.futures import Future
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from app.core.database import Database
from app.providers.yahoo_news import YahooFinanceNewsProvider, YahooNewsError
from app.services.news import NewsService, yahoo_symbol_for


def test_fast_completion_and_news_outage(tmp_path, monkeypatch):
    instrument = dict(symbol="MSFT", name="Microsoft", exchange="NASDAQ", market="global",
                      instrument_id="global:NASDAQ:MSFT")
    resolver = SimpleNamespace(get=lambda key: instrument if key == instrument["instrument_id"] else None,
                               resolve_or_raise=lambda value: instrument)
    replies = []
    article = dict(title="Microsoft earnings", relatedTickers=["MSFT"], link="https://example.org/earnings",
                   providerPublishTime=datetime.now(UTC).timestamp(), publisher="Fixture", thumbnail={"resolutions": [
                       {"url": "https://example.org/thumbnail"}]})

    def respond(request):
        replies.append(request)
        return httpx.Response(200, json={"news": [article, article, None], "quotes": [
            None, {}, {"symbol": "MSFT", "longname": "Microsoft Corp"},
            {"symbol": "MSFT", "longname": "Microsoft"}, {"symbol": "OTHER", "longname": "Other"}]})

    db = Database(tmp_path / "news.sqlite3")
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        provider = YahooFinanceNewsProvider(client=client, max_retries=0)
        service = NewsService(db, resolver, SimpleNamespace(), provider)
        service.start()
        service.start()

        def immediate(fn, item):
            done = Future()
            done.set_result(fn(item))
            return done

        monkeypatch.setattr(service._executor, "submit", immediate)
        monkeypatch.setattr(db, "get_watchlist", lambda: [{}, instrument])
        assert service.resolve_instrument("MSFT") == service.resolve_instrument(instrument_id=instrument["instrument_id"])
        assert service.search_instruments("Microsoft")["count"] == 1
        with pytest.raises(ValueError):
            service.resolve_instrument(instrument_id="missing")
        with pytest.raises(ValueError):
            service.resolve_instrument("?")
        with pytest.raises(ValueError):
            service.search_instruments(" ")
        assert not service.request_refresh({})
        assert service.refresh_watchlist() == 1
        assert service.refresh_watchlist() == 0
        feed = service.symbol_feed(instrument)
        assert not feed["stale"] and feed["count"] == 1
        assert feed["items"][0]["title"] == article["title"]
        assert feed["items"][0]["canonical_url"] == article["link"]
        assert service.general_feed()["count"] == 0  # No actual SQLite Watchlist membership
        assert service.refresh_status(instrument)["failures"] == 0

        def unavailable(*args):
            raise YahooNewsError("limited", status_code=429)

        monkeypatch.setattr(provider, "get_symbol_articles", unavailable)
        assert service.request_refresh(instrument, respect_cooldown=False)
        assert service.refresh_status()["failures"] == 1
        assert service.general_feed()["stale"]
        failed = service.symbol_feed(instrument)
        assert failed["stale"] and failed["items"] == feed["items"]
        assert failed["error_code"] == "http_429"
        service.close()


@pytest.mark.parametrize("status", [403, 429, 503, 302, 404])
def test_provider_failure_is_visible(status):
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(status))) as client:
        provider = YahooFinanceNewsProvider(client=client, max_retries=0)
        with pytest.raises(YahooNewsError):
            provider.get_symbol_articles("MSFT", "Microsoft")


def test_news_reconnect_and_invalid_payloads():
    sequence = iter([httpx.ReadTimeout("timeout"), httpx.ConnectError("offline"), b"malformed", b"[]",
                     b"{}", b"{}", b"<!DOCTYPE rss>", b"{}", b"<rss><channel><item>"
                     b"<title>Microsoft earnings</title><link>https://example.org/news</link>"
                     b"<pubDate>Mon, 02 Jun 2025 10:30:00 GMT</pubDate></item></channel></rss>"])

    def respond(request):
        result = next(sequence)
        if isinstance(result, Exception):
            raise result
        return httpx.Response(200, content=result)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        provider = YahooFinanceNewsProvider(client=client, max_retries=0)
        for _ in range(4):
            with pytest.raises(YahooNewsError):
                provider.search("Microsoft")
        assert provider.search_instruments("MSFT") == []
        with pytest.raises(YahooNewsError, match="prohibited"):
            provider.get_symbol_articles("Microsoft", "Microsoft")
        articles = provider.get_symbol_articles("Microsoft", "Microsoft")
        assert len(articles) == 1 and articles[0]["title"] == "Microsoft earnings"


def test_exchange_aware_headline_lookup():
    assert yahoo_symbol_for(dict(market="india", exchange="NSE", symbol="ABC")) == "ABC.NS"
    assert yahoo_symbol_for(dict(market="india", exchange="BSE", symbol="ABC")) == "ABC.BO"
    assert yahoo_symbol_for(dict(market="crypto", symbol="BTCUSDT")) == "BTC-USD"
    assert yahoo_symbol_for(dict(market="crypto", symbol="ETH-USD")) == "ETH-USD"
    assert yahoo_symbol_for(dict(symbol="BRK.B")) == "BRK-B"
    assert yahoo_symbol_for(dict(symbol="ABC.NS")) == "ABC.NS"
    for invalid in [{}, dict(symbol="ABC", market="india"), dict(symbol="ETHBTC", market="crypto")]:
        with pytest.raises(ValueError):
            yahoo_symbol_for(invalid)


def test_news_candidate_mapping_requires_verified_listing_and_name(tmp_path):
    india = dict(symbol="TEST", exchange="NSE", market="india", name="Test")
    crypto = dict(symbol="BTCUSDT", exchange="BINANCE", market="crypto", name="Bitcoin")

    def missing(value):
        raise ValueError("unknown listing")

    def resolve(symbol, **kwargs):
        instrument = {"TEST": india, "BTCUSDT": crypto}.get(symbol)
        return {"status": "resolved" if instrument else "missing", "instrument": instrument}

    def search(value):
        if value == "offline":
            raise YahooNewsError("offline")
        return [{"yahoo_symbol": "BTC-USD", "name": "Bitcoin USD"}]

    resolver = SimpleNamespace(resolve_or_raise=missing, resolve=resolve)
    provider = SimpleNamespace(search_instruments=search, close=lambda: None)
    service = NewsService(Database(tmp_path / "mapping.sqlite3"), resolver, SimpleNamespace(), provider)
    try:
        assert service.resolve_instrument("TEST.NS") == india
        assert service.resolve_instrument("BTC-USD") == crypto
        for query in ("OTHER", "offline"):
            with pytest.raises(ValueError, match="unknown listing"):
                service.resolve_instrument(query)
        for symbol, expected in (("TEST.NS", india), ("BTC-USD", crypto)):
            assert service._map_yahoo_candidate({"yahoo_symbol": symbol, "name": expected["name"]}) == expected
            assert service._map_yahoo_candidate({"yahoo_symbol": symbol, "name": "Other"}) is None
    finally:
        service.close()
