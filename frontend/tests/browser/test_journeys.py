"""End-to-end checks against the production bundle and isolated FastAPI process."""
import re
from urllib.parse import unquote

import pytest
from playwright.sync_api import expect


def test_watchlist_keyboard_search_and_refresh(page, site):
    page.goto(site)
    add = page.get_by_role("button", name="Add Instrument")
    add.click()
    dialog = page.get_by_role("dialog")
    search = dialog.get_by_role("combobox")
    expect(search).to_be_focused()
    search.fill("AAPL")
    expect(dialog.get_by_role("option").first).to_contain_text("AAPL")
    search.fill("MSFT")
    search.press("Enter")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role("option").first).to_contain_text("MSFT")
    with page.expect_response(lambda r: r.url.endswith("/api/watchlist") and r.request.method == "POST") as saved:
        search.press("Enter")
    assert saved.value.json()["instrument_id"] == "global:NASDAQ:MSFT"
    expect(add).to_be_focused()
    expect(page.get_by_role("row", name="Open analysis for MSFT")).to_contain_text("100")
    with page.expect_response(lambda r: "/api/watchlist" in r.url and r.request.method == "GET"):
        page.get_by_role("button", name="Refresh watchlist data").click()
    page.get_by_role("button", name="Actions for MSFT").click()
    page.get_by_role("menuitem", name="Remove").click()
    expect(page.get_by_role("row", name="Open analysis for MSFT")).to_have_count(0)


def test_obsolete_resolution_and_failed_retry(page, site):
    page.goto(site)
    search = page.get_by_role("combobox", name="Instrument Search").first
    requests = []
    page.route(re.compile(r"/api/instruments/global(%3A|:)NASDAQ(%3A|:)AAPL$", re.I), lambda route: requests.append(route))
    search.fill("AAPL")
    expect(page.get_by_role("option").first).to_contain_text("AAPL")
    with page.expect_request(lambda r: unquote(r.url).endswith("/global:NASDAQ:AAPL")):
        search.press("Enter")
    search.press("Enter")
    assert len(requests) == 1
    search.fill("MSFT")
    requests[0].fulfill(json={"detail": "Fixture resolution failure"}, status=503)
    expect(page.get_by_role("option").first).to_contain_text("MSFT")
    assert page.url == site + "/"
    search.fill("AAPL")
    expect(page.get_by_role("option").first).to_contain_text("AAPL")
    with page.expect_request(lambda r: unquote(r.url).endswith("/global:NASDAQ:AAPL")):
        search.press("Enter")
    requests[-1].fulfill(json={"detail": "Fixture resolution failure"}, status=503)
    expect(page.get_by_role("alert")).to_contain_text("Fixture resolution failure")
    page.unroute_all()
    search.press("Enter")
    page.wait_for_url("**/analysis?**")
    assert "instrument=global:NASDAQ:AAPL" in unquote(page.url)


@pytest.mark.parametrize("width", [320, 375, 390, 768, 1024, 1280, 1440, 1920])
def test_route_layouts(page, site, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(site)
    for label in ("Watchlist", "Analytics", "Portfolio", "Backtesting", "News"):
        link = page.get_by_role("navigation").get_by_role("link", name=label, exact=True)
        expect(link).to_be_in_viewport(ratio=1)
        link.click()
        expect(link).to_have_attribute("aria-current", "page")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_analytics_switch_chart_and_refresh(page, site):
    page.goto(site + "/analysis?instrument=global%3ANASDAQ%3AAAPL&interval=1d")
    ratings = page.get_by_role("heading", name="Technical Ratings")
    expect(ratings).to_be_visible(timeout=20000)
    toggle = page.get_by_role("button", name="SMA", exact=True)
    before = toggle.get_attribute("aria-pressed")
    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed", "true" if before == "false" else "false")
    weekly = page.get_by_role("tab", name="1 Week")
    weekly.click()
    expect(weekly).to_have_attribute("aria-selected", "true")
    expect(page).to_have_url(re.compile(r"interval=1wk"))
    page.get_by_role("button", name="Refresh", exact=True).click()
    search = page.get_by_role("banner").get_by_role("combobox")
    search.fill("MSFT")
    expect(page.get_by_role("option").first).to_contain_text("MSFT")
    search.press("Enter")
    page.wait_for_url("**/*MSFT*")
    expect(ratings).to_be_visible(timeout=20000)


def test_portfolio_previews_records_and_closes(page, site):
    page.goto(site + "/portfolio")
    search = page.locator("form").get_by_role("combobox", name="Instrument Search")
    search.fill("BTCUSDT")
    expect(page.get_by_role("option").first).to_contain_text("BTCUSDT")
    search.press("Enter")
    amount = page.get_by_role("textbox", name="Position Notional in USDT")
    amount.fill("500")
    expect(page.get_by_text("USDT", exact=True).first).to_be_visible()
    expect(page.get_by_label("Execution price (optional)")).to_have_count(0)
    buy = page.get_by_role("button", name="Record Long", exact=True)
    expect(buy).to_be_enabled(timeout=15000)
    with page.expect_response(lambda r: r.url.endswith("/transactions") and r.request.method == "POST") as response:
        buy.click()
    assert response.value.ok
    row = response.value.json()["transaction"]
    assert row["instrument_id"] == "crypto:BINANCE:BTCUSDT"
    assert row["quantity"] == 5 and row["price"] == 100
    assert row["currency"] == "USDT"
    assert "trade_time" not in response.value.request.post_data_json
    assert "execution_price" not in response.value.request.post_data_json
    page.get_by_role("button", name="Close Position").click()
    sell = page.get_by_role("button", name="Record close", exact=True)
    expect(sell).to_be_enabled(timeout=15000)
    with page.expect_response(lambda r: r.url.endswith("/transactions") and r.request.method == "POST") as sale:
        sell.click()
    assert sale.value.json()["summary"]["completed_trade_count"] == 1
    assert sale.value.ok
    assert sale.value.json()["transaction"]["quantity"] == 5
    assert sale.value.json()["transaction"]["intent"] == "SELL"
    expect(page.get_by_role("button", name="Close Position")).to_have_count(0)


def test_portfolio_short_records_and_covers(page, site):
    page.goto(site + "/portfolio")
    search = page.locator("form").get_by_role("combobox", name="Instrument Search")
    search.fill("BTCUSDT")
    expect(page.get_by_role("option").first).to_contain_text("BTCUSDT")
    search.press("Enter")
    page.get_by_role("button", name="Short", exact=True).click()
    page.get_by_role("textbox", name="Position Notional in USDT").fill("500")
    short = page.get_by_role("button", name="Record Short", exact=True)
    expect(short).to_be_enabled(timeout=15000)
    with page.expect_response(lambda r: r.url.endswith("/transactions") and r.request.method == "POST") as opened:
        short.click()
    assert opened.value.ok
    assert opened.value.json()["transaction"]["intent"] == "SELL_SHORT"
    assert opened.value.json()["transaction"]["quantity"] == 5
    page.get_by_role("button", name="Close Position").click()
    cover = page.get_by_role("button", name="Record close", exact=True)
    expect(cover).to_be_enabled(timeout=15000)
    with page.expect_response(lambda r: r.url.endswith("/transactions") and r.request.method == "POST") as closed:
        cover.click()
    assert closed.value.ok
    assert closed.value.json()["transaction"]["intent"] == "BUY_TO_COVER"
    assert closed.value.json()["transaction"]["quantity"] == 5


def test_backtest_fresh_runs_and_timeframe_comparison(page, site):
    page.add_init_script("""if (!sessionStorage.getItem('seeded')) {
      localStorage.setItem('tradely.backtest.results', '[{"corrupt":true}]');
      localStorage.setItem('tradely.backtest.presets', '{"malformed":true}');
      sessionStorage.setItem('seeded','1'); }""")
    page.goto(site + "/backtesting")
    search = page.locator("form").get_by_role("combobox", name="Instrument Search")
    search.fill("AAPL")
    expect(page.get_by_role("option").first).to_contain_text("AAPL")
    search.press("Enter")
    run = page.get_by_role("button", name="Run Backtest")
    timeframe = page.get_by_label("Backtest Timeframe", exact=True)
    assert timeframe.locator("option").all_text_contents() == ["1H", "2H", "4H", "1D", "1W"]
    for capital, interval in [("1000", "1d"), ("2000", "2h")]:
        timeframe.select_option(interval)
        page.get_by_label("Initial Capital", exact=True).fill(capital)
        with page.expect_response(lambda r: r.url.endswith("/trend-breakout")) as result:
            run.click()
        assert result.value.ok, result.value.text()
        assert result.value.request.post_data_json["instrument_id"] == "global:NASDAQ:AAPL"
        assert result.value.request.post_data_json["interval"] == interval
        assert "days" not in result.value.request.post_data_json
    expect(page.get_by_text("Backtest Comparison", exact=True)).to_be_visible()
    page.reload()
    expect(page.get_by_text("No Backtest Run", exact=True)).to_be_visible()


def test_news_filters_secure_links_and_provider_failure(page, site):
    from datetime import UTC, datetime
    article = {"id": "fixture", "title": "Browser fixture headline", "article_url": "https://example.org/story",
               "publisher": "Fixture", "published_at": datetime.now(UTC).isoformat(), "related_symbols": []}
    page.route("**/api/news?**", lambda route: route.fulfill(json={"items": [article], "count": 1, "page": 1,
                                                                  "page_size": 20, "stale": False}))
    page.goto(site + "/news")
    headline = page.get_by_role("link", name=article["title"] + " (opens in a new tab)", exact=True)
    expect(headline).to_have_attribute("rel", "noopener noreferrer")
    with page.expect_response(lambda r: "/api/news?" in r.url):
        page.get_by_role("button", name="Refresh News").click()
    with page.expect_response(lambda r: "/api/news?" in r.url and "date_from=" in r.url):
        page.get_by_label("Filter from date").fill("2025-01-01")
    expect(headline).to_have_attribute("href", article["article_url"])
    page.context.route(article["article_url"], lambda route: route.fulfill(body="Publisher fixture"))
    with page.expect_popup() as popup:
        headline.click()
    expect(popup.value.locator("body")).to_have_text("Publisher fixture")
    popup.value.close()
    page.unroute("**/api/news?**")
    page.route("**/api/news?**", lambda route: route.fulfill(status=503, json={"detail": "Provider offline"}))
    page.reload()
    expect(page.get_by_role("alert")).to_contain_text("Provider offline")


def test_backup_create_verify_and_restore_browser_api(page, site):
    api = page.request
    row = {"instrument_id": "global:NASDAQ:MSFT"}
    watch = site + "/api/watchlist"
    assert api.post(watch, data=row).ok
    created = api.post(site + "/api/backup/create", data={"force": True, "targets": "local"})
    assert created.ok, created.text()
    path = created.json()["results"][0]["path"]
    assert path
    assert api.post(site + "/api/backup/verify", data={"path": path}).ok
    assert api.delete(watch + "/instruments/global%3ANASDAQ%3AMSFT").ok
    body = {"path": path, "overwrite": True}
    assert api.post(site + "/api/backup/restore", data={**body, "dry_run": True}).ok
    restored = api.post(site + "/api/backup/restore", data={**body, "confirm": True})
    assert restored.ok, restored.text()
    page.goto(site)
    expect(page.get_by_role("row", name="Open analysis for MSFT")).to_be_visible()

def test_five_portfolio_cards_reflow_on_mobile(page, site):
    page.goto(site + "/portfolio")
    overview = page.get_by_role("region", name="Portfolio performance")
    cards = overview.locator(":scope > div")
    expect(cards).to_have_count(5)
    for index, label in enumerate(["Indian", "International", "Crypto", "Total Trades Taken", "Combined Profit Factor"]):
        expect(cards.nth(index).get_by_text(label, exact=True)).to_be_visible()
    def boxes():
        return [card.bounding_box() for card in cards.all()]
    desktop = boxes()
    assert len({box["y"] for box in desktop}) == 1
    page.set_viewport_size({"width": 390, "height": 844})
    mobile = boxes()
    assert len({box["y"] for box in mobile}) == 5
    assert all(box["x"] + box["width"] <= 390 for box in mobile)

@pytest.mark.parametrize("status,value,display,color", [
    ("finite", 2.5, "2.50", "green"), ("finite", 1, "1.00", "text"),
    ("finite", 0, "0.00", "red"), ("infinite", None, "∞", "green"),
    ("undefined", None, "—", "muted"),
])
def test_combined_factor_presentation(page, site, status, value, display, color):
    summary = {"ledger_revision": 1, "total_trades_taken": 6, "completed_trade_count": 6,
               "markets": {}, "combined_profit_factor": value,
               "profit_factor_status": status, "profit_factor_result": status}
    page.route("**/api/portfolio/snapshot*", lambda route: route.fulfill(json={"positions": [], "summary": summary}))
    page.goto(site + "/portfolio")
    overview = page.get_by_role("region", name="Portfolio performance")
    factor = overview.locator(":scope > div").filter(has_text="Combined Profit Factor").locator(".num")
    expect(factor).to_have_text(display)
    expect(factor).to_have_class(re.compile(f"text-terminal-{color}"))
