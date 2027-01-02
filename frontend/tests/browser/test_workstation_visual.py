"""Capture repeatable workstation evidence against the disposable market fixture."""
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from playwright.sync_api import expect

ROUTES = (
    ("watchlist", "/", "Watchlist"),
    ("technicals", "/analysis?instrument=crypto%3ABINANCE%3ABTCUSDT&section=technicals", "Technical analysis"),
    ("screener", "/screener", "Smart Screener"),
    ("portfolio", "/portfolio", "Portfolio"),
    ("backtesting", "/backtesting", "Backtesting"),
    ("news", "/news", "News"),
    ("missing-route", "/missing-workspace", "Page Not Found"),
)

FRAME_PROBE = """() => {
  const samples = { frameGaps: [], longTasks: [], layoutShifts: [], mutations: 0 };
  const observers = ['longtask', 'layout-shift'].map(type => {
    const observer = new PerformanceObserver(list => {
      for (const entry of list.getEntries()) {
        if (type === 'longtask') samples.longTasks.push(entry.duration);
        else samples.layoutShifts.push({ value: entry.value, recentInput: entry.hadRecentInput });
      }
    });
    observer.observe({ type });
    return observer;
  });
  const mutations = new MutationObserver(records => { samples.mutations += records.length; });
  mutations.observe(document.querySelector('main'), { childList: true, subtree: true });
  let prior = 0;
  let handle = requestAnimationFrame(function frame(now) {
    if (prior) samples.frameGaps.push(now - prior);
    prior = now;
    handle = requestAnimationFrame(frame);
  });
  window.stopMotionProbe = () => {
    cancelAnimationFrame(handle);
    mutations.disconnect();
    observers.forEach(observer => observer.disconnect());
    return samples;
  };
}"""


VISUAL_ROUTES = (*ROUTES, ("superview", "/superview", "SuperView"))


@pytest.mark.parametrize("key,route,heading", VISUAL_ROUTES, ids=[row[0] for row in VISUAL_ROUTES])
def test_workstation_visual_contract(page, site, key, route, heading):
    page.goto(site + route)
    if key == "watchlist":
        expect(page.get_by_role("complementary", name=heading)).to_be_visible()
    else:
        role = "region" if key in ("superview", "technicals") else "heading"
        expect(page.get_by_role(role, name=heading, exact=True).first).to_be_visible(timeout=15_000)
    expect(page.locator("body")).to_have_css("background-color", "rgb(0, 0, 0)")
    expect(page.locator("body")).to_have_css("color", "rgb(224, 224, 224)")
    expect(page.locator("body")).to_have_css("background-image", "none")
    expect(page.get_by_role("region", name="Market sync")).to_have_count(0)
    expect(page.get_by_role("progressbar", name="Market synchronization")).to_have_count(0)
    if key == "technicals":
        expect(page.locator(".overview-series canvas").first).to_be_visible()
        expect(page.locator(".rating-gauge")).to_have_count(3, timeout=15_000)
        expect(page.locator(".rating-tables table")).to_have_count(2)
        for width in (853, 1280, 1366, 1440, 1920, 2560, 3840):
            page.set_viewport_size({"width": width, "height": 800})
            assert page.locator(".rating-intervals").evaluate("e => e.scrollWidth <= e.clientWidth")


def test_chart_toolbar_keeps_actions_reachable_at_intermediate_widths(page, site):
    from test_superview import VIEW, market_fixture

    market_fixture(page)
    page.goto(site + VIEW)
    toolbar = page.locator(".sv-top")
    tools = page.get_by_role("button", name="Chart tools", exact=True)
    for width in (911, 960, 1024, 1280):
        page.set_viewport_size({"width": width, "height": 720})
        if width < 1024:
            expect(tools).to_be_visible()
            tools.click()
        else:
            expect(tools).to_have_count(0)
        for action in ("Indicators", "Alert", "Replay"):
            button = toolbar.get_by_role("button", name=action, exact=True)
            expect(button).to_be_visible()
            assert button.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        assert toolbar.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        if width < 1024:
            page.keyboard.press("Escape")
            expect(tools).to_be_focused()


def test_dark_navigation_on_mobile_and_desktop(page, site):
    page.goto(site)
    nav = page.get_by_role("navigation", name="Main")
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 850})
        expect(nav.get_by_role("link")).to_have_count(6)
        expect(nav.get_by_role("link", name="Smart Screener")).to_be_visible()
        expect(nav.get_by_role("link", name="Watchlist")).to_have_attribute("aria-current", "page")
        expect(nav.locator('svg[aria-hidden="true"]')).to_have_count(6)


def capture_populated_workspaces(page, site, output):
    page.goto(site + "/portfolio")
    search = page.locator("form").get_by_role("combobox", name="Instrument Search")
    search.fill("BTCUSDT")
    expect(page.locator('[role="option"]').first).to_contain_text("BTCUSDT")
    search.press("Enter")
    page.get_by_role("textbox", name="Position Notional in USDT").fill("500")
    page.get_by_role("button", name="Open Long", exact=True).click(timeout=15_000)
    close = page.get_by_role("button", name="Close Long", exact=True).first
    expect(close).to_be_visible()
    page.evaluate("window.scrollTo(0,0)")
    page.screenshot(path=output / "portfolio-positions.png", animations="disabled")
    close.click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.screenshot(path=output / "portfolio-close.png", animations="disabled")
    page.keyboard.press("Escape")

    page.goto(site + "/backtesting")
    search = page.locator("form").get_by_role("combobox", name="Instrument Search")
    search.fill("BTCUSDT")
    expect(page.locator('[role="option"]').first).to_contain_text("BTCUSDT")
    search.press("Enter")
    page.get_by_role("button", name="Run Backtest").click()
    expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_be_attached(timeout=15_000)
    page.get_by_role("button", name="Hide configuration").click()
    page.screenshot(path=output / "backtesting-results.png", animations="disabled")

    items = [{"id": f"sample-{i}", "title": title, "publisher": "Example Wire",
              "article_url": f"https://example.com/market/{i}", "published_at": datetime.now(UTC).isoformat(),
              "related_symbols": ["AAPL"], "summary": summary}
             for i, (title, summary) in enumerate((
                 ("Technology shares lead the early session", "Large-cap equities rose as investors weighed the latest economic releases."),
                 ("Market breadth improves as traders look to earnings", "Investors are watching company guidance and expected volume."),
                 ("Volatility eases ahead of the next policy decision", "Sectors traded in a narrow range during the morning session."),
             ))]
    page.route("**/api/news?**", lambda route: route.fulfill(json={
        "items": items, "count": len(items), "page": 1, "page_size": 20, "stale": False,
    }))
    page.goto(site + "/news")
    expect(page.get_by_role("link", name=f'{items[0]["title"]} (opens in a new tab)', exact=True)).to_be_visible()
    page.screenshot(path=output / "news-headlines.png", animations="disabled")
    page.unroute("**/api/news?**")


@pytest.mark.skipif(not os.getenv("TRADELY_MOTION_CAPTURE"), reason="Opt-in screenshot and performance recording")
def test_capture_motion_evidence(browser, site):
    output = Path(os.environ["TRADELY_MOTION_CAPTURE"])
    output.mkdir(parents=True, exist_ok=True)
    context = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="no-preference",
                                  record_video_dir=output, record_video_size={"width": 1440, "height": 900})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(8_000)
    try:
        for key, route, heading in ROUTES:
            page.goto(site + route)
            expect(page.locator("main")).to_be_visible()
            if key == "watchlist":
                page.get_by_role("button", name="Add Instrument").click()
                add = page.get_by_role("combobox", name="Instrument Search")
                add.fill("AAPL")
                expect(page.locator('[role="option"]').first).to_contain_text("AAPL")
                page.screenshot(path=output / "instrument-search.png", animations="disabled")
                add.press("Enter")
                expect(page.get_by_role("button", name="AAPL · NASDAQ", exact=True)).to_be_visible()
            if key == "technicals":
                expect(page.locator(".rating-gauge")).to_have_count(3, timeout=15_000)
            elif key != "watchlist":
                expect(page.get_by_role("heading", name=heading, exact=True).first).to_be_visible()
            page.screenshot(path=output / f"{key}.png", animations="disabled")

        page.goto(site + ROUTES[1][1])
        plot = page.locator(".overview-series")
        labels = ("1 day", "1 week", "1 month")

        def switch_intervals():
            for label in labels:
                page.locator(".rating-intervals").get_by_role("button", name=label, exact=True).click()
                expect(page.locator(".rating-gauge")).to_have_count(3, timeout=15_000)

        switch_intervals()
        cdp = context.new_cdp_session(page)
        cdp.send("Performance.enable")
        metrics = {}

        def measure(name, action):
            before = {row["name"]: row["value"] for row in cdp.send("Performance.getMetrics")["metrics"]}
            page.evaluate(FRAME_PROBE)
            page.wait_for_timeout(120)
            action()
            page.wait_for_timeout(380)
            result = page.evaluate("window.stopMotionProbe()")
            after = {row["name"]: row["value"] for row in cdp.send("Performance.getMetrics")["metrics"]}
            result["cdp"] = {key: after[key] - before[key] for key in (
                "LayoutCount", "RecalcStyleCount", "LayoutDuration", "RecalcStyleDuration", "TaskDuration",
            )}
            metrics[name] = result

        plot.evaluate("node => window.originalPlot = node.querySelector('canvas')")
        measure("cachedTimeframes", switch_intervals)
        metrics["cachedTimeframes"]["sameCanvas"] = plot.evaluate("node => window.originalPlot === node.querySelector('canvas')")

        def resize_viewport():
            for width in (1370, 1320, 1260, 1360, 1440):
                page.set_viewport_size({"width": width, "height": 900})
                page.wait_for_timeout(50)

        measure("viewportResize", resize_viewport)
        divider = page.get_by_role("separator", name="Resize watchlist")
        if divider.count():
            box = divider.bounding_box()
            x, y = box["x"] + box["width"] / 2, box["y"] + 180

            def drag_panel():
                page.mouse.move(x, y)
                page.mouse.down()
                for offset in (18, 38, 68, 95, 48, 15):
                    page.mouse.move(x - offset, y, steps=4)
                page.mouse.up()

            measure("watchlistPanelDrag", drag_panel)
            metrics["watchlistPanelDrag"]["sameCanvas"] = plot.evaluate("node => window.originalPlot === node.querySelector('canvas')")

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(site)
        expect(page.get_by_role("button", name="Watchlist", exact=True)).to_be_visible()
        page.screenshot(path=output / "watchlist-mobile.png", animations="disabled")
        expect(page.get_by_role("navigation", name="Main")).to_be_visible()
        (output / "frames.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
        page.set_viewport_size({"width": 1440, "height": 900})
        capture_populated_workspaces(page, site, output)
        assert not errors
    finally:
        video = page.video
        context.close()
        if video:
            video.save_as(output / "interaction-walkthrough.webm")
