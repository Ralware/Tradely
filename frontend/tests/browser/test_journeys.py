"""End-to-end checks against the production bundle and isolated FastAPI process."""
import json
import os
import re
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from playwright.sync_api import expect


@pytest.mark.parametrize("width", [390, 1440])
def test_watchlist_refresh_icon_and_header_button_heights(page, site, width):
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(site)
    refresh = page.get_by_role("button", name="Refresh watchlist data")
    expect(refresh).to_be_enabled()
    icon = refresh.locator("svg")
    expect(icon).to_be_visible()
    icon_box = icon.bounding_box()
    button_box = refresh.bounding_box()
    assert icon_box and icon_box["width"] == icon_box["height"] == 20
    assert button_box and button_box["width"] == button_box["height"] == 30
    for name in ("Add Instrument", "Select symbol"):
        other = page.get_by_role("button", name=name, exact=True).bounding_box()
        assert other and other["height"] == button_box["height"]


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
    row = page.get_by_role("row", name="Open analysis for MSFT")
    expect(row.get_by_text("+5.26%", exact=True)).to_be_visible()
    page.goto(site + "/analysis?instrument=global%3ANASDAQ%3AMSFT")
    rail = page.get_by_role("complementary", name="Analytics watchlist")
    expect(rail.get_by_role("button", name="Open analysis for MSFT").get_by_text("+5.26%", exact=True)).to_be_visible()
    page.goto(site)
    with page.expect_response(lambda r: "/api/watchlist" in r.url and r.request.method == "GET"):
        page.get_by_role("button", name="Refresh watchlist data").click()
    page.get_by_role("button", name="Actions for MSFT").click()
    page.get_by_role("menuitem", name="Remove").click()
    expect(page.get_by_role("row", name="Open analysis for MSFT")).to_have_count(0)


def test_obsolete_resolution_and_failed_retry(page, site):
    page.goto(site)
    page.get_by_role("button", name="Select symbol").click()
    search = page.get_by_role("dialog", name="Symbol search").get_by_role("combobox")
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
    mobile = width < 640
    drawer = page.get_by_role("dialog", name="Navigation")
    if mobile:
        page.get_by_role("button", name="Open navigation").click()
    for label in ("Watchlist", "Analytics", "Portfolio", "Backtesting", "News"):
        link = page.get_by_role("navigation").get_by_role("link", name=label, exact=True)
        expect(link).to_be_in_viewport(ratio=1)
        link.click()
        if mobile:
            expect(drawer).to_have_count(0)
            page.get_by_role("button", name="Open navigation").click()
        expect(link).to_have_attribute("aria-current", "page")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.locator(
            '#root select, #root datalist, #root input:is([type="date"], [type="time"], [type="datetime-local"], [type="color"])'
        )).to_have_count(0)
    if mobile:
        page.keyboard.press("Escape")


def test_analytics_switch_chart_and_refresh(page, site):
    page.goto(site + "/analysis?instrument=global%3ANASDAQ%3AAAPL&interval=1d")
    ratings = page.get_by_role("heading", name="Technical Analysis")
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
    page.get_by_role("button", name="AAPL", exact=True).click()
    search = page.get_by_role("dialog", name="Symbol search").get_by_role("combobox")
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
    buy = page.get_by_role("button", name="Open Long", exact=True)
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
    page.get_by_role("button", name="Close Long", exact=True).first.click()
    sell = page.get_by_role("dialog").get_by_role("button", name="Close Long", exact=True)
    expect(sell).to_be_enabled(timeout=15000)
    with page.expect_response(lambda r: r.url.endswith("/transactions") and r.request.method == "POST") as sale:
        sell.click()
    assert sale.value.json()["summary"]["completed_trade_count"] == 1
    assert sale.value.ok
    assert sale.value.json()["transaction"]["quantity"] == 5
    assert sale.value.json()["transaction"]["intent"] == "SELL"
    expect(page.get_by_role("button", name="Close Long", exact=True)).to_have_count(0)


def test_portfolio_short_records_and_covers(page, site):
    page.goto(site + "/portfolio")
    search = page.locator("form").get_by_role("combobox", name="Instrument Search")
    search.fill("BTCUSDT")
    expect(page.get_by_role("option").first).to_contain_text("BTCUSDT")
    search.press("Enter")
    page.get_by_role("button", name="Short", exact=True).click()
    page.get_by_role("textbox", name="Position Notional in USDT").fill("500")
    short = page.get_by_role("button", name="Open Short", exact=True)
    expect(short).to_be_enabled(timeout=15000)
    with page.expect_response(lambda r: r.url.endswith("/transactions") and r.request.method == "POST") as opened:
        short.click()
    assert opened.value.ok
    assert opened.value.json()["transaction"]["intent"] == "SELL_SHORT"
    assert opened.value.json()["transaction"]["quantity"] == 5
    page.get_by_role("button", name="Close Short", exact=True).first.click()
    cover = page.get_by_role("dialog").get_by_role("button", name="Close Short", exact=True)
    expect(cover).to_be_enabled(timeout=15000)
    with page.expect_response(lambda r: r.url.endswith("/transactions") and r.request.method == "POST") as closed:
        cover.click()
    assert closed.value.ok
    assert closed.value.json()["transaction"]["intent"] == "BUY_TO_COVER"
    assert closed.value.json()["transaction"]["quantity"] == 5


def test_portfolio_recovers_after_losing_commit_response_and_reloading(page, site):
    page.goto(site + "/portfolio")
    form = page.locator("form")
    search = form.get_by_role("combobox", name="Instrument Search")
    search.fill("ETHUSDT")
    expect(page.get_by_role("option").first).to_contain_text("ETHUSDT")
    search.press("Enter")
    # Quote eligibility and the signed preview arrive independently of selection.
    expect(form.get_by_text("Live", exact=True)).to_be_visible()
    with page.expect_response(lambda r: r.url.endswith("/transactions/preview") and r.request.method == "POST") as preview:
        page.get_by_role("textbox", name="Position Notional in USDT").fill("500")
    assert preview.value.ok
    payload = preview.value.json()
    assert payload["valid"] and payload["preview_id"], payload.get("error")
    buy = page.get_by_role("button", name="Open Long", exact=True)
    expect(buy).to_be_enabled(timeout=15000)
    recorded = []

    def lose_response(route):
        if route.request.method == "POST":
            saved = route.fetch()
            assert saved.ok, saved.text()
            recorded.append(saved.json()["transaction"]["id"])
            route.abort()
        else:
            route.continue_()

    page.route("**/api/portfolio/transactions", lose_response)
    page.route("**/api/portfolio/transactions/status", lambda route: route.abort())
    buy.click()
    expect(page.get_by_role("button", name="Check status")).to_be_enabled()
    assert len(recorded) == 1
    page.unroute("**/api/portfolio/transactions/status")
    page.reload()
    expect(page.get_by_text(f"Transaction #{recorded[0]} was confirmed in the ledger.")).to_be_visible()
    saved = page.request.get(site + "/api/portfolio/transactions").json()["transactions"]
    assert sum(transaction["id"] == recorded[0] for transaction in saved) == 1
    assert page.request.delete(site + f"/api/portfolio/transactions/{recorded[0]}").ok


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
    timeframe = page.get_by_role("combobox", name="Backtest Timeframe", exact=True)
    timeframe.click()
    options = page.get_by_role("listbox", name="Backtest Timeframe")
    assert options.get_by_role("option").all_text_contents() == ["1H", "2H", "4H", "1D", "1W"]
    timeframe.press("Escape")
    for capital, interval, label in [("1000", "1d", "1D"), ("2000", "2h", "2H")]:
        timeframe.click()
        options.get_by_role("option", name=label, exact=True).click()
        page.get_by_label("Initial Capital", exact=True).fill(capital)
        with page.expect_response(lambda r: r.url.endswith("/api/backtests/jobs") and r.request.method == "POST") as result:
            run.click()
        assert result.value.ok, result.value.text()
        assert result.value.request.post_data_json["instrument_id"] == "global:NASDAQ:AAPL"
        assert result.value.request.post_data_json["interval"] == interval
        assert "evaluation_end" not in result.value.request.post_data_json
        assert "days" not in result.value.request.post_data_json
        expect(page.get_by_text(f"AAPL · {label} ·", exact=False)).to_be_visible()
    expect(page.get_by_text("Backtest Comparison", exact=True)).to_be_visible()
    page.reload()
    expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_have_count(0)
    page.get_by_text("Recent experiments", exact=True).click()
    page.get_by_role("button", name=re.compile(r"^AAPL · 2H ·")).first.click()
    expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_be_visible()


def test_news_filters_secure_links_and_provider_failure(page, site):
    article = {"id": "fixture", "title": "Browser fixture headline", "article_url": "https://example.org/story",
               "publisher": "Fixture", "published_at": datetime.now(UTC).isoformat(), "related_symbols": []}
    page.route("**/api/news?**", lambda route: route.fulfill(json={"items": [article], "count": 1, "page": 1,
                                                                  "page_size": 20, "stale": False}))
    page.goto(site + "/news?news_date_from=2025-01-02&news_date_to=2025-01-03")
    headline = page.get_by_role("link", name=article["title"] + " (opens in a new tab)", exact=True)
    expect(headline).to_have_attribute("rel", "noopener noreferrer")
    with page.expect_response(lambda r: "/api/news?" in r.url):
        page.get_by_role("button", name="Refresh News").click()
    page.get_by_role("button", name="From: 2025-01-02").click()
    expected_start = page.evaluate("new Date(2025, 0, 1).toISOString()")
    with page.expect_response(lambda r: "/api/news?" in r.url and
                              parse_qs(urlsplit(r.url).query).get("date_from") == [expected_start]):
        page.get_by_role("dialog", name="From").get_by_role("button", name="Wednesday, January 1, 2025").click()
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

def test_portfolio_metric_groups_reflow_on_mobile(page, site):
    page.goto(site + "/portfolio")
    overview = page.get_by_role("region", name="Portfolio performance")
    groups = overview.locator(".workstation-metric-group")
    expect(groups).to_have_count(2)
    metrics = groups.locator(":scope > div")
    expect(metrics).to_have_count(5)
    for index, label in enumerate(["Indian", "International", "Crypto", "Total Trades Taken", "Combined Profit Factor"]):
        expect(metrics.nth(index).get_by_text(label, exact=True)).to_be_visible()
    def boxes():
        return [metric.bounding_box() for metric in metrics.all()]
    desktop = boxes()
    assert len({box["y"] for box in desktop}) == 1
    page.set_viewport_size({"width": 390, "height": 844})
    mobile = boxes()
    assert len({box["y"] for box in mobile}) == 3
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
    factor = overview.locator(".workstation-metric-group > div").filter(has_text="Combined Profit Factor").locator(".num")
    expect(factor).to_have_text(display)
    expect(factor).to_have_class(re.compile(f"text-terminal-{color}"))

def test_hedged_algousdt_browser_updates_both_marks_through_sse(page, site):
    from app.main import app

    recorded = []
    try:
        page.goto(site + "/portfolio")
        search = page.locator("form").get_by_role("combobox", name="Instrument Search")
        search.fill("ALGOUSDT")
        expect(page.get_by_role("option").first).to_contain_text("ALGOUSDT")
        search.press("Enter")
        for direction in ("Short", "Long"):
            page.get_by_role("button", name=direction, exact=True).click()
            page.get_by_role("textbox", name="Position Notional in USDT").fill("500")
            submit = page.get_by_role("button", name=f"Open {direction}", exact=True)
            expect(submit).to_be_enabled(timeout=15000)
            with page.expect_response(lambda response: response.url.endswith("/transactions") and response.request.method == "POST") as response:
                submit.click()
            assert response.value.ok, response.value.text()
            recorded.append(response.value.json()["transaction"]["id"])
        rows = page.get_by_role("button", name=re.compile(r"ALGOUSDT (Long|Short)"))
        expect(rows).to_have_count(2)
        open_positions = page.locator("section").filter(has=page.get_by_role("heading", name="Open Positions", exact=True))
        detail = page.locator("section").filter(has=page.get_by_role("heading", name="Position details", exact=True))
        expect(detail.get_by_role("heading", name="ALGOUSDT", exact=True)).to_be_visible()
        visible_marks = open_positions.get_by_text("USDT 105", exact=True).or_(detail.get_by_text("USDT 105", exact=True))
        started = time.monotonic()
        instrument = app.state.db.instrument_for_id("crypto:BINANCE:ALGOUSDT")
        assert app.state.market_stream.ingest_trade(instrument, {
            "s": "ALGOUSDT", "e": "aggTrade", "p": "105", "T": int(datetime.now(UTC).timestamp() * 1000),
        })
        expect(visible_marks).to_have_count(3, timeout=2000)
        print(f"Portfolio fixture trade to three visible marks: {round((time.monotonic() - started) * 1000)} ms")
        expect(open_positions.get_by_text(re.compile(r"USDT 25"))).to_be_visible()
        expect(open_positions.get_by_text(re.compile(r"USDT -25"))).to_be_visible()
        expect(page.get_by_text("Average Opening Proceeds", exact=True)).to_have_count(0)
    finally:
        page.goto(site)
        for transaction_id in recorded:
            assert page.request.delete(site + f"/api/portfolio/transactions/{transaction_id}").ok


def test_luxalgo_toolbar_and_durable_indicator_preferences(page, site):
    endpoint = site + "/api/indicator-preferences"
    initial = page.request.get(endpoint).json()
    for kind in ("smc", "mlma", "legacy"):
        defaults = {field["key"]: field["default"] for field in initial["fields"][kind]}
        if kind != "legacy":
            defaults["enabled"] = True
        assert page.request.post(endpoint + "/" + kind, data={"changes": defaults}).ok

    def open_settings(title):
        page.get_by_role("button", name=title + " settings").click()
        return page.get_by_role("dialog", name=title + " Settings")

    mlma = "Machine Learning Moving Average"
    smc = "Smart Money Concepts"
    analysis = site + "/analysis?instrument=crypto%3ABINANCE%3AALGOUSDT&interval=1d"
    try:
        page.goto(analysis)
        toolbar = page.locator(".tv-price-chart header").get_by_role("button", pressed=True)
        expect(toolbar).to_have_text(["SMC", "MLMA"])
        buttons = page.locator(".tv-price-chart header").get_by_role("button")
        assert buttons.evaluate_all(
            "buttons => buttons.map(button => button.getAttribute('aria-label') ?? button.textContent.trim())"
        ) == ["SMC", smc + " settings", "MLMA", mlma + " settings", "SMA", "EMA", "Bollinger", "RSI", "MACD",
              "Fullscreen chart"]
        dialog = open_settings(mlma)
        expect(page.get_by_role("button", name="MLMA", exact=True)).to_have_attribute("aria-pressed", "true")
        dialog.get_by_label("Window", exact=True).fill("150")
        dialog.get_by_label("Sigma", exact=True).fill("0.05")
        dialog.get_by_role("button", name="Style", exact=True).click()
        dialog.get_by_label("Bullish Moving Average", exact=True).fill("#123456")
        dialog.get_by_role("button", name="Apply", exact=True).click()
        expect(dialog).to_have_count(0)
        dialog = open_settings(smc)
        dialog.get_by_label("Swing Length", exact=True).fill("30")
        dialog.get_by_label("Number of Internal Order Blocks", exact=True).fill("10")
        dialog.get_by_label("Fair Value Gaps", exact=True).check()
        dialog.get_by_role("button", name="Apply", exact=True).click()
        expect(dialog).to_have_count(0)
        page.reload()
        page.get_by_role("navigation").get_by_role("link", name="Portfolio").click()
        page.get_by_role("navigation").get_by_role("link", name="Analytics").click()

        for target in (
            "/analysis?instrument=crypto%3ABINANCE%3ABTCUSDT&interval=1d",
            "/analysis?instrument=global%3ANASDAQ%3AMSFT&interval=1wk",
        ):
            page.goto(site + target)
            dialog = open_settings(mlma)
            expect(dialog.get_by_label("Window", exact=True)).to_have_value("150")
            expect(dialog.get_by_label("Sigma", exact=True)).to_have_value("0.05")
            dialog.get_by_role("button", name="Style", exact=True).click()
            expect(dialog.get_by_label("Bullish Moving Average", exact=True)).to_have_value("#123456")
            dialog.get_by_role("button", name="Cancel").click()

        toggle = page.get_by_role("button", name="MLMA", exact=True)
        toggle.click()
        expect(toggle).to_have_attribute("aria-pressed", "false")
        page.evaluate("sessionStorage.clear()")
        page.reload()
        expect(toggle).to_have_attribute("aria-pressed", "false")
        dialog = open_settings(mlma)
        expect(dialog.get_by_label("Window", exact=True)).to_have_value("150")
        dialog.get_by_role("button", name="Reset to Defaults").click()
        dialog.get_by_role("button", name="Apply").click()
        expect(dialog).to_have_count(0)
        expect(toggle).to_have_attribute("aria-pressed", "false")
        toggle.click()
        expect(toggle).to_have_attribute("aria-pressed", "true")
        dialog = open_settings(mlma)
        expect(dialog.get_by_label("Window", exact=True)).to_have_value("100")
        expect(dialog.get_by_label("Sigma", exact=True)).to_have_value("0.01")
        dialog.get_by_role("button", name="Cancel").click()
        dialog = open_settings(smc)
        expect(dialog.get_by_label("Swing Length", exact=True)).to_have_value("30")
        expect(dialog.get_by_label("Number of Internal Order Blocks", exact=True)).to_have_value("10")
        expect(dialog.get_by_label("Fair Value Gaps", exact=True)).to_be_checked()
    finally:
        for kind, values in initial["values"].items():
            assert page.request.post(endpoint + "/" + kind, data={"changes": values}).ok


def test_indicator_settings_render_app_owned_pickers(page, site):
    browser_dialogs = []
    page.on("dialog", lambda dialog: (browser_dialogs.append(dialog.type), dialog.dismiss()))
    page.goto(site + "/analysis?instrument=crypto%3ABINANCE%3AALGOUSDT&interval=1d")
    settings = page.get_by_role("button", name="Machine Learning Moving Average settings")
    settings.click()
    dialog = page.get_by_role("dialog", name="Machine Learning Moving Average Settings")
    expect(dialog.locator('select, input[type="color"], [title]')).to_have_count(0)

    source = dialog.get_by_role("combobox", name="Source")
    source.focus()
    source.press("Space")
    options = dialog.get_by_role("listbox", name="Source")
    expect(options).to_be_visible()
    source.press("Escape")
    expect(options).to_have_count(0)
    expect(dialog).to_be_visible()
    source.click()
    options.get_by_role("option", name="High", exact=True).click()
    expect(source).to_have_text("High")

    dialog.get_by_role("button", name="Style", exact=True).click()
    picker = dialog.get_by_role("button", name="Bullish Moving Average picker", exact=True)
    picker.click()
    sliders = dialog.get_by_role("group", name="Bullish Moving Average RGB controls")
    red = sliders.get_by_role("slider", name="Red")
    expect(red).to_be_focused()
    red.press("End")
    expect(dialog.get_by_role("textbox", name="Bullish Moving Average", exact=True)).to_have_value(
        re.compile(r"^#ff[0-9a-f]{4}$")
    )
    red.press("Escape")
    expect(sliders).to_have_count(0)
    expect(picker).to_be_focused()
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    expect(settings).to_be_focused()
    assert not browser_dialogs


def test_chart_header_shows_white_ohlc_and_enabled_indicator_values(page, site):
    endpoint = site + "/api/indicator-preferences"
    initial = page.request.get(endpoint).json()["values"]
    try:
        assert page.request.post(endpoint + "/legacy", data={"changes": {
            "sma": False, "ema": False, "bollinger": False, "rsi": False, "macd": False,
        }}).ok
        assert page.request.post(endpoint + "/mlma", data={"changes": {
            "enabled": False, "line": True, "upperLine": False, "lowerLine": False,
        }}).ok
        page.goto(site + "/analysis?instrument=crypto%3ABINANCE%3AALGOUSDT&interval=1h")
        chart = page.locator(".tv-price-chart")
        header = chart.locator("header")
        readout = header.get_by_role("group", name="Candle and indicator values")
        expect(readout.locator("span")).to_have_text([re.compile(rf"^{label} [0-9]") for label in "OHLC"])
        expect(chart.get_by_role("group", name="Candle and indicator values")).to_have_count(1)
        heading = header.get_by_role("heading", name="Price Chart").bounding_box()
        readout_box = readout.bounding_box()
        controls = header.get_by_role("button", name="SMC", exact=True).bounding_box()
        assert heading and readout_box and controls
        assert heading["x"] < readout_box["x"] < controls["x"]

        for name in ("Smart Money Concepts settings", "Machine Learning Moving Average settings"):
            control = header.get_by_role("button", name=name)
            expect(control).to_have_css("border-left-width", "0px")
            expect(control.locator('svg[aria-hidden="true"]')).to_be_visible()

        ohlc = readout.locator(":scope > div > span")
        latest = ohlc.all_text_contents()
        plot = chart.get_by_label("Price chart", exact=True).bounding_box()
        assert plot
        page.mouse.move(plot["x"] + plot["width"] * 0.35, plot["y"] + plot["height"] * 0.35)
        expect(ohlc).not_to_have_text(latest)
        page.mouse.move(5, 5)
        expect(ohlc).to_have_text(latest)

        header.get_by_role("button", name="MLMA", exact=True).click()
        expect(readout.get_by_text(re.compile(r"^MLMA [0-9]"))).to_be_visible()
        header.get_by_role("button", name="SMA", exact=True).click()
        expect(readout.get_by_text(re.compile(r"^SMA 20 [0-9]"))).to_be_visible()
        assert readout.locator("span").evaluate_all(
            "nodes => nodes.every(node => getComputedStyle(node).color === 'rgb(255, 255, 255)')"
        )
        assert not any(word in readout.inner_text() for word in ("ALGOUSDT", "IST", "Vol", "EMA", "RSI", "MACD"))

        page.set_viewport_size({"width": 390, "height": 844})
        expect(readout).to_be_visible()
        assert chart.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
    finally:
        for kind, values in initial.items():
            assert page.request.post(endpoint + "/" + kind, data={"changes": values}).ok
def test_binance_countdown_and_open_comparison_survive_timeframe_switch(page, site):
    from app.main import app

    now_ms = int(datetime.now(UTC).timestamp() * 1000)
    start = now_ms // 86_400_000 * 86_400_000
    assert app.state.market_stream.ingest("BTCUSDT", "1d", {
        "s": "BTCUSDT", "E": now_ms,
        "k": {"s": "BTCUSDT", "i": "1d", "t": start, "T": start + 86_400_000 - 1, "x": False,
              "o": "130", "h": "134", "l": "126", "c": "131", "v": "400"},
    })
    day = datetime.fromtimestamp(start / 1_000, UTC)
    week = day - timedelta(days=day.weekday())
    month = day.replace(day=1)
    next_month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    for interval, opened, closed, price in (("1wk", week, week + timedelta(days=7), "133"),
                                             ("1mo", month, next_month, "131")):
        assert app.state.market_stream.ingest("BTCUSDT", interval, {"s": "BTCUSDT", "E": now_ms,
            "k": {"s": "BTCUSDT", "i": "1w" if interval == "1wk" else "1M", "x": False,
                  "t": int(opened.timestamp() * 1000), "T": int(closed.timestamp() * 1000) - 1,
                  "o": price, "h": "140", "l": "120", "c": "131", "v": "400"}})
    page.add_init_script("localStorage.setItem('tradely.candle-timezone', 'ist')")
    page.emulate_media(reduced_motion="no-preference")
    page.goto(site + "/analysis?instrument=crypto%3ABINANCE%3ABTCUSDT")
    panel = page.get_by_role("region", name="Open Price Comparison")
    daily = panel.get_by_role("article", name="Daily")
    opening = daily.get_by_text(re.compile(r"^Open 130(?:\.0+)?$"))
    expect(opening).to_be_visible(timeout=15_000)
    chart = page.get_by_label("Price chart", exact=True)
    expect(chart.locator("canvas").first).to_be_visible(timeout=15_000)
    page.mouse.move(5, 5)
    before_tick = chart.screenshot()
    page.wait_for_timeout(1150)
    assert chart.screenshot() != before_tick
    expect(page.get_by_role("combobox", name="Candle close timezone")).to_have_count(0)
    closing = page.get_by_text(re.compile(r"^Closes "))
    expect(closing).to_be_visible()
    want = page.evaluate("""ms => new Intl.DateTimeFormat(undefined, {
      month:'short',day:'numeric',hour:'numeric',minute:'2-digit'
    }).format(new Date(ms))""", start + 86_400_000)
    expect(closing).to_have_text("Closes " + want)
    assert not re.search(r"GMT|UTC|IST", closing.inner_text())
    chart = page.get_by_label("Price chart", exact=True)
    expect(page.get_by_label("Current price and candle close countdown")).to_have_count(0)
    before = chart.screenshot()
    overlay = panel.get_by_role("button", name="Overlay daily high and low")
    overlay.click()
    page.evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    assert chart.screenshot() != before
    expect(overlay).to_have_attribute("aria-pressed", "true")
    overlay.click()
    expect(overlay).to_have_attribute("aria-pressed", "false")
    overlay.click()
    assert page.locator(".tv-technicals").evaluate("""node => {
      const names = ['.tv-instrument-heading','.tv-price-chart','.open-comparison','.tv-rating-overview','.tv-technical-tables'];
      const ordered = names.map(key => node.querySelector(key).getBoundingClientRect().top);
      return ordered.every((value,i) => i===0 || value>ordered[i-1]);
    }""")
    expect(panel).to_have_count(1)
    expect(page.get_by_role("tablist", name="Timeframe").get_by_role("tab")).to_have_text(["1H", "2H", "4H", "1D", "1W", "1M"])
    expect(daily.get_by_test_id("open-range-reference")).to_have_css("left", re.compile(r".+px"))
    assert daily.get_by_test_id("open-range-reference").evaluate("node => node.style.left") == "50%"
    assert daily.get_by_test_id("open-range-fill").evaluate("node => node.style.width") == "12.5%"
    weekly = panel.get_by_role("article", name="Weekly").get_by_test_id("open-range-fill")
    fill = daily.get_by_test_id("open-range-fill")
    expect(weekly).to_have_css("background-color", "rgb(240, 68, 82)")
    expect(fill).to_have_css("background-color", "rgb(22, 133, 255)")
    expect(panel.get_by_role("article", name="Monthly").get_by_test_id("open-range-fill")).to_have_count(0)
    expect(panel.get_by_text("USDT", exact=True)).to_be_visible()
    assert not re.search(r"live|confirmed", daily.inner_text(), re.I)
    expect(panel.locator("svg, [role=tooltip]")).to_have_count(0)
    expect(panel).to_have_css("border-top-width", "1px")
    expect(panel).to_have_css("border-top-left-radius", "10px")
    expect(opening).to_have_css("border-top-width", "0px")
    expect(opening).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    track = daily.get_by_test_id("daily-range-track")
    expect(track).to_have_css("height", "6px")
    assert opening.bounding_box()["y"] >= track.bounding_box()["y"] + track.bounding_box()["height"]
    panel.scroll_into_view_if_needed()
    assert panel.evaluate("""node => node.getAnimations({subtree:true})
      .every(animation => animation.effect.getTiming().iterations === 1)""")
    if output := os.environ.get("TRADELY_BROWSER_VISUAL_OUTPUT"):
        page.set_viewport_size({"width": 1440, "height": 1050})
        panel.scroll_into_view_if_needed()
        panel.screenshot(path=Path(output) / "open-comparison-desktop.png")
        page.screenshot(path=Path(output) / "open-comparison-workspace.png")
    assert panel.get_by_role("article").evaluate_all("""cards => {
      const [first, ...rest] = cards.map(card => card.getBoundingClientRect());
      return cards.every(card => getComputedStyle(card).borderTopWidth === '1px')
        && rest.every(box => Math.abs(box.width - first.width) < 1 && box.y === first.y);
    }""")
    daily.evaluate("""card => {
      card.dataset.rangeTransitions = '';
      card.addEventListener('transitionrun', event => {
        card.dataset.rangeTransitions += event.target.className + ':' + event.propertyName + ' ';
      });
    }""")
    received_at = int(datetime.now(UTC).timestamp() * 1000)
    instrument = app.state.db.instrument_for_id("crypto:BINANCE:BTCUSDT")
    trade_start = time.perf_counter()
    assert app.state.market_stream.ingest_trade(instrument, {"s": "BTCUSDT", "e": "aggTrade", "T": received_at, "p": "145"})
    expect(daily.get_by_text(re.compile(r"^High 145(?:\.0+)?$"))).to_be_visible(timeout=7000)
    trade_ms = (time.perf_counter() - trade_start) * 1000
    expect(daily).to_have_attribute("data-range-transitions", re.compile(r"comparison-fill:width"))
    expect(daily).to_have_attribute("data-range-transitions", re.compile(r"comparison-open-tick:left"))
    expect(daily).to_have_attribute("data-range-transitions", re.compile(r"comparison-open-label:left"))
    assert float(fill.evaluate("node => parseFloat(node.style.width)")) == pytest.approx(1500 / 19)
    now_trade = int(datetime.now(UTC).timestamp() * 1000)
    assert app.state.market_stream.ingest_trade(instrument, {"s": "BTCUSDT", "e": "aggTrade", "T": now_trade, "p": "124"})
    expect(daily.get_by_text(re.compile(r"^Low 124(?:\.0+)?$"))).to_be_visible(timeout=7000)
    expect(daily.get_by_text(re.compile(r"^High 145(?:\.0+)?$"))).to_be_visible()
    expect(fill).to_have_count(1)
    expect(fill).to_have_css("background-color", "rgb(240, 68, 82)")
    assert fill.evaluate("node => node.style.left") == "0%"
    assert float(fill.evaluate("node => parseFloat(node.style.width)")) == pytest.approx(600 / 21, abs=.0001)
    pointer = daily.get_by_test_id("open-range-reference")
    assert abs(float(pointer.evaluate("node => parseFloat(node.style.left)")) - 600 / 21) < .01
    expect(opening).to_be_visible()
    default_start = time.perf_counter()
    page.get_by_role("tab", name="1 Hour", exact=True).click()
    expect(page.locator(".tv-price-chart").get_by_text(re.compile(r"^1 Hour.*Bars$"))).to_be_visible(timeout=10_000)
    default_ms = (time.perf_counter() - default_start) * 1000
    expect(panel.get_by_role("button", name="Overlay daily high and low")).to_have_attribute("aria-pressed", "true")
    expect(opening).to_be_visible()
    extra = page.get_by_role("combobox", name="Add interval")
    extra.focus()
    extra.press("Enter")
    expect(page.get_by_role("option", name="1 Minute", exact=True)).to_be_visible()
    expect(page.get_by_role("option", name="1 Hour", exact=True)).to_have_count(0)
    optional_start = time.perf_counter()
    page.get_by_role("option", name="1 Minute", exact=True).click()
    expect(page.get_by_role("tab", name="1 Minute", exact=True)).to_have_attribute("aria-selected", "true")
    expect(page.locator(".tv-price-chart").get_by_text(re.compile(r"^1 Minute.*Bars$"))).to_be_visible(timeout=10_000)
    optional_ms = (time.perf_counter() - optional_start) * 1000
    if output:
        (Path(output) / "comparison-browser-performance.json").write_text(json.dumps({
            "shared_trade_update_ms": round(trade_ms, 1), "default_chart_switch_ms": round(default_ms, 1),
            "optional_chart_switch_ms": round(optional_ms, 1),
        }), encoding="utf-8")
    page.reload()
    expect(page.get_by_role("tab", name="1 Minute", exact=True)).to_be_visible()
    page.get_by_role("button", name="Remove 1 Minute interval").click()
    expect(page.get_by_role("tab", name="1 Minute", exact=True)).to_have_count(0)
    expect(page.get_by_role("tab", name="1 Day", exact=True)).to_have_attribute("aria-selected", "true")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(panel.get_by_role("article")).to_have_count(3)
    assert panel.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
    assert panel.get_by_role("article").evaluate_all("""cards =>
      cards.map(card => card.getBoundingClientRect().top).every((top, index, tops) => index === 0 || top > tops[index - 1])""")
    if output:
        panel.scroll_into_view_if_needed()
        panel.screenshot(path=Path(output) / "open-comparison-mobile.png")


def test_comparison_endpoint_labels_flat_and_missing_observations(page, site):
    equity = "global:NASDAQ:AAPL"
    crypto = "crypto:BINANCE:BTCUSDT"

    def snapshot_with_precision(route):
        response = route.fetch()
        if not response.ok:
            route.fulfill(response=response)
            return
        snapshot = response.json()
        instrument = unquote(urlsplit(route.request.url).path.split("/")[-2])
        snapshot["analysis"]["price_metadata"] = {"price_precision": 2 if instrument == equity else 4}
        route.fulfill(response=response, json=snapshot)

    def comparison(route):
        instrument = unquote(route.request.url.rsplit("/", 1)[-1])
        is_equity = instrument == equity
        currency, provider = ("USD", "yahoo") if is_equity else ("USDT", "binance")
        as_of = datetime.now(UTC).isoformat()
        values = ((90.01, 90, 110, 100.1267), (109.99, 90, 110, 100.1267), (100, 100, 100, 100)) if is_equity else (
            (0.131, 0.1166, 0.1316, 0.123456), (0.07864, 0.0762, 0.1361, 0.123456), (None, None, None, None))
        route.fulfill(json={"instrument_id": instrument, "currency": currency, "provider": provider,
                            "market_status": "closed" if is_equity else "24/7", "as_of": as_of, "periods": {
            name: {"period": name, "provider": provider, "currency": currency, "is_forming": False,
                   "open": opening, "low": low, "high": high, "current_price": price,
                   "current_price_timestamp": as_of, "coverage_status": "complete", "freshness_status": "fresh"}
            for name, (opening, low, high, price) in zip(("daily", "weekly", "monthly"), values)
        }})

    page.route("**/api/market/open-comparison/**", comparison)
    page.route(re.compile(r"/api/analytics/(?:precomputed|on-demand)/[^/?]+/1d(?:\?|$)"), snapshot_with_precision)
    page.set_viewport_size({"width": 320, "height": 800})
    page.goto(site + "/analysis?instrument=" + equity)
    panel = page.get_by_role("region", name="Open Price Comparison")
    expect(panel.get_by_text("USD", exact=True)).to_be_visible()
    expect(panel.get_by_text("Market closed", exact=True)).to_be_visible()
    for name, position in (("Daily", .0005), ("Weekly", .9995)):
        card = panel.get_by_role("article", name=name)
        expect(card.get_by_text("100.13 USD", exact=True)).to_be_visible()
        track = card.get_by_test_id(name.lower() + "-range-track").bounding_box()
        tick = card.get_by_test_id("open-range-reference").bounding_box()
        label = card.get_by_text(re.compile("^Open ")).bounding_box()
        assert tick["x"] + tick["width"] / 2 == pytest.approx(track["x"] + track["width"] * position, abs=.1)
        assert label["x"] >= track["x"] - .1 and label["x"] + label["width"] <= track["x"] + track["width"] + .1
    flat = panel.get_by_role("article", name="Monthly")
    expect(flat.get_by_text(re.compile("^Flat range"))).to_be_visible()
    expect(flat.get_by_text("Open 100", exact=True)).to_be_visible()
    expect(flat.get_by_test_id("open-range-reference")).to_have_count(0)
    expect(flat.get_by_test_id("open-range-fill")).to_have_count(0)
    assert panel.evaluate("node => node.scrollWidth <= node.clientWidth + 1")

    page.goto(site + "/analysis?instrument=" + crypto)
    expect(panel.get_by_text("USDT", exact=True)).to_be_visible()
    expect(panel.get_by_role("article", name="Daily").get_by_text("0.1235 USDT", exact=True)).to_be_visible()
    expect(panel.get_by_role("article", name="Weekly").get_by_text("Open 0.0786", exact=True)).to_be_visible()
    missing = panel.get_by_role("article", name="Monthly")
    expect(missing.get_by_text("Awaiting observations", exact=True)).to_be_visible()
    expect(missing.get_by_test_id("open-range-fill")).to_have_count(0)
    expect(missing.get_by_test_id("open-range-reference")).to_have_count(0)
    expect(panel.get_by_test_id("daily-range-track").get_by_test_id("open-range-fill")).to_have_css("transition-property", "none")
    expect(page.get_by_label("Price chart", exact=True)).to_be_visible()
    page.unroute_all(behavior="wait")


def test_venue_rules_are_explicit_and_timeframe_drafts_are_independent(page, site):
    page.goto(site + "/backtesting")
    page.get_by_text("Strategy Configuration", exact=False).first.click()
    fast = page.get_by_label("Fast SMA Period", exact=True)
    fast.fill("35")
    timeframe = page.get_by_role("combobox", name="Backtest Timeframe", exact=True)
    timeframe.click()
    page.get_by_role("option", name="4H", exact=True).click()
    expect(fast).to_have_value("50")
    timeframe.click()
    page.get_by_role("option", name="1D", exact=True).click()
    expect(fast).to_have_value("35")
    page.get_by_label("Use venue constraints").check()
    for label, value in [("Rule source", "fixture"), ("Quantity step (lot)", "1"), ("Price tick", "0.01"),
                         ("Minimum quantity", "1"), ("Minimum notional", "10")]:
        page.get_by_label(label, exact=True).fill(value)
    with page.expect_response(lambda response: "/backtests/jobs/" in response.url and response.ok
                              and response.json()["stage"] in ("completed", "failed")) as completed:
        page.get_by_role("button", name="Run Backtest").click()
    assert completed.value.ok, completed.value.text()
    result = completed.value.json()["result"]
    assert result["execution_mode"] == "venue" and result["venue_rules"]["instrument_id"] == "crypto:BINANCE:BTCUSDT"
    assert result["cost_bps_per_side"] == 0
    page_requests = []
    page.on("request", lambda request: page_requests.append(request.url))
    expect(page.get_by_role("heading", name="Backtest result", exact=True)).to_be_visible()
    assert not any("/trades" in url or "/prices" in url for url in page_requests)
    page.get_by_text(re.compile(r"^Trades ·")).click()
    expect(page.get_by_text("Venue assumptions from fixture")).to_be_visible()
    page.get_by_label("Price tick", exact=True).fill("0.05")
    expect(page.get_by_text("Configuration changed since this run.", exact=True)).to_be_visible()
    page.get_by_label("Price tick", exact=True).fill("0.01")
    expect(page.get_by_role("heading", name="Backtest result", exact=True)).to_be_visible()


def test_backtest_request_edits_and_archive_disclosures(page, site):
    page.goto(site + "/backtesting")
    page.get_by_role("button", name="Run Backtest").click()
    current = page.get_by_role("heading", name="Backtest result", exact=True)
    changed = page.get_by_text("Configuration changed since this run.", exact=True)
    expect(current).to_be_visible()
    page.get_by_text("Strategy Configuration", exact=False).first.click()
    for label, edit in [
        ("Initial Capital", "1275"), ("Risk per Trade (%)", "0.75"), ("Max Position (%)", "80"),
        ("Taker Commission per Fill (bps)", "9"), ("Slippage per Side (bps)", "7"),
        ("Fast SMA Period", "35"),
    ]:
        field = page.get_by_label(label, exact=True)
        before = field.input_value()
        field.fill(edit)
        expect(changed).to_be_visible()
        field.fill(before)
        expect(current).to_be_visible()

    for label, edit in [("Strategy Direction", "Short Only"), ("Historical Data Policy", re.compile("Exploratory")),
                        ("Research variant", "Variant B · untested"), ("Backtest Timeframe", "4H"),
                        ("Evaluation end mode", "Fixed historical date")]:
        field = page.get_by_role("combobox", name=label, exact=True)
        field.click()
        options = page.get_by_role("listbox", name=label, exact=True)
        original = options.locator('[aria-selected="true"]').inner_text()
        options.get_by_role("option", name=edit).click()
        expect(changed).to_be_visible()
        field.click()
        options.get_by_role("option", name=original, exact=True).click()
        expect(current).to_be_visible()

    page.get_by_text("Detailed statistics", exact=True).click()
    expect(page.get_by_text("Drawdown duration", exact=True)).to_be_visible()
    page.get_by_text("Experiment actions", exact=True).click()
    with page.expect_download() as export:
        page.get_by_role("link", name="Export experiment", exact=True).click()
    assert export.value.suggested_filename.endswith(".research.gz")
    page.get_by_role("button", name="Reproduce saved run").click()
    expect(page.get_by_text("Reproduction matched the saved result.")).to_be_visible()
    page.get_by_text("Research studies", exact=True).click()
    expect(page.get_by_role("button", name="Register selected history")).to_be_visible()
    for width in (390, 768, 1024, 1366, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_be_visible()

    page.get_by_text("Recent experiments", exact=True).click()
    record = page.get_by_role("button", name=re.compile(r"^BTCUSDT · 1D ·")).first
    record.click()
    expect(page.get_by_role("heading", name="Archived backtest result")).to_be_visible()
    record.locator("..").get_by_role("button", name="Name and notes").click()
    page.get_by_label("Experiment name").fill("Temporary browser experiment")
    page.get_by_role("button", name="Save notes").click()
    renamed = page.get_by_role("button", name=re.compile(r"Temporary browser experiment"))
    expect(renamed).to_be_visible()
    renamed.locator("..").get_by_role("button", name="Name and notes").click()
    page.get_by_role("button", name="Remove experiment", exact=True).click()
    page.get_by_role("button", name="Keep experiment").click()
    expect(renamed).to_be_visible()
    renamed.locator("..").get_by_role("button", name="Name and notes").click()
    page.get_by_role("button", name="Remove experiment", exact=True).click()
    page.get_by_role("button", name="Confirm removal").click()
    expect(renamed).to_have_count(0)


def test_private_preferences_roundtrip(page, site, tmp_path):
    page.goto(site + "/preferences.html")
    page.evaluate("""() => {
        localStorage.setItem('tradely.chart-drawings.v1', '{"version":1,"items":[]}');
        localStorage.setItem('tradely.backtest.presets', '[]');
        localStorage.setItem('tradely:pending-transaction:test', 'excluded');
    }""")
    with page.expect_download() as download:
        page.get_by_text("Download browser backup").click()
    path = tmp_path / "browser.private.json"
    download.value.save_as(path)
    assert "pending-transaction" not in path.read_text()
    page.evaluate("""() => {
        localStorage.removeItem('tradely.chart-drawings.v1');
        localStorage.setItem('tradely.backtest.presets', '[1]');
    }""")
    page.locator("#file").set_input_files(path)
    expect(page.locator("#status")).to_contain_text("1 missing settings")
    page.locator("#restore").click()
    assert page.evaluate("localStorage.getItem('tradely.backtest.presets')") == "[1]"
    assert page.evaluate("JSON.parse(localStorage.getItem('tradely.chart-drawings.v1')).version") == 1
    path.write_text("{}")
    page.locator("#file").set_input_files(path)
    expect(page.locator("#restore")).to_be_disabled()
