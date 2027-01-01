"""Manual Chromium benchmark. Pass this module explicitly to pytest with -s."""
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

from playwright.sync_api import expect
from test_superview import VIEW, market_fixture


def test_cached_navigation(page, site):
    page.emulate_media(reduced_motion="no-preference")
    polls, _, _ = market_fixture(page, count=10_000)
    cdp = page.context.new_cdp_session(page)
    cdp.send("Performance.enable")
    page.add_init_script("""
    window.reads = 0
    const get = IDBObjectStore.prototype.get
    IDBObjectStore.prototype.get = function(...args) { reads++; return get.apply(this, args) }
    document.addEventListener('click', event => {
      if (!event.target.closest('a[href*="superview"]')) return
      const start = performance.now()
      window.ready = 0
      const observer = new MutationObserver(() => {
        if (!document.querySelector('[aria-label="Chart readout"]')?.textContent.includes('O ')
            || !document.querySelector('canvas')) return
        observer.disconnect()
        requestAnimationFrame(() => { window.ready = performance.now() - start })
      })
      observer.observe(document.body, {subtree:true, childList:true, characterData:true})
    }, true)
    """)
    page.goto(site + VIEW)
    expect(page.get_by_label("Chart readout")).to_contain_text("O ", timeout=15000)
    if folder := os.environ.get("TRADELY_PROFILE_OUTPUT"):
        output = Path(folder)
        output.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=output / "superview-populated.png")
    # Sample actual frame gaps during the same chart gesture on both builds.
    page.evaluate("""() => {
      window.gaps = [];
      let prior;
      window.frame = requestAnimationFrame(function measure(now) {
        if (prior) gaps.push(now - prior);
        prior = now;
        window.frame = requestAnimationFrame(measure);
      });
    }""")
    page.mouse.move(160, 230)
    page.mouse.move(1080, 350, steps=90)
    page.mouse.move(160, 230, steps=90)
    gaps = page.evaluate("() => { cancelAnimationFrame(window.frame); return gaps }")
    print("FRAME_GAPS_MS", gaps)
    nav = page.get_by_role("navigation", name="Main", exact=True)
    captured = polls["history"]
    cdp.send("Profiler.enable")
    cdp.send("Profiler.start")
    for i in range(int(os.environ.get("TRADELY_PROFILE_ROUNDS", "13"))):
        page.get_by_role("button", name="Workspaces").click()
        page.get_by_role("navigation", name="Workspaces").get_by_role("link", name="News").click()
        expect(page.get_by_role("heading", name="News", exact=True)).to_be_visible()
        reads = page.evaluate("reads")
        start = perf_counter()
        nav.get_by_role("link", name="SuperView").click()
        expect(page.get_by_label("Chart readout")).to_contain_text("O ")
        elapsed = (perf_counter() - start) * 1000
        # Playwright's string predicate uses eval, which production CSP forbids.
        deadline = perf_counter() + 10
        while not page.evaluate("window.ready > 0"):
            assert perf_counter() < deadline, "Chart did not publish its first painted readout"
            page.wait_for_timeout(16)
        ready, count = page.evaluate("[ready, reads]")
        cdp.send("HeapProfiler.collectGarbage")
        heap = cdp.send("Runtime.getHeapUsage")["usedSize"] / 1048576
        print("RETURN", round(elapsed), round(ready), round(heap, 2), count - reads)
        assert polls["history"] == captured
    print("HISTORY_REQUESTS", captured, polls["history"])
    profile = cdp.send("Profiler.stop")["profile"]
    hits = Counter()
    for node in profile["nodes"]:
        frame = node["callFrame"]
        if "/assets/" in frame["url"]:
            hits[frame["url"].split("/")[-1],frame["functionName"],frame["lineNumber"],frame["columnNumber"]] += node["hitCount"]
    print("SELF", hits.most_common(15))
