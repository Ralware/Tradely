"""Exercise chart transitions using the current Watchlist and SuperView controls."""
import re

from playwright.sync_api import expect
from test_superview import VIEW, chart_range, expect_range, market_fixture, wheel_zoom


def test_cached_chart_frame_continuity(page, site):
    counters, _, _ = market_fixture(page)
    page.goto(site + VIEW)
    plot = page.locator(".research-canvas")
    expect(plot.locator("canvas").first).to_be_visible()
    plot.evaluate("node => window.firstCanvas = node.querySelector('canvas')")
    for cycle in range(2):
        for frame in ("1h", "4h", "2h"):
            page.get_by_role("group", name="Timeframe").get_by_role("button", name=frame, exact=True).click()
            expect(page.get_by_label("Chart readout")).to_contain_text("· " + frame)
            expect(page.locator("[data-rise]")).to_be_visible()
            assert plot.evaluate("node => node.contains(window.firstCanvas)")
        if not cycle:
            warmed = counters["history"]
    assert counters["history"] == warmed


def test_rapid_switch_and_failed_optional_request_retain_previous_chart(page, site):
    page.goto(site + "/?instrument=crypto%3ABINANCE%3ABTCUSDT&section=technicals")
    plot = page.locator(".overview-series")
    expect(plot.locator("canvas").first).to_be_visible()
    plot.evaluate("node => window.initialChart = node.querySelector('canvas')")
    page.route("**/api/analytics/on-demand/**/1m*", lambda route: route.fulfill(status=503, json={"detail": "Offline"}))
    ratings = page.get_by_role("region", name="Technical analysis")
    for label in ("4 hours", "1 hour", "1 minute"):
        ratings.get_by_role("button", name=label, exact=True).click()
    expect(ratings).to_contain_text("Technical ratings unavailable.", timeout=15000)
    expect(ratings).to_have_attribute("data-interval", "1m")
    assert plot.evaluate("node => node.contains(window.initialChart)")
    page.unroute("**/api/analytics/on-demand/**/1m*")
    ratings.get_by_role("button", name="Refresh").click()
    expect(ratings.get_by_role("table")).to_have_count(2, timeout=15000)


def test_saved_historical_viewport_survives_switch_and_wheel_interaction(page, site):
    market_fixture(page)
    page.goto(site + VIEW)
    plot = page.locator(".research-canvas")
    expect(plot).to_have_attribute("data-visible-from", re.compile(r".+"))
    initial = chart_range(plot)
    wheel_zoom(page, plot)
    page.wait_for_timeout(550)
    changed = chart_range(plot)
    assert changed[1] - changed[0] < initial[1] - initial[0]
    for frame in ("4h", "2h"):
        page.get_by_role("group", name="Timeframe").get_by_role("button", name=frame, exact=True).click()
        expect(page.get_by_label("Chart readout")).to_contain_text("· " + frame)
        expect(page.locator("[data-rise]")).to_be_visible()
    page.wait_for_timeout(350)
    current = chart_range(plot)
    assert abs((current[1] - current[0]) - (changed[1] - changed[0])) < 2


def test_instrument_switch_hides_previous_prices_and_keeps_chart_mounted(page, site):
    page.emulate_media(reduced_motion="no-preference")
    market_fixture(page)
    page.goto(site + VIEW)
    plot = page.locator(".research-canvas")
    expect(page.locator("[data-rise]")).to_be_visible()
    plot.evaluate("node => window.originalCanvas = node.querySelector('canvas')")
    pending = []
    page.route("**/api/market/candles*ETHUSDT*", lambda route: pending.append(route))
    page.get_by_role("button", name="BTCUSDT", exact=True).click()
    page.get_by_role("option", name="ETHUSDT").click()
    expect(page.get_by_role("button", name="ETHUSDT", exact=True)).to_be_visible()
    expect(page.get_by_label("Chart readout")).not_to_contain_text("Bitcoin")
    expect(page.locator(".chart-progress")).to_be_visible()
    page.unroute("**/api/market/candles*ETHUSDT*")
    page.get_by_role("group", name="Timeframe").get_by_role("button", name="4h", exact=True).click()
    expect(page.get_by_label("Chart readout")).to_contain_text("4h")
    expect(page.locator(".chart-progress")).to_have_count(0)
    for route in pending:
        route.fallback()
    expect(page.locator("[data-rise]")).to_be_visible()
    assert plot.evaluate("node => node.contains(window.originalCanvas)")


def test_watchlist_resize_and_drawer_preserve_chart_canvas(page, site):
    page.emulate_media(reduced_motion="no-preference")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(site + "/analysis?instrument=crypto%3ABINANCE%3AETHUSDT")
    plot = page.locator(".overview-series")
    expect(plot.locator("canvas").first).to_be_visible(timeout=15000)
    plot.evaluate("node => { window.resizeCanvas = node.querySelector('canvas'); }")
    divider = page.get_by_role("separator", name="Resize watchlist")
    divider.focus()
    divider.press("End")
    expect(divider).to_have_attribute("aria-valuenow", "540")
    divider.press("Home")
    expect(divider).to_have_attribute("aria-valuenow", "340")
    expect(page.get_by_role("complementary", name="Watchlist")).to_have_css("width", "340px")
    initial = plot.bounding_box()
    divider.scroll_into_view_if_needed()
    handle = divider.bounding_box()
    assert initial and handle
    page.mouse.move(handle["x"] + 2, handle["y"] + 5)
    page.mouse.down()
    page.mouse.move(handle["x"] - 58, handle["y"] + 5, steps=8)
    page.mouse.up()
    expect(divider).to_have_attribute("aria-valuenow", "400")
    assert plot.bounding_box()["width"] == initial["width"] - 60
    page.get_by_role("button", name="Collapse watchlist").click()
    page.get_by_role("button", name="Expand watchlist").click()
    expect(divider).to_have_attribute("aria-valuenow", "400")
    expect(plot).to_be_visible()
    assert plot.evaluate("node => window.resizeCanvas === node.querySelector('canvas')")

    page.set_viewport_size({"width": 390, "height": 844})
    opener = page.get_by_role("button", name="Watchlist", exact=True).filter(visible=True).first
    opener.press("Enter")
    drawer = page.get_by_role("dialog", name="Watchlist", exact=True)
    expect(drawer).to_be_visible()
    expect(drawer.get_by_role("button", name="Close Drawer")).to_be_focused()
    drawer.get_by_role("button", name="Close Drawer").press("Escape")
    expect(drawer).to_have_count(0)
    expect(opener).to_be_focused()
    assert plot.evaluate("node => window.resizeCanvas === node.querySelector('canvas')")


def test_warm_superview_return_preserves_live_view_and_motion(page, site):
    page.emulate_media(reduced_motion="no-preference")
    counters, _, _ = market_fixture(page, count=10_000)
    page.goto(site + VIEW)
    plot = page.locator(".research-canvas")
    expect(plot).to_have_attribute("data-visible-from", re.compile(r".+"))
    expect(page.get_by_label("Data freshness")).to_have_text("Live", timeout=15000)
    initial = chart_range(plot)
    wheel_zoom(page, plot)
    expect(plot).to_have_attribute("data-viewport", "manual")
    expect(plot).not_to_have_attribute("data-visible-from", f"{initial[0]:.3f}")
    zoomed = chart_range(plot)
    assert zoomed[1] - zoomed[0] < initial[1] - initial[0]
    history = counters["history"]
    page.get_by_role("button", name="Workspaces").click()
    page.get_by_role("navigation", name="Workspaces").get_by_role("link", name="News").click()
    expect(page.locator(".news")).to_be_visible()
    page.go_back()
    expect(page.get_by_label("Chart readout")).to_contain_text("2h")
    expect(page.get_by_label("Data freshness")).to_have_text("Live", timeout=15000)
    expect(page.locator(".sv-top")).to_have_css("animation-name", "workspace-in")
    expect(plot).to_have_css("animation-name", "none")
    expect_range(page, plot, zoomed, note="return should retain the zoomed live range")
    assert counters["history"] == history


def test_pending_zoom_survives_repeated_context_changes(page, site):
    # Hold the viewport debounce to model a switch before the idle write.
    page.add_init_script("""const schedule = window.setTimeout;
        window.setTimeout = (fn, ms, ...args) => ms === 140 ? 0 : schedule(fn, ms, ...args);
    """)
    market_fixture(page)
    page.goto(site + VIEW)
    plot = page.locator(".research-canvas")
    expect(page.locator("[data-rise]")).to_be_visible()
    initial = chart_range(plot)
    wheel_zoom(page, plot)
    page.wait_for_function("""span => {
        const d = document.querySelector('.research-canvas').dataset;
        return d.visibleTo - d.visibleFrom < span;
    }""", arg=initial[1] - initial[0])
    zoom = chart_range(plot)
    for _ in range(2):
        for frame in ("4h", "2h"):
            page.get_by_role("button", name=frame, exact=True).click()
            expect(page.get_by_label("Chart readout")).to_contain_text("· " + frame)
            expect(page.locator("[data-rise]")).to_be_visible()
        expect_range(page, plot, zoom)
        for previous, symbol in (("BTCUSDT", "ETHUSDT"), ("ETHUSDT", "BTCUSDT")):
            page.get_by_role("button", name=previous, exact=True).click()
            page.get_by_role("option", name=symbol).click()
            expect(page.get_by_role("button", name=symbol, exact=True)).to_be_visible()
            expect(page.locator("[data-rise]")).to_be_visible()
        expect_range(page, plot, zoom)

def test_saved_time_anchor_survives_prepended_history(page, site):
    from test_superview import chart_time_range, drag_chart

    market_fixture(page)
    page.goto(site + VIEW)
    plot = page.locator(".research-canvas")
    expect(page.get_by_label("Data freshness")).to_have_text("Live")
    drag_chart(page, plot, 360)
    page.wait_for_function("""() => {
        const key = 'tradely.superview.viewport.crypto:BINANCE:BTCUSDT.2h';
        const saved = JSON.parse(localStorage.getItem(key));
        return saved?.range.to < 380;
    }""")
    original = chart_range(plot)
    times = chart_time_range(plot)
    # A fresh canvas shares preferences, but hydrates another 100 older bars.
    other = page.context.new_page()
    try:
        market_fixture(other, count=480)
        other.goto(site + VIEW)
        restored = other.locator(".research-canvas")
        expect(other.get_by_label("Data freshness")).to_have_text("Live")
        expect_range(other, restored, tuple(v + 100 for v in original))
        assert chart_time_range(restored) == times
    finally:
        other.close()
