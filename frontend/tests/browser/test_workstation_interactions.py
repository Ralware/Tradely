import re

import pytest
from playwright.sync_api import expect


def test_navigation_resize_preserves_chart(page, site):
    page.goto(site + "/analysis?instrument=crypto%3ABINANCE%3ABTCUSDT&interval=1d")
    canvas = page.locator('.overview-series').locator("canvas").first
    expect(canvas).to_be_visible()
    canvas.evaluate("node => window.initialCanvas = node")
    for width in (390, 1440, 768):
        page.set_viewport_size({"width": width, "height": 850})
        expect(page.get_by_role("link", name="Watchlist")).to_have_attribute("aria-current", "page")
        assert canvas.evaluate("node => node === window.initialCanvas")
        assert "interval=1d" in page.url


def test_mobile_keyboard_navigation(page, site):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(site)
    skip = page.get_by_role("link", name="Skip to main content")
    expect(skip).to_be_visible()
    page.keyboard.press("Tab")
    expect(skip).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.get_by_role("main")).to_be_focused()
    news = page.get_by_role("navigation", name="Main").get_by_role("link", name="News")
    news.press("Enter")
    expect(news).to_have_attribute("aria-current", "page")


def test_lazy_loading_shell_and_browser_history_with_blocked_storage(page, site):
    page.add_init_script("""Object.defineProperty(window, 'localStorage', {
      get() { throw new DOMException('Storage blocked', 'SecurityError'); }
    });""")
    page.goto(site)
    rail = page.get_by_role("navigation", name="Main")
    rail.evaluate("node => { window.initialRail = node; }")
    pending = []
    page.route(re.compile(r"/assets/PortfolioPage-[^/]+\.js$"), lambda route: pending.append(route))
    rail.get_by_role("link", name="Portfolio").click()
    expect(page.get_by_role("status").filter(has_text="Loading...")).to_be_visible()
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
    expect(rail).to_be_visible()


@pytest.mark.parametrize("alias,canonical,label", [
    ("/analysis", "/", "Watchlist"),
    ("/dashboard", "/", "Watchlist"),
    ("/stocks", "/", "Watchlist"),
    ("/crypto", "/", "Watchlist"),
])
def test_route_aliases_keep_canonical_navigation_selection(page, site, alias, canonical, label):
    page.goto(site + alias)
    expect(page).to_have_url(re.compile(re.escape(site + canonical) + r"(?:\?.*)?$"))
    expect(page.get_by_role("navigation").get_by_role("link", name=label, exact=True)).to_have_attribute("aria-current", "page")


def test_server_owns_market_sync_without_duplicate_launch_post(page, site):
    writes = []
    page.on("request", lambda request: writes.append(request.url) if request.method == "POST" else None)
    page.goto(site + "/analysis?instrument=global%3ANASDAQ%3AAAPL")
    expect(page.get_by_role("region", name="Technical analysis")).to_be_visible()
    assert not any("/api/market/synchronization" in url for url in writes)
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
