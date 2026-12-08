import json
import os
import re
from pathlib import Path

from playwright.sync_api import expect


def test_wave_matches_ready_count_and_respects_animation_lifecycle(page, site):
    state = {"total": 6, "ready": 2, "running": 1, "pending": 3, "failed": 0, "rate_limited": 0, "enabled": True}

    def response(route):
        route.fulfill(json={"progress": state, "required": [], "series": [], "database_bytes": 4096,
                            "watchlist_count": 1, "metrics": {"providers": {}, "candles": {}},
                            "stream": {"connections": 1}})

    page.emulate_media(reduced_motion="no-preference")
    page.route("**/api/market/synchronization*", response)
    page.goto(site + "/analysis?instrument=crypto%3ABINANCE%3ABTCUSDT")
    # Complete the initial chart and technical layout before bringing the
    # footer into view. Later scrolls intentionally exercise the observer.
    expect(page.locator(".tv-price-chart").get_by_text(re.compile(r"^1 Day.*Bars$"))).to_be_visible(timeout=15_000)
    region = page.get_by_role("region", name="Market sync")
    wave = region.get_by_role("progressbar")
    fill = wave.get_by_test_id("sync-wave-fill")
    expect(wave).to_have_attribute("aria-valuenow", "33.33")
    # The footer is initially off-screen and pauses even while reporting progress.
    expect(fill).to_have_attribute("data-active", "false")
    region.scroll_into_view_if_needed()
    expect(fill).to_have_attribute("data-active", "true")
    svg = fill.locator("svg")
    def moving():
        return svg.evaluate("""async node => {
          const animation = node.getAnimations()[0];
          animation.currentTime = 430;
          const first = new DOMMatrixReadOnly(getComputedStyle(node).transform).m41;
          await new Promise(resolve => setTimeout(resolve, 180));
          return new DOMMatrixReadOnly(getComputedStyle(node).transform).m41 - first;
        }""")
    assert moving() > 0.6
    expect(fill.locator("path")).to_have_attribute("stroke", "currentColor")
    expect(fill).to_have_css("color", "rgb(255, 255, 255)")
    assert abs(float(fill.evaluate("node => parseFloat(node.style.width)")) - 100/3) < .01
    assert 32 <= region.bounding_box()["height"] <= 44
    assert wave.evaluate("node => getComputedStyle(node, '::before').backgroundColor") == "rgb(41, 44, 48)"
    if output := os.environ.get("TRADELY_BROWSER_VISUAL_OUTPUT"):
        region.screenshot(path=Path(output) / "sync-wave.png")
        # Sample only the rendered waveform and its CSS. Chart rendering, API
        # polling and React hydration would otherwise dominate the measurement.
        styles = page.evaluate("Array.from(document.styleSheets).flatMap(s => Array.from(s.cssRules))"
                               ".filter(rule => rule.cssText.includes('wave-') ||"
                               "['.absolute','.relative','.inset-y-0','.overflow-hidden'].includes(rule.selectorText))"
                               ".map(rule => rule.cssText).join('\\n')")
        markup = wave.evaluate("node => node.outerHTML")
        sample_context = page.context.browser.new_context(reduced_motion="no-preference")
        sample = sample_context.new_page()
        sample.set_content(f"<style>{styles}</style>{markup}")
        requests = []
        sample.on("request", lambda request: requests.append(request.url))
        cdp = sample_context.new_cdp_session(sample)
        cdp.send("Performance.enable")

        def sample_task_seconds():
            def duration():
                return next(metric["value"] for metric in cdp.send("Performance.getMetrics")["metrics"]
                            if metric["name"] == "TaskDuration")

            start = duration()
            sample.wait_for_timeout(2200)
            return round(duration() - start, 4)

        active_sample = sample_task_seconds()
        sample.emulate_media(reduced_motion="reduce")
        reduced_sample = sample_task_seconds()
        sample_context.close()
        assert not requests
        (Path(output) / "sync-renderer-performance.json").write_text(json.dumps({
            "sample_seconds": 2.2, "animated_renderer_task_seconds": active_sample,
            "reduced_motion_renderer_task_seconds": reduced_sample,
        }), encoding="utf-8")

    page.emulate_media(reduced_motion="reduce")
    expect(fill.locator("svg")).to_have_css("animation-name", "none")
    page.emulate_media(reduced_motion="no-preference")
    page.evaluate("Object.defineProperty(document,'hidden',{value:true, configurable:true}); document.dispatchEvent(new Event('visibilitychange')); ")
    expect(fill).to_have_attribute("data-active", "false")
    page.evaluate("delete document.hidden; document.dispatchEvent(new Event('visibilitychange')); ")
    expect(fill).to_have_attribute("data-active", "true")

    state.update(rate_limited=1, running=0, failed=1, pending=2)
    region.get_by_role("button", name="Market sync", exact=False).click()
    expect(region.get_by_text("Rate limited", exact=True)).to_be_visible()
    expect(wave).to_have_attribute("aria-valuenow", "33.33")
    expect(fill).to_have_attribute("data-active", "false")
    expect(region.get_by_role("button", name="Retry failed series")).to_be_visible()

    state.update(ready=6, rate_limited=0, failed=0, pending=0)
    region.get_by_role("button", name="Market sync", exact=False).click()
    expect(wave).to_have_attribute("aria-valuenow", "100")
    expect(fill).to_have_attribute("data-active", "true")
    expect(region.get_by_text("Ready", exact=True)).to_be_visible()
    assert fill.evaluate("node => node.style.width") == "100%"
    assert moving() > 0.6
    if output:
        region.screenshot(path=Path(output) / "sync-wave-complete.png")
    page.emulate_media(reduced_motion="reduce")
    expect(svg).to_have_css("animation-name", "none")
    assert svg.is_visible()
