import json
import os
import re
from pathlib import Path

from playwright.sync_api import expect

DEFAULTS = ("1 Hour", "2 Hours", "4 Hours", "1 Day", "1 Week", "1 Month")


def chart_summary(page, label):
    return page.locator(".tv-price-chart").get_by_text(re.compile(rf"^{label}.*Bars$"))


def test_cached_chart_frame_continuity(page, site):
    from app.main import app

    baseline = os.getenv("TRADELY_MEASURE_BASELINE") == "1"
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    page.emulate_media(reduced_motion="no-preference")
    page.goto(site + "/analysis?instrument=crypto%3ABINANCE%3AETHUSDT")
    expect(chart_summary(page, "1 Day")).to_be_visible(timeout=15_000)
    plot = page.get_by_label("Price chart", exact=True)
    box = plot.bounding_box()
    # Populate precisely the same six datasets before measuring both builds.
    for label in DEFAULTS:
        page.get_by_role("tab", name=label, exact=True).click()
        expect(chart_summary(page, label)).to_be_visible(timeout=12_000)
    expect(plot.locator("canvas").first).to_be_visible()
    start_metrics = plot.evaluate("node => ({ ...node.dataset })")
    upstream = {key: value["requests"] for key, value in app.state.market_service.metrics()["providers"].items()}
    start_requests = len(requests)
    page.evaluate("""() => {
      const first = document.querySelector('[aria-label="Price chart"] canvas');
      const observed = window.chartProbe = {first, mounts: 0, unmounts: 0, blank: 0, last: 0, started: 0,
        frames: {}, latencies: [], cover: false, done: false};
      const observer = new MutationObserver((records) => {
        for (const row of records) {
          for (const node of row.removedNodes) {
            if (node.nodeType === 1 && (node.matches('[aria-label="Price chart"]') || node.querySelector('[aria-label="Price chart"]'))) observed.unmounts++;
          }
          for (const node of row.addedNodes) {
            if (node.nodeType === 1 && (node.matches('[aria-label="Price chart"]') || node.querySelector('[aria-label="Price chart"]'))) observed.mounts++;
          }
        }
      });
      observer.observe(document.body, {subtree:true, childList:true});
      function frame(now) {
        if (observed.done) { observer.disconnect(); return; }
        const chart = document.querySelector('.tv-price-chart');
        if (observed.last && !chart?.querySelector('[aria-label="Price chart"] canvas')) observed.blank += now - observed.last;
        observed.last = now;
        if (chart?.querySelector('.chart-transition-cover')) observed.cover = true;
        if (observed.target && [...(chart?.querySelectorAll('header span') || [])].some(
          node => node.textContent.startsWith(observed.target + ' ·') && node.textContent.endsWith('Bars'))) {
          observed.latencies.push(now - observed.started);
          observed.target = null;
        }
        requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    }""")
    for label in DEFAULTS:
        page.evaluate("label => {window.chartProbe.target=label; window.chartProbe.started=performance.now()}", label)
        page.get_by_role("tab", name=label, exact=True).click()
        expect(chart_summary(page, label)).to_be_visible(timeout=10_000)
        page.wait_for_function("() => window.chartProbe.target === null")
    end_metrics = plot.evaluate("node => ({ ...node.dataset })")
    result = page.evaluate("""() => {
      const {first, ...probe} = window.chartProbe;
      window.chartProbe.done = true;
      return {...probe, persistent_canvas: first === document.querySelector('[aria-label="Price chart"] canvas')};
    }""")
    result.update(dataset_requests=sum("/market/dataset" in url for url in requests[start_requests:]),
                  snapshot_requests=sum("/analytics/on-demand" in url for url in requests[start_requests:]),
                  external_requests={key: value["requests"] - upstream[key]
                                     for key, value in app.state.market_service.metrics()["providers"].items()},
                  series_replacements=int(end_metrics.get("seriesReplacements", 0))-int(start_metrics.get("seriesReplacements", 0)),
                  incremental_updates=int(end_metrics.get("incrementalUpdates", 0))-int(start_metrics.get("incrementalUpdates", 0)))
    cdp = page.context.new_cdp_session(page)
    result["js_heap_bytes"] = cdp.send("Runtime.getHeapUsage")["usedSize"]
    if output := os.getenv("TRADELY_BROWSER_VISUAL_OUTPUT"):
        (Path(output) / ("baseline-switch.json" if baseline else "revised-switch.json")).write_text(json.dumps(result), encoding="utf-8")
    if baseline:
        return
    assert plot.bounding_box()["height"] == box["height"]
    assert result["blank"] == 0 and result["mounts"] == result["unmounts"] == 0
    assert result["persistent_canvas"] and result["cover"]


def test_rapid_switch_and_failed_optional_request_retain_previous_chart(page, site):
    page.add_init_script("""(() => {
      const fetchNative = window.fetch;
      window.fetch = async (...args) => {
        const result = await fetchNative(...args);
        if (String(args[0]).includes('/analytics/on-demand/') && String(args[0]).endsWith('/4h')) {
          await new Promise(resolve => setTimeout(resolve, 700));
        }
        return result;
      };
    })();""")
    page.goto(site + "/analysis?instrument=crypto%3ABINANCE%3AETHUSDT")
    expect(chart_summary(page, "1 Day")).to_be_visible(timeout=15_000)
    plot = page.get_by_label("Price chart", exact=True)
    plot.evaluate("node => window.startCanvas = node.querySelector('canvas')")

    def on_demand(route):
        if route.request.url.endswith("/1m"):
            route.fulfill(status=503, json={"detail": "Optional interval unavailable"})
        else:
            route.continue_()

    page.route("**/api/analytics/on-demand/**", on_demand)
    page.get_by_role("tab", name="4 Hours", exact=True).click()
    expect(page.get_by_text("Preparing 4 Hours…", exact=True)).to_be_visible()
    expect(chart_summary(page, "1 Day")).to_be_visible()
    for label in ("1 Hour", "1 Month", "1 Week"):
        page.get_by_role("tab", name=label, exact=True).click()
    expect(chart_summary(page, "1 Week")).to_be_visible(timeout=15_000)
    assert plot.evaluate("node => window.startCanvas === node.querySelector('canvas')")
    page.get_by_role("combobox", name="Add interval").click()
    page.get_by_role("option", name="1 Minute", exact=True).click()
    expect(page.get_by_text("Optional interval unavailable", exact=False).first).to_be_visible(timeout=12_000)
    expect(chart_summary(page, "1 Week")).to_be_visible()
    assert plot.evaluate("node => window.startCanvas === node.querySelector('canvas')")


def test_saved_historical_viewport_survives_switch_and_wheel_interaction(page, site):
    page.add_init_script("""(() => {
      const key = 'tradely:analytics-view:v1';
      if (!sessionStorage.getItem(key)) sessionStorage.setItem(key, JSON.stringify({
        ranges: {'crypto:BINANCE:ETHUSDT\\u00001wk': {from: 20, to: 85, following:false}}
      }));
    })();""")
    page.emulate_media(reduced_motion="no-preference")
    page.goto(site + "/analysis?instrument=crypto%3ABINANCE%3AETHUSDT")
    expect(chart_summary(page, "1 Day")).to_be_visible(timeout=15_000)
    page.get_by_role("tab", name="1 Week", exact=True).click()
    expect(chart_summary(page, "1 Week")).to_be_visible(timeout=12_000)
    plot = page.get_by_label("Price chart", exact=True)
    plot.scroll_into_view_if_needed()
    box = plot.bounding_box()
    assert box
    chart_range = "() => JSON.parse(sessionStorage.getItem('tradely:analytics-view:v1')).ranges['crypto:BINANCE:ETHUSDT\\u00001wk']"
    expect(plot.locator(".chart-transition-cover")).to_have_count(0)
    assert page.evaluate(chart_range)["to"] == 85
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, -250)
    page.wait_for_function(f"({chart_range})().to !== 85")
    saved = page.evaluate(chart_range)
    assert saved["to"] < 200 and not saved["following"]
    page.get_by_role("tab", name="1 Day", exact=True).click()
    expect(chart_summary(page, "1 Day")).to_be_visible()
    page.get_by_role("tab", name="1 Week", exact=True).click()
    expect(chart_summary(page, "1 Week")).to_be_visible()
    expect(plot.locator(".chart-transition-cover")).to_have_count(0)
    assert abs(page.evaluate(chart_range)["to"] - saved["to"]) < .1


def test_instrument_switch_hides_previous_prices_and_keeps_chart_mounted(page, site):
    instrument = "crypto:BINANCE:BTCUSDT"
    assert page.request.post(site + "/api/watchlist", data={"instrument_id": instrument}).ok
    page.add_init_script("""(() => {
      const fetchNative = window.fetch;
      const held = new Promise(resolve => { window.releaseInstrument = resolve; });
      window.fetch = async (...args) => {
        const endpoint = decodeURIComponent(String(args[0]));
        if (endpoint.endsWith('/instruments/crypto:BINANCE:BTCUSDT') ||
            endpoint.includes('/analytics/on-demand/crypto:BINANCE:BTCUSDT/')) await held;
        return await fetchNative(...args);
      };
    })();""")
    page.goto(site + "/analysis?instrument=crypto%3ABINANCE%3AETHUSDT")
    expect(chart_summary(page, "1 Day")).to_be_visible(timeout=15_000)
    plot = page.get_by_label("Price chart", exact=True)
    plot.evaluate("node => { window.instrumentCanvas = node.querySelector('canvas'); }")
    legend = page.get_by_role("group", name="Candle and indicator values")
    expect(legend).to_contain_text("O ")
    rail = page.get_by_role("complementary", name="Analytics watchlist")
    rail.get_by_role("button", name="Open analysis for BTCUSDT").click()
    expect(page.get_by_role("heading", name="BTCUSDT", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="ETHUSDT", exact=True)).to_have_count(0)
    expect(page.get_by_text("Loading BTCUSDT · 1 Day", exact=True)).to_be_visible()
    expect(chart_summary(page, "1 Day")).to_have_count(0)
    expect(legend).to_have_text("")
    assert plot.evaluate("node => window.instrumentCanvas === node.querySelector('canvas')")
    page.evaluate("window.releaseInstrument()")
    expect(chart_summary(page, "1 Day")).to_be_visible(timeout=15_000)
    expect(legend).to_contain_text("O ")
    assert plot.evaluate("node => window.instrumentCanvas === node.querySelector('canvas')")


def test_watchlist_resize_and_drawer_preserve_chart_canvas(page, site):
    page.emulate_media(reduced_motion="no-preference")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(site + "/analysis?instrument=crypto%3ABINANCE%3AETHUSDT")
    expect(chart_summary(page, "1 Day")).to_be_visible(timeout=15_000)
    plot = page.get_by_label("Price chart", exact=True)
    plot.evaluate("node => { window.resizeCanvas = node.querySelector('canvas'); }")
    divider = page.get_by_role("separator", name="Resize analytics watchlist")
    divider.focus()
    divider.press("End")
    expect(divider).to_have_attribute("aria-valuenow", "400")
    divider.press("Home")
    expect(divider).to_have_attribute("aria-valuenow", "240")
    page.wait_for_function("document.querySelector('.tv-watchlist-rail').getBoundingClientRect().width === 240")
    initial = plot.bounding_box()
    handle = divider.bounding_box()
    assert initial and handle
    page.mouse.move(handle["x"] + 2, handle["y"] + 120)
    page.mouse.down()
    page.mouse.move(handle["x"] - 58, handle["y"] + 120, steps=8)
    page.mouse.up()
    expect(divider).to_have_attribute("aria-valuenow", "300")
    assert plot.bounding_box()["width"] < initial["width"]
    page.get_by_role("button", name="Collapse watchlist").click()
    page.get_by_role("button", name="Expand watchlist").click()
    expect(divider).to_have_attribute("aria-valuenow", "300")
    expect(chart_summary(page, "1 Day")).to_be_visible()
    assert plot.evaluate("node => window.resizeCanvas === node.querySelector('canvas')")

    page.set_viewport_size({"width": 390, "height": 844})
    opener = page.get_by_role("button", name="Watchlist", exact=True).filter(visible=True).first
    opener.press("Enter")
    drawer = page.get_by_role("dialog", name="Watchlist", exact=True)
    expect(drawer).to_be_visible()
    expect(drawer.get_by_role("button", name="Close Drawer")).to_be_focused()
    drawer.get_by_role("button", name="Close Drawer").press("Escape")
    expect(drawer).to_have_count(0)
    expect(opener).to_be_focused()
    assert plot.evaluate("node => window.resizeCanvas === node.querySelector('canvas')")
