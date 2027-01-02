"""Theme and keyboard regressions in the production bundle."""
import os
from pathlib import Path

from playwright.sync_api import expect
from test_superview import VIEW, market_fixture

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
    page.evaluate("window.dispatchEvent(new Event('offline'))")
    expect(dot).to_have_attribute("data-state", "disconnected")
    expect(dot).to_have_css("background-color", "rgb(242, 54, 69)")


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
