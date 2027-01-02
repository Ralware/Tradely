"""Production icon geometry, navigation, input affordances and chart actions."""

from playwright.sync_api import expect
from test_superview import VIEW, market_fixture


def test_lucide_navigation_and_native_indicators(page, site):
    page.goto(site + "/news")
    nav = page.get_by_role("navigation", name="Main")
    expect(nav.locator("a > svg.lucide[aria-hidden=true]")).to_have_count(6)
    expect(nav.get_by_role("link", name="Smart Screener").locator("svg.lucide")).to_have_count(1)
    for link in nav.get_by_role("link").all():
        expect(link).to_have_accessible_name(link.inner_text().strip())
        expect(link.locator("svg")).to_have_css("width", "20px")
    for selector in (".news select", "#news-instrument-search"):
        control = page.locator(selector).first
        assert "lucide" in control.evaluate("el => getComputedStyle(el).backgroundImage")
    search = page.get_by_role("combobox", name="Search supported instruments")
    search.fill("A")
    page.get_by_role("button", name="Clear search").click()
    expect(search).to_have_value("")
    expect(search).to_be_focused()


def test_dark_form_marks(page, site):
    page.goto(site + "/screener")
    enabled = page.get_by_role("checkbox", name="Enabled", exact=True).first
    expect(enabled).to_be_checked()
    assert enabled.evaluate("""el => {
        const mark = getComputedStyle(el, '::after')
        return mark.content !== 'none' && mark.borderRightColor === 'rgb(255, 255, 255)'
            && mark.borderRightWidth === '2px' && mark.transform !== 'none'
    }""")
    enabled.click()
    expect(enabled).not_to_be_checked()
    assert enabled.evaluate("el => getComputedStyle(el, '::after').content") == "none"
    enabled.press("Space")
    expect(enabled).to_be_checked()
    # Exercise the shared radio style even on pages without a radio group.
    assert page.evaluate("""() => {
        const radio = document.createElement('input')
        radio.type = 'radio'
        radio.checked = true
        document.body.append(radio)
        const dot = getComputedStyle(radio, '::after')
        const visible = dot.backgroundColor === 'rgb(255, 255, 255)' && dot.width === '8px'
        radio.remove()
        return visible
    }""")


def test_lucide_chart_tools(page, site):
    market_fixture(page)
    page.goto(site + VIEW)
    expect(page.locator(".research-canvas canvas").first).to_be_visible()
    tools = page.locator(".sv-top button, .sv-utilities button, [aria-label='Drawing tools'] button, .sv-clock button")
    checked = 0
    for button in tools.all():
        if not button.is_visible() or not button.locator("svg").count():
            continue
        assert button.get_attribute("aria-label")
        icon = button.locator("svg.lucide[aria-hidden=true]")
        expect(icon).to_have_count(1)
        assert icon.evaluate("e => parseFloat(getComputedStyle(e).strokeWidth)") == 1.75
        box = button.bounding_box()
        assert box["width"] >= 32 and box["height"] >= 32
        checked += 1
    assert checked >= 12
    for name, count in [("Line tools", 7), ("Shape tools", 3), ("Annotation tools", 4),
                        ("Measurement tools", 6), ("Position and range tools", 3)]:
        control = page.get_by_role("button", name=name, exact=True)
        control.click()
        group = page.get_by_role("group", name=name, exact=True)
        expect(group.locator("button > svg.lucide[aria-hidden=true]")).to_have_count(count)
        page.keyboard.press("Escape")
        expect(control).to_be_focused()


def test_news_clock_has_compact_size_and_clearance(page, site):
    from datetime import UTC, datetime, timedelta

    item = {
        "id": "clock-test", "publisher": "Test publisher", "title": "Sample headline",
        "article_url": "https://example.org/story", "related_symbols": [],
        "published_at": (datetime.now(UTC) - timedelta(hours=2)).isoformat(),
    }
    page.route("**/api/news?**", lambda route: route.fulfill(json={"count": 1, "items": [item]}))
    page.goto(site + "/news")
    time = page.locator(".news li time")
    expect(time).to_contain_text("2 hours ago")
    for width in (1280, 390):
        page.set_viewport_size({"width": width, "height": 850})
        clock = time.locator("svg")
        expect(clock).to_have_css("width", "12px")
        expect(clock).to_have_css("height", "12px")
        expect(time).to_have_css("column-gap", "6px")
        assert time.evaluate("""el => {
            const range = document.createRange();
            range.selectNodeContents(el.lastChild);
            const icon = el.querySelector('svg').getBoundingClientRect();
            return range.getBoundingClientRect().left - icon.right >= 5;
        }""")


def test_symbol_search_follows_dark_theme_and_returns_focus(page, site):
    market_fixture(page)
    page.goto(site + VIEW)
    trigger = page.get_by_role("button", name="BTCUSDT", exact=True)
    trigger.click()
    dialog = page.get_by_role("dialog", name="Symbol search")
    expect(dialog.get_by_role("option").first).to_be_visible()
    expect(dialog).to_have_css("background-color", "rgb(10, 10, 10)")
    expect(dialog.get_by_role("listbox")).to_have_css("background-color", "rgb(10, 10, 10)")
    expect(dialog.get_by_role("combobox")).to_have_css("background-color", "rgb(13, 13, 13)")
    selected = dialog.get_by_role("button", name="All", exact=True)
    expect(selected).to_have_attribute("aria-pressed", "true")
    expect(selected).to_have_css("background-color", "rgb(28, 28, 28)")
    expect(dialog.get_by_role("combobox")).to_be_focused()
    dialog.get_by_role("button", name="Close symbol search").click()
    expect(trigger).to_be_focused()
