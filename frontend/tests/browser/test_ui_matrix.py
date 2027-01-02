"""Production-bundle geometry checks and optional repeatable visual/performance evidence."""

import json
import os
from pathlib import Path

import pytest
from playwright.sync_api import expect
from test_superview import BTC, VIEW, market_fixture
from test_workstation_visual import FRAME_PROBE, capture_populated_workspaces

WIDTHS = (320, 360, 390, 480, 481, 768, 1024, 1280, 1440, 1920, 2560, 3440)
PAGES = {
    "watchlist": ("/analysis?instrument=" + BTC, ".instrument-view"),
    "superview": (VIEW, ".chart-stage canvas"),
    "screener": ("/screener", ".sc-feature"),
    "portfolio": ("/portfolio", "form"),
    "backtesting": ("/backtesting", "form"),
    "news": ("/news", ".news-controls"),
}
OUTPUT = os.getenv("TRADELY_UI_AUDIT")
GEOMETRY = """() => {
  const extra = e => e ? Math.max(0, e.scrollWidth - e.clientWidth) : 0;
  const header = document.querySelector('.sv-top');
  const footer = document.querySelector('.superview > footer');
  return { width:innerWidth, height:innerHeight, overflow:extra(document.documentElement),
    toolbar:extra(header), footer:extra(footer),
    buttons:header ? [...header.children].filter(e => e.clientWidth).map(e => [
      e.className || e.ariaLabel, Math.round(e.getBoundingClientRect().x),e.clientWidth,e.clientHeight]) : [],
    edges:[...document.querySelectorAll('main input, main button, main select')].filter(e =>
      e.clientWidth && e.getBoundingClientRect().right>innerWidth+1 &&
      !e.closest('[inert], [hidden], table, footer, .sv-top')).slice(0,6).map(e=>e.ariaLabel || e.textContent.slice(0,25)),
    dom:document.querySelectorAll('*').length};
}"""


REACT_PROBE = """window.commits=0;
      window.__REACT_DEVTOOLS_GLOBAL_HOOK__ = {supportsFiber:true, inject(){return 1},
        onCommitFiberRoot(){window.commits++}, onCommitFiberUnmount(){}, onPostCommitFiberRoot(){}};
"""


def record_table_scroll(page, table):
    table.evaluate("el => el.scrollIntoView({block:'end'})")
    page.wait_for_timeout(250)
    page.evaluate(FRAME_PROBE)
    result = table.evaluate("""async el => {
      const next = () => new Promise(requestAnimationFrame)
      const count = () => el.querySelectorAll('tbody button').length
      const before = window.commits
      let maxRows = count()
      for (let i = 1; i <= 120; i++) {
        el.scrollTop = 4 * i
        await next()
        maxRows = Math.max(maxRows, count())
      }
      await next()
      return {...window.stopMotionProbe(), commits:window.commits - before, maxRows, top:el.scrollTop}
    }""")
    assert result["top"] == 480 and result["maxRows"] <= 24
    (Path(OUTPUT) / "table-profile.json").write_text(json.dumps(result, indent=2))


@pytest.mark.parametrize("workspace", PAGES)
def test_responsive_workspaces(page, site, workspace):
    route, selector = PAGES[workspace]
    if workspace == "screener" and OUTPUT:
        page.add_init_script(REACT_PROBE)
    if workspace == "superview":
        market_fixture(page)
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(site + route)
    expect(page.locator(selector).first).to_be_visible(timeout=15000)
    if workspace == "watchlist":
        expect(page.locator(".overview-series canvas").first).to_be_visible(timeout=15000)
    if workspace == "superview":
        expect(page.get_by_label("Data freshness")).to_have_text("Live", timeout=15000)
    if workspace == "screener":
        page.get_by_label("Universe", exact=True).select_option("Market crypto")
        page.get_by_role("button", name="Scan", exact=True).click()
        expect(page.locator(".sc-coverage")).to_contain_text("scanned successfully")
        expect(page.get_by_role("button", name="Scan", exact=True)).to_be_visible(timeout=20000)
        page.get_by_label("Show results").select_option("All instruments")
    samples = []
    widths = WIDTHS
    if workspace == "superview":
        widths = sorted((*WIDTHS, 374, 375, 540, 541, 639, 640, 641, 767, 769, 1199, 1200, 1279))
    for width in widths:
        height = 640 if width <= 481 else 820 if width <= 1280 else 950
        page.set_viewport_size({"width": width, "height": height})
        page.evaluate(
            "new Promise(done => requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true)))))"
        )
        samples.append(page.evaluate(GEOMETRY))
        if OUTPUT and width in (320, 481, 1440):
            page.screenshot(
                path=Path(OUTPUT) / f"{workspace}-{width}.png",
                full_page=True,
                animations="disabled",
            )
    if OUTPUT:
        (Path(OUTPUT) / (workspace + ".json")).write_text(json.dumps(samples, indent=2))
    assert not [
        (x["width"], x["overflow"], x["toolbar"], x["footer"])
        for x in samples
        if x["overflow"] or x["toolbar"] > 1 or x["footer"] > 1
    ]
    if workspace == "superview":
        for sample in samples:
            heights = [item[3] for item in sample["buttons"]]
            assert min(heights) >= 28 and max(heights) <= 38
        page.set_viewport_size({"width": 481, "height": 420})
        expect(page.get_by_label("Chart date range", exact=True)).to_be_visible()
        page.get_by_label("Chart date range", exact=True).select_option("30")
        expect(page.locator(".sv-clock .market-status")).to_be_in_viewport()
        page.get_by_role("button", name="Chart tools", exact=True).click()
        expect(page.get_by_role("button", name="Indicators", exact=True)).to_be_in_viewport()
        page.keyboard.press("Escape")
    if workspace == "screener":
        table = page.locator(".sc-grid")
        expect(table.locator("tbody button").first).to_be_visible()
        assert table.locator("tbody button").count() <= 24
        if OUTPUT:
            record_table_scroll(page, table)
        table.evaluate("el=>{el.scrollIntoView({block:'end'});el.scrollTop=el.scrollHeight}")
        expect(table.locator("tbody tr").last.locator("button")).to_be_visible()
        expect(table.locator("tbody button").last).to_be_in_viewport()
        assert table.locator("tbody button").count() <= 24


@pytest.mark.skipif(not OUTPUT, reason="Opt-in production profiling and image capture")
def test_record_ui_metrics(page, site):
    output = Path(OUTPUT)
    page.set_viewport_size({"width": 1600, "height": 900})
    page.emulate_media(reduced_motion="no-preference")
    page.add_init_script(
        REACT_PROBE
        + """      window.chartChanges=0;
      const Native=window.ResizeObserver;
      window.ResizeObserver=class extends Native {constructor(fn){super((entries,o)=>{
        if(entries.some(e=>e.target.closest('.chart-stage')))window.chartChanges++;
        fn(entries,o)})}};"""
    )
    counts, _, _ = market_fixture(page)
    page.goto(site + VIEW)
    expect(page.get_by_label("Data freshness")).to_have_text("Live", timeout=15000)
    page.wait_for_timeout(800)
    cdp = page.context.new_cdp_session(page)
    cdp.send("Performance.enable")
    cdp.send("LayerTree.enable")
    events = []
    cdp.on("Tracing.dataCollected", lambda payload: events.extend(payload["value"]))
    cdp.send(
        "Tracing.start",
        {"categories": "devtools.timeline,blink.user_timing", "transferMode": "ReportEvents"},
    )
    cdp.send("HeapProfiler.collectGarbage")
    layers = []
    cdp.on(
        "LayerTree.layerTreeDidChange", lambda event: layers.append(len(event.get("layers", [])))
    )
    page.evaluate("window.canvas=document.querySelector('.chart-stage canvas')")

    def read():
        metrics = {m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}
        return {
            **{
                k: metrics[k]
                for k in (
                    "LayoutCount",
                    "RecalcStyleCount",
                    "LayoutDuration",
                    "RecalcStyleDuration",
                    "TaskDuration",
                    "JSHeapUsedSize",
                    "JSEventListeners",
                    "Nodes",
                )
            },
            **page.evaluate(
                "({commits:window.commits, resizes:window.chartChanges, dom:document.querySelectorAll('*').length})"
            ),
            "history": counts["history"],
        }

    results = []
    for pause in (340, 340, 90):
        before = read()
        page.evaluate(FRAME_PROBE)
        page.evaluate(
            """async duration => {
          const toggle=document.querySelector('.sv-utilities [aria-label=Watchlist]');
          for(let n=0;n<6;n++){toggle.click(); await new Promise(r=>setTimeout(r,duration))}
        }""",
            pause,
        )
        page.wait_for_timeout(300)
        result = page.evaluate("window.stopMotionProbe()")
        result.update(
            before=before,
            after=read(),
            interval=pause,
            sameCanvas=page.evaluate(
                "window.canvas===document.querySelector('.chart-stage canvas')"
            ),
            maxLayers=max(layers, default=0),
        )
        results.append(result)
    complete = []
    cdp.on("Tracing.tracingComplete", lambda _: complete.append(True))
    cdp.send("Tracing.end")
    for _ in range(60):
        if complete:
            break
        page.wait_for_timeout(50)
    assert complete
    cdp.send("HeapProfiler.collectGarbage")
    trace = {
        key: sum(1 for e in events if e["name"] == key and e["ph"] == "X")
        for key in ("Paint", "Layout", "UpdateLayerTree", "Layerize", "PrePaint", "CompositeLayers")
    }
    trace["afterGC"] = read()
    (output / "trace.json").write_text(json.dumps(trace, indent=2))
    (output / "profile.json").write_text(json.dumps(results, indent=2))
    assert all(r["sameCanvas"] and r["before"]["history"] == r["after"]["history"] for r in results)
    cdp.detach()


@pytest.mark.skipif(not OUTPUT, reason="Opt-in populated captures")
def test_record_populated(page, site):
    capture_populated_workspaces(page, site, Path(OUTPUT))


def test_chart_fullscreen_and_zoom(page, site):
    market_fixture(page)
    page.goto(site + VIEW)
    expect(page.get_by_label("Data freshness")).to_have_text("Live", timeout=15000)
    page.evaluate("window.chartNode=document.querySelector('.research-canvas canvas')")
    page.get_by_role("button", name="Fullscreen", exact=True).click()
    exit_button = page.get_by_role("button", name="Exit fullscreen", exact=True)
    expect(exit_button).to_be_visible()
    assert page.evaluate("!!document.fullscreenElement")
    exit_button.click()
    cdp = page.context.new_cdp_session(page)
    page.wait_for_function("!document.fullscreenElement")
    # Model desktop zoom by holding physical pixels constant as CSS viewport and DPR change.
    for factor in (1.25, 1.5, 2, 1):
        width, height = round(1440 / factor), round(900 / factor)
        cdp.send(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": width,
                "height": height,
                "deviceScaleFactor": factor,
                "mobile": False,
            },
        )
        page.wait_for_function(
            "size => innerWidth === size[0] && devicePixelRatio === size[1]", arg=[width, factor]
        )
        expect(page.locator(".sv-clock .market-status")).to_be_in_viewport()
        assert page.evaluate(
            "!!window.chartNode && window.chartNode===document.querySelector('.research-canvas canvas')"
        )
        assert not page.evaluate(GEOMETRY)["overflow"]
    cdp.send("Emulation.clearDeviceMetricsOverride")
    cdp.detach()


def test_news_loading_failure_and_recovery(page, site):
    pending = []
    page.route("**/api/news?**", lambda route: pending.append(route))
    with page.expect_request("**/api/news?**"):
        page.goto(site + "/news")
    expect(page.get_by_text("Loading news…", exact=True)).to_be_visible()
    controls = page.locator(".news-controls")
    box = controls.bounding_box()
    if OUTPUT:
        page.screenshot(path=Path(OUTPUT) / "news-loading.png", animations="disabled")
    assert pending
    pending.pop().fulfill(status=503, json={"detail": "Headline provider unavailable"})
    retry = page.get_by_role("button", name="Retry", exact=True)
    expect(retry).to_be_visible(timeout=15000)
    if OUTPUT:
        page.screenshot(path=Path(OUTPUT) / "news-error.png", animations="disabled")
    page.unroute("**/api/news?**")
    page.route(
        "**/api/news?**",
        lambda route: route.fulfill(
            json={
                "items": [],
                "count": 0,
                "page": 1,
                "page_size": 20,
                "stale": False,
            }
        ),
    )
    retry.click()
    expect(page.get_by_text("No matching headlines", exact=True)).to_be_visible()
    assert abs(controls.bounding_box()["height"] - box["height"]) <= 2


def test_keyboard_picker_and_scrollbars(page, site):
    page.add_init_script("""const supported = CSS.supports.bind(CSS);
       CSS.supports = (...args) => args[0] === 'appearance: base-select' ? false : supported(...args);""")
    page.goto(site + "/screener")
    # The fallback list is built from the underlying select when it opens.
    expect(page.locator('.sc-universe select option[value="Market crypto"]')).to_have_count(1)
    choice = page.get_by_role("combobox", name="Universe", exact=True)
    choice.press("Enter")
    popup = page.get_by_role("listbox", name="Universe")
    expect(popup).to_have_css("background-color", "rgb(10, 10, 10)")
    # Firefox's headless profile forces scrollbar-width to none even for explicit thin rules.
    thin = page.evaluate("""() => {
      const probe = document.body.appendChild(document.createElement('div'))
      probe.style.scrollbarWidth = 'thin'
      const width = getComputedStyle(probe).scrollbarWidth
      probe.remove()
      return width
    }""")
    expect(popup).to_have_css("scrollbar-width", thin)
    expect(popup).to_have_css("overflow-y", "auto")
    option = popup.get_by_role("option", name="Market crypto", exact=True)
    option.hover()
    expect(option).to_be_in_viewport()
    if OUTPUT:
        page.screenshot(path=Path(OUTPUT) / "universe.png", animations="disabled")
    last = popup.get_by_role("option").last
    last.scroll_into_view_if_needed()
    expect(last).to_be_in_viewport()
    assert popup.evaluate("el => el.scrollTop > 0")
    page.keyboard.press("Escape")
    expect(popup).to_have_count(0)
    expect(choice).to_be_focused()


@pytest.mark.parametrize(
    "state, market, freshness, label",
    [
        ("stale", "24/7", "stale", "Stale or delayed data"),
        ("closed", "closed", "live", "Market closed"),
    ],
)
def test_inactive_market_status(page, site, state, market, freshness, label):
    _, feed, _ = market_fixture(page)
    feed.update(market_status=market, freshness=freshness)
    page.emulate_media(reduced_motion="no-preference")
    page.goto(site + VIEW)
    for area in (".chart-stage", ".sv-clock"):
        dot = page.locator(area + " .market-status")
        expect(dot).to_have_attribute("data-state", state, timeout=15000)
        expect(dot).to_have_attribute("aria-label", label)
        expect(dot).to_have_css("animation-name", "none")
        expect(dot).not_to_have_css("background-color", "rgb(8, 153, 129)")
    if OUTPUT:
        page.screenshot(path=Path(OUTPUT) / f"status-{state}.png", animations="disabled")


@pytest.mark.skipif(not OUTPUT, reason="Opt-in tab zoom check requires full Chromium")
def test_desktop_zoom(tmp_path, site, playwright_driver):
    """Exercise Chromium tab zoom in a disposable profile with a local, permission-free extension."""
    output = Path(OUTPUT)
    ext = tmp_path / "zoom"
    ext.mkdir()
    (ext / "manifest.json").write_text(
        json.dumps(
            {
                "manifest_version": 3,
                "version": "1.0",
                "name": "Tradely zoom check",
                "background": {"service_worker": "worker.js"},
            }
        )
    )
    (ext / "worker.js").write_text("chrome.runtime.onInstalled.addListener(()=>{});")
    rows, errors = [], []
    with playwright_driver.chromium.launch_persistent_context(
        str(tmp_path / "user"),
        channel="chromium",
        headless=True,
        args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}"],
        viewport={"width": 1440, "height": 900},
    ) as ctx:
        worker = (
            ctx.service_workers[0]
            if ctx.service_workers
            else ctx.wait_for_event("serviceworker", timeout=12000)
        )
        page = ctx.pages[0]
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda e: errors.append(e.text) if e.type == "error" else None)
        market_fixture(page)
        for name, (route, selector) in PAGES.items():
            page.goto(site + route)
            expect(page.locator(selector).first).to_be_visible(timeout=15000)
            if name == "superview":
                expect(page.get_by_label("Data freshness")).to_have_text("Live", timeout=15000)
                page.evaluate("window.canvas=document.querySelector('.research-canvas canvas')")
            for zoom in [0.8, 1.25, 1.5, 2, 1]:
                actual = worker.evaluate(
                    """async zoom=>{
                   const [tab] = await chrome.tabs.query({active:true,currentWindow:true});
                   await chrome.tabs.setZoom(tab.id, zoom);
                   return chrome.tabs.getZoom(tab.id)
                }""",
                    zoom,
                )
                page.wait_for_timeout(250)
                item = page.evaluate(GEOMETRY)
                item.update(name=name, zoom=actual, dpr=page.evaluate("devicePixelRatio"))
                assert actual == pytest.approx(zoom)
                rows.append(item)
                if name == "superview":
                    assert page.evaluate(
                        "!!window.canvas && window.canvas===document.querySelector('.research-canvas canvas')"
                    )
    (output / "zoom.json").write_text(json.dumps(dict(rows=rows, errors=errors), indent=2))
    assert not errors, errors
    assert all(
        abs(1440 / r["zoom"] - r["width"]) <= 1
        and not r["overflow"]
        and not r["toolbar"]
        and not r["footer"]
        for r in rows
    )


def test_timeframe_picker_opens_in_chart_theme(page, site):
    market_fixture(page)
    page.set_viewport_size({"width": 611, "height": 980})
    page.goto(site + VIEW)
    expect(page.get_by_label("Data freshness")).to_have_text("Live", timeout=15000)
    choice = page.get_by_role("combobox", name="More timeframes")
    if choice.evaluate("el => el.tagName === 'SELECT'"):
        expect(choice).to_have_css("appearance", "base-select")
    choice.click()
    current = page.get_by_role("option", name="2H", exact=True)
    expect(current).to_have_css("background-color", "rgb(28, 28, 28)")
    next_option = page.get_by_role("option", name="4H", exact=True)
    next_option.hover()
    expect(next_option).to_have_css("background-color", "rgb(23, 23, 23)")
    next_option.click()
    expect(page.locator(".sv-top [aria-label=Timeframe] select")).to_have_value("4h")
    expect(choice).to_be_enabled()
    choice.click()
    expect(page.get_by_role("option", name="4H", exact=True)).to_be_in_viewport()
    if OUTPUT:
        page.screenshot(path=Path(OUTPUT) / "timeframes.png", animations="disabled")
    page.keyboard.press("Escape")
    expect(choice).to_be_focused()
    chart_type = page.get_by_role("combobox", name="Chart type", exact=True)
    chart_type.click()
    expect(page.get_by_role("option", name="Candlestick", exact=True)).to_be_in_viewport()
    if OUTPUT:
        page.screenshot(path=Path(OUTPUT) / "chart-type.png", animations="disabled")
    page.keyboard.press("Escape")


def test_open_picker_receives_late_catalogue(page, site):
    page.add_init_script(
        "const supported = CSS.supports.bind(CSS); CSS.supports = (...args) => args[0] === 'appearance: base-select' ? false : supported(...args)"
    )
    pending = []
    pattern = "**/api/screener/catalogue?*"
    page.route(pattern, lambda route: pending.append(route), times=1)
    with page.expect_request(pattern):
        page.goto(site + "/screener")
    choice = page.get_by_role("combobox", name="Universe", exact=True)
    choice.press("Enter")
    popup = page.get_by_role("listbox", name="Universe")
    expect(popup).to_be_visible()
    pending[0].continue_()
    expect(popup.get_by_role("option", name="Market crypto", exact=True)).to_be_visible()
