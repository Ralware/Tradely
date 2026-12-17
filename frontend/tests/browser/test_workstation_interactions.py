import re

import pytest
from playwright.sync_api import expect


def test_sidebar_reverses_without_replacing_the_chart_and_persists(page, site):
    page.emulate_media(reduced_motion="no-preference")
    page.goto(site + "/analysis?instrument=global%3ANASDAQ%3AAAPL&interval=1d")
    rail = page.get_by_role("complementary", name="Application sidebar")
    canvas = page.get_by_label("Price chart", exact=True).locator("canvas").first
    expect(canvas).to_be_visible(timeout=15_000)
    canvas.evaluate("node => { window.initialCanvas = node; }")
    expect(rail).to_have_css("width", "56px")
    link = rail.get_by_role("link", name="Analytics")
    icon = link.locator("svg")
    initial_x = icon.bounding_box()["x"]
    link.hover()
    expect(page.get_by_role("tooltip", name="Analytics")).to_be_visible()
    toggle = rail.locator(".workstation-sidebar-toggle")
    toggle.hover()
    expect(page.get_by_role("tooltip", name="Expand sidebar")).to_be_visible()
    toggle.click()
    page.wait_for_function("() => { const w = document.querySelector('.workstation-sidebar').getBoundingClientRect().width; return w > 65 && w < 202; }")
    expect(page.get_by_role("tooltip", name="Expand sidebar")).to_have_count(0)
    for _ in range(3):
        toggle.evaluate("node => node.click()")
    expect(rail).to_have_css("width", "56px")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    toggle.click()
    expect(rail).to_have_css("width", "208px")
    assert icon.bounding_box()["x"] == initial_x
    assert canvas.evaluate("node => node === window.initialCanvas")
    expect(link).to_have_attribute("aria-current", "page")
    assert "interval=1d" in page.url
    page.reload()
    expect(rail).to_have_css("width", "208px")


def test_mobile_navigation_focus_and_resize_during_close(page, site):
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(reduced_motion="no-preference")
    page.goto(site)
    skip = page.get_by_role("link", name="Skip to main content")
    trigger = page.get_by_role("button", name="Open navigation")
    # The load event can precede React's initial commit. Do not move focus manually.
    expect(skip).to_be_attached()
    expect(trigger).to_be_visible()
    page.keyboard.press("Tab")
    try:
        expect(skip).to_be_focused()
    except AssertionError as exc:
        focused = page.evaluate("""() => {
            const {tagName, id, className} = document.activeElement;
            return {tagName, id, className};
        }""")
        raise AssertionError(f"First Tab focused {focused} instead of the skip link") from exc
    page.keyboard.press("Tab")
    expect(trigger).to_be_focused()
    expect(trigger).to_have_css("outline-color", "rgb(138, 138, 138)")
    expect(trigger).to_have_css("outline-style", "solid")
    page.keyboard.press("Enter")
    drawer = page.get_by_role("dialog", name="Navigation")
    expect(drawer.get_by_role("link", name="Watchlist")).to_be_focused()
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    page.keyboard.press("Enter")
    expect(drawer.get_by_role("link", name="Watchlist")).to_be_focused()
    drawer.get_by_role("link", name="Portfolio").press("Enter")
    expect(page).to_have_url(site + "/portfolio")
    expect(drawer).to_have_count(0)
    expect(trigger).to_be_focused()
    page.keyboard.press("Enter")
    expect(drawer.get_by_role("link", name="Portfolio")).to_be_focused()
    page.set_viewport_size({"width": 1280, "height": 850})
    expect(drawer).to_have_count(0)
    expect(page.get_by_role("navigation").get_by_role("link", name="Portfolio")).to_have_attribute("aria-current", "page")


def test_lazy_loading_shell_and_browser_history_with_blocked_storage(page, site):
    page.add_init_script("""Object.defineProperty(window, 'localStorage', {
      get() { throw new DOMException('Storage blocked', 'SecurityError'); }
    });""")
    page.goto(site)
    rail = page.get_by_role("complementary", name="Application sidebar")
    rail.evaluate("node => { window.initialRail = node; }")
    expect(rail).to_have_css("transition-duration", "0s")
    rail.get_by_role("button", name="Expand sidebar").click()
    expect(rail).to_have_css("width", "208px")
    pending = []
    page.route(re.compile(r"/assets/PortfolioPage-[^/]+\.js$"), lambda route: pending.append(route))
    rail.get_by_role("link", name="Portfolio").click()
    expect(page.get_by_role("status").filter(has_text="Loading Portfolio")).to_be_visible()
    assert rail.evaluate("node => node === window.initialRail")
    assert len(pending) == 1
    pending[0].continue_()
    expect(page.get_by_role("heading", name="Portfolio", exact=True)).to_be_visible()
    rail.get_by_role("link", name="News").click()
    expect(page.get_by_role("heading", name="News", exact=True)).to_be_visible()
    page.go_back()
    expect(rail.get_by_role("link", name="Portfolio")).to_have_attribute("aria-current", "page")
    page.go_forward()
    expect(rail.get_by_role("link", name="News")).to_have_attribute("aria-current", "page")
    assert rail.evaluate("node => node === window.initialRail")
    page.reload()
    expect(rail).to_have_css("width", "56px")


@pytest.mark.parametrize("alias,canonical,label", [
    ("/dashboard", "/", "Watchlist"),
    ("/stocks", "/analysis", "Analytics"),
    ("/crypto", "/analysis", "Analytics"),
])
def test_route_aliases_keep_canonical_sidebar_selection(page, site, alias, canonical, label):
    page.goto(site + alias)
    expect(page).to_have_url(re.compile(re.escape(site + canonical) + r"(?:\?.*)?$"))
    expect(page.get_by_role("navigation").get_by_role("link", name=label, exact=True)).to_have_attribute("aria-current", "page")


def test_market_sync_verifies_in_background_without_a_status_panel(page, site):
    with page.expect_response(lambda response: response.request.method == "POST"
                              and "/api/market/synchronization?verify=true" in response.url) as verification:
        page.goto(site + "/analysis?instrument=global%3ANASDAQ%3AAAPL")
    assert verification.value.ok
    expect(page.get_by_role("heading", name="Technical Analysis", exact=True)).to_be_visible()
    expect(page.get_by_role("region", name="Market sync")).to_have_count(0)
    expect(page.get_by_role("progressbar", name="Market synchronization")).to_have_count(0)
    summary = page.request.get(site + "/api/market/synchronization?summary=true")
    assert summary.ok
    assert {"total", "ready", "pending", "running"} <= summary.json()["progress"].keys()


def test_failed_workspace_chunk_keeps_navigation_available(page, site):
    page.route("**/assets/BacktestingPage-*.js", lambda route: route.abort())
    page.goto(site + "/backtesting")
    expect(page.get_by_role("alert")).to_contain_text("Workspace unavailable")
    expect(page.get_by_role("button", name="Reload application")).to_be_visible()
    page.get_by_role("link", name="News", exact=True).first.click()
    expect(page.get_by_role("heading", name="News", exact=True)).to_be_visible()
