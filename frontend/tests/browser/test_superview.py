"""Exercise the production SuperView bundle with a fixed market contract."""
from datetime import UTC, datetime, timedelta
from math import sin
from pathlib import Path
from time import perf_counter
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect

BTC = "crypto:BINANCE:BTCUSDT"
ETH = "crypto:BINANCE:ETHUSDT"
VIEW = "/superview?instrument=crypto%3ABINANCE%3ABTCUSDT&interval=2h"
BASIS = {
    "provider_id": "binance", "provider_symbol": "BTCUSDT", "adjustment_mode": "raw",
    "session_policy": "continuous", "aggregation_version": "session-v1", "dataset_revision": 10,
    "action_basis_revision": 0, "price_basis_status": "verified",
}


def market_fixture(page, count=380):
    now = datetime.now(UTC)
    active = now.replace(hour=now.hour // 2 * 2, minute=0, second=0, microsecond=0)
    counters = {"poll": 0, "release": 0, "history": 0}
    state = {"bearish": False, "revision": 0}
    closes = {}

    def history(interval, ceiling=None):
        hours = {"1h": 1, "2h": 2, "4h": 4, "1d": 24}.get(interval, 2)
        end = active.replace(hour=active.hour // hours * hours)
        if ceiling:
            end = min(end, ceiling.replace(hour=ceiling.hour // hours * hours))
        bars = []
        for i in range(count):
            start = end - timedelta(hours=hours * (count - i))
            price = 48000 + sin(i / 29) * 3100 + sin(i / 7) * 530 - i * 7 * 380 / count
            close = price + sin(i) * 260
            bars.append({"timestamp": start.isoformat(), "expected_close_at": (start + timedelta(hours=hours)).isoformat(),
                         "open": price, "high": max(price, close) + 120, "low": min(price, close) - 95,
                         "close": close, "volume": 400 + i})
        return bars

    def payload(route, kind):
        query = parse_qs(urlparse(route.request.url).query)
        interval = query.get("interval", ["2h"])[0]
        instrument = query.get("instrument_id", [BTC])[0]
        symbol = instrument.rsplit(":", 1)[-1]
        identity = {**BASIS, "provider_symbol": symbol, "action_basis_revision": state["revision"]}
        if kind == "identity":
            route.fulfill(json={**identity, "instrument_id": instrument, "interval": interval})
            return
        if kind == "release":
            counters["release"] += 1
            route.fulfill(status=204)
            return
        ceiling = datetime.fromisoformat(query["end_at"][0]) if "end_at" in query else None
        bars = history(interval, ceiling)
        closes[interval] = bars
        price = bars[-1]["close"]
        forming = {
            "timestamp": active.isoformat(), "expected_close_at": (active + timedelta(hours=2)).isoformat(),
            "open": price, "high": price + 180, "low": price - 180, "freshness": "live",
            "close": price + (-85 if state["bearish"] else 85), "volume": 80,
        } if interval == "2h" and ceiling is None else None
        if kind == "poll":
            counters["poll"] += 1
            route.fulfill(json={"candles": bars[-4:], "forming_candle": forming, "dataset_identity": identity,
                                "market_status": "24/7", "exchange_timezone": "UTC", "server_time": datetime.now(UTC).isoformat()})
        else:
            counters["history"] += 1
            route.fulfill(json={"instrument": {"instrument_id": instrument}, "symbol": symbol, "market": "crypto",
                                "exchange": "BINANCE", "interval": interval, "source": "browser-test-fixture",
                                "dataset_identity": identity, "price_metadata": {"price_precision": 2},
                                "history_truncated": True, "is_stale": False, "freshness": "confirmed", "candles": bars})
    def handler(kind):
        return lambda route: payload(route, kind)

    for api, kind in (("candles", "history"), ("dataset", "identity"), ("live-candle", "poll"), ("live-subscription", "release")):
        page.route(f"**/api/market/{api}*", handler(kind))
    page.route("**/api/watchlist", lambda route: route.fulfill(json={"items": [
        {"id": 1, "instrument_id": BTC, "symbol": "BTCUSDT", "name": "Bitcoin", "market": "crypto", "exchange": "BINANCE", "currency": "USDT"},
        {"id": 2, "instrument_id": ETH, "symbol": "ETHUSDT", "name": "Ether", "market": "crypto", "exchange": "BINANCE", "currency": "USDT"},
    ]}) if route.request.method == "GET" else route.continue_())
    return counters, state, closes


def ui_price(value):
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def test_superview_replay_layout_and_symbol_dialog(page, site):
    polls, _, closes = market_fixture(page)
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    plot = section.get_by_label("SuperView price and indicator chart")
    canvas = plot.locator("canvas").first
    readout = section.locator(".research-readout")
    expect(canvas).to_be_visible()
    expect(readout).to_contain_text("O ", timeout=15_000)
    assert plot.locator("canvas").count() >= 8
    assert plot.bounding_box()["height"] > 700
    canvas.evaluate("node => window.superviewCanvas = node")
    rail = page.get_by_role("complementary", name="Application sidebar")
    logo = rail.get_by_role("link", name="Tradely home")
    assert logo.get_attribute("data-tooltip") is None

    selector = section.get_by_role("button", name="BTCUSDT")
    selector.click()
    dialog = page.get_by_role("dialog", name="Symbol search")
    search = dialog.get_by_role("combobox")
    expect(search).to_be_focused()
    expect(dialog.get_by_role("option", name="ETHUSDT", exact=False)).to_be_visible()
    search.press("ArrowDown")
    expect(dialog.get_by_role("option", name="ETHUSDT", exact=False)).to_have_attribute("aria-selected", "true")
    search.press("Escape")
    expect(selector).to_be_focused()
    assert canvas.evaluate("node => node === window.superviewCanvas")

    section.get_by_role("button", name="Indicators", exact=True).click()
    settings = page.get_by_role("dialog", name="Indicators")
    expect(settings.get_by_role("button", name="SuperTrend Inputs")).to_be_visible()
    settings.get_by_role("button", name="SuperTrend Inputs").click()
    expect(settings.get_by_label("ATR Period")).to_have_value("10")
    settings.get_by_role("button", name="Squeeze Momentum").click()
    settings.get_by_role("button", name="Compatibility").click()
    expect(settings.get_by_text("Corrected uses the BB multiplier", exact=False)).to_be_visible()
    settings.get_by_role("button", name="Cancel").click()
    assert canvas.evaluate("node => node === window.superviewCanvas")

    section.get_by_role("button", name="Replay", exact=True).click()
    section.get_by_role("button", name="Start by date").click()
    date_dialog = page.get_by_role("dialog", name="Start replay by close time")
    start = datetime.fromisoformat(closes["2h"][-12]["expected_close_at"])
    date_dialog.get_by_label("Date and time (UTC)").fill(start.strftime("%Y-%m-%dT%H:%M"))
    date_dialog.get_by_role("button", name="Start replay").click()
    replay = section.get_by_label("Replay controls")
    expect(replay).to_be_visible()
    page.mouse.move(8, 8)
    initial_close = ui_price(closes["2h"][-12]["close"])
    expect(readout).to_contain_text("C " + initial_close)
    current_poll = polls["poll"]
    section.get_by_role("button", name="Next candle").click()
    expect(readout).to_contain_text("C " + ui_price(closes["2h"][-11]["close"]))
    section.get_by_role("button", name="Previous candle").click()
    expect(readout).to_contain_text("C " + initial_close)
    replay.get_by_label("Playback speed").select_option("10")
    replay.get_by_role("button", name="Play", exact=True).click()
    expect(replay.get_by_text("End of data")).to_be_visible(timeout=5000)
    assert polls["poll"] == current_poll

    section.get_by_role("button", name="Restart").click()
    section.get_by_role("combobox", name="Timeframe").select_option("4h")
    expect(page).to_have_url(site + "/superview?instrument=crypto%3ABINANCE%3ABTCUSDT&interval=4h")
    expect(replay).to_be_visible()
    section.get_by_role("button", name="Watchlist").click()
    watchlist = page.get_by_role("dialog", name="Watchlist")
    expect(watchlist.get_by_text("Live quotes are suspended in replay.")).to_be_visible()
    watchlist.get_by_role("button", name="ETHUSDT", exact=False).first.click()
    confirm = page.get_by_role("dialog", name="Exit replay and switch symbol?")
    confirm.get_by_role("button", name="Keep replay").click()
    expect(replay).to_be_visible()
    expect(readout).to_contain_text("BTCUSDT")
    section.get_by_role("button", name="Exit replay").click()
    expect(replay).to_have_count(0)

    section.get_by_role("button", name="Focus mode", exact=True).click()
    expect(rail).to_have_count(0)
    section.get_by_role("button", name="Exit focus mode", exact=True).click()
    expect(rail).to_be_visible()
    assert canvas.evaluate("node => node === window.superviewCanvas")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(section.get_by_role("button", name="Open navigation")).to_be_visible()
    assert section.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
    expect(canvas).to_be_visible()
    expect(readout).to_contain_text("O ")
    page.set_viewport_size({"width": 1280, "height": 850})
    section.get_by_role("button", name="BTCUSDT", exact=True).click()
    search = page.get_by_role("dialog", name="Symbol search").get_by_role("combobox")
    search.press("ArrowDown")
    search.press("Enter")
    expect(page).to_have_url(site + "/superview?instrument=crypto%3ABINANCE%3AETHUSDT&interval=4h")
    expect(readout).to_contain_text("ETHUSDT")
    page.reload()
    expect(section.get_by_role("button", name="ETHUSDT", exact=True)).to_be_visible()


def test_superview_intrabar_marker_changes_native_canvas(page, site, tmp_path: Path):
    _, state, closes = market_fixture(page)
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    plot = section.get_by_label("SuperView price and indicator chart")
    expect(section.locator(".research-freshness")).to_have_text("live", timeout=15_000)
    bullish_close = ui_price(closes["2h"][-1]["close"] + 85)
    expect(section.locator(".research-readout")).to_contain_text("C " + bullish_close)
    before = plot.screenshot()
    state["bearish"] = True
    bearish_close = ui_price(closes["2h"][-1]["close"] - 85)
    expect(section.locator(".research-readout")).to_contain_text("C " + bearish_close, timeout=6000)
    page.evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    assert plot.screenshot() != before
    assert plot.get_by_label("Current price and candle close countdown").count() == 0
    plot.screenshot(path=tmp_path / "intrabar-bearish.png")
    first_canvas = plot.locator("canvas").first
    first_canvas.evaluate("node => window.nativeChartCanvas = node")
    bounds = plot.bounding_box()
    page.mouse.move(bounds["x"] + bounds["width"] * .6, bounds["y"] + bounds["height"] * .3)
    page.mouse.wheel(0, -400)
    page.mouse.move(bounds["x"] + bounds["width"] - 25, bounds["y"] + 140)
    page.mouse.down()
    page.mouse.move(bounds["x"] + bounds["width"] - 25, bounds["y"] + 200, steps=6)
    page.mouse.up()
    section.get_by_role("button", name="Replay", exact=True).click()
    page.mouse.click(bounds["x"] + bounds["width"] * .65, bounds["y"] + 180)
    replay = section.get_by_label("Replay controls")
    expect(replay).to_be_visible()
    prior = replay.locator("output").inner_text()
    section.get_by_role("button", name="Next candle").focus()
    page.keyboard.press("ArrowLeft")
    expect(replay.locator("output")).not_to_have_text(prior)
    assert first_canvas.evaluate("node => node === window.nativeChartCanvas")


def test_superview_pane_settings_and_fullscreen(page, site):
    market_fixture(page)
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    plot = section.get_by_label("SuperView price and indicator chart")
    expect(section.locator(".research-readout")).to_contain_text("O ", timeout=15_000)
    pane_split = plot.locator('[style*="cursor: row-resize"][style*="position: absolute"]').first
    expect(pane_split).to_be_visible()
    divider = pane_split.bounding_box()
    page.mouse.move(divider["x"] + divider["width"] / 2, divider["y"] + divider["height"] / 2)
    page.mouse.down()
    page.mouse.move(divider["x"] + divider["width"] / 2, divider["y"] - 55, steps=10)
    page.mouse.up()
    assert pane_split.bounding_box()["y"] < divider["y"] - 10

    endpoint = site + "/api/indicator-preferences"
    initial = page.request.get(endpoint).json()["values"]
    try:
        section.get_by_role("button", name="Indicators", exact=True).click()
        settings = page.get_by_role("dialog", name="Indicators")
        settings.get_by_role("button", name="Squeeze Momentum").click()
        settings.get_by_role("checkbox", name="Enabled").uncheck()
        settings.get_by_role("button", name="Apply", exact=True).click()
        expect(settings).to_have_count(0)
        expect(pane_split).to_have_count(0)
        stored = page.request.get(endpoint).json()["values"]
        assert stored["superview_squeeze_v1"]["enabled"] is False
        assert stored["legacy"] == initial["legacy"]
        page.reload()
        expect(section.locator(".research-readout")).to_contain_text("O ", timeout=15_000)
        expect(pane_split).to_have_count(0)
    finally:
        assert page.request.post(endpoint + "/superview_squeeze_v1",
                                 data={"changes": initial["superview_squeeze_v1"]}).ok

    section.get_by_role("button", name="Chart settings", exact=True).click()
    page.get_by_role("button", name="Enter fullscreen", exact=True).click()
    page.wait_for_function("Boolean(document.fullscreenElement)")
    section.get_by_role("button", name="Chart settings", exact=True).click()
    page.get_by_role("button", name="Exit fullscreen", exact=True).click()
    page.wait_for_function("!document.fullscreenElement")

def test_superview_production_bundle_with_ten_thousand_bars(page, site):
    polls, _, closes = market_fixture(page, count=10_000)
    cdp = page.context.new_cdp_session(page)
    cdp.send("Performance.enable")

    def used_heap():
        return next(metric["value"] for metric in cdp.send("Performance.getMetrics")["metrics"]
                    if metric["name"] == "JSHeapUsedSize")

    started = perf_counter()
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    expect(section.locator(".research-readout")).to_contain_text("O ", timeout=15_000)
    cold_ms = (perf_counter() - started) * 1000
    cdp.send("HeapProfiler.collectGarbage")
    before = used_heap()
    captured = polls["history"]
    page.get_by_role("navigation", name="Main navigation").get_by_role("link", name="News").click()
    expect(page.get_by_role("heading", name="News", exact=True)).to_be_visible()
    started = perf_counter()
    page.get_by_role("navigation", name="Main navigation").get_by_role("link", name="SuperView").click()
    expect(section.locator(".research-readout")).to_contain_text("O ", timeout=15_000)
    warm_ms = (perf_counter() - started) * 1000
    assert polls["history"] == captured

    section.get_by_role("button", name="Replay", exact=True).click()
    section.get_by_role("button", name="Start by date").click()
    dialog = page.get_by_role("dialog", name="Start replay by close time")
    start = datetime.fromisoformat(closes["2h"][-122]["expected_close_at"])
    dialog.get_by_label("Date and time (UTC)").fill(start.strftime("%Y-%m-%dT%H:%M"))
    dialog.get_by_role("button", name="Start replay").click()
    replay = section.get_by_label("Replay controls")
    expect(replay).to_be_visible()
    replay.get_by_label("Playback speed").select_option("10")
    started = perf_counter()
    replay.get_by_role("button", name="Play", exact=True).click()
    expect(replay.get_by_text("End of data")).to_be_visible(timeout=22_000)
    playback = (perf_counter() - started) * 1000
    before_collection = used_heap()
    cdp.send("HeapProfiler.collectGarbage")
    after = used_heap()
    print(f"SuperView 10000 bars, cold={cold_ms:.0f}ms, cache return={warm_ms:.0f}ms, "
          f"121 replay steps={playback:.0f}ms, heap before={before / 1024**2:.1f}MiB, "
          f"heap before GC={before_collection / 1024**2:.1f}MiB, retained at end={after / 1024**2:.1f}MiB.")
