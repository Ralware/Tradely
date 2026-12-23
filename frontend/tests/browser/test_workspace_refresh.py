"""Verify that financial workspaces keep their chrome and coherent data during refresh."""

from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect


def test_watchlist_filter_and_menu_survive_refresh_failure(page, site):
    instruments = [{"instrument_id": f"global:NASDAQ:{symbol}", "symbol": symbol,
                    "name": name, "market": "global", "exchange": "NASDAQ"}
                   for symbol, name in [("AAPL", "Apple"), ("MSFT", "Microsoft")]]
    page.route("**/api/watchlist", lambda route: route.fulfill(json={"items": instruments}))
    page.goto(site)
    watchlist = page.get_by_role("region", name="Watchlist quotes")
    expect(watchlist.get_by_role("row", name="Open analysis for AAPL")).to_be_visible()
    search = page.get_by_role("textbox", name="Filter watchlist")
    search.fill("Microsoft")
    expect(watchlist.get_by_role("row", name="Open analysis for AAPL")).to_have_count(0)
    opener = watchlist.get_by_role("button", name="Actions for MSFT")
    opener.focus()
    opener.press("Enter")
    menu = page.get_by_role("menu", name="Instrument actions")
    expect(menu.get_by_role("menuitem", name="View Analysis")).to_be_focused()
    page.keyboard.press("End")
    expect(menu.get_by_role("menuitem", name="Remove")).to_be_focused()
    page.keyboard.press("Escape")
    expect(opener).to_be_focused()
    expect(menu).to_be_hidden()

    page.unroute("**/api/watchlist")
    page.route("**/api/watchlist", lambda route: route.fulfill(status=503, json={"detail": "Fixture unavailable"}))
    page.get_by_role("button", name="Refresh watchlist data").click()
    expect(page.get_by_text("Showing the last available watchlist.", exact=False)).to_contain_text("Fixture unavailable")
    expect(search).to_have_value("Microsoft")
    expect(opener).to_be_visible()


def news_fixture(key, title, count=21, page=1):
    return {"items": [{"id": key, "title": title, "article_url": f"https://example.com/{key}",
                       "publisher": "Fixture", "published_at": "2025-01-01T12:00:00Z", "related_symbols": []}],
            "count": count, "page": page, "page_size": 20, "stale": False}


def test_news_keeps_the_latest_filter_identity_across_pagination_and_history(page, site):
    pending = []

    def market_feed(route):
        if parse_qs(urlsplit(route.request.url).query)["page"] == ["2"]:
            pending.append(route)
        else:
            route.fulfill(json=news_fixture("general", "Market fixture headline"))

    page.route("**/api/news?**", market_feed)
    page.route("**/api/news/AAPL?**", lambda route: route.fulfill(json=news_fixture("apple", "Apple fixture headline", 1)))
    page.route("**/api/news/search?**", lambda route: route.fulfill(json={"items": [{
        "instrument_id": "global:NASDAQ:AAPL", "symbol": "AAPL", "name": "Apple",
        "exchange": "NASDAQ", "market": "global",
    }]}))
    page.goto(site + "/news?news_date_from=2025-01-01&news_date_to=2025-01-02")
    expect(page.get_by_text("Market fixture headline")).to_be_visible()
    with page.expect_request(lambda request: "/api/news?" in request.url and "page=2" in request.url):
        page.get_by_role("button", name="Load more headlines").click()
    expect(page.get_by_role("button", name="Load more headlines")).to_be_disabled()

    search = page.get_by_role("combobox", name="Search supported instruments")
    search.fill("Apple")
    option = page.get_by_role("option", name="AAPL Apple", exact=True)
    expect(option.locator(":scope > span")).to_have_text(["AAPL", "Apple"])
    search.press("ArrowDown")
    expect(option).to_have_attribute("aria-selected", "true")
    search.press("Enter")
    expect(page.get_by_text("Apple fixture headline")).to_be_visible()
    pending[0].fulfill(json=news_fixture("obsolete", "Obsolete page-two headline", page=2))
    expect(page.get_by_text("Obsolete page-two headline")).to_have_count(0)
    expect(page.get_by_text("Market fixture headline")).to_have_count(0)

    page.go_back()
    expect(page.get_by_text("Market fixture headline")).to_be_visible()
    page.go_forward()
    expect(page.get_by_text("Apple fixture headline")).to_be_visible()
    expect(page.get_by_text("Market fixture headline")).to_have_count(0)
    page.unroute("**/api/news/AAPL?**")
    page.route("**/api/news/AAPL?**", lambda route: route.fulfill(status=503, json={"detail": "Fixture news provider unavailable"}))
    page.get_by_role("button", name="Refresh News").click()
    expect(page.get_by_text("Showing previously cached headlines.", exact=False)).to_contain_text("Fixture news provider unavailable")
    expect(page.get_by_text("Apple fixture headline")).to_be_visible()


def test_backtest_configuration_is_keyboard_collapsible_and_job_survives_navigation(page, site):
    page.goto(site + "/backtesting")
    search = page.locator("form").get_by_role("combobox", name="Instrument Search")
    search.fill("ETHUSDT")
    expect(page.get_by_role("option").first).to_contain_text("ETHUSDT")
    search.press("Enter")
    toggle = page.get_by_role("button", name="Hide configuration")
    toggle.focus()
    toggle.press("Enter")
    expect(page.get_by_role("button", name="Show configuration")).to_have_attribute("aria-expanded", "false")
    expect(page.get_by_label("Initial Capital", exact=True)).to_be_hidden()
    expect(page.get_by_role("button", name="Run Backtest")).to_be_enabled()
    with page.expect_response(lambda response: response.url.endswith("/api/backtests/jobs")) as accepted:
        page.get_by_role("button", name="Run Backtest").click()
    identity = accepted.value.json()["id"]
    expect(page.get_by_role("button", name="Cancel Backtest")).to_be_visible()
    page.get_by_role("link", name="News", exact=True).first.click()
    expect(page.get_by_role("heading", name="News", exact=True)).to_be_visible()
    page.go_back()
    page.get_by_role("button", name="Cancel Backtest").click()
    expect(page.get_by_text("Backtest cancelled", exact=True)).to_be_visible()
    assert page.request.get(site + "/api/backtests/jobs/" + identity).json()["stage"] == "cancelled"


def test_portfolio_holds_chart_selection_and_dialog_input_during_refresh(page, site):
    position = {"instrument_id": "crypto:BINANCE:BTCUSDT", "symbol": "BTCUSDT", "market": "crypto",
                "exchange": "BINANCE", "name": "Bitcoin", "direction": "LONG", "position_side": "LONG",
                "currency": "USDT", "quantity": 1, "average_cost": 100, "cost_basis": 100, "current_price": None,
                "realised_pnl": 0, "fees_total": 0, "quote": None, "lifecycle_id": 1}
    candles = [{"timestamp": f"2025-01-0{day}T00:00:00Z", "open": 100, "high": 103, "low": 99, "close": 102}
               for day in (1, 2, 3)]
    detail = {"position": position, "candles": candles, "transactions": [], "candle_error": None}
    pending = []

    def position_detail(route):
        if parse_qs(urlsplit(route.request.url).query).get("force") == ["true"]:
            pending.append(route)
        else:
            route.fulfill(json=detail)

    page.route("**/api/portfolio/snapshot*", lambda route: route.fulfill(json={"positions": [position]}))
    page.route("**/api/portfolio/positions/**", position_detail)
    page.goto(site + "/portfolio")
    details = page.locator("section").filter(has=page.get_by_role("heading", name="Position details", exact=True))
    chart = details.get_by_label("Price Chart", exact=True).locator("canvas").first
    expect(chart).to_be_visible()
    canvas = chart.element_handle()
    with page.expect_request(lambda request: "/api/portfolio/positions/" in request.url and "force=true" in request.url):
        details.get_by_role("button", name="Refresh", exact=True).click()

    close = details.get_by_role("button", name="Close Long", exact=True)
    close.click()
    dialog = page.get_by_role("dialog", name="Close Long · BTCUSDT")
    note = dialog.get_by_role("textbox", name="Note (optional)")
    note.fill("Keep a draft close note")
    pending[0].fulfill(json={**detail, "position": {**position, "name": "Bitcoin refreshed"}})
    expect(page.get_by_text("Bitcoin refreshed", exact=True)).to_be_visible()
    expect(note).to_have_value("Keep a draft close note")
    assert canvas.evaluate("node => node.isConnected")
    note.press("Escape")
    expect(dialog).to_be_hidden()
    expect(close).to_be_focused()
