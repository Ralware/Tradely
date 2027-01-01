"""News controls and cancellation against the production bundle."""

import os
import socket
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect
from test_fresh_install import run_app
from test_superview import BTC, ETH, VIEW, market_fixture


def feed(instrument):
    symbol = instrument.split(":")[-1]
    return {
        "instrument": {"instrument_id": instrument, "symbol": symbol},
        "items": [
            {
                "id": instrument,
                "title": f"{symbol} market update",
                "related_symbols": [symbol],
                "article_url": "https://wire.example/update",
                "publisher": "Wire",
                "published_at": None,
            }
        ],
        "count": 1,
        "refresh_status": "ready",
        "publishers": ["Wire"],
        "categories": ["Market movements"],
    }


def test_switch_cancels_previous_news(page, site):
    market_fixture(page)
    pending = []
    page.route("**/api/news/BTCUSDT?**", lambda route: pending.append(route))
    page.route("**/api/news/ETHUSDT?**", lambda route: route.fulfill(json=feed(ETH)))
    with page.expect_request("**/api/news/BTCUSDT?**"):
        page.goto(site + VIEW)
    page.get_by_role("button", name="Instrument news", exact=True).click()
    expect(page.get_by_text("Updating headlines…")).to_be_visible()
    page.get_by_role("button", name="BTCUSDT", exact=True).click()
    page.get_by_role("option", name="ETHUSDT").click()
    expect(page.get_by_text("ETHUSDT market update")).to_be_visible()
    assert pending
    pending[0].fulfill(json=feed(BTC))
    expect(page.locator(".research-canvas canvas").first).to_be_visible()
    expect(page.get_by_text("BTCUSDT market update")).to_have_count(0)
    expect(page.get_by_text("ETHUSDT market update")).to_be_visible()


def test_news_filters_reach_backend(page, site):
    requests = []

    def response(route):
        requests.append(parse_qs(urlsplit(route.request.url).query))
        route.fulfill(json=feed(ETH))

    page.route("**/api/news?**", response)
    page.goto(site + "/news?news_scope=watchlist&news_sort=relevance")
    expect(page.get_by_text("ETHUSDT market update")).to_be_visible()
    assert requests[-1]["scope"] == ["watchlist"]
    for name, value in [
        ("Sort by", "newest"),
        ("Publisher", "Wire"),
        ("Category", "Market movements"),
        ("Headline sentiment", "bullish"),
        ("Feed", "forex"),
    ]:
        with page.expect_response("**/api/news?**"):
            page.get_by_role("combobox", name=name).select_option(value)
    assert requests[-2]["sentiment"] == ["bullish"]
    assert requests[-2]["publisher"] == ["Wire"] and requests[-2]["category"] == [
        "Market movements"
    ]
    assert requests[-1]["scope"] == ["forex"] and requests[-1]["sort"] == ["newest"]
    assert "publisher" not in requests[-1] and "category" not in requests[-1]
    assert "sentiment" not in requests[-1]
    expect(page.get_by_role("combobox", name="Headline sentiment")).to_be_disabled()


@pytest.mark.skipif(os.getenv("TRADELY_NEWS_LIVE") != "1", reason="Opt-in live news requests")
def test_live_news_restart(page, tmp_path, pytestconfig, monkeypatch):
    # Use new ephemeral ports to avoid reusing a just-terminated Windows listener.
    def server():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        return run_app(pytestconfig.rootpath, tmp_path, port, background_work=False)

    monkeypatch.setenv("NEWS_GOOGLE_ENABLED", "true")
    monkeypatch.setenv("NEWS_GOOGLE_SEARCH_KEY", "")
    monkeypatch.setenv("NEWS_PUBLISHER_HOSTS", "[]")
    path = "/api/news/AAPL?instrument_id=global%3ANASDAQ%3AAAPL"
    with server() as base:
        page.goto(base + "/news?news_scope=watchlist")
        expect(page.get_by_text("No matching headlines")).to_be_visible()
        assert not page.request.get(base + "/api/news/status").json()["items"]
        page.get_by_role("combobox", name="Search supported instruments").fill("NASDAQ:AAPL")
        page.get_by_role("option", name="AAPL Apple Inc.").click()
        expect(page.locator(".news li a").first).to_be_visible(timeout=45000)
        for _ in range(60):
            data = page.request.get(base + path).json()
            if data["refresh_status"] != "refreshing":
                break
            time.sleep(0.5)
        assert data["providers"] == {"Yahoo Finance": "available", "Google News": "available"}
        assert data["count"] > 0
        print("Live combined story count", data["count"])
        for width in (1280, 390):
            page.set_viewport_size({"width": width, "height": 850})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.goto("about:blank")
    with server() as base:
        restored = page.request.get(base + path).json()
        assert restored["count"] == data["count"] and not restored["stale"]
        assert not page.request.get(base + "/api/news").json()["count"]


def test_top_bar_news_pagination_and_resize(page, site):
    market_fixture(page)
    requests = []

    def news(route):
        query = parse_qs(urlsplit(route.request.url).query)
        requests.append(query)
        start = (int(query["page"][0]) - 1) * 20
        data = feed(BTC)
        template = data["items"][0]
        data["count"] = 24
        data["items"] = [
            dict(template, id=str(i), title="Bitcoin report " + str(i + 1))
            for i in range(start, min(24, start + 20))
        ]
        route.fulfill(json=data)

    page.route("**/api/news/BTCUSDT?**", news)
    page.goto(site + VIEW)
    toolbar = page.locator(".sv-top")
    news_toggle = toolbar.get_by_role("button", name="Instrument news", exact=True)
    event_toggle = toolbar.get_by_role("button", name="News options", exact=True)
    expect(news_toggle.locator("svg.lucide-radio")).to_be_visible()
    expect(event_toggle.locator("svg.lucide-chevron-down")).to_be_visible()
    news_toggle.click()
    panel = page.get_by_role("region", name="Instrument headlines")
    expect(panel.locator("article")).to_have_count(20)
    assert requests[-1]["sort"] == ["newest"]
    panel.get_by_role("button", name="Load more headlines").click()
    expect(panel.locator("article")).to_have_count(24)
    expect(panel.get_by_text("24 of 24 headlines")).to_be_visible()
    panel.get_by_label("Sort headlines").select_option("relevance")
    expect(panel.locator("article")).to_have_count(20)
    assert requests[-1]["sort"] == ["relevance"]
    event_toggle.click()
    page.get_by_role("button", name="News Events", exact=True).click()
    page.keyboard.press("Escape")
    for width in (1440, 1280, 1200, 1024, 768, 390, 360):
        page.set_viewport_size({"width": width, "height": 820})
        expect(news_toggle).to_be_in_viewport()
        expect(event_toggle).to_be_in_viewport()
        expect(panel.get_by_role("button", name="Close news")).to_be_in_viewport()
        assert toolbar.evaluate("el => el.scrollWidth <= el.clientWidth+1"), width
        assert panel.evaluate("el => el.scrollWidth <= el.clientWidth+1"), width
    news_toggle.focus()
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    expect(news_toggle).to_be_focused()


def test_grid_retry_and_refresh_keep_loaded_pages(page, site):
    pages = []

    def respond(route):
        n = int(parse_qs(urlsplit(route.request.url).query)["page"][0])
        pages.append(n)
        if n == 2 and pages.count(2) == 1:
            route.fulfill(status=503, json={"detail": "Temporary error"})
            return
        ids = list(range(20)) if n == 1 else [19, 20, 20]
        items = [dict(id=str(i), title=f"Item {i}", publisher="Sample", related_symbols=[],
                      article_url=f"https://example.org/{i}", published_at=None) for i in ids]
        route.fulfill(json=dict(items=items, count=21, page=n, page_size=20))

    page.route("**/api/news?**", respond)
    page.goto(site + "/news")
    more = page.get_by_role("button", name="Load more headlines")
    cards = page.locator(".news-card")
    more.click()
    expect(page.get_by_text("Temporary error", exact=False)).to_be_visible()
    expect(cards).to_have_count(20)
    more.click()
    expect(cards).to_have_count(21)
    with page.expect_response("**/api/news?**"):
        page.get_by_role("button", name="Refresh News").click()
    expect(more).to_have_count(0)
    expect(cards).to_have_count(21)
    expect(cards.last).to_contain_text("Item 20")
    assert pages == [1, 2, 2, 1]


@pytest.mark.skipif(not os.getenv("TRADELY_WORLD_URL"), reason="Opt-in live international news")
def test_live_empty_watchlist_global_discovery(page):
    base = os.environ["TRADELY_WORLD_URL"].rstrip("/")
    assert page.request.get(base + "/api/watchlist").json()["items"] == []
    page.goto(base + "/news")
    cards = page.locator(".news-card")
    expect(cards.first).to_be_visible(timeout=60000)
    for scope, category in [("politics", "Politics"), ("geopolitics", "Geopolitics"),
                            ("conflict", "Wars and conflicts"), ("world", None), ("general", None)]:
        page.get_by_label("Feed", exact=True).select_option(scope)
        expect(cards.first).to_be_visible(timeout=60000)
        data = page.request.get(base + "/api/news?scope=" + scope + "&sort=newest").json()
        assert data["count"] and (not category or all(category in a["categories"] for a in data["items"]))
        expect(cards.first).to_contain_text(data["items"][0]["title"], timeout=10000)
        assert all(a["article_url"].startswith(("https://", "http://")) for a in data["items"])
        print(scope, data["count"], data["providers"])
