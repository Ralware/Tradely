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
    expect(popup.get_by_role("option").first).to_contain_text("AAPL")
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
