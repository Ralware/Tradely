"""Browser checks against the production bundle, with local article fixtures."""

from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect
from test_superview import BTC, VIEW, market_fixture


def neutral_focus(field):
    field.focus()
    expect(field).to_be_focused()
    popup = field.evaluate("el => !!el.closest('dialog, [popover]')")
    expect(field).to_have_css("outline-color", "rgb(255, 255, 255)" if popup else "rgb(163, 163, 163)")
    expect(field).to_have_css("outline-width", "2px" if popup else "1px")
    expect(field).to_have_css("outline-offset", "-1px")
    expect(field).to_have_css("box-shadow", "none")


@pytest.mark.parametrize("width", [390, 768, 1440])
def test_watchlist_and_world_feed(page, site, width):
    market_fixture(page)
    page.set_viewport_size({"width": width, "height": 820})
    page.goto(site + "/analysis?instrument=" + BTC)
    if width < 1024:
        page.get_by_role("button", name="Watchlist", exact=True).click()
    page.get_by_role("button", name="Filter watchlist").click()
    neutral_focus(page.get_by_label("Filter symbols"))
    selected = page.locator(".quote-list:visible [aria-current=true]").first
    expect(selected).to_be_visible()
    expect(selected).to_have_css("outline-style", "none")
    expect(selected.locator("..")).to_have_css("border-bottom-width", "1px")
    page.keyboard.press("Tab")
    selected.focus()
    expect(selected).to_have_css("outline-color", "rgb(255, 255, 255)" if width < 1024 else "rgb(163, 163, 163)")

    queries = []

    def respond(route):
        params = parse_qs(urlsplit(route.request.url).query)
        queries.append(params)
        items = (
            [
                dict(
                    id="1",
                    title="Parliament approves election timetable",
                    publisher="Example",
                    categories=["Politics"],
                    evidence=["official statement"],
                    providers=["GDELT"],
                    related_symbols=[],
                    article_url="https://example.org/story",
                    published_at=None,
                )
            ]
            if params.get("scope") == ["politics"]
            else []
        )
        route.fulfill(json=dict(items=items, count=len(items), refresh_status="ok"))

    page.route("**/api/news?**", respond)
    page.goto(site + "/news")
    search = page.get_by_label("Search supported instruments")
    before = search.bounding_box()
    neutral_focus(search)
    assert search.bounding_box() == before
    page.get_by_role("combobox", name="Feed", exact=True).select_option("politics")
    expect(page.get_by_text("Parliament approves election timetable")).to_be_visible()
    assert "date_from" not in queries[-1] and "instrument_id" not in queries[-1]
    expect(page.get_by_text("official statement", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="GDELT Project")).to_have_attribute(
        "href", "https://www.gdeltproject.org/"
    )
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto(site + VIEW)
    page.get_by_role("button", name="BTCUSDT", exact=True).click()
    neutral_focus(page.get_by_role("dialog", name="Symbol search").get_by_role("combobox"))


def test_default_grid_search_sort_and_source(page, site):
    observed = []
    def respond(route):
        observed.append(parse_qs(urlsplit(route.request.url).query))
        items = [
            dict(id=str(i), title=f"Parliament votes on bill {i}", publisher="Example",
                 categories=["Politics"], countries=["Kenya"], related_symbols=[],
                 article_url=f"https://example.org/{i}", published_at=None,
                 thumbnail_url="https://127.0.0.1/private",
                 provider_seen_at="2026-02-02T11:12:00Z")
            for i in range(18)
        ]
        route.fulfill(json=dict(items=items, count=len(items), locations=["Kenya"], publishers=["Example"]))

    page.route("**/api/news?**", respond)
    page.route("**/api/news/search?**", lambda r: r.fulfill(json={"items": []}))
    page.goto(site + "/news")
    cards = page.locator(".news-card")
    expect(cards).to_have_count(18)
    assert observed[0]["scope"] == ["all"] and observed[0]["sort"] == ["newest"]
    assert "date_from" not in observed[0] and "date_to" not in observed[0]
    expect(cards.first.locator("time")).to_contain_text("Discovered")
    expect(cards.locator("img")).to_have_count(0)
    expect(page.get_by_role("button", name="All News")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("button", name="News Feed")).to_have_css("border-bottom-color", "rgb(255, 255, 255)")
    assert page.locator(".sidebar [aria-current]").evaluate(
        "e => getComputedStyle(e, '::before').backgroundColor") == "rgb(255, 255, 255)"
    for width, count in [(2560, 5), (1920, 4), (1440, 3), (1280, 3), (768, 2), (390, 1), (320, 1)]:
        page.set_viewport_size({"width": width, "height": 820})
        grid = page.locator(".news-grid")
        assert grid.evaluate("e => getComputedStyle(e).gridTemplateColumns.split(' ').length") == count
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert cards.evaluate_all("""(els, n) => els.slice(0,n).every(e =>
            e.offsetHeight===els[0].offsetHeight && e.offsetTop===els[0].offsetTop)""", count)
        assert page.locator(".news-controls").evaluate("""e => [...e.querySelectorAll('input,button,select')]
            .filter(c => c.offsetWidth).every(c => c.offsetHeight === 36)""")
    page.evaluate("window.scrollTo(0, 600)")
    assert page.locator(".news-controls").bounding_box()["y"] == 0
    for control, value in [("Country or region", "Kenya"), ("Publisher", "Example"), ("Sort by", "importance")]:
        with page.expect_response("**/api/news?**"):
            page.get_by_label(control, exact=True).select_option(value)
    with page.expect_response("**/api/news?**"):
        page.get_by_label("Search supported instruments").fill("Parliament")
    for key, value in dict(q="Parliament", geography="Kenya", publisher="Example", sort="importance").items():
        assert observed[-1][key] == [value]


def test_visible_checks_and_keyboard_toggle(page, site):
    from test_event_intelligence import fixtures
    fixtures(page)

    def check(control):
        control.uncheck()
        control.focus()
        expect(control).to_have_css("width", "16px")
        expect(control).to_have_css("height", "16px")
        expect(control).to_have_css("background-color", "rgb(0, 0, 0)")
        control.press("Space")
        expect(control).to_be_checked()
        expect(control).to_have_css("background-color", "rgb(34, 34, 34)")
        assert control.evaluate("""el => {
            const tick = getComputedStyle(el,'::after');
            return tick.borderRightColor === 'rgb(255, 255, 255)' && tick.transform !== 'none' &&
              tick.borderBottomWidth === '2px' && tick.borderRightWidth === '2px';
        }""")
        control.press("Space")
        expect(control).not_to_be_checked()

    page.goto(site + "/news?news_view=events")
    page.set_viewport_size({"width": 390, "height": 844})
    check(page.get_by_role("checkbox", name="Opposite reaction"))
    assert page.locator(".event-tools select").evaluate_all(
        "els => els.every(e => e.scrollHeight <= e.clientHeight)"
    )
    page.set_viewport_size({"width": 1280, "height": 850})
    market_fixture(page)
    page.goto(site + VIEW)
    page.get_by_role("button", name="Indicators", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="SMC + SuperTrend").first.click()
    check(dialog.get_by_role("checkbox").first)


def test_thumbnail_host_restrictions_and_failed_image_fallback(page, site):
    import struct
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    base = "https://s.yimg.com/ny/api/res/"
    urls = [base + "ok.png", base + "failed.png", "https://s.yimg.com.other.example/x.png"]
    articles = [
        dict(id=str(i), title=f"News {i}", thumbnail_url=url, article_url=f"https://example.org/{i}",
             publisher="Example", related_symbols=[], published_at=None)
        for i, url in enumerate(urls)
    ]
    requested = []
    page.on("request", lambda r: requested.append(r.url) if r.resource_type == "image" else None)
    page.route("**/api/news?**", lambda r: r.fulfill(json=dict(items=articles, count=3)))
    # Generate one synthetic RGB pixel with no metadata.
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(4)))
        + chunk(b"IEND", b"")
    )
    page.route(urls[0], lambda r: r.fulfill(content_type="image/png", body=png))
    page.route(urls[1], lambda r: r.fulfill(status=404))
    page.goto(site + "/news")
    cards = page.locator(".news-card")
    expect(cards).to_have_count(3)
    expect(cards.nth(1).locator("img")).to_have_attribute("hidden", "")
    expect(cards.first.locator("img")).to_be_visible()
    expect(cards.first.locator("img")).to_have_attribute("referrerpolicy", "no-referrer")
    expect(cards.last.locator("img")).to_have_count(0)
    assert urls[2] not in requested
