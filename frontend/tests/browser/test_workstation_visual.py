"""Capture repeatable workstation evidence against the disposable market fixture."""
import base64
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from playwright.sync_api import expect

ROUTES = (
    ("watchlist", "/", "Watchlist"),
    ("analytics", "/analysis?instrument=global%3ANASDAQ%3AAAPL&interval=1d", "Technical Analysis"),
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


def screenshot_pixels(page, points):
    screenshot = base64.b64encode(page.screenshot(animations="disabled")).decode("ascii")
    return page.evaluate("""async ({ screenshot, points }) => {
      const img = new Image();
      img.src = 'data:image/png;base64,' + screenshot;
      await img.decode();
      const canvas = document.createElement('canvas');
      canvas.width = img.width;
      canvas.height = img.height;
      const context = canvas.getContext('2d', { willReadFrequently: true });
      context.drawImage(img, 0, 0);
      return points.map(([x, y]) => Array.from(context.getImageData(x, y, 1, 1).data));
    }""", {"screenshot": screenshot, "points": points})


VISUAL_ROUTES = (*ROUTES, ("superview", "/superview", "SuperView"))


@pytest.mark.parametrize("key,route,heading", VISUAL_ROUTES, ids=[row[0] for row in VISUAL_ROUTES])
def test_workstation_visual_contract(page, site, key, route, heading):
    page.goto(site + route)
    role = "region" if key == "superview" else "heading"
    expect(page.get_by_role(role, name=heading, exact=True).first).to_be_attached(timeout=15_000)
    rail = page.locator(".workstation-sidebar")
    assert rail.bounding_box() == {"x": 0, "y": 0, "width": 56, "height": 850}
    main = page.get_by_role("main")
    assert main.bounding_box() == {"x": 56, "y": 0, "width": 1224, "height": 850}
    assert screenshot_pixels(page, [[6, 360], [55, 360]]) == [[5, 5, 5, 255], [24, 24, 24, 255]]
    expect(page.get_by_role("region", name="Market sync")).to_have_count(0)
    expect(page.get_by_role("progressbar", name="Market synchronization")).to_have_count(0)
    workspace = main.locator(".workstation-route")
    if key == "superview":
        expect(workspace).to_have_css("background-color", "rgb(9, 9, 9)")
        expect(workspace).to_have_css("background-image", "none")
    else:
        expect(workspace).to_have_css("background-image", re.compile(r"^radial-gradient\((?:ellipse )?75% 290px at 65% -100px"))
    if key == "analytics":
        plot = page.get_by_label("Price chart", exact=True)
        canvas = plot.locator("canvas").first
        expect(canvas).to_be_visible()
        expect(page.locator(".chart-plot")).to_have_css("background-color", "rgb(9, 9, 9)")
        assert canvas.evaluate("""node => {
          const pixels = node.getContext('2d').getImageData(0, 0, 24, 24).data;
          return pixels.some((red, i) => i % 4 === 0 && red === 9
            && pixels[i + 1] === 9 && pixels[i + 2] === 9 && pixels[i + 3] === 255);
        }""")
        assert plot.bounding_box()["height"] >= 320


def test_drawer_and_expanded_sidebar_visual_contract(page, site):
    page.goto(site)
    rail = page.locator(".workstation-sidebar")
    rail.get_by_role("button", name="Expand sidebar").click()
    expect(rail).to_have_css("width", "208px")
    selected = rail.get_by_role("link", name="Watchlist", exact=True)
    expect(selected).to_have_css("background-color", "rgb(26, 26, 26)")
    expect(selected).to_have_css("background-image", re.compile(r"^linear-gradient\(125deg"))
    expect(selected).to_have_css("border-top-color", "rgb(58, 58, 58)")
    assert screenshot_pixels(page, [[0, 76], [207, 360]]) == [[138, 138, 138, 255], [24, 24, 24, 255]]
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("button", name="Open navigation").click()
    drawer = page.get_by_role("dialog", name="Navigation")
    expect(drawer).to_be_visible()
    assert drawer.bounding_box() == {"x": 0, "y": 0, "width": 256, "height": 844}
    assert screenshot_pixels(page, [[6, 360], [255, 360]]) == [[5, 5, 5, 255], [42, 42, 42, 255]]


def capture_populated_workspaces(page, site, output):
    page.goto(site + "/portfolio")
    search = page.locator("form").get_by_role("combobox", name="Instrument Search")
    search.fill("BTCUSDT")
    expect(page.get_by_role("option").first).to_contain_text("BTCUSDT")
    search.press("Enter")
    page.get_by_role("textbox", name="Position Notional in USDT").fill("500")
    page.get_by_role("button", name="Open Long", exact=True).click(timeout=15_000)
    close = page.get_by_role("button", name="Close Long", exact=True).first
    expect(close).to_be_visible()
    page.locator(".app-page").evaluate("node => { node.scrollTop = 0; }")
    page.screenshot(path=output / "portfolio-positions.png", animations="disabled")
    close.click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.screenshot(path=output / "portfolio-close.png", animations="disabled")
    page.keyboard.press("Escape")

    page.goto(site + "/backtesting")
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
            expect(page.get_by_role("heading", name=heading, exact=True).first).to_be_attached(timeout=15_000)
            if key == "watchlist":
                page.get_by_role("button", name="Add Instrument").click()
                add = page.get_by_role("dialog").get_by_role("combobox")
                add.fill("AAPL")
                expect(page.get_by_role("option").first).to_contain_text("AAPL")
                page.screenshot(path=output / "instrument-search.png", animations="disabled")
                add.press("Enter")
                expect(page.get_by_role("row", name="Open analysis for AAPL").get_by_text("+5.26%", exact=True)).to_be_visible()
            if key == "analytics":
                expect(page.locator(".tv-price-chart").get_by_text(re.compile(r"^1 Day.*Bars$"))).to_be_visible(timeout=15_000)
            page.screenshot(path=output / f"{key}.png", animations="disabled")

        page.goto(site + ROUTES[1][1])
        plot = page.get_by_label("Price chart", exact=True)
        summary = page.locator(".tv-price-chart")
        labels = ("1 Day", "1 Week", "1 Month")
        for label in labels:
            page.get_by_role("tab", name=label, exact=True).click()
            expect(summary.get_by_text(re.compile(rf"^{label}.*Bars$"))).to_be_visible(timeout=15_000)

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

        def switch_intervals():
            for label in (*labels, *labels):
                page.get_by_role("tab", name=label, exact=True).click()
                expect(summary.get_by_text(re.compile(rf"^{label}.*Bars$"))).to_be_visible(timeout=15_000)

        plot.evaluate("node => window.originalPlot = node.querySelector('canvas')")
        measure("cachedTimeframes", switch_intervals)
        metrics["cachedTimeframes"]["sameCanvas"] = plot.evaluate("node => window.originalPlot === node.querySelector('canvas')")

        def resize_viewport():
            for width in (1370, 1320, 1260, 1360, 1440):
                page.set_viewport_size({"width": width, "height": 900})
                page.wait_for_timeout(50)

        measure("viewportResize", resize_viewport)
        divider = page.get_by_role("separator", name="Resize analytics watchlist")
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

        toggle = page.locator(".workstation-sidebar-toggle")
        if toggle.count():
            box = toggle.bounding_box()
            x, y = box["x"] + 20, box["y"] + box["height"] / 2

            def toggle_sidebar():
                for _ in range(6):
                    page.mouse.click(x, y)
                    page.wait_for_timeout(100)

            measure("sidebarReversal", toggle_sidebar)
            toggle.click()
            page.screenshot(path=output / "analytics-expanded.png", animations="disabled")

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(site)
        expect(page.get_by_role("heading", name="Watchlist", exact=True)).to_be_visible()
        page.screenshot(path=output / "watchlist-mobile.png", animations="disabled")
        menu = page.get_by_role("button", name="Open navigation")
        if menu.count():
            menu.click()
            page.screenshot(path=output / "navigation-mobile.png", animations="disabled")
            page.keyboard.press("Escape")
        (output / "frames.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
        if menu.count():
            page.set_viewport_size({"width": 1440, "height": 900})
            capture_populated_workspaces(page, site, output)
        assert not errors
    finally:
        video = page.video
        context.close()
        if video:
            video.save_as(output / "interaction-walkthrough.webm")
