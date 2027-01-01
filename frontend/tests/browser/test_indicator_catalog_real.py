"""Exercise SuperView's optional indicator catalog against the running market-data backend."""

import os
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from playwright.sync_api import expect

REAL_URL = os.getenv("TRADELY_REAL_URL")
ARTIFACTS = os.getenv("TRADELY_REAL_ARTIFACTS")
ALGO = "crypto:BINANCE:ALGOUSDT"
BTC = "crypto:BINANCE:BTCUSDT"


@pytest.mark.skipif(not REAL_URL, reason="Requires a running Tradely app with the actual market data database")
def test_real_catalog_presets_comparison_and_replay(playwright_browser):
    with playwright_browser("msedge") as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(REAL_URL + "/superview?" + urlencode({"instrument": ALGO, "interval": "2h"}),
                  wait_until="domcontentloaded")
        section = page.get_by_role("region", name="SuperView", exact=True)
        chart = section.get_by_label("SuperView price and indicator chart")
        readout = section.get_by_label("Chart readout", exact=True)
        splitters = chart.locator('[style*="cursor: row-resize"][style*="position: absolute"]')
        replay_button = section.get_by_role("button", name="Replay", exact=True)
        expect(readout).to_contain_text("C ", timeout=45_000)
        expect(replay_button).to_be_enabled(timeout=45_000)
        expect(splitters.first).to_be_visible()
        base_panes = splitters.count()

        def capture(name):
            if ARTIFACTS:
                folder = Path(ARTIFACTS)
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=folder / f"msedge-{name}.png", animations="disabled")

        def indicators():
            section.get_by_role("button", name="Indicators", exact=True).click()
            return page.get_by_role("dialog", name="Indicators", exact=True)

        dialog = indicators()
        search = dialog.get_by_role("searchbox", name="Search indicators")
        search.fill("relative strength")
        dialog.get_by_role("button", name="RSI", exact=True).click()
        dialog.get_by_role("button", name="Enable", exact=True).click()
        dialog.get_by_role("spinbutton", name="Length").fill("21")
        capture("indicator-catalog-rsi")
        dialog.get_by_role("button", name="Apply", exact=True).click()
        expect(splitters).to_have_count(base_panes + 1)
        page.reload(wait_until="domcontentloaded")
        expect(splitters).to_have_count(base_panes + 1)
        dialog = indicators()
        dialog.get_by_role("button", name="RSI Active", exact=True).click()
        expect(dialog.get_by_role("spinbutton", name="Length")).to_have_value("21")
        dialog.get_by_role("button", name="Presets", exact=True).click()
        dialog.get_by_role("textbox", name="Preset name").fill("Research with RSI")
        dialog.get_by_role("button", name="Save preset", exact=True).click()
        expect(dialog.get_by_role("list", name="Saved indicator presets")).to_contain_text("Research with RSI")
        capture("indicator-presets")
        dialog.get_by_role("button", name="Presets", exact=True).click()
        dialog.get_by_role("button", name="Hide", exact=True).click()
        expect(splitters).to_have_count(base_panes)
        dialog.get_by_role("button", name="Presets", exact=True).click()
        dialog.get_by_role("button", name="Apply Research with RSI", exact=True).click()
        expect(splitters).to_have_count(base_panes + 1)
        dialog.get_by_role("button", name="Presets", exact=True).click()

        search.fill("ratio")
        dialog.get_by_role("button", name="Ratio", exact=True).click()
        dialog.get_by_role("button", name="Enable", exact=True).click()
        comparison = dialog.get_by_role("combobox", name="Comparison symbol")
        comparison.fill("BINANCE:BTCUSDT")
        choice = dialog.get_by_role("option").and_(dialog.locator('[id$="-option-crypto:BINANCE:BTCUSDT"]'))
        choice.click(timeout=30_000)
        expect(comparison).to_have_value("BTCUSDT")
        capture("indicator-comparison-settings")

        def btc_candles(response):
            url = urlsplit(response.url)
            return url.path == "/api/market/candles" and parse_qs(url.query).get("instrument_id") == [BTC]

        with page.expect_response(btc_candles, timeout=45_000) as request:
            dialog.get_by_role("button", name="Apply", exact=True).click()
        result = request.value
        assert result.ok, result.status
        data = result.json()
        assert len(data["candles"]) > 100 and data["instrument"]["instrument_id"] == BTC
        expect(readout).not_to_contain_text("Loading comparison candles", timeout=30_000)
        expect(readout).not_to_contain_text("No aligned", timeout=30_000)
        expect(splitters).to_have_count(base_panes + 2)

        bounds = splitters.last.bounding_box()
        x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x, y - 28, steps=8)
        page.mouse.up()
        assert splitters.last.bounding_box()["y"] < bounds["y"] - 8
        capture("optional-indicator-panes")

        with page.expect_response(btc_candles, timeout=45_000) as request:
            replay_button.click()
        replay_query = parse_qs(urlsplit(request.value.url).query)
        assert replay_query.get("end_at"), "Secondary dataset must be bounded by the frozen replay ceiling"
        expect(section.get_by_label("Select replay start")).to_be_visible()
        bounds = chart.bounding_box()
        page.mouse.click(bounds["x"] + bounds["width"] * .68, bounds["y"] + bounds["height"] * .22)
        replay = section.get_by_label("Replay controls")
        cursor = replay.locator("output")
        expect(cursor).to_be_visible()
        begin = cursor.inner_text()
        replay.get_by_role("button", name="Next candle").click()
        expect(cursor).not_to_have_text(begin)
        replay.get_by_role("button", name="Previous candle").click()
        expect(cursor).to_have_text(begin)
        capture("optional-indicators-replay")
        dialog = indicators()
        dialog.get_by_role("button", name="Ratio Active", exact=True).click()
        dialog.get_by_role("button", name="Remove", exact=True).click()
        expect(splitters).to_have_count(base_panes + 1)
        assert not errors, errors
