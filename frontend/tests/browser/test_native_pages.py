"""Regression checks for the native HTML interface on the isolated API."""
import pytest
from playwright.sync_api import expect


@pytest.mark.parametrize("path", [
    "/", "/analysis?instrument=global%3ANASDAQ%3AMSFT",
    "/superview?instrument=crypto%3ABINANCE%3ABTCUSDT", "/portfolio",
    "/backtesting", "/screener", "/news", "/preferences.html", "/stocks", "/crypto", "/dashboard", "/missing",
])
def test_native_pages(page, site, path):
    errors = []
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.goto(site + path)
    expect(page.locator("main")).to_be_visible()
    if path.startswith("/superview"):
        page.get_by_role("button", name="Workspaces").click()
        expect(page.get_by_role("navigation", name="Workspaces").get_by_role("link")).to_have_count(6)
        expect(page.get_by_role("navigation", name="Workspaces").get_by_role("link", name="Smart Screener")).to_have_attribute("href", "/screener")
        page.keyboard.press("Escape")
    elif path != "/preferences.html":
        expect(page.get_by_role("navigation", name="Main").get_by_role("link")).to_have_count(6)
        expect(page.get_by_role("navigation", name="Main").get_by_role("link", name="Smart Screener")).to_have_attribute("href", "/screener")
    if path.startswith(("/analysis", "/superview")):
        expect(page.locator("canvas").first).to_be_visible(timeout=15000)
    page.wait_for_timeout(600)
    assert page.locator("body").evaluate("e => getComputedStyle(e).backgroundColor") == "rgb(0, 0, 0)"
    assert not page.locator("button:visible").evaluate_all(
        """els => els.filter(e => !e.innerText.trim() &&
            !e.getAttribute('aria-label')?.trim())
            .map(e => e.outerHTML)""")
    assert not errors
