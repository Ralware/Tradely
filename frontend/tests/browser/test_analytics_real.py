"""Opt-in browser verification for Analytics against the real local Tradely feed."""

import os
from pathlib import Path

import pytest
from playwright.sync_api import expect

REAL_URL = os.getenv("TRADELY_REAL_URL")
ARTIFACTS = os.getenv("TRADELY_REAL_ARTIFACTS")


@pytest.mark.skipif(not REAL_URL, reason="Requires a running Tradely app with the real market data database")
def test_real_analytics_overview_and_research(playwright_browser):
    with playwright_browser("msedge") as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def capture(name, element=None):
            if not ARTIFACTS:
                return
            folder = Path(ARTIFACTS)
            folder.mkdir(parents=True, exist_ok=True)
            (element or page).screenshot(path=folder / f"analytics-{name}.png", animations="disabled")

        page.goto(REAL_URL + "/analysis?instrument=crypto%3ABINANCE%3ABTCUSDT&interval=1d")
        plot = page.locator(".overview-series")
        expect(plot.locator("canvas").first).to_be_visible(timeout=45_000)
        order = page.get_by_role("button", name="Sort by absolute change")
        order.click()
        expect(order).to_have_attribute("aria-pressed", "true")
        page.get_by_role("button", name="Filter watchlist").click()
        filter_box = page.get_by_role("searchbox", name="Filter symbols")
        filter_box.fill("no instrument has this phrase")
        expect(page.get_by_text("No matching instruments.")).to_be_visible()
        filter_box.press("Escape")
        expect(page.get_by_role("button", name="Filter watchlist")).to_be_focused()
        capture("overview")

        performance = page.get_by_role("group", name="Historical range")
        expect(performance.get_by_role("button", name="24 hours")).to_contain_text("%", timeout=30_000)
        performance.get_by_role("button", name="3 months").click()
        expect(performance.get_by_role("button", name="3 months")).to_have_attribute("aria-pressed", "true")
        capture("performance", performance)
        ratings = page.get_by_role("region", name="Technical analysis")
        expect(ratings.locator(".rating-gauge")).to_have_count(3, timeout=60_000)
        expect(ratings.get_by_role("table")).to_have_count(2)
        ratings.scroll_into_view_if_needed()
        capture("technical-analysis")

        # These contracts remain available independently of the consolidated workspace.
        for path in ("associated-perpetual?instrument_id=", "open-comparison/"):
            result = page.request.get(REAL_URL + "/api/market/" + path + "crypto%3ABINANCE%3ABTCUSDT", timeout=45_000)
            assert result.ok
            data = result.json()
            assert data.get("spot_instrument_id", data.get("instrument_id")) == "crypto:BINANCE:BTCUSDT"

        page.goto(REAL_URL + "/superview?instrument=crypto%3ABINANCE%3ABTCUSDT&interval=1d")
        expect(page.get_by_role("button", name="Replay", exact=True)).to_be_enabled(timeout=60_000)
        chart = page.get_by_label("SuperView price and indicator chart")
        chart.evaluate("node => {window.analyticsCanvas = node.querySelector('canvas')}")
        settings = page.get_by_role("combobox", name="Chart type")
        for name, chart_type in [("Line", "line"), ("Area", "area"), ("OHLC bar", "bar"),
                                 ("Volume histogram", "volume"), ("Candlestick", "candlestick")]:
            settings.select_option(label=name)
            expect(page.locator("[data-crosshair]")).to_have_attribute("data-chart-type", chart_type)
            assert chart.evaluate("node => node.contains(window.analyticsCanvas)")
        page.get_by_role("button", name="Fullscreen", exact=True).click()
        page.get_by_role("button", name="Exit fullscreen", exact=True).click()
        page.go_back()
        expect(plot.locator("canvas").first).to_be_visible(timeout=45_000)
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        opener = page.get_by_role("button", name="Watchlist", exact=True)
        expect(opener).to_be_visible()
        opener.click()
        expect(page.get_by_role("dialog", name="Watchlist", exact=True)).to_be_visible()
        capture("mobile-watchlist")
        page.keyboard.press("Escape")
        expect(opener).to_be_focused()
        capture("mobile-overview")
        assert not errors
