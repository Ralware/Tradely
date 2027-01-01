"""Production UI with fixed article, analysis and market responses."""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect
from test_superview import BTC, VIEW, click_closed_candle, market_fixture


def fixtures(page):
    t = int(datetime.now(UTC).timestamp()) // 7200 * 7200 - 7200 * 8
    item = dict(
        event_id="abc",
        instrument_id=BTC,
        symbol="BTCUSDT",
        published_at=t,
        first_seen_at=t,
        calculated_at=t + 3600,
        latest_publication=t,
        category="Crypto",
        title="Example protocol upgrade",
        subtype="Protocol upgrade",
        direction="bullish",
        confidence=0.7,
        relevance=88,
        confirmation="reported",
        publishers=["Wire"],
        source_count=1,
        timestamp_quality="publisher",
        reaction=dict(
            status="complete",
            clock="elapsed",
            resolution="1m",
            source="fixture",
            metrics=dict(relative_volume=1.2, volume_unit="base", status="complete"),
            horizons=[
                dict(
                    minutes=60,
                    status="complete",
                    reference_price=100,
                    reference_at=t,
                    observed_at=t + 3600,
                    price=99,
                    elapsed_seconds=3600,
                    completeness=1,
                    direction="negative",
                    return_pct=-1,
                    adjusted_direction="unavailable",
                )
            ],
            chart=[
                dict(time=t + i * 60, open=100, high=102, low=98, close=99, volume=10)
                for i in range(-10, 10)
            ],
        ),
    )
    queries = []

    def send(route):
        query = parse_qs(urlsplit(route.request.url).query)
        queries.append(query)
        items = [] if "as_of" in query else [item]
        route.fulfill(json=dict(items=items, count=len(items), page=1, page_size=20))

    page.route("**/api/news/events?**", send)
    page.route("**/api/news/events/abc?**", lambda route: route.fulfill(json=item))
    page.route(
        "**/api/news/events/abc/similar?**",
        lambda route: route.fulfill(json=dict(items=[], count=0)),
    )
    return queries


def test_event_panel_mobile_and_keyboard(page, site):
    queries = fixtures(page)
    page.set_viewport_size({"width": 390, "height": 840})
    page.goto(site + "/news")
    page.get_by_role("button", name="Event Intelligence").click()
    page.get_by_role("combobox", name="Event category").select_option("Crypto")
    row = page.get_by_role("button", name="Example protocol upgrade")
    expect(row).to_be_visible()
    assert queries[-1]["category"] == ["Crypto"]
    row.press("Enter")
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("table", name="Observed movement")).to_be_visible()
    expect(dialog.locator(".event-price canvas").first).to_be_visible()
    assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth+1")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(row).to_be_focused()
    page.get_by_role("checkbox", name="Opposite reaction").check()
    expect(row).to_be_visible()
    assert queries[-1]["divergent"] == ["true"]
    page.get_by_role("button", name="Historical study").click()
    expect(page.get_by_text("At least five non-overlapping", exact=False)).to_be_visible(
        timeout=10000
    )
    page.get_by_label("Minimum coverage").select_option("0.95")
    expect(page.get_by_text("Effective n = 0", exact=False)).to_be_visible(timeout=10000)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_marker_replay_and_filters(page, site):
    market_fixture(page)
    queries = fixtures(page)
    page.goto(site + VIEW)
    section = page.get_by_role("region", name="SuperView", exact=True)
    chart = section.get_by_label("SuperView price and indicator chart")
    expect(chart.locator("canvas").first).to_be_visible()
    options = section.get_by_role("button", name="News options", exact=True)
    options.click()
    toggle = page.get_by_role("button", name="News Events", exact=True)
    toggle.click()
    page.keyboard.press("Escape")
    expect(toggle).to_be_hidden()
    marker = page.get_by_role("button", name="News event Example")
    marker.click(timeout=6000)
    card = page.get_by_label("Selected news events")
    expect(card).to_contain_text("Headline bullish")
    expect(card).to_contain_text("negative")
    card.get_by_role("button", name="Full event intelligence").click()
    expect(
        page.get_by_role("dialog").get_by_role("table", name="Observed movement")
    ).to_be_visible()
    page.keyboard.press("Escape")
    options.click()
    page.get_by_label("Marker relevance").select_option("80")
    expect(marker).to_be_visible()
    assert queries[-1]["min_relevance"] == ["80"]
    page.keyboard.press("Escape")
    section.get_by_role("button", name="Replay", exact=True).click()
    expect(marker).to_have_count(0)
    with page.expect_request("**/api/news/events?*as_of=*"):
        click_closed_candle(page, section, chart)
    expect(section.get_by_role("button", name="Instrument news", exact=True)).to_be_disabled()
    expect(marker).to_have_count(0)
    replay = section.get_by_label("Replay controls")
    cursor = float(queries[-1]["as_of"][0])
    for label, expected in (("Next candle", cursor + 7200), ("Previous candle", cursor)):
        with page.expect_response("**/api/news/events?*as_of=*"):
            replay.get_by_role("button", name=label).click()
        assert float(queries[-1]["as_of"][0]) == expected
        expect(marker).to_have_count(0)
    options.click()
    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed", "false")
    with page.expect_response("**/api/news/events?*as_of=*"):
        toggle.click()
    page.keyboard.press("Escape")
    expect(marker).to_have_count(0)
    section.get_by_role("button", name="Replay", exact=True).click()
    expect(marker).to_be_visible()
    assert "as_of" not in queries[-1]


def test_chart_news_button_geometry(page, site):
    import os
    from pathlib import Path

    market_fixture(page)
    fixtures(page)
    page.goto(site + VIEW)
    toolbar = page.locator(".sv-top")
    expect(page.locator(".research-canvas canvas").first).to_be_visible()
    options = toolbar.get_by_role("button", name="News options", exact=True)
    actions = toolbar.locator(".sv-actions button")
    boxes = actions.evaluate_all("buttons => buttons.map(b => b.getBoundingClientRect().toJSON())")
    assert len(boxes) >= 3
    assert all(b["width"] == b["height"] == 34 and b["y"] == boxes[0]["y"] for b in boxes)
    assert all(b["x"] - a["right"] >= 4 for a, b in zip(boxes, boxes[1:], strict=False))
    options.click()
    toggle = page.get_by_role("button", name="News Events", exact=True)
    label_color = toggle.evaluate("button => getComputedStyle(button).color")
    toggle.click()
    expect(toggle).to_have_css("color", label_color)
    assert (
        actions.evaluate_all("buttons => buttons.map(b => b.getBoundingClientRect().toJSON())")
        == boxes
    )
    page.keyboard.press("Escape")
    expect(options).to_be_focused()
    marker = page.get_by_role("button", name="News event Example")
    expect(marker).to_be_visible()
    assert marker.bounding_box()["width"] >= 24
    assert marker.locator("span").bounding_box()["width"] == 16
    assert marker.locator("svg").bounding_box()["width"] <= 11
    capture = os.getenv("TRADELY_TOOLBAR_CAPTURE")
    for width in (1920, 1440, 1280, 1200, 1024, 1023, 768, 481, 480, 390, 375, 360, 320):
        page.set_viewport_size({"width": width, "height": 760})
        if width < 1024:
            expect(toolbar.get_by_label("Chart tools", exact=True)).to_be_visible()
        if capture:
            page.mouse.move(50, 200)
            options.evaluate("button => button.blur()")
            toolbar.screenshot(path=str(Path(capture) / f"toolbar-{width}.png"))
            if width == 1440:
                page.screenshot(path=str(Path(capture) / "chart.png"))
            if width in (1440, 390):
                options.click()
                page.locator("#sv-event-filters").screenshot(
                    path=str(Path(capture) / f"options-{width}.png")
                )
                page.keyboard.press("Escape")
        expect(options).to_be_in_viewport()
        assert toolbar.evaluate("el=>el.scrollWidth<=el.clientWidth+1"), width


def test_overlay_follows_chart_without_replacing_data(page, site):
    from test_superview import chart_range, wheel_zoom

    counters, _, _ = market_fixture(page)
    fixtures(page)
    page.goto(site + VIEW)
    plot = page.locator(".research-canvas")
    expect(page.locator("[data-rise]")).to_be_visible()
    plot.evaluate("el => window.chartNode = el.querySelector('canvas')")
    initial = chart_range(plot)
    history = counters["history"]
    options = page.get_by_role("button", name="News options")
    marker = page.get_by_role("button", name="News event Example")
    for enabled in (True, False, True):
        options.click()
        page.get_by_role("button", name="News Events", exact=True).click()
        page.keyboard.press("Escape")
        expect(marker).to_have_count(int(enabled))
        assert chart_range(plot) == initial
    for resize in (False, True):
        before = marker.bounding_box()["x"]
        if resize:
            page.set_viewport_size({"width": 1120, "height": 760})
        else:
            wheel_zoom(page, plot)
        page.wait_for_function(
            """x => Math.abs(
            document.querySelector('.event-pin').getBoundingClientRect().x - x) > 1""",
            arg=before,
        )
        expect(marker).to_be_in_viewport()
    assert plot.evaluate("el => el.contains(window.chartNode)")
    assert counters["history"] == history
