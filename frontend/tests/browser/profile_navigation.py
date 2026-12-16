"""Manual Chromium benchmark. Pass this module explicitly to pytest with -s."""
from collections import Counter
from time import perf_counter

from playwright.sync_api import expect
from test_superview import VIEW, market_fixture


def test_cached_navigation(page, site):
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
        if (!document.querySelector('.research-readout')?.textContent.includes('O ')
            || !document.querySelector('canvas')) return
        observer.disconnect()
        requestAnimationFrame(() => { window.ready = performance.now() - start })
      })
      observer.observe(document.body, {subtree:true, childList:true, characterData:true})
    }, true)
    """)
    page.goto(site + VIEW)
    expect(page.locator(".research-readout")).to_contain_text("O ", timeout=15000)
    nav = page.get_by_role("navigation", name="Main navigation")
    captured = polls["history"]
    cdp.send("Profiler.enable")
    for i in range(13):
        nav.get_by_role("link", name="News").click()
        expect(page.get_by_role("heading", name="News", exact=True)).to_be_visible()
        if i == 10:
            cdp.send("Profiler.start")
        reads = page.evaluate("reads")
        start = perf_counter()
        nav.get_by_role("link", name="SuperView").click()
        expect(page.locator(".research-readout")).to_contain_text("O ")
        elapsed = (perf_counter() - start) * 1000
        page.wait_for_function("window.ready > 0")
        ready, count = page.evaluate("[ready, reads]")
        cdp.send("HeapProfiler.collectGarbage")
        heap = cdp.send("Runtime.getHeapUsage")["usedSize"] / 1048576
        print("RETURN", round(elapsed), round(ready), round(heap, 2), count - reads)
        assert polls["history"] == captured
    profile = cdp.send("Profiler.stop")["profile"]
    hits = Counter()
    for node in profile["nodes"]:
        frame = node["callFrame"]
        if "/assets/" in frame["url"]:
            hits[frame["url"].split("/")[-1],frame["functionName"],frame["lineNumber"],frame["columnNumber"]] += node["hitCount"]
    print("SELF", hits.most_common(15))
