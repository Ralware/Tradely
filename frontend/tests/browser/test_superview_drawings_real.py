"""Draw on a real Tradely chart and verify the workspace's native studies."""
import os
from pathlib import Path
from urllib.parse import urlencode

import pytest
from playwright.sync_api import expect

REAL_URL = os.getenv("TRADELY_REAL_URL")
ARTIFACTS = os.getenv("TRADELY_REAL_ARTIFACTS")


@pytest.mark.skipif(not REAL_URL, reason="Requires the running Tradely app with real market data")
def test_superview_drawings_and_plugins_on_real_history(playwright_browser):
    instrument = "crypto:BINANCE:BTCUSDT"
    path = "/superview?" + urlencode({"instrument": instrument, "interval": "2h"})
    with playwright_browser("msedge") as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        def capture(name):
            if ARTIFACTS:
                folder = Path(ARTIFACTS)
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=folder / f"superview-{name}.png", animations="disabled")

        page.goto(REAL_URL + path, wait_until="domcontentloaded")
        section = page.get_by_role("region", name="SuperView", exact=True)
        chart = section.get_by_label("SuperView price and indicator chart")
        replay = section.get_by_role("button", name="Replay", exact=True)
        expect(replay).to_be_enabled(timeout=45_000)
        expect(chart).to_be_visible()

        def point(x, y):
            bounds = chart.bounding_box()
            return bounds["x"] + bounds["width"] * x, bounds["y"] + bounds["height"] * y

        def choose(group, tool):
            section.get_by_role("button", name=group, exact=True).click()
            section.get_by_role("button", name=tool, exact=True).click()

        def records():
            return page.evaluate("JSON.parse(localStorage.getItem('tradely.chart-drawings.v1') || '{\"items\":[]}').items")

        section.get_by_role("button", name="Drawings", exact=True).click()
        rail = section.get_by_label("Drawing tools", exact=True)
        expect(rail).to_be_visible()
        rail.get_by_role("button", name="Magnet mode").click()
        expect(rail.get_by_role("button", name="Magnet mode")).to_have_attribute("aria-pressed", "true")
        capture("drawing-tools")
        choose("Line tools", "Trendline")
        first, second = point(.42, .34), point(.59, .46)
        page.mouse.click(*first)
        page.mouse.move(*second)
        page.mouse.click(*second)
        inspector = section.get_by_role("group", name="Selected drawing")
        expect(inspector).to_contain_text("Trendline")
        before = records()[0]
        assert before["instrumentId"] == instrument and before["anchors"][0]["time"] < before["anchors"][1]["time"]
        assert before["timeframe"] == "2h"
        rail.get_by_role("button", name="Magnet mode").click()
        page.mouse.move(*first)
        page.mouse.down()
        page.mouse.move(first[0] + 24, first[1] + 30, steps=8)
        page.mouse.up()
        assert records()[0]["anchors"] != before["anchors"]
        inspector.get_by_role("combobox", name="Drawing color").click()
        page.get_by_role("option", name="Amber", exact=True).click()
        assert records()[0]["style"]["color"] == "#ffac64"
        inspector.get_by_role("button", name="Drawing settings").click()
        settings = page.get_by_role("dialog", name="Trendline settings")
        expect(settings.get_by_role("combobox", name="Line pattern")).to_be_visible()
        capture("trendline-editing")
        settings.get_by_role("button", name="Done").click()

        choose("Shape tools", "Rectangle")
        page.mouse.click(*point(.23, .24))
        page.mouse.click(*point(.35, .44))
        expect(inspector).to_contain_text("Rectangle")
        capture("rectangle-drawing")
        rail.get_by_role("button", name="Undo drawing").click()
        assert [row["kind"] for row in records()] == ["trend"]
        rail.get_by_role("button", name="Redo drawing").click()
        assert {row["kind"] for row in records()} == {"trend", "rectangle"}

        choose("Position and range tools", "Long position")
        for x, y in [(.67, .43), (.74, .55), (.79, .25)]:
            page.mouse.click(*point(x, y))
        expect(inspector).to_contain_text("Long position")
        capture("risk-reward")
        inspector.get_by_role("button", name="Drawing settings").click()
        settings = page.get_by_role("dialog", name="Long position settings")
        expect(settings.get_by_text("Reward / risk", exact=True)).to_be_visible()
        expect(settings.get_by_text("Check stop and target", exact=True)).to_have_count(0)
        settings.get_by_role("button", name="Done").click()
        page.keyboard.press("Delete")
        expect(inspector).to_have_count(0)
        assert {row["kind"] for row in records()} == {"trend", "rectangle"}

        def studies():
            section.get_by_role("button", name="Chart settings", exact=True).click()
            page.get_by_role("dialog", name="Chart settings").get_by_role("button", name="Chart studies").click()
            return page.get_by_role("dialog", name="Chart studies")

        settings = studies()
        settings.get_by_role("checkbox", name="Visible-range volume profile").check()
        expect(settings.get_by_text("Estimated from reported OHLCV", exact=False)).to_be_visible()
        settings.get_by_role("button", name="Done").click()
        capture("volume-profile")
        settings = studies()
        settings.get_by_role("button", name="Volume profile", exact=True).click()
        settings.get_by_role("checkbox", name="Visible-range volume profile").uncheck()
        settings.get_by_role("button", name="Draw fixed-range profile").click()
        page.mouse.click(*point(.37, .34))
        page.mouse.click(*point(.64, .58))
        expect(inspector).to_contain_text("Fixed-range volume profile")
        capture("fixed-volume-profile")
        inspector.get_by_role("button", name="Delete drawing").click()
        settings = studies()
        settings.get_by_role("button", name="Market sessions", exact=True).click()
        settings.get_by_role("checkbox", name="Highlight market sessions").check()
        settings.get_by_role("button", name="Done").click()
        capture("session-highlighting")

        section.get_by_role("button", name="Chart settings", exact=True).click()
        page.get_by_role("dialog", name="Chart settings").get_by_role("button", name="Price alerts").click()
        alerts = page.get_by_role("dialog", name="Price alerts")
        alerts.get_by_role("textbox", name="Price level").fill("1")
        alerts.get_by_role("button", name="Create alert").click()
        expect(alerts.get_by_text("Cross above 1", exact=True)).to_be_visible()
        alerts.get_by_role("button", name="Cross above 1").click()
        alerts.get_by_role("textbox", name="Price level").fill("2")
        alerts.get_by_role("button", name="Save alert").click()
        expect(alerts.get_by_text("Cross above 2", exact=True)).to_be_visible()
        alerts.get_by_role("button", name="Remove alert 2").click()
        expect(alerts.get_by_text("Cross above 2", exact=True)).to_have_count(0)
        alerts.get_by_role("button", name="Done").click()

        page.reload(wait_until="domcontentloaded")
        expect(replay).to_be_enabled(timeout=45_000)
        section.get_by_role("button", name="Drawings", exact=True).click()
        rail.get_by_role("button", name="Manage drawings").click()
        saved = page.get_by_role("dialog", name="Manage drawings")
        expect(saved.get_by_role("button", name="Trendline", exact=True)).to_be_visible()
        expect(saved.get_by_role("button", name="Rectangle", exact=True)).to_be_visible()
        saved.get_by_role("button", name="Done").click()

        replay.click()
        expect(section.get_by_label("Select replay start")).to_be_visible()
        page.mouse.click(*point(.65, .28))
        controls = section.get_by_label("Replay controls")
        expect(controls).to_be_visible()
        rail.get_by_role("button", name="Manage drawings").click()
        expect(saved.get_by_text("No drawings in this chart scope.")).to_be_visible()
        saved.get_by_role("button", name="Done").click()
        controls.get_by_role("button", name="Next candle").click()
        choose("Line tools", "Horizontal line")
        page.mouse.click(*point(.48, .36))
        expect(inspector).to_contain_text("Horizontal line")
        assert {row["kind"] for row in records()} == {"trend", "rectangle"}
        controls.get_by_role("button", name="Previous candle").click()
        expect(inspector).to_have_count(0)
        controls.get_by_role("button", name="Next candle").click()
        expect(inspector).to_contain_text("Horizontal line")
        controls.get_by_role("button", name="Exit replay").click()
        expect(inspector).to_have_count(0)
        page.set_viewport_size({"width": 390, "height": 844})
        expect(rail).to_be_visible()
        assert section.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
        assert not errors, errors
