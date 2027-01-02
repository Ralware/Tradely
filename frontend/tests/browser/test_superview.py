"""Exercise the production SuperView bundle with a fixed market contract."""
import re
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
    state = {"bearish": False, "revision": 0, "legacy_history": False, "missing_identity": False}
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
            "open": price, "high": price + 180, "low": price - 180, "freshness": state.get("freshness", "live"),
            "close": price + (-85 if state["bearish"] else 85), "volume": 80,
        } if interval == "2h" and ceiling is None else None
        if kind == "poll":
            counters["poll"] += 1
            route.fulfill(json={"candles": bars[-4:], "forming_candle": forming, "dataset_identity": identity,
                                "market_status": state.get("market_status", "24/7"), "exchange_timezone": "UTC", "server_time": datetime.now(UTC).isoformat()})
        else:
            counters["history"] += 1
            if state["legacy_history"]:
                bars = [{key: value for key, value in candle.items()
                         if key != "expected_close_at" or i == 0} for i, candle in enumerate(bars)]
            route.fulfill(json={"instrument": {"instrument_id": instrument, "symbol": symbol}, "symbol": symbol, "market": "crypto",
                                "exchange": "BINANCE", "interval": interval, "source": "browser-test-fixture",
                                "dataset_identity": None if state["missing_identity"] else identity, "price_metadata": {"price_precision": 2},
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


def readout_close(readout):
    found = re.search(r"C\s+([\d,]+(?:\.\d+)?)", readout.inner_text())
    assert found, readout.inner_text()
    return found.group(1)


def candle_index(closes, close):
    target = ui_price(float(close.replace(",", "")))
    for index, candle in enumerate(closes):
        if ui_price(candle["close"]) == target:
            return index
    raise AssertionError(f"Close {close} does not belong to the rendered fixture")


def start_replay_from_chart(page, section, chart, fraction=None):
    bounds = chart.bounding_box()
    replay = section.get_by_label("Replay controls")
    start = bounds["x"] + bounds["width"] - 100
    points = [bounds["x"] + bounds["width"] * fraction] if fraction is not None \
        else [start - 6 * step for step in range(45)]
    for x in points:
        page.mouse.click(x, bounds["y"] + 180)
        page.wait_for_timeout(40)
        if replay.count():
            expect(replay).to_be_visible()
            return replay
    raise AssertionError("Clicking a closed candle did not start replay")


def chart_range(chart):
    return float(chart.get_attribute("data-visible-from")), float(chart.get_attribute("data-visible-to"))


def expect_range(page, chart, expected, tolerance=.08, note=""):
    page.wait_for_timeout(350)
    actual = chart_range(chart)
    assert abs(actual[0] - expected[0]) <= tolerance and abs(actual[1] - expected[1]) <= tolerance, \
        f"{note}: expected {expected}, got {actual}"
    return actual


def drag_chart(page, chart, dx, fraction=.45):
    bounds = chart.bounding_box()
    x = bounds["x"] + bounds["width"] * fraction
    y = bounds["y"] + bounds["height"] * .35
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y, steps=10)
    page.mouse.up()


def wheel_zoom(page, chart, delta=-220):
    bounds = chart.bounding_box()
    page.mouse.move(bounds["x"] + bounds["width"] * .45, bounds["y"] + bounds["height"] * .35)
    page.mouse.wheel(0, delta)


def chart_time_range(chart):
    return float(chart.get_attribute("data-visible-time-from")), float(chart.get_attribute("data-visible-time-to"))


def chart_data_window(chart):
    """Visible time range clipped to real candles, ignoring blank right/left space."""
    start, end = chart_time_range(chart)
    first = float(chart.get_attribute("data-first-time"))
    last = float(chart.get_attribute("data-last-time"))
    return max(start, first), min(end, last)


def test_watchlist_sidebar_tracks_chart_width_without_recreating_chart(page, site):
    polls, _, _ = market_fixture(page)
    page.set_viewport_size({"width": 1600, "height": 900})
    page.emulate_media(reduced_motion="no-preference")
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("O ", timeout=15_000)
    indicator_values = page.request.get(site + "/api/indicator-preferences").json()["values"]
    assert indicator_values["superview_smc_v1"]["enabled"]
    assert indicator_values["superview_squeeze_v1"]["enabled"]
    sidebar = page.locator("#superview-watchlist")
    chart = section.locator(".chart-stage")
    toggle = page.locator(".sv-utilities button[aria-label='Watchlist']")
    canvases = chart.locator("canvas")
    page.wait_for_timeout(1_000)
    initial_width = chart.evaluate("node => node.getBoundingClientRect().width")
    initial_range = chart.get_attribute("data-visible-time-from"), chart.get_attribute("data-visible-time-to")
    canvas_count = canvases.count()
    chart.evaluate("node => { node.__watchlistCanvases = [...node.querySelectorAll('canvas')]; }")
    page.evaluate("""() => {
      window.__watchlistSamples = [];
      window.__watchlistTransitions = [];
      document.querySelector('.superview').addEventListener('transitionend', event => {
        if (event.propertyName === 'grid-template-columns') window.__watchlistTransitions.push(event.elapsedTime * 1000);
      });
      const sizes = new ResizeObserver(entries => {
        for (const entry of entries) window.__watchlistSamples.push([
          entry.target.id === 'superview-watchlist' ? 'rail' : 'chart', entry.contentRect.width, performance.now(),
        ]);
      });
      sizes.observe(document.querySelector('#superview-watchlist'));
      sizes.observe(document.querySelector('.chart-stage'));
    }""")
    toggle.click()
    expect(sidebar).to_have_attribute("data-expanded", "true")
    page.wait_for_timeout(280)
    expanded_width = chart.evaluate("node => node.getBoundingClientRect().width")
    samples = page.evaluate("window.__watchlistSamples")
    transitions = page.evaluate("window.__watchlistTransitions")
    assert expanded_width < initial_width - 100
    assert any(target == "rail" and 1 < rail_width < 370 for target, rail_width, _ in samples)
    assert any(target == "chart" and expanded_width < chart_width < initial_width
               for target, chart_width, _ in samples)
    assert transitions and abs(transitions[0] - 220) <= 5
    opened_range = chart.get_attribute("data-visible-time-from"), chart.get_attribute("data-visible-time-to")
    assert opened_range == initial_range
    assert canvases.count() == canvas_count
    assert chart.evaluate("node => node.__watchlistCanvases.every((canvas, i) => node.querySelectorAll('canvas')[i] === canvas)")
    assert polls["history"] == 1
    row = sidebar.locator(".quote-entry button[aria-current=true]")
    expect(row).to_be_visible()
    expect(row).not_to_have_attribute("data-tooltip")
    expect(row).not_to_have_attribute("title")
    row.hover()
    page.wait_for_timeout(700)
    expect(page.locator('[role="tooltip"]')).to_have_count(0)

    # Reversals during the transition must settle at the latest requested state.
    for _ in range(4):
        toggle.click()
        page.wait_for_timeout(45)
    expect(sidebar).to_have_attribute("data-expanded", "true")
    page.wait_for_timeout(280)
    expect(sidebar).to_have_css("visibility", "visible")
    assert chart.evaluate("node => [...node.querySelectorAll('canvas')].length") == canvas_count
    assert polls["history"] == 1
    previous_poll = polls["poll"]
    page.wait_for_timeout(2_100)
    assert polls["poll"] > previous_poll
    expect(section.get_by_label("Data freshness", exact=True)).to_have_text("Live")

    # Reverse a close during an active viewport resize, then change timeframe while closing.
    toggle.click()
    page.wait_for_timeout(45)
    page.set_viewport_size({"width": 1580, "height": 900})
    toggle.click()
    expect(sidebar).to_have_attribute("data-expanded", "true")
    page.wait_for_timeout(280)
    resized_open_width = chart.evaluate("node => node.getBoundingClientRect().width")
    assert resized_open_width < initial_width - 100
    assert (chart.get_attribute("data-visible-time-from"), chart.get_attribute("data-visible-time-to")) == initial_range
    toggle.click()
    page.wait_for_timeout(45)
    section.get_by_role("group", name="Timeframe").get_by_role("button", name="4h", exact=True).click()
    page.wait_for_url("**interval=4h")
    expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("O ", timeout=15_000)
    expect(sidebar).to_have_attribute("data-expanded", "false")

    # A symbol switch during an opening transition must keep the live chart instance.
    toggle.click()
    page.wait_for_timeout(45)
    section.get_by_role("button", name="BTCUSDT", exact=True).click()
    expect(page.get_by_role("dialog", name="Symbol search").get_by_role("option", name=re.compile("ETHUSDT"))).to_be_visible()
    page.get_by_role("dialog", name="Symbol search").get_by_role("option", name=re.compile("ETHUSDT")).click()
    page.wait_for_url("**instrument=crypto%3ABINANCE%3AETHUSDT**")
    expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("O ", timeout=15_000)
    expect(sidebar).to_have_attribute("data-expanded", "true")
    assert chart.evaluate("node => [...node.querySelectorAll('canvas')].length") == canvas_count
    assert chart.evaluate("node => node.__watchlistCanvases.every((canvas, i) => node.querySelectorAll('canvas')[i] === canvas)")
    final_range = chart.get_attribute("data-visible-time-from"), chart.get_attribute("data-visible-time-to")
    history_after_switch = polls["history"]

    page.emulate_media(reduced_motion="reduce")
    toggle.click()
    expect(sidebar).to_have_attribute("data-expanded", "false")
    expect(sidebar).to_have_css("visibility", "hidden")
    page.wait_for_timeout(20)
    closed_width = chart.evaluate("node => node.getBoundingClientRect().width")
    assert closed_width > resized_open_width + 100
    assert (chart.get_attribute("data-visible-time-from"), chart.get_attribute("data-visible-time-to")) == final_range
    assert polls["history"] == history_after_switch

def expect_time_range(page, chart, expected, tolerance=1, note=""):
    page.wait_for_timeout(450)
    actual = chart_data_window(chart)
    assert abs(actual[0] - expected[0]) <= tolerance and abs(actual[1] - expected[1]) <= tolerance, \
        f"{note}: expected time range {expected}, got {actual}"
    return actual


def click_closed_candle(page, section, chart):
    """Clicks horizontally until a real candle starts replay (never an axis or empty space)."""
    bounds = chart.bounding_box()
    replay = section.get_by_label("Replay controls")
    y = bounds["y"] + bounds["height"] * .3
    for fraction in (.5, .45, .55, .4, .6, .35, .65, .3, .7, .25, .75):
        page.mouse.click(bounds["x"] + bounds["width"] * fraction, y)
        page.wait_for_timeout(60)
        if replay.count():
            expect(replay).to_be_visible()
            return replay
    raise AssertionError("Clicking a closed candle did not start replay")


def expect_stable(page, chart, expected, tolerance=.05, note=""):
    actual = expect_range(page, chart, expected, tolerance=tolerance, note=note)
    # A second observation catches asynchronous snap-backs scheduled after the first.
    page.wait_for_timeout(450)
    again = chart_range(chart)
    assert abs(again[0] - actual[0]) <= tolerance and abs(again[1] - actual[1]) <= tolerance, \
        f"{note}: viewport drifted from {actual} to {again}"
    return again


def test_native_chart_types_share_live_and_replay_lifecycle(page, site):
    counters, _, _ = market_fixture(page)
    page.goto(site + VIEW)
    section = page.get_by_role('region', name='SuperView', exact=True)
    chart = section.get_by_label('SuperView price and indicator chart')
    plot = section.locator('[data-crosshair]')
    replay_button = section.get_by_role('button', name='Replay', exact=True)
    selector = section.get_by_role('combobox', name='Chart type', exact=True)
    expect(replay_button).to_be_enabled()
    expect(chart.locator('canvas').first).to_be_visible()
    chart.evaluate("element => { element.knownCanvas = element.querySelector('canvas'); }")
    history = counters['history']
    initial = chart_range(chart)

    def select_chart(label, key):
        selector.select_option(label=label)
        expect(plot).to_have_attribute('data-chart-type', key)
        assert chart.evaluate('element => element.contains(element.knownCanvas)')

    for label, key in [('OHLC bar', 'bar'), ('Line', 'line'), ('Area', 'area'), ('Baseline', 'baseline'),
                       ('Volume histogram', 'volume'), ('Candlestick', 'candlestick')]:
        select_chart(label, key)
        actual = chart_range(chart)
        assert max(abs(actual[i] - initial[i]) for i in (0, 1)) < 1, (key, initial, actual)
    assert counters['history'] == history

    replay_button.click()
    replay = click_closed_candle(page, section, chart)
    time = replay.locator('output').inner_text()
    select_chart('Baseline', 'baseline')
    expect(replay.locator('output')).to_have_text(time)
    replay.get_by_role('button', name='Next candle').click()
    expect(replay.locator('output')).not_to_have_text(time)
    replay.get_by_role('button', name='Previous candle').click()
    expect(replay.locator('output')).to_have_text(time)
    assert chart.evaluate('element => element.contains(element.knownCanvas)')


def test_superview_replay_selection_navigation_is_free(page, site):
    market_fixture(page)
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    chart = section.get_by_label("SuperView price and indicator chart")
    readout = section.get_by_label("Chart readout", exact=True)
    expect(readout).to_contain_text("O ", timeout=15_000)
    canvas = chart.locator("canvas").first
    canvas.evaluate("node => window.selectionCanvas = node")

    initial = chart_range(chart)
    replay_button = section.get_by_role("button", name="Replay", exact=True)
    replay_button.click()
    selecting = section.get_by_label("Select replay start")
    expect(selecting).to_be_visible()
    expect_range(page, chart, initial, tolerance=1, note="entering selection preserves the viewport")
    assert canvas.evaluate("node => node === window.selectionCanvas")

    before = chart_range(chart)
    drag_chart(page, chart, -150)
    moved = chart_range(chart)
    assert abs(moved[0] - before[0]) > 2 or abs(moved[1] - before[1]) > 2, \
        f"dragging during selection did not move the chart: {before} -> {moved}"
    assert chart.get_attribute("data-viewport") == "manual"
    expect_stable(page, chart, moved, note="selection pan must not snap back")
    expect(selecting).to_be_visible()
    assert section.get_by_label("Replay controls").count() == 0

    span = moved[1] - moved[0]
    wheel_zoom(page, chart, -340)
    page.wait_for_timeout(150)
    zoomed = chart_range(chart)
    assert zoomed[1] - zoomed[0] < span - .5, f"wheel did not zoom: {moved} -> {zoomed}"
    expect_stable(page, chart, zoomed, note="selection zoom must persist")

    # A long drag across many candles is navigation, never a replay start.
    drag_chart(page, chart, -220, fraction=.55)
    page.wait_for_timeout(120)
    expect(selecting).to_be_visible()
    assert section.get_by_label("Replay controls").count() == 0
    assert canvas.evaluate("node => node === window.selectionCanvas")

    # Clicks outside the price pane (indicator pane / time axis) are ignored.
    bounds = chart.bounding_box()
    page.mouse.click(bounds["x"] + bounds["width"] * .5, bounds["y"] + bounds["height"] - 12)
    page.wait_for_timeout(120)
    expect(selecting).to_be_visible()

    selected_view = chart_range(chart)
    replay = click_closed_candle(page, section, chart)
    expect(section.locator("[data-crosshair]")).to_have_attribute("data-crosshair", "default")
    expect_stable(page, chart, selected_view, tolerance=.5, note="manual candle selection preserves the viewport")
    assert canvas.evaluate("node => node === window.selectionCanvas")
    expect(replay.get_by_role("button", name="Play", exact=True)).to_be_visible()

    replay.get_by_role("button", name="Exit replay").click()
    expect(selecting).to_have_count(0)
    live = chart_range(chart)
    drag_chart(page, chart, 140)
    live_moved = chart_range(chart)
    assert abs(live_moved[0] - live[0]) > 2 or abs(live_moved[1] - live[1]) > 2, \
        f"live navigation broke after cancelling selection: {live} -> {live_moved}"
    expect_stable(page, chart, live_moved, note="live navigation after cancel")


def test_superview_replay_navigation_stays_independent_of_cursor(page, site):
    market_fixture(page)
    endpoint = site + "/api/indicator-preferences"
    original = page.request.get(endpoint).json()["values"]
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    chart = section.get_by_label("SuperView price and indicator chart")
    expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("O ", timeout=15_000)
    canvas = chart.locator("canvas").first
    canvas.evaluate("node => window.replayCanvas = node")

    section.get_by_role("button", name="Replay", exact=True).click()
    expect(section.get_by_label("Select replay start")).to_be_visible()
    replay = click_closed_candle(page, section, chart)
    output = replay.locator("output")

    # Paused replay: drag the chart and keep the manual position.
    paused = chart_range(chart)
    cursor = output.inner_text()
    drag_chart(page, chart, -170)
    moved = chart_range(chart)
    assert abs(moved[0] - paused[0]) > 2 or abs(moved[1] - paused[1]) > 2, \
        f"paused replay did not pan: {paused} -> {moved}"
    assert output.inner_text() == cursor, "panning must not move the replay cursor"
    assert chart.get_attribute("data-viewport") == "manual"
    follow = replay.get_by_role("button", name="Follow cursor")
    expect(follow).to_be_visible()
    expect_stable(page, chart, moved, note="paused replay pan must not snap back")

    # Stepping must advance the cursor without moving the viewport.
    cursor = output.inner_text()
    replay.get_by_role("button", name="Next candle").click()
    expect(output).not_to_have_text(cursor)
    expect_stable(page, chart, moved, note="advance must preserve manual viewport")
    cursor = output.inner_text()
    replay.get_by_role("button", name="Previous candle").click()
    expect(output).not_to_have_text(cursor)
    expect_stable(page, chart, moved, note="reverse must preserve a valid viewport")

    # Follow cursor is the only action that re-enables automatic following.
    follow.click()
    page.wait_for_timeout(200)
    followed = chart_range(chart)
    newest = int(chart.get_attribute("data-newest"))
    assert newest >= 0 and newest <= followed[1] <= newest + 10, \
        f"Follow cursor did not return to the replay cursor: {moved} -> {followed}, newest={newest}"
    assert chart.get_attribute("data-viewport") == "follow"
    expect(replay.get_by_role("button", name="Follow cursor")).to_have_count(0)

    # Any further drag immediately disables following, even with the newest
    # candle still visible.
    drag_chart(page, chart, -70)
    page.wait_for_timeout(150)
    after_drag = chart_range(chart)
    assert abs(after_drag[0] - followed[0]) > 1 or abs(after_drag[1] - followed[1]) > 1
    expect(replay.get_by_role("button", name="Follow cursor")).to_be_visible()
    assert chart.get_attribute("data-viewport") == "manual"
    expect_stable(page, chart, after_drag, note="drag after follow disables following")

    # Playback advances candles without repositioning a manually navigated chart.
    replay.get_by_role("combobox", name="Playback speed").select_option(value="5")
    cursor = output.inner_text()
    replay.get_by_role("button", name="Play", exact=True).click()
    expect(output).not_to_have_text(cursor, timeout=4000)
    expect_stable(page, chart, after_drag, note="active playback must preserve manual viewport")
    replay.get_by_role("button", name="Pause", exact=True).click()
    assert canvas.evaluate("node => node === window.replayCanvas")

    # Browser resize keeps the visible time window.
    window = chart_data_window(chart)
    page.set_viewport_size({"width": 1120, "height": 780})
    expect_time_range(page, chart, window, tolerance=2, note="resize keeps the time window")
    page.set_viewport_size({"width": 1280, "height": 850})
    expect_time_range(page, chart, window, tolerance=2, note="resize back keeps the time window")

    # Indicator recalculation must not reset the viewport.
    window = chart_data_window(chart)
    view = chart_range(chart)
    try:
        section.get_by_role("button", name="Indicators", exact=True).click()
        dialog = page.get_by_role("dialog", name="Indicators", exact=True)
        dialog.get_by_role("button", name="SuperTrend Inputs").click()
        dialog.get_by_role("spinbutton", name="ATR Period").fill("27")
        dialog.get_by_role("button", name="Apply", exact=True).click()
        expect(dialog).to_have_count(0)
        expect_stable(page, chart, view, tolerance=.5, note="indicator apply keeps the viewport")
        expect_time_range(page, chart, window, tolerance=2, note="indicator apply keeps the time window")
        assert canvas.evaluate("node => node === window.replayCanvas")
    finally:
        assert page.request.post(endpoint + "/superview_smc_v1",
                                 data={"changes": original["superview_smc_v1"]}).ok


def test_superview_replay_layout_and_symbol_dialog(page, site):
    polls, _, closes = market_fixture(page)
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    plot = section.get_by_label("SuperView price and indicator chart")
    canvas = plot.locator("canvas").first
    readout = section.get_by_label("Chart readout", exact=True)
    expect(canvas).to_be_visible()
    expect(readout).to_contain_text("O ", timeout=15_000)
    assert plot.locator("canvas").count() >= 8
    assert plot.bounding_box()["height"] > 700
    canvas.evaluate("node => window.superviewCanvas = node")
    rail = page.get_by_role("navigation", name="Chart utilities")
    expect(rail.get_by_role("button", name="Watchlist", exact=True)).to_be_visible()
    expect(section.get_by_role("button", name="Workspaces")).to_be_visible()

    selector = section.get_by_role("button", name="BTCUSDT")
    expect(selector).to_have_text("BTCUSDT")
    assert selector.locator("svg").count() == 0
    assert selector.get_attribute("data-tooltip") is None
    assert selector.get_attribute("title") is None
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
    settings.get_by_role("button", name="Reset to Tradely Research").click()
    expect(settings.get_by_label("Show SuperTrend", exact=True)).not_to_be_checked()
    settings.get_by_role("button", name="Squeeze Momentum").click()
    settings.get_by_role("button", name="Reset to Tradely Research").click()
    settings.get_by_role("button", name="Style", exact=True).click()
    for state in ("On", "Off"):
        expect(settings.get_by_label(f"Squeeze {state} transparency")).to_have_value("100")
    settings.get_by_role("button", name="Compatibility").click()
    expect(settings.get_by_text("Corrected uses the BB multiplier", exact=False)).to_be_visible()
    settings.get_by_role("button", name="Cancel").click()
    assert canvas.evaluate("node => node === window.superviewCanvas")

    replay_button = section.get_by_role("button", name="Replay", exact=True)
    assert replay_button.get_attribute("data-tooltip") is None
    expect(replay_button).to_have_attribute("title", "Replay")
    replay_button.click()
    selecting = section.get_by_label("Select replay start")
    expect(selecting.get_by_text("Select a closed candle", exact=True)).to_be_visible()
    expect(selecting.get_by_role("button", name="Start by date")).to_have_count(0)
    expect(section.locator("[data-crosshair]")).to_have_attribute("data-crosshair", "selection")
    bounds = plot.bounding_box()
    page.mouse.move(bounds["x"] + bounds["width"] * .5, bounds["y"] + 220)
    page.mouse.down()
    page.mouse.move(bounds["x"] + bounds["width"] * .5 + 70, bounds["y"] + 230, steps=6)
    page.mouse.up()
    expect(selecting).to_be_visible()
    page.mouse.click(bounds["x"] + bounds["width"] - 30, bounds["y"] + 180)
    page.mouse.click(bounds["x"] + bounds["width"] * .6, bounds["y"] + bounds["height"] - 40)
    expect(selecting).to_be_visible()
    page.keyboard.press("Escape")
    expect(selecting).to_have_count(0)
    replay_button.click()
    expect(selecting).to_be_visible()
    replay_button.click()
    expect(selecting).to_have_count(0)
    expect(section.locator("[data-crosshair]")).to_have_attribute("data-crosshair", "default")
    replay_button.click()
    expect(selecting).to_be_visible()
    selecting.get_by_role("button", name="Cancel").click()
    expect(selecting).to_have_count(0)
    replay_button.click()
    expect(selecting).to_be_visible()
    replay = start_replay_from_chart(page, section, plot)
    expect(section.locator("[data-crosshair]")).to_have_attribute("data-crosshair", "default")
    assert canvas.evaluate("node => node === window.superviewCanvas")
    page.mouse.move(8, 8)
    initial_close = readout_close(readout)
    initial_index = candle_index(closes["2h"], initial_close)
    expect(readout).to_contain_text("C " + initial_close)
    current_poll = polls["poll"]
    section.get_by_role("button", name="Next candle").click()
    expect(readout).to_contain_text("C " + ui_price(closes["2h"][initial_index + 1]["close"]))
    section.get_by_role("button", name="Previous candle").click()
    expect(readout).to_contain_text("C " + initial_close)
    assert replay.get_by_role("button", name="Next candle").get_attribute("title") is None
    assert replay.get_by_role("button", name="Next candle").get_attribute("data-tooltip") is None
    replay.get_by_role("combobox", name="Playback speed").select_option(value="10")
    replay.get_by_role("button", name="Play", exact=True).click()
    expect(replay.get_by_text("End of data")).to_be_visible(timeout=5000)
    assert polls["poll"] == current_poll

    section.get_by_role("button", name="Restart").click()
    section.get_by_role("group", name="Timeframe").get_by_role("button", name="4h", exact=True).click()
    expect(page).to_have_url(site + "/superview?instrument=crypto%3ABINANCE%3ABTCUSDT&interval=4h")
    expect(replay).to_be_visible()
    section.get_by_role("button", name="BTCUSDT", exact=True).click()
    symbol = page.get_by_role("dialog", name="Symbol search")
    expect(symbol.get_by_text("Watchlist", exact=True)).to_be_visible()
    expect(symbol.get_by_role("option", name="ETHUSDT", exact=False)).to_be_visible()
    symbol.get_by_role("option", name="ETHUSDT", exact=False).click()
    confirm = page.get_by_role("dialog", name="Exit replay and switch symbol?")
    confirm.get_by_role("button", name="Keep replay").click()
    expect(replay).to_be_visible()
    expect(section.get_by_role("button", name="BTCUSDT", exact=True)).to_be_visible()
    section.get_by_role("button", name="Exit replay").click()
    expect(replay).to_have_count(0)

    section.get_by_role("button", name="Focus mode", exact=True).click()
    expect(rail).to_have_count(0)
    section.get_by_role("button", name="Exit focus mode", exact=True).click()
    expect(rail).to_be_visible()
    assert canvas.evaluate("node => node === window.superviewCanvas")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(section.get_by_role("button", name="Workspaces")).to_be_visible()
    assert section.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
    expect(canvas).to_be_visible()
    expect(readout).to_contain_text("O ")
    page.set_viewport_size({"width": 1280, "height": 850})
    section.get_by_role("button", name="BTCUSDT", exact=True).click()
    search = page.get_by_role("dialog", name="Symbol search").get_by_role("combobox")
    search.press("ArrowDown")
    search.press("Enter")
    expect(page).to_have_url(site + "/superview?instrument=crypto%3ABINANCE%3AETHUSDT&interval=4h")
    expect(section.get_by_role("button", name="ETHUSDT", exact=True)).to_be_visible()
    page.reload()
    expect(section.get_by_role("button", name="ETHUSDT", exact=True)).to_be_visible()


def test_superview_intrabar_marker_changes_native_canvas(page, site, tmp_path: Path):
    _, state, closes = market_fixture(page)
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    plot = section.get_by_label("SuperView price and indicator chart")
    expect(section.get_by_label("Data freshness")).to_have_text("Live", timeout=15_000)
    bullish_close = ui_price(closes["2h"][-1]["close"] + 85)
    expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("C " + bullish_close)
    before = plot.screenshot()
    state["bearish"] = True
    bearish_close = ui_price(closes["2h"][-1]["close"] - 85)
    expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("C " + bearish_close, timeout=6000)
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
    replay = click_closed_candle(page, section, plot)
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
    expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("O ", timeout=15_000)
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
        expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("O ", timeout=15_000)
        expect(pane_split).to_have_count(0)
    finally:
        assert page.request.post(endpoint + "/superview_squeeze_v1",
                                 data={"changes": initial["superview_squeeze_v1"]}).ok

    page.get_by_role("button", name="Fullscreen", exact=True).click()
    expect(page.locator(":fullscreen")).to_have_count(1)
    watchlist_toggle = page.locator(".sv-utilities button[aria-label='Watchlist']")
    watchlist_toggle.click()
    expect(page.locator("#superview-watchlist")).to_have_attribute("data-expanded", "true")
    watchlist_toggle.click()
    expect(page.locator("#superview-watchlist")).to_have_attribute("data-expanded", "false")
    page.get_by_role("button", name="Exit fullscreen", exact=True).click()
    expect(page.locator(":fullscreen")).to_have_count(0)

def test_superview_recovery_from_legacy_history_and_missing_identity(page, site):
    _, state, _ = market_fixture(page)
    state["missing_identity"] = True
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("C ", timeout=15_000)
    expect(section.get_by_text("The backend did not verify the historical dataset identity.", exact=True)).to_be_visible()
    expect(section.get_by_role("button", name="Replay", exact=True)).to_be_disabled()
    state["missing_identity"] = False
    state["legacy_history"] = True
    section.get_by_role("button", name="Retry replay history").click()
    expect(section.get_by_text("The backend did not supply enough authoritative candle close times.", exact=False)).to_be_visible()
    expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("C ")
    state["legacy_history"] = False
    section.get_by_role("button", name="Retry replay history").click()
    expect(section.get_by_role("button", name="Retry replay history")).to_have_count(0)
    section.get_by_role("button", name="Replay", exact=True).click()
    selecting = section.get_by_label("Select replay start")
    expect(selecting).to_be_visible()
    expect(selecting).to_contain_text("Select a closed candle")
    expect(selecting.get_by_role("button", name="Start by date")).to_have_count(0)


def test_superview_settings_failure_can_apply_temporarily_and_retry(page, site):
    market_fixture(page)
    state = {"settings": "old", "writes": 0}

    def settings_api(route):
        if state["settings"] == "old":
            route.fulfill(json={"fields": {"smc": []}, "values": {"smc": {}}, "stored": []})
        elif state["settings"] == "failed":
            route.fulfill(status=503, json={"detail": "Indicator store is unavailable"})
        else:
            route.continue_()

    def save_api(route):
        state["writes"] += 1
        route.fulfill(status=503, json={"detail": "Indicator store is unavailable"})

    page.route("**/api/indicator-preferences", settings_api)
    page.route("**/api/indicator-preferences/superview_smc_v1", save_api)
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    open_settings = section.get_by_role("button", name="Indicators", exact=True)
    open_settings.click()
    dialog = page.get_by_role("dialog", name="Indicators", exact=True)
    expect(dialog.get_by_role("alert")).to_contain_text("incompatible fields")
    expect(dialog.get_by_text("Loading settings…", exact=True)).to_have_count(0)
    dialog.get_by_role("button", name="SuperTrend Inputs").click()
    dialog.get_by_role("spinbutton", name="ATR Period").fill("14")
    dialog.get_by_role("button", name="Apply for this session").click()
    assert state["writes"] == 0
    open_settings.click()
    dialog.get_by_role("button", name="SuperTrend Inputs").click()
    expect(dialog.get_by_role("spinbutton", name="ATR Period")).to_have_value("14")
    expect(dialog.get_by_text("session-only settings", exact=False)).to_be_visible()
    state["settings"] = "failed"
    dialog.get_by_role("button", name="Retry loading settings").click()
    expect(dialog.get_by_role("alert")).to_contain_text("store is unavailable")
    state["settings"] = "ready"
    dialog.get_by_role("button", name="Retry loading settings").click()
    expect(dialog.get_by_role("button", name="Apply", exact=True)).to_be_visible()
    dialog.get_by_role("button", name="Apply", exact=True).click()
    expect(dialog.get_by_role("alert")).to_contain_text("Settings were not saved")
    assert state["writes"] == 1


def test_apply_both_indicator_packages_recalculates_frozen_replay(page, site):
    market_fixture(page)
    endpoint = site + "/api/indicator-preferences"
    original = page.request.get(endpoint).json()["values"]
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    chart = section.get_by_label("SuperView price and indicator chart")
    expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("O ", timeout=15_000)
    section.get_by_role("button", name="Replay", exact=True).click()
    expect(section.get_by_label("Select replay start")).to_be_visible()
    replay = start_replay_from_chart(page, section, chart)
    cursor = replay.locator("output").inner_text()
    chart.locator("canvas").first.evaluate("node => window.replayIndicatorCanvas = node")
    page.mouse.move(3, 3)
    previous = chart.screenshot()
    for package, group, label, key, field, value in (
        ("SMC + SuperTrend", "SuperTrend Inputs", "ATR Period", "superview_smc_v1", "stPeriod", 37),
        ("Squeeze Momentum", "Inputs", "KC Length", "superview_squeeze_v1", "kcLength", 33),
    ):
        try:
            section.get_by_role("button", name="Indicators", exact=True).click()
            dialog = page.get_by_role("dialog", name="Indicators", exact=True)
            dialog.get_by_role("button", name=package).click()
            dialog.get_by_role("button", name=group, exact=True).click()
            if field == "stPeriod":
                dialog.get_by_label("Show SuperTrend", exact=True).check()
            dialog.get_by_role("spinbutton", name=label).fill(str(value))
            dialog.get_by_role("button", name="Apply", exact=True).click()
            expect(dialog).to_have_count(0)
            expect(replay.locator("output")).to_have_text(cursor)
            assert chart.locator("canvas").first.evaluate("node => node === window.replayIndicatorCanvas")
            page.mouse.move(3, 3)
            page.evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
            after = chart.screenshot()
            assert after != previous
            previous = after
            assert page.request.get(endpoint).json()["values"][key][field] == value
        finally:
            assert page.request.post(endpoint + "/" + key, data={"changes": original[key]}).ok


def test_superview_production_bundle_with_ten_thousand_bars(page, site):
    polls, _, _ = market_fixture(page, count=10_000)
    cdp = page.context.new_cdp_session(page)
    cdp.send("Performance.enable")

    def used_heap():
        return next(metric["value"] for metric in cdp.send("Performance.getMetrics")["metrics"]
                    if metric["name"] == "JSHeapUsedSize")

    started = perf_counter()
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("O ", timeout=15_000)
    cold_ms = (perf_counter() - started) * 1000
    cdp.send("HeapProfiler.collectGarbage")
    before = used_heap()
    captured = polls["history"]
    page.get_by_role("button", name="Workspaces").click()
    page.get_by_role("navigation", name="Workspaces").get_by_role("link", name="News").click()
    expect(page.get_by_role("heading", name="News", exact=True)).to_be_visible()
    started = perf_counter()
    page.get_by_role("navigation", name="Main").get_by_role("link", name="SuperView").click()
    expect(section.get_by_label("Chart readout", exact=True)).to_contain_text("O ", timeout=15_000)
    warm_ms = (perf_counter() - started) * 1000
    assert polls["history"] == captured

    chart = section.get_by_label("SuperView price and indicator chart")
    section.get_by_role("button", name="Replay", exact=True).click()
    expect(section.get_by_label("Select replay start")).to_be_visible()
    replay = start_replay_from_chart(page, section, chart, .25)
    replay.get_by_role("combobox", name="Playback speed").select_option(value="10")
    started = perf_counter()
    replay.get_by_role("button", name="Play", exact=True).click()
    expect(replay.get_by_text("End of data")).to_be_visible(timeout=22_000)
    playback = (perf_counter() - started) * 1000
    before_collection = used_heap()
    cdp.send("HeapProfiler.collectGarbage")
    after = used_heap()
    print(f"SuperView 10000 bars, cold={cold_ms:.0f}ms, cache return={warm_ms:.0f}ms, "
          f"replay playback={playback:.0f}ms, heap before={before / 1024**2:.1f}MiB, "
          f"heap before GC={before_collection / 1024**2:.1f}MiB, retained at end={after / 1024**2:.1f}MiB.")


def test_drawing_and_alert_persistence(page, site):
    market_fixture(page)
    page.goto(site + VIEW)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    expect(button("Replay")).to_be_enabled()
    button("Line tools").click()
    lines = page.get_by_role("group", name="Line tools").get_by_role("button")
    expect(lines.first).to_be_focused()
    page.keyboard.press("ArrowUp")
    expect(lines.last).to_be_focused()
    page.keyboard.press("Home")
    expect(lines.first).to_be_focused()
    page.keyboard.press("Escape")
    expect(button("Line tools")).to_be_focused()
    button("Line tools").click()
    button("Horizontal line").click()
    page.locator(".research-canvas").click(position={"x": 400, "y": 180})
    selected_drawing = page.get_by_role("group", name="Selected drawing")
    expect(selected_drawing).to_contain_text("Horizontal line")
    watchlist_toggle = page.locator(".sv-utilities button[aria-label='Watchlist']")
    watchlist_toggle.click()
    expect(selected_drawing).to_contain_text("Horizontal line")
    watchlist_toggle.click()
    expect(selected_drawing).to_contain_text("Horizontal line")
    button("Alert").click()
    page.get_by_label("Price level").fill("1")
    button("Create alert").click()
    expect(button("Cross above 1")).to_be_visible()
    page.reload()
    expect(button("Replay")).to_be_enabled()
    button("Manage drawings").click()
    button("Delete Horizontal line").click()
    expect(page.get_by_role("dialog")).to_contain_text("No drawings")
    button("Done").click()
    button("Alert").click()
    button("Remove alert 1").click()
    expect(button("Cross above 1")).to_have_count(0)
