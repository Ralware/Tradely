"""Run with the disposable market fixture. Optional images never enter the app."""
import json
import os
import re
from pathlib import Path

from playwright.sync_api import expect


def capture(page, name):
    if target := os.getenv("TRADELY_SCREENSHOTS"):
        page.screenshot(path=Path(target) / (name + ".png"), full_page=True)


def add_symbol(page, name):
    page.get_by_label("Instrument search", exact=True).fill(name)
    page.locator(".sc-options button").filter(has_text=name).first.click()


def test_screen_journey(page, site):
    page.goto(site + "/screener")
    expect(page.get_by_role("heading", name="Smart Screener")).to_be_visible()
    add_symbol(page, "BTCUSDT")
    add_symbol(page, "ETHUSDT")
    page.locator(".sc-feature").first.click()
    page.get_by_label("Search conditions").fill("momentum")
    page.locator(".sc-menu b").get_by_text("Momentum", exact=True).click()
    page.get_by_label("Comparison", exact=True).select_option("≥")
    page.get_by_label("Value", exact=True).fill("0")
    page.get_by_title("Duplicate", exact=True).click()
    page.get_by_label("Condition timeframe", exact=True).last.select_option("4h")
    page.get_by_role("button", name="Condition", exact=True).click()
    page.locator(".sc-menu b").get_by_text("Bullish FVG", exact=True).click()
    page.get_by_label("Operator", exact=True).last.select_option("Absent")
    page.get_by_role("button", name="Group", exact=True).click()
    expect(page.get_by_label("Group logic", exact=True)).to_have_count(2)
    page.get_by_title("Remove", exact=True).last.click()
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_label("Preset name").fill("Momentum comparison")
    page.get_by_role("button", name="Create preset").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.get_by_title("Reset configuration").click()
    page.get_by_role("button", name="Presets").click()
    page.get_by_role("button", name="Momentum comparison").click()
    page.get_by_role("button", name="Scan", exact=True).click()
    expect(page.locator(".sc-page [role=status]")).to_contain_text("2 scanned", timeout=20000)
    expect(page.locator(".sc-grid tbody button")).to_have_count(2)
    expect(page.locator(".sc-grid thead")).to_contain_text("Momentum · 4H")
    page.get_by_role("button", name="Confluence", exact=True).click()
    capture(page, "screener")
    with page.expect_download() as export:
        page.get_by_role("button", name="CSV").click()
    assert "BTCUSDT" in export.value.path().read_text()
    page.locator(".sc-grid tbody button").first.click()
    expect(page.locator(".sc-mini")).to_be_visible()
    capture(page, "details")
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    capture(page, "mobile")
    page.set_viewport_size({"width": 1280, "height": 850})
    page.locator(".sc-grid tbody button").first.click()
    page.get_by_role("link", name="Open in SuperView · 4H").click()
    page.wait_for_url("**/superview?**interval=4h")
    expect(page.locator(".chart-stage canvas").first).to_be_visible(timeout=15000)


def test_screen_historical_and_cancel(page, site):
    page.goto(site + "/screener")
    add_symbol(page, "BTCUSDT")
    page.get_by_label("Operator", exact=True).select_option("Absent")
    page.get_by_label("Candle mode").select_option("Historical")
    page.get_by_label("As of UTC", exact=True).fill(page.evaluate("new Date(Date.now()-86400000).toISOString().slice(0,16)"))
    page.get_by_role("button", name="Scan", exact=True).click()
    expect(page.locator(".sc-grid tbody button")).to_have_count(1, timeout=20000)
    page.get_by_label("Candle mode").select_option("Confirmed")
    page.get_by_label("Universe", exact=True).select_option("Catalogue")
    page.get_by_role("button", name="Scan", exact=True).click()
    page.get_by_role("button", name="Cancel scan").click()
    expect(page.get_by_text("Cancelled · partial results")).to_be_visible()


def test_screen_gap_lifecycle_live_and_issues(page, site):
    state = {"gap": False, "calls": 0, "unavailable": False}

    def market(route):
        state["calls"] += 1
        if state["unavailable"]:
            route.fulfill(status=422, json={"detail": "No history"})
            return
        response = route.fetch()
        payload = response.json()
        if state["gap"]:
            for candle, (o, low, high, c) in zip(payload["candles"][-6:], [
                (98, 96, 100, 99), (99, 98, 124, 122), (123, 120, 130, 125),
                (120, 113, 124, 120), (121, 119, 125, 122), (124, 120.1, 128, 120 / .9958),
            ], strict=True):
                candle.update(open=o, low=low, high=high, close=c)
        route.fulfill(response=response, json=payload)

    page.context.route("**/api/market/candles?**", market)
    page.goto(site + "/screener")
    page.set_viewport_size({"width": 1620, "height": 940})
    add_symbol(page, "BTCUSDT")
    page.get_by_role("button", name="Condition", exact=True).click()
    page.locator(".sc-menu b").get_by_text("Active Bullish FVG", exact=True).click()
    page.get_by_label("Operator", exact=True).last.select_option("Distance")
    page.get_by_label("Value", exact=True).last.fill("1")
    page.get_by_label("Refresh interval").select_option("15")
    page.get_by_role("button", name="Start live").click()
    expect(page.locator(".sc-page [role=status]")).to_contain_text("1 scanned", timeout=15000)
    expect(page.locator(".sc-grid tbody button")).to_have_count(0)
    state["gap"] = True
    expect(page.locator(".sc-grid tbody button")).to_have_count(1, timeout=25000)
    expect(page.locator(".sc-new")).to_contain_text("Formed 3 candles ago")
    expect(page.locator(".sc-new")).to_contain_text("35% filled · Active · 0.42% below price")
    expect(page.get_by_role("button", name="History · 1")).to_be_visible()
    page.get_by_role("button", name="Pause live").click()
    assert state["calls"] == 2
    capture(page, "gap")
    page.locator(".sc-grid tbody button").first.click()
    capture(page, "lifecycle")
    page.keyboard.press("Escape")
    state["unavailable"] = True
    page.get_by_role("button", name="Refresh", exact=True).click()
    expect(page.locator(".sc-page [role=status]")).to_contain_text("1 with errors")
    page.get_by_label("Show results").select_option("Issues")
    expect(page.locator(".sc-grid tbody")).to_contain_text("Data unavailable")


def test_historical_screen_opens_in_replay(page, site):
    page.goto(site + "/screener")
    add_symbol(page, "ETHUSDT")
    page.get_by_label("Operator", exact=True).select_option("Absent")
    page.get_by_label("Candle mode").select_option("Historical")
    page.get_by_label("As of UTC", exact=True).fill(page.evaluate("new Date(Date.now()-3*86400000).toISOString().slice(0,16)"))
    page.get_by_role("button", name="Scan", exact=True).click()
    page.locator(".sc-grid tbody button").first.click(timeout=15000)
    page.get_by_role("link", name="Open in SuperView · 1D").first.click()
    page.wait_for_url("**/superview?**interval=1d")
    expect(page.get_by_role("button", name="Exit replay", exact=True)).to_be_visible(timeout=15000)


def test_confirmed_screen_traces_retired_gap_to_superview(page, site):
    def market(route):
        response = route.fetch()
        payload = response.json()
        for candle, (o, low, high, c) in zip(payload["candles"][-4:], [
            (98, 96, 100, 99), (99, 98, 124, 122), (123, 120, 130, 125), (120, 99, 122, 112),
        ], strict=True):
            candle.update(open=o, low=low, high=high, close=c)
        route.fulfill(response=response, json=payload)

    page.context.route("**/api/market/candles?**", market)
    page.goto(site + "/screener")
    add_symbol(page, "BTCUSDT")
    page.get_by_label("Condition timeframe", exact=True).select_option("4h")
    page.get_by_role("button", name="Scan", exact=True).click()
    expect(page.locator(".sc-page [role=status]")).to_contain_text("1 scanned", timeout=15000)
    expect(page.locator(".sc-grid tbody button")).to_have_count(0)
    page.locator(".sc-feature").first.click()
    page.locator(".sc-menu b").get_by_text("Bullish FVG formation", exact=True).click()
    page.get_by_role("button", name="Scan", exact=True).click()
    page.locator(".sc-grid tbody button").first.click(timeout=15000)
    condition = page.locator(".sc-detail section")
    expect(condition).to_contain_text("Formed 1 candle ago")
    expect(condition).to_contain_text("BTCUSDT/4h/Bullish FVG/")
    expect(condition).to_contain_text("100 – 120 · Invalidated")
    expect(condition).to_contain_text("Confirmation")
    condition.get_by_role("link", name="Open in SuperView · 4H").click()
    page.wait_for_url("**/superview?**interval=4h")
    expect(page.get_by_role("button", name="Exit replay", exact=True)).to_be_visible(timeout=15000)


def test_numeric_sort_columns_and_import(page, site):
    def market(route):
        response = route.fetch()
        payload = response.json()
        for candle in payload["candles"]:
            price = 9 if payload["symbol"] == "ETHUSDT" else 101
            candle.update(open=price, low=price-1, high=price+1, close=price)
        route.fulfill(response=response, json=payload)

    page.context.route("**/api/market/candles?**", market)
    page.goto(site + "/screener")
    add_symbol(page, "BTCUSDT")
    add_symbol(page, "ETHUSDT")
    page.get_by_label("Operator", exact=True).select_option("Absent")
    page.get_by_role("button", name="Scan", exact=True).click()
    expect(page.locator(".sc-grid tbody button")).to_have_count(2, timeout=15000)
    heading = page.locator(".sc-grid th").get_by_role("button", name="Close", exact=True)
    heading.click()
    expect(page.locator(".sc-grid tbody button").first).to_contain_text("ETHUSDT")
    heading.click()
    expect(page.locator(".sc-grid tbody button").first).to_contain_text("BTCUSDT")
    page.get_by_role("button", name="Columns").click()
    page.get_by_role("checkbox", name="Volume").uncheck()
    page.get_by_role("button", name="Done").click()
    expect(page.locator(".sc-grid th").filter(has_text="Volume")).to_have_count(0)
    page.get_by_role("button", name="Presets").click()
    with page.expect_download() as export:
        page.get_by_role("button", name="Export current").click()
    upload = page.locator('input[type="file"]')
    upload.set_input_files({"name": "bad.json", "mimeType": "application/json", "buffer": b'{"version":100}'})
    expect(page.get_by_role("dialog").get_by_role("alert")).to_contain_text("Invalid preset")
    upload.set_input_files({"name": "valid.json", "mimeType": "application/json", "buffer": export.value.path().read_bytes()})
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.get_by_label("Operator", exact=True)).to_have_value("Absent")

def test_screener_retry_diagnostics(page, site):
    calls = {"BTCUSDT": 0, "ETHUSDT": 0}

    def stale(route):
        response = route.fetch()
        payload = response.json()
        symbol = payload["instrument"]["symbol"]
        calls[symbol] += 1
        if symbol == "ETHUSDT" and calls[symbol] < 3:
            payload.update(is_stale=True, warnings=["Latest verified candle is stale"])
        route.fulfill(response=response, json=payload)

    page.context.route("**/api/market/candles?**", stale)
    page.goto(site + "/screener")
    page.set_viewport_size({"width": 1520, "height": 940})
    for symbol in calls:
        add_symbol(page, symbol)
    page.get_by_label("Operator", exact=True).select_option("Absent")
    page.get_by_role("button", name="Scan", exact=True).click()
    page.get_by_role("button", name="1 with errors").click(timeout=15000)
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("50% coverage")
    page.get_by_label("Diagnostic category").select_option("STALE_DATA")
    page.get_by_label("Diagnostic timeframe").select_option("1d")
    page.get_by_label("Diagnostic exchange").select_option("BINANCE")
    expect(dialog.get_by_role("link", name="SuperView")).to_have_attribute("href", re.compile("ETHUSDT"))
    capture(page, "diagnostics-retry")
    with page.expect_download() as download:
        dialog.get_by_role("button", name="Export diagnostics").click()
    exported = json.loads(download.value.path().read_text())
    assert [d["category"] for d in exported["failures"]] == ["STALE_DATA"]
    dialog.get_by_role("button", name="Retry ETHUSDT").click()
    expect(dialog).to_contain_text("Latest verified candle is stale")
    dialog.get_by_role("button", name="Retry failed").click()
    expect(dialog).to_contain_text("All issues resolved.", timeout=15000)
    expect(dialog).to_contain_text("100% coverage")
    assert calls == {"BTCUSDT": 1, "ETHUSDT": 3}
    page.keyboard.press("Escape")
    page.get_by_label("Show results").select_option("All instruments")
    expect(page.locator(".sc-grid tbody button")).to_have_count(2)
