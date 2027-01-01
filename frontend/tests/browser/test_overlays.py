"""Interaction regressions for native dialogs and portalled controls."""
import re

from playwright.sync_api import expect


def test_search_popup_and_dialog_can_close_and_reopen_independently(page, site):
    page.emulate_media(reduced_motion="no-preference")
    page.set_viewport_size({"width": 390, "height": 560})
    page.goto(site)
    drawer = page.get_by_role("button", name="Watchlist", exact=True)
    drawer.click()
    opener = page.get_by_role("button", name="Add Instrument", exact=True)
    opener.focus()
    opener.press("Enter")
    dialog = page.get_by_role("dialog", name="Watchlist")
    search = dialog.get_by_role("combobox", name="Instrument Search")
    expect(search).to_be_focused()
    search.fill("AAPL")
    popup = dialog.get_by_role("listbox")
    option = popup.get_by_role("option").first
    expect(option.locator(":scope > span")).to_have_text(["AAPL", "Apple Inc."])
    expect(search).to_have_css("outline-style", "solid")
    expect(popup).to_be_in_viewport(ratio=1)
    assert popup.evaluate("node => node.matches(':popover-open')")
    expect(popup).to_have_css("opacity", "1")
    expect(option).to_have_css("animation-name", "reveal")

    for _ in range(3):
        search.press("Escape")
        expect(search).to_have_attribute("aria-expanded", "false")
        expect(dialog).to_be_visible()
        search.press("ArrowDown")
        expect(search).to_have_attribute("aria-expanded", "true")

    search.press("Escape")
    search.press("Escape")
    expect(search).to_have_count(0)
    expect(opener).to_be_focused()
    opener.press("Enter")
    expect(search).to_be_focused()
    expect(page.locator("dialog[open]")).to_have_count(1)
    search.press("Escape")
    expect(opener).to_be_focused()
    expect(page.locator(":popover-open")).to_have_count(0)


def test_symbol_dialog_filters_search_rows_and_selects_the_listing(page, site):
    page.set_viewport_size({"width": 390, "height": 700})
    page.goto(site + "/news")
    page.get_by_role("button", name="Select symbol").click()
    dialog = page.get_by_role("dialog", name="Symbol search")
    search = dialog.get_by_role("combobox")
    expect(search).to_be_focused()
    expect(search).to_have_css("outline-style", "solid")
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
    expect(page).to_have_url(re.compile(r"/\?instrument=global%3ANASDAQ%3AAAPL"))


def test_native_calendar_focus_and_geometry_are_stable_across_months(page, site):
    page.goto(site + "/news")
    start = page.get_by_label("From", exact=True)
    start.focus()
    box = start.bounding_box()
    for date in ("2025-01-31", "2025-02-28", "2025-03-31"):
        start.fill(date)
        expect(start).to_have_value(date)
        expect(start).to_be_focused()
        assert start.bounding_box() == box
    page.get_by_label("To", exact=True).fill("2025-01-01")
    expect(page.get_by_role("alert")).to_contain_text("Start date must be on or before")


def test_collapsed_navigation_is_keyboard_accessible(page, site):
    page.goto(site + "/superview")
    opener = page.get_by_role("button", name="Workspaces")
    opener.press("Enter")
    nav = page.get_by_role("navigation", name="Workspaces")
    expect(nav).to_be_in_viewport(ratio=1)
    page.keyboard.press("Tab")
    expect(nav.get_by_role("link", name="Watchlist")).to_be_focused()
    page.keyboard.press("Escape")
    expect(nav).to_be_hidden()
    expect(opener).to_be_focused()
