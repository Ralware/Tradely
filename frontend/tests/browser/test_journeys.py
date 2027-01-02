"""End-to-end checks against the production bundle and isolated FastAPI process."""
import re
import time
from datetime import UTC, datetime
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from playwright.sync_api import expect


@pytest.mark.parametrize("width", [390, 1440])
def test_native_watchlist_actions(page, site, width):
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(site)
    if width < 1024:
        page.get_by_role("button", name="Watchlist", exact=True).click()
    for name in ("Filter watchlist", "Add Instrument", "Watchlist menu"):
        button = page.get_by_role("button", name=name, exact=True)
        expect(button).to_be_enabled()
        expect(button.locator("svg")).to_be_visible()
    page.get_by_role("button", name="Watchlist menu").click()
    expect(page.get_by_role("button", name="Refresh quotes")).to_be_enabled()


def test_watchlist_keyboard_search_and_refresh(page, site):
    page.goto(site)
    add = page.get_by_role("button", name="Add Instrument")
    add.click()
    search = page.get_by_role("combobox", name="Instrument Search")
    expect(search).to_be_focused()
    search.fill("AAPL")
    expect(page.get_by_role("option").first).to_contain_text("AAPL")
    search.fill("MSFT")
    expect(page.get_by_role("option").first).to_contain_text("MSFT")
    with page.expect_response(lambda r: r.url.endswith("/api/watchlist") and r.request.method == "POST") as saved:
        search.press("Enter")
    assert saved.value.json()["instrument_id"] == "global:NASDAQ:MSFT"
    expect(add).to_be_focused()
    row = page.get_by_role("button", name="MSFT · NASDAQ", exact=True)
    expect(row).to_have_attribute("aria-current", "true")
    expect(row).to_contain_text("100")
    add.click()
    search.fill("MSFT")
    expect(page.get_by_role("option").first).to_contain_text("MSFT")
    search.press("Enter")
    expect(add).to_be_focused()
    expect(row).to_have_count(1)
    sort = page.get_by_role("button", name="Sort by last price")
    sort.click()
    expect(sort).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Watchlist menu").click()
    with page.expect_response(lambda r: r.url.endswith("/api/watchlist") and r.request.method == "GET"):
        page.get_by_role("button", name="Refresh quotes").click()
    row.hover()
    page.get_by_role("button", name="Remove MSFT · NASDAQ").click()
    expect(row).to_have_count(0)


def test_obsolete_resolution_and_failed_retry(page, site):
    page.goto(site + "/portfolio")
    page.get_by_role("button", name="Select symbol").click()
    search = page.get_by_role("dialog", name="Symbol search").get_by_role("combobox")
    requests = []
    page.route(re.compile(r"/api/instruments/global(%3A|:)NASDAQ(%3A|:)AAPL$", re.I), lambda route: requests.append(route))
    search.fill("AAPL")
    expect(page.locator('[role="option"]').first).to_contain_text("AAPL")
    with page.expect_request(lambda r: unquote(r.url).endswith("/global:NASDAQ:AAPL")):
        search.press("Enter")
    search.press("Enter")
    assert len(requests) == 1
    search.fill("MSFT")
    requests[0].fulfill(json={"detail": "Fixture resolution failure"}, status=503)
    expect(page.locator('[role="option"]').first).to_contain_text("MSFT")
    assert page.url == site + "/portfolio"
    search.fill("AAPL")
    expect(page.locator('[role="option"]').first).to_contain_text("AAPL")
    with page.expect_request(lambda r: unquote(r.url).endswith("/global:NASDAQ:AAPL")):
        search.press("Enter")
    requests[-1].fulfill(json={"detail": "Fixture resolution failure"}, status=503)
    expect(page.get_by_role("alert")).to_contain_text("Fixture resolution failure")
    page.unroute_all()
    search.press("Enter")
    page.wait_for_url("**/?instrument=**")
    assert "instrument=global:NASDAQ:AAPL" in unquote(page.url)


@pytest.mark.parametrize("width", [320, 375, 390, 768, 1024, 1280, 1440, 1920])
def test_route_layouts(page, site, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(site)
    for label in ("Watchlist", "Portfolio", "Backtesting", "News", "SuperView"):
        link = page.get_by_role("navigation", name="Main").get_by_role("link", name=label, exact=True)
        expect(link).to_be_in_viewport(ratio=1)
        link.click()
        if label == "SuperView":
            expect(page.get_by_role("button", name="Workspaces")).to_be_visible()
        else:
            expect(link).to_have_attribute("aria-current", "page")
        if label == "News":
            expect(page.locator('input[type=date]').first).to_be_visible()
        expect(page.locator("main")).to_be_visible()
        expect(page.locator("main")).not_to_have_text("Loading...")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (label, page.evaluate(
            "[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth).map(e=>e.outerHTML.slice(0,90)).slice(0,4)"))


def test_analytics_switch_chart_and_refresh(page, site):
    page.goto(site + "/analysis?instrument=crypto%3ABINANCE%3ABTCUSDT&section=technicals&technicalInterval=bad")
    ratings = page.get_by_role("region", name="Technical analysis")
    expect(ratings).to_have_attribute("data-interval", "1d")
    expect(ratings.get_by_role("table")).to_have_count(2, timeout=15000)
    with page.expect_response(lambda r: "/analytics/on-demand/" in r.url and "/4h" in r.url) as data:
        ratings.get_by_role("button", name="4 hours").click()
    payload = data.value.json()["technical_ratings"]
    expect(ratings.locator(".rating-gauge strong").nth(1)).to_have_text(payload["summary"]["overall"]["action"])
    for table, key in zip(ratings.get_by_role("table").all(), ("oscillators", "moving_averages")):
        expect(table.locator("tbody tr")).to_have_count(len(payload[key]))
        assert table.locator("td[data-action]").evaluate_all("rows => rows.map(r => r.dataset.action)") == [
            row["action"] for row in payload[key]]
    with page.expect_response(lambda r: "refresh_latest=true" in r.url):
        ratings.get_by_role("button", name="Refresh").click()
    page.reload()
    expect(ratings).to_have_attribute("data-interval", "4h")


def test_portfolio_previews_records_and_closes(page, site):
    page.emulate_media(reduced_motion="no-preference")
    page.goto(site + "/portfolio")
    search = page.locator("form").get_by_role("combobox", name="Instrument Search")
    search.fill("BTCUSDT")
    expect(page.locator('[role="option"]').first).to_contain_text("BTCUSDT")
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
    expect(page.get_by_role("dialog")).to_have_css("opacity", "1")
    rows = page.get_by_role("dialog").locator(".summary-row")
    expect(rows).to_have_count(6)
    assert rows.evaluate_all("rows => rows.every(row => getComputedStyle(row).display === 'flex')")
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
    expect(page.locator('[role="option"]').first).to_contain_text("BTCUSDT")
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
    expect(page.locator('[role="option"]').first).to_contain_text("ETHUSDT")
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
    expect(page.locator('[role="option"]').first).to_contain_text("AAPL")
    search.press("Enter")
    run = page.get_by_role("button", name="Run Backtest")
    timeframe = page.get_by_role("combobox", name="Backtest Timeframe", exact=True)
    options = timeframe
    assert options.get_by_role("option").all_text_contents() == ["1H", "2H", "4H", "1D", "1W"]
    timeframe.press("Escape")
    for capital, interval, label in [("1000", "1d", "1D"), ("2000", "2h", "2H")]:
        timeframe.select_option(label=label)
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
    expect(page.get_by_text("Recent experiments", exact=True)).to_have_count(0)
    expect(page.get_by_label("Search experiments")).to_have_count(0)
    archive = site + "/api/backtests/experiments"
    entries = page.request.get(archive, params={"interval": "2h"}).json()["items"]
    saved = next(entry for entry in entries if entry["symbol"] == "AAPL")
    reopened = page.request.get(archive + "/" + saved["id"], params={"compact": "true"})
    assert reopened.ok and reopened.json()["equity_curve"]
    assert reopened.json()["initial_capital"] == 2000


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
    expect(page.get_by_label("From", exact=True)).to_have_value("2025-01-02")
    expected_start = page.evaluate("new Date(2025, 0, 1).toISOString()")
    with page.expect_response(lambda r: "/api/news?" in r.url and
                              parse_qs(urlsplit(r.url).query).get("date_from") == [expected_start]):
        page.get_by_label("From", exact=True).fill("2025-01-01")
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
    expect(page.get_by_role("button", name="MSFT · NASDAQ", exact=True)).to_be_visible()

def test_portfolio_metric_groups_reflow_on_mobile(page, site):
    page.goto(site + "/portfolio")
    overview = page.get_by_role("region", name="Portfolio performance")
    groups = overview.locator(":scope > div")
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

@pytest.mark.parametrize("status,value,display", [
    ("finite", 2.5, "2.50"), ("finite", 1, "1.00"),
    ("finite", 0, "0.00"), ("infinite", None, "∞"),
    ("undefined", None, "—"),
])
def test_combined_factor_presentation(page, site, status, value, display):
    summary = {"ledger_revision": 1, "total_trades_taken": 6, "completed_trade_count": 6,
               "markets": {}, "combined_profit_factor": value,
               "profit_factor_status": status, "profit_factor_result": status}
    page.route("**/api/portfolio/snapshot*", lambda route: route.fulfill(json={"positions": [], "summary": summary}))
    page.goto(site + "/portfolio")
    overview = page.get_by_role("region", name="Portfolio performance")
    factor = overview.get_by_text("Combined Profit Factor", exact=True).locator("..")
    expect(factor).to_contain_text(display)
    expect(factor).to_have_css("color", "rgb(224, 224, 224)")

def test_hedged_algousdt_browser_updates_both_marks_through_sse(page, site):
    from app.main import app

    recorded = []
    try:
        page.goto(site + "/portfolio")
        search = page.locator("form").get_by_role("combobox", name="Instrument Search")
        search.fill("ALGOUSDT")
        expect(page.locator('[role="option"]').first).to_contain_text("ALGOUSDT")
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
    from test_superview import VIEW, market_fixture

    market_fixture(page)
    page.goto(site + VIEW)
    page.get_by_role("button", name="Indicators").click()
    dialog = page.get_by_role("dialog", name="Indicators")
    expect(dialog.get_by_role("button", name="SMC + SuperTrend")).to_be_visible()
    dialog.get_by_role("searchbox").fill("simple moving average")
    dialog.get_by_role("button", name="SMA", exact=True).click()
    dialog.get_by_role("button", name="Enable", exact=True).click()
    dialog.get_by_label("Length", exact=True).fill("25")
    dialog.get_by_role("button", name="Apply", exact=True).click()
    page.reload()
    page.get_by_role("button", name="Indicators").click()
    dialog.get_by_role("button", name="SMA Active").click()
    expect(dialog.get_by_label("Length", exact=True)).to_have_value("25")
    dialog.get_by_role("button", name="Hide", exact=True).click()
    expect(dialog.get_by_role("button", name="SMA Hidden")).to_be_visible()
    dialog.get_by_role("button", name="Remove", exact=True).click()
    expect(dialog.get_by_label("Length", exact=True)).to_have_value("20")
    expect(dialog.get_by_role("button", name="SMA", exact=True)).to_be_visible()


def test_indicator_settings_render_native_pickers(page, site):
    from test_superview import VIEW, market_fixture

    market_fixture(page)
    page.goto(site + VIEW)
    page.get_by_role("button", name="Indicators").click()
    dialog = page.get_by_role("dialog", name="Indicators")
    dialog.get_by_role("button", name="EMA", exact=True).click()
    picker = dialog.locator("input[type=color]")
    expect(picker).to_be_visible()
    picker.fill("#112233")
    expect(dialog.get_by_role("textbox", name="Color", exact=True)).to_have_value("#112233")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)


def test_chart_header_shows_dark_ohlc_and_enabled_indicator_values(page, site):
    from test_superview import VIEW, candle_index, market_fixture, readout_close

    _, _, closes = market_fixture(page)
    page.goto(site + VIEW)
    chart = page.locator(".research-canvas")
    readout = page.get_by_label("Chart readout")
    page.get_by_role("button", name="Indicators", exact=True).click()
    dialog = page.get_by_role("dialog", name="Indicators")
    dialog.get_by_role("button", name="SuperTrend Inputs").click()
    dialog.get_by_label("Show SuperTrend", exact=True).check()
    dialog.get_by_role("button", name="Apply", exact=True).click()
    expect(readout).to_contain_text("SuperTrend")
    chart.hover(position={"x": 400, "y": 180})
    expect(readout).to_contain_text("O ")
    candle = closes["2h"][candle_index(closes["2h"], readout_close(readout))]
    for field, key in zip("OHLC", ("open", "high", "low", "close")):
        expect(readout).to_contain_text(f"{field} {candle[key]:,.2f}".rstrip("0").rstrip("."))
    expect(page.locator(".chart-stage")).to_have_css("background-color", "rgb(0, 0, 0)")


def test_binance_freshness_and_readout_follow_timeframe_switch(page, site):
    from test_superview import VIEW, market_fixture

    market_fixture(page)
    page.goto(site + VIEW)
    status = page.get_by_label("Data freshness")
    expect(status).to_have_text("Live")
    frames = page.get_by_role("group", name="Timeframe")
    frames.get_by_role("button", name="4h", exact=True).click()
    expect(status).to_have_text("Indicative data")
    frames.get_by_role("button", name="2h", exact=True).click()
    expect(status).to_have_text("Live")
    expect(page.locator("[data-rise]")).to_contain_text("+85")


def test_open_comparison_endpoint_identifies_periods_and_instrument(page, site):
    # The open comparison contract remains available to external API consumers.
    response = page.request.get(site + "/api/market/open-comparison/crypto%3ABINANCE%3ABTCUSDT")
    assert response.ok
    payload = response.json()
    assert payload["instrument_id"] == "crypto:BINANCE:BTCUSDT"
    assert set(payload["periods"]) == {"daily", "weekly", "monthly"}
    for period in payload["periods"].values():
        assert period["open"] is None or period["open"] > 0


def test_venue_rules_are_explicit_and_timeframe_drafts_are_independent(page, site, select_backtest_instrument):
    page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
    page.get_by_text("Strategy Configuration", exact=False).first.click()
    fast = page.get_by_label("Fast SMA Period", exact=True)
    fast.fill("35")
    timeframe = page.get_by_role("combobox", name="Backtest Timeframe", exact=True)
    timeframe.select_option(label="4H")
    expect(fast).to_have_value("50")
    timeframe.select_option(label="1D")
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


def test_backtest_request_edits_and_archive_disclosures(page, site, select_backtest_instrument):
    page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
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

    for label, edit in [("Strategy Direction", "Short Only"), ("Historical Data Policy", "Exploratory · unverified"),
                        ("Research variant", "Variant B · untested"), ("Backtest Timeframe", "4H"),
                        ("Evaluation end mode", "Fixed historical date")]:
        field = page.get_by_role("combobox", name=label, exact=True)
        original = field.input_value()
        field.select_option(label=edit)
        expect(changed).to_be_visible()
        field.select_option(value=original)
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

    expect(page.get_by_text("Recent experiments", exact=True)).to_have_count(0)
    # The library UI was removed. Archive metadata and deletion remain supported by the API.
    archive = site + "/api/backtests/experiments"
    href = page.get_by_role("link", name="Export experiment", exact=True).get_attribute("href")
    identity = href.split("/")[-2]
    record = archive + "/" + identity
    assert page.request.get(record).ok
    title = "Temporary browser experiment"
    update = page.request.post(record + "/metadata", data={"title": title, "notes": "Fixture"})
    assert update.ok and update.json()["title"] == title
    assert page.request.get(archive, params={"query": title}).json()["items"][0]["id"] == identity
    assert page.request.delete(record).ok
    assert page.request.get(record).status == 404
    assert page.request.get(archive, params={"query": title}).json()["total"] == 0


def test_private_preferences_roundtrip(page, site, tmp_path):
    page.goto(site + "/preferences.html")
    page.evaluate("""() => {
        localStorage.setItem('tradely.chart-drawings.v1', '{"version":1,"items":[]}');
        localStorage.setItem('tradely.backtest.presets', '[]');
        localStorage.setItem('tradely:analytics-view:v1', '{"instrumentId":"global:NASDAQ:AAPL","interval":"1d","days":3650}');
        localStorage.setItem('tradely:pending-transaction:test', 'excluded');
    }""")
    with page.expect_download() as download:
        page.get_by_text("Download browser backup").click()
    path = tmp_path / "browser.private.json"
    download.value.save_as(path)
    assert "pending-transaction" not in path.read_text()
    page.evaluate("""() => {
        localStorage.removeItem('tradely.chart-drawings.v1');
        localStorage.removeItem('tradely:analytics-view:v1');
        localStorage.setItem('tradely.backtest.presets', '[1]');
    }""")
    page.locator("#file").set_input_files(path)
    expect(page.locator("#status")).to_contain_text("2 missing settings")
    page.locator("#restore").click()
    assert page.evaluate("localStorage.getItem('tradely.backtest.presets')") == "[1]"
    assert page.evaluate("JSON.parse(localStorage.getItem('tradely.chart-drawings.v1')).version") == 1
    assert page.evaluate("JSON.parse(localStorage.getItem('tradely:analytics-view:v1')).instrumentId") == "global:NASDAQ:AAPL"
    path.write_text("{}")
    page.locator("#file").set_input_files(path)
    expect(page.locator("#restore")).to_be_disabled()
