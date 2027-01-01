"""Production motion contracts with disposable local data."""
import pytest
from playwright.sync_api import expect
from test_superview import VIEW, market_fixture


@pytest.mark.parametrize("path,root", [
    ("/", ".market-overview"), (VIEW, ".superview"), ("/portfolio", ".portfolio"),
    ("/news", ".news"), ("/backtesting", ".backtesting"),
])
def test_workspace_motion_and_geometry(page, site, path, root):
    if path == VIEW:
        market_fixture(page)
    page.emulate_media(reduced_motion="no-preference")
    page.goto(site + path)
    expect(page.locator(root)).to_be_visible()
    content = page.locator(".sv-top" if path == VIEW else "main > *").first
    expect(content).to_have_css("animation-name", "workspace-in")
    expect(content).to_have_css("translate", "none")
    for width in (320, 375, 768, 1024, 1280, 1440, 1920, 2560):
        page.set_viewport_size({"width": width, "height": 880})
        page.evaluate("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (path, width)
        assert page.locator(root).evaluate("e => e.getBoundingClientRect().right <= innerWidth + 1"), width
        if path == VIEW:
            expect(page.locator(".research-canvas canvas").first).to_be_visible()
        else:
            expect(page.locator(".sidebar [aria-current=page]")).to_be_in_viewport()
    page.emulate_media(reduced_motion="reduce")
    expect(content).to_have_css("animation-name", "none")
    page.evaluate("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
    assert page.evaluate("document.getAnimations().map(a => [a.animationName, a.transitionProperty])") == []


def test_navigation_history_and_cleanup_under_load(page, site):
    page.emulate_media(reduced_motion="no-preference")
    session = page.context.new_cdp_session(page)
    session.send("Emulation.setCPUThrottlingRate", {"rate": 3})
    session.send("Network.enable")
    session.send("Network.emulateNetworkConditions", {
        "offline": False, "latency": 100, "downloadThroughput": 750000, "uploadThroughput": 250000,
    })
    page.goto(site + "/portfolio")
    nav = page.get_by_role("navigation", name="Main")
    nav.evaluate("e => {window.shell = e}")
    for target in ("News", "Portfolio", "Backtesting", "News"):
        link = nav.get_by_role("link", name=target)
        link.press("Enter")
        expect(link).to_have_attribute("aria-current", "page")
    expect(page.locator(".news")).to_be_visible()
    page.go_back()
    expect(page.locator(".backtesting")).to_be_visible()
    page.go_forward()
    expect(page.locator(".news")).to_be_visible()
    assert nav.evaluate("e => e === window.shell")
    page.get_by_label("From", exact=True).fill("2099-01-01")
    expect(page.get_by_role("alert")).to_be_visible()
    expect(page.locator("main > *").first).to_have_css("translate", "none")
    assert page.evaluate("document.getAnimations().every(a => a.effect.target.isConnected)")


def test_settings_exit_releases_modal_lock_and_cleans_up(page, site):
    page.emulate_media(reduced_motion="no-preference")
    market_fixture(page)
    page.goto(site + VIEW)
    button = page.get_by_role("button", name="Chart settings", exact=True)
    button.click()
    dialog = page.get_by_role("dialog", name="Chart settings")
    expect(dialog).to_have_css("opacity", "1")
    page.keyboard.press("Escape")
    expect(button).to_be_focused()
    expect(page.locator("dialog[open]")).to_have_count(0)
    expect(page.locator("dialog").filter(has_text="Chart settings")).to_have_count(0)
    button.click()
    expect(dialog).to_be_visible()


def test_drawer_exit_does_not_hold_focus_or_leave_overlays(page, site):
    page.set_viewport_size({"width": 375, "height": 740})
    page.emulate_media(reduced_motion="no-preference")
    page.goto(site)
    trigger = page.get_by_role("button", name="Watchlist", exact=True)
    trigger.click()
    dialog = page.get_by_role("dialog", name="Watchlist")
    expect(dialog).to_have_css("opacity", "1")
    expect(dialog).to_have_css("transition-behavior", "normal, normal, allow-discrete, allow-discrete")
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    expect(page.locator("dialog")).to_be_hidden()
    expect(page.locator(":popover-open")).to_have_count(0)
