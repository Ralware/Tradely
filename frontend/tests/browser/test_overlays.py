"""Interaction regressions for native dialogs and portalled controls."""
import re

from playwright.sync_api import expect


def test_search_popup_and_dialog_can_close_and_reopen_independently(page, site):
    page.emulate_media(reduced_motion="no-preference")
    page.set_viewport_size({"width": 390, "height": 560})
    page.goto(site)
    opener = page.get_by_role("button", name="Add Instrument", exact=True)
    opener.focus()
    opener.press("Enter")
    dialog = page.get_by_role("dialog", name="Add to Watchlist")
    search = dialog.get_by_role("combobox", name="Instrument Search")
    expect(search).to_be_focused()
    search.fill("AAPL")
    popup = dialog.get_by_role("listbox")
    option = popup.get_by_role("option").first
    expect(option.locator(":scope > span")).to_have_text(["AAPL", "Apple Inc."])
    expect(search).to_have_css("outline-style", "none")
    expect(search).to_have_css("border-top-color", "rgb(161, 161, 170)")
    expect(popup).to_be_in_viewport(ratio=1)
    assert popup.evaluate("node => node.matches(':popover-open')")

    for _ in range(3):
        search.press("Escape")
        expect(search).to_have_attribute("aria-expanded", "false")
        expect(dialog).to_be_visible()
        search.press("ArrowDown")
        expect(search).to_have_attribute("aria-expanded", "true")

    search.press("Escape")
    search.press("Escape")
    expect(dialog).to_have_count(0)
    expect(opener).to_be_focused()
    opener.press("Enter")
    expect(search).to_be_focused()
    expect(page.locator("dialog[open]")).to_have_count(1)
    search.press("Escape")
    expect(opener).to_be_focused()
    expect(page.locator(":popover-open")).to_have_count(0)


def test_symbol_dialog_filters_search_rows_and_selects_the_listing(page, site):
    page.set_viewport_size({"width": 390, "height": 700})
    page.goto(site)
    page.get_by_role("button", name="Select symbol").click()
    dialog = page.get_by_role("dialog", name="Symbol search")
    search = dialog.get_by_role("combobox")
    expect(search).to_be_focused()
    expect(search).to_have_css("outline-style", "none")
    expect(search).to_have_css("border-top-color", "rgb(161, 161, 170)")
    search.fill("AAPL")
    option = dialog.get_by_role("option").first
    expect(option.locator(":scope > span")).to_have_text(["AAPL", "Apple Inc."])
    assert option.locator("span").first.bounding_box()["x"] < option.locator("span").last.bounding_box()["x"]
    for market in ("Crypto", "India"):
        dialog.get_by_role("button", name=market, exact=True).click()
        expect(dialog.get_by_role("option")).to_have_count(0)
    dialog.get_by_role("button", name="Global", exact=True).click()
    expect(option).to_be_visible()
    search.press("Enter")
    expect(page).to_have_url(re.compile(r"/analysis\?instrument=global%3ANASDAQ%3AAAPL"))


def test_calendar_focus_and_geometry_are_stable_across_months(page, site):
    page.goto(site + "/news")
    opener = page.get_by_role("button", name=re.compile("^From:"))
    opener.press("Enter")
    dialog = page.get_by_role("dialog", name="From")
    focused_day = dialog.locator("[data-calendar-focused]")
    expect(focused_day).to_be_focused()
    height = dialog.bounding_box()["height"]

    for _ in range(3):
        focused_day.press("PageDown")
        expect(focused_day).to_be_focused()
        assert dialog.bounding_box()["height"] == height

    focused_day.press("Escape")
    expect(opener).to_be_focused()
    expect(dialog).to_have_count(0)


def test_collapsed_navigation_tooltip_is_keyboard_accessible(page, site):
    page.goto(site)
    analytics = page.get_by_role("navigation").get_by_role("link", name="Analytics", exact=True)
    analytics.focus()
    tooltip = page.get_by_role("tooltip", name="Analytics")
    expect(tooltip).to_be_in_viewport(ratio=1)
    expect(tooltip).to_have_attribute("data-placement", "right")
    expect(analytics).to_have_accessible_description("Analytics")
    assert tooltip.bounding_box()["x"] >= analytics.bounding_box()["x"] + analytics.bounding_box()["width"]
    analytics.press("Escape")
    expect(tooltip).to_have_count(0)
    expect(analytics).to_be_focused()
