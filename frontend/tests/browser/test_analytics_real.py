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
        ticker = page.get_by_role("button", name="BTCUSDT", exact=True)
        expect(ticker).to_be_visible(timeout=45_000)
        expect(ticker.locator("svg")).to_have_count(0)
        expect(page.get_by_role("group", name="Candle and indicator values")).to_contain_text("O ", timeout=45_000)
        plot = page.get_by_label("Price chart", exact=True)
        plot.evaluate("node => {window.analyticsCanvas = node.querySelector('canvas')}")

        rail = page.get_by_role("complementary", name="Analytics watchlist")
        rail.get_by_role("button", name="Sort by absolute change").click()
        expect(rail.get_by_role("button", name="Sort by absolute change")).to_have_attribute("aria-pressed", "true")
        filter_box = rail.get_by_role("searchbox", name="Filter analytics watchlist")
        filter_box.fill("no instrument has this phrase")
        expect(rail.get_by_text("No matching instruments.")).to_be_visible()
        filter_box.fill("")
        expect(rail.get_by_role("button", name="Open analysis for ETHUSDT")).to_contain_text("%", timeout=30_000)
        capture("watchlist", rail)
        capture("overview")

        settings = page.get_by_role("combobox", name="Analytics chart type")
        for name, chart_type in [("Line", "line"), ("Area", "area"), ("OHLC bar", "bar"), ("Candlestick", "candlestick")]:
            settings.click()
            page.get_by_role("option", name=name, exact=True).click()
            expect(page.locator(".analytics-chart-surface")).to_have_attribute("data-chart-type", chart_type)
            assert plot.evaluate("node => window.analyticsCanvas === node.querySelector('canvas')")
        volume = page.get_by_role("button", name="Volume", exact=True)
        volume.click()
        expect(volume).to_have_attribute("aria-pressed", "false")
        page.get_by_label("Historical chart range").get_by_role("button", name="3M", exact=True).click()
        assert "range=3m" in page.url
        page.get_by_role("button", name="Fullscreen chart").click()
        expect(page.get_by_role("button", name="Exit chart fullscreen")).to_be_visible()
        page.get_by_role("button", name="Exit chart fullscreen").click()

        performance = page.get_by_role("region", name="Performance", exact=True)
        expect(performance.get_by_text("24 hours", exact=True)).to_be_visible()
        expect(performance.locator("dd").first).to_contain_text("%", timeout=30_000)
        capture("performance", performance)

        nav = page.get_by_role("navigation", name="Analytics sections")
        nav.get_by_role("link", name="Technicals").click()
        expect(page.get_by_role("heading", name="Technical Analysis")).to_be_visible()
        expect(page.locator(".tv-rating-gauge")).to_have_count(3, timeout=45_000)
        capture("technical-analysis")

        nav.get_by_role("link", name="Seasonals").click()
        seasons = page.get_by_role("region", name="Seasonality")
        expect(seasons.get_by_role("heading", name="Monthly return distribution")).to_be_visible(timeout=60_000)
        expect(seasons.get_by_role("columnheader", name="Samples")).to_be_visible()
        capture("seasonality")
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.locator(".tv-analysis-main").evaluate("node => node.scrollWidth <= node.clientWidth + 1")
        page.set_viewport_size({"width": 1440, "height": 900})
        nav.get_by_role("link", name="Markets").click()
        futures = page.get_by_role("region", name="Associated perpetual")
        expect(futures.get_by_text("BTCUSDT perpetual", exact=False)).to_be_visible(timeout=45_000)
        expect(futures.get_by_text("Open interest", exact=True).first).to_be_visible()
        expect(futures.get_by_text("Funding rate", exact=True).first).to_be_visible()
        futures.scroll_into_view_if_needed()
        capture("derivatives")
        search = page.get_by_placeholder("Search for a comparable instrument")
        search.fill("ETHUSDT")
        expect(page.get_by_role("option").first).to_contain_text("ETHUSDT", timeout=20_000)
        search.press("Enter")
        expect(page.get_by_role("img", name="Normalized performance")).to_be_visible(timeout=45_000)
        capture("comparison")
        page.go_back()
        expect(nav.get_by_role("link", name="Seasonals")).to_have_attribute("aria-current", "page")

        page.set_viewport_size({"width": 390, "height": 844})
        overview = nav.get_by_role("link", name="Overview")
        overview.click()
        expect(overview).to_have_attribute("aria-current", "page")
        expect(page.get_by_role("group", name="Candle and indicator values")).to_contain_text("O ", timeout=45_000)
        assert page.locator(".tv-analysis-main").evaluate("node => node.scrollWidth <= node.clientWidth + 1")
        opener = page.get_by_role("button", name="Watchlist", exact=True)
        expect(opener).to_be_visible()
        opener.click()
        expect(page.get_by_role("dialog", name="Watchlist", exact=True)).to_be_visible()
        capture("mobile-watchlist")
        page.keyboard.press("Escape")
        expect(opener).to_be_focused()
        capture("mobile-overview")
        assert not errors
