"""Theme and keyboard regressions in the production bundle."""
import os
from pathlib import Path

from playwright.sync_api import expect
from test_superview import BTC, VIEW, market_fixture

POPUP = "rgb(10, 10, 10)"


def capture(page, name):
    if folder := os.getenv("TRADELY_SCREENSHOTS"):
        page.screenshot(path=Path(folder) / (name + ".png"), animations="disabled")


def test_live_marker_portal_and_calendar(page, site):
    market_fixture(page)
    page.goto(site + VIEW)
    legend = page.get_by_label("Data freshness")
    expect(legend).to_have_text("Live", timeout=15000)
    dot = legend.locator(".market-status")
    footer_clock = page.locator(".superview > footer .sv-clock")
    footer_status = footer_clock.locator(".market-status")
    expect(footer_clock).to_contain_text("UTC")
    expect(footer_clock).not_to_contain_text("Live")
    expect(footer_status).to_have_attribute("data-state", "live")
    expect(footer_status).to_have_attribute("aria-label", "Live")
    expect(footer_status).to_have_css("background-color", "rgb(8, 153, 129)")
    expect(dot).to_have_css("background-color", "rgb(8, 153, 129)")
    expect(dot).to_have_css("width", "7px")
    expect(dot).to_have_css("border-width", "0px")
    expect(dot).to_have_css("animation-name", "none")
    page.emulate_media(reduced_motion="no-preference")
    expect(dot).to_have_css("animation-duration", "2s")
    expect(dot).to_have_css("animation-name", "market-pulse")
    assert dot.evaluate("el=>getComputedStyle(el).boxShadow !== 'none'")
    capture(page, "live")
    page.emulate_media(reduced_motion="reduce")
    tools = page.get_by_role("button", name="Indicators", exact=True)
    tools.click()
    panel = page.get_by_role("dialog", name="Indicators")
    expect(panel).to_have_css("background-color", POPUP)
    expect(panel.get_by_role("button", name="SuperTrend Inputs")).to_be_visible()
    capture(page, "indicators")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Go to date").click()
    page.get_by_role("button", name="Open calendar for Calendar date").click()
    calendar = page.get_by_role("dialog", name="Choose date for Calendar date")
    expect(calendar).to_have_css("background-color", POPUP)
    day = calendar.locator("[data-cursor=true]")
    expect(day).to_be_focused()
    old = day.get_attribute("aria-label")
    page.keyboard.press("ArrowRight")
    expect(day).not_to_have_attribute("aria-label", old)
    capture(page, "calendar")
    page.keyboard.press("Escape")
    expect(calendar).to_have_count(0)
    expect(page.get_by_role("dialog", name="Go to date")).to_be_visible()
    page.keyboard.press("Escape")
    if folder := os.getenv("TRADELY_SCREENSHOTS"):
        page.locator(".superview > footer").screenshot(path=Path(folder) / "after-superview-footer.png", animations="disabled")
    page.evaluate("window.dispatchEvent(new Event('offline'))")
    expect(dot).to_have_attribute("data-state", "disconnected")
    expect(dot).to_have_css("background-color", "rgb(242, 54, 69)")
    expect(footer_status).to_have_attribute("data-state", "disconnected")
    expect(footer_status).to_have_css("background-color", "rgb(242, 54, 69)")


def test_condition_theme_keyboard_and_viewport(page, site):
    page.goto(site + "/screener")
    trigger = page.locator(".sc-feature").first
    trigger.click()
    panel = page.get_by_role("dialog", name="Choose a condition")
    expect(panel).to_have_css("background-color", POPUP)
    search = panel.get_by_role("searchbox")
    expect(search).to_be_focused()
    active = panel.locator(".sc-menu button[aria-current=true]")
    expect(active).to_contain_text("Bullish FVG")
    expect(active).to_have_css("background-color", "rgb(28, 28, 28)")
    active.scroll_into_view_if_needed()
    capture(page, "conditions")
    search.fill("momentum")
    first = panel.locator(".sc-menu button").first
    first.hover()
    expect(first).to_have_css("background-color", "rgb(23, 23, 23)")
    search.press("ArrowDown")
    expect(first).to_be_focused()
    expect(first).to_have_css("outline-style", "solid")
    page.set_viewport_size({"width": 360, "height": 600})
    assert panel.evaluate("el => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().bottom <= innerHeight")
    capture(page, "conditions-mobile")
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()


def test_select_fallback_keyboard(page, site):
    page.add_init_script('''const supported = CSS.supports.bind(CSS);
      CSS.supports = (...args) => args[0] === 'appearance: base-select' ? false : supported(...args);''')
    page.goto(site + "/screener")
    page.locator(".sc-feature").first.click()
    choice = page.get_by_role("combobox", name="Category", exact=True)
    choice.press("Enter")
    popup = page.get_by_role("listbox", name="Category")
    expect(popup).to_have_css("background-color", POPUP)
    choice.press("m")
    choice.press("o")
    choice.press("Enter")
    expect(choice).to_have_text("Momentum")
    expect(popup).to_have_count(0)
    expect(page.locator(".sc-menu h3")).to_have_text("Momentum")
    choice.press("Enter")
    choice.press("Escape")
    expect(page.get_by_role("dialog", name="Choose a condition")).to_be_visible()


def test_screener_instrument_suggestions_are_themed_and_viewport_safe(page, site):
    page.goto(site + "/screener")
    search = page.get_by_role("combobox", name="Instrument search", exact=True)
    search.fill("BTC")
    popup = page.get_by_role("listbox", name="Instrument search results")
    expect(popup).to_be_visible()
    expect(popup).to_have_css("background-color", POPUP)
    assert popup.evaluate("node => node.matches(':popover-open')")
    first = popup.get_by_role("option").first
    expect(first).to_be_visible()
    first.hover()
    expect(first).to_have_css("background-color", "rgb(23, 23, 23)")
    capture(page, "instrument-search")

    page.set_viewport_size({"width": 360, "height": 480})
    bounds = popup.evaluate("node => { const r=node.getBoundingClientRect(); return {left:r.left,right:r.right,top:r.top,bottom:r.bottom}; }")
    assert bounds["left"] >= 0 and bounds["right"] <= 360
    assert bounds["top"] >= 0 and bounds["bottom"] <= 480
    search.press("ArrowDown")
    expect(first).to_be_focused()
    page.keyboard.press("Escape")
    expect(search).to_be_focused()
    expect(search).to_have_attribute("aria-expanded", "false")


def test_watchlist_sidebar_fills_height_without_selected_summary(page, site):
    market_fixture(page)
    page.set_viewport_size({"width": 1600, "height": 900})
    page.goto(site + "/analysis?instrument=" + BTC)
    sidebar = page.locator("#overview-list .quote-list")
    expect(sidebar).to_be_visible(timeout=15000)
    expect(sidebar.locator(".listing-details")).to_have_count(0)
    selected = sidebar.locator(".quote-entry button[aria-current=true]")
    expect(selected).to_be_visible()
    expect(sidebar.locator(".quote-entry")).to_have_count(2)
    second_instrument = sidebar.get_by_role("button", name="ETHUSDT · BINANCE", exact=True)
    expect(second_instrument).to_contain_text("100")
    second_instrument.click()
    expect(second_instrument).to_have_attribute("aria-current", "true")
    geometry = sidebar.evaluate("""node => ({
      height: node.getBoundingClientRect().height,
      viewport: innerHeight,
      bodyHeight: node.querySelector('.list-body').clientHeight,
      overflowY: getComputedStyle(node.querySelector('.list-body')).overflowY,
    })""")
    assert abs(geometry["height"] - geometry["viewport"]) <= 2
    assert geometry["bodyHeight"] > 0 and geometry["overflowY"] == "auto"
    if folder := os.getenv("TRADELY_SCREENSHOTS"):
        sidebar.screenshot(path=Path(folder) / "after-watchlist-sidebar.png", animations="disabled")
