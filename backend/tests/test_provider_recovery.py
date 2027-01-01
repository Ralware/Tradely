"""Exercise provider transport failures without contacting upstream services."""
import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from app.providers.base import ProviderError, ProviderRateLimited
from app.providers.yahoo_finance import YahooFinanceProvider
from app.services.market_stream import MarketStream
from yfinance.exceptions import YFRateLimitError


def test_stream_reconnect_after_interruption(monkeypatch):
    row = dict(instrument_id="crypto:BINANCE:BTCUSDT", market="crypto", symbol="BTCUSDT")
    quotes, analytics = Mock(), Mock()
    market = SimpleNamespace(settings=SimpleNamespace(market_watchlist_sync_enabled=True))
    stream = MarketStream(None, market, analytics, quotes)
    trade = dict(e="aggTrade", s="BTCUSDT", p="40", T=1750000000000)
    for changes in [dict(s="OTHER"), dict(p="-1"), dict(p="nan"), dict(T="invalid")]:
        assert not stream.ingest_trade(row, trade | changes)
    messages = iter([OSError("interrupted"), [], {"stream": "trades", "data": []},
                     {"stream": "trades", "data": trade}])
    delays = []

    async def receive():
        item = next(messages)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, dict) and item["data"] == trade:
            stream._stop.set()
        return json.dumps(item)

    @asynccontextmanager
    async def connect(*args, **kwargs):
        yield SimpleNamespace(recv=receive)

    async def delay(seconds):
        delays.append(seconds)

    monkeypatch.setattr("app.services.market_stream.connect", connect)
    monkeypatch.setattr(asyncio, "sleep", delay)
    asyncio.run(stream._subscribe({"trades": row, "bars": ("BTCUSDT", "1h")}, temporary=True))
    assert len(delays) == 1 and 1 <= delays[0] <= 2
    analytics.enqueue.assert_called_once_with(row["instrument_id"], "1h", job_type="LIVE_REFRESH")
    assert quotes.ingest_live_quote.call_count == 1
    assert quotes.ingest_live_quote.call_args.args[1]["price"] == 40
    assert stream.status()["reconnects"] == stream.status()["errors"] == 1
    assert stream.status()["connections"] == 0


def test_viewer_subscriptions_do_not_duplicate_portfolio(monkeypatch):
    row = dict(instrument_id="crypto:BINANCE:BTCUSDT", market="crypto", symbol="BTCUSDT")
    db = Mock()
    db.get_watchlist.return_value = [row]
    db.portfolio_revision.return_value = 0
    db.ledger_snapshot.return_value = (0, SimpleNamespace(accounts={}), None)
    stream = MarketStream(db, Mock(), Mock(), Mock())
    stream.retain_view("a", row, "45m")
    assert stream.analytics.live_view_required(row["instrument_id"], "15m")
    subscribed = []

    async def subscribe(streams, **kwargs):
        subscribed.extend(streams)

    sleep = asyncio.sleep

    async def finish(seconds):
        await sleep(0)
        stream._stop.set()

    monkeypatch.setattr(stream, "_subscribe", subscribe)
    monkeypatch.setattr(asyncio, "sleep", finish)
    asyncio.run(stream._serve())
    assert len(set(subscribed)) == len(subscribed) == stream.status()["subscriptions"]
    assert "btcusdt@aggTrade" in subscribed
    stream.release_view("a")
    assert not stream.analytics.live_view_required(row["instrument_id"], "15m")


def test_equity_throttling_and_shutdown(monkeypatch):
    provider = YahooFinanceProvider(ticker=Mock())
    monkeypatch.setattr(provider._stopping, "wait", lambda *_: False)
    assert provider._call(Mock(side_effect=[TimeoutError(), 7])) == 7
    for error in [TimeoutError(), ValueError("possibly delisted"), ProviderError("empty")]:
        with pytest.raises(ProviderError):
            provider._call(Mock(side_effect=error))
    provider._remember_metadata("TEST", dict(currency="GBp", priceHint=2))
    assert provider.price_metadata("TEST")["price_precision"] == 4
    with pytest.raises(ProviderRateLimited):
        provider._call(Mock(side_effect=YFRateLimitError()))
    with pytest.raises(ProviderRateLimited):
        provider._call(lambda: pytest.fail("request during cooldown"))
    provider.stop_requests()
    with pytest.raises(ProviderError, match="shutting down"):
        provider._call(lambda: pytest.fail("request during shutdown"))
