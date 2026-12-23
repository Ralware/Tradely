import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect


def select_option(page, label, option):
    page.get_by_role("combobox", name=label, exact=True).click()
    page.get_by_role("option", name=option, exact=True).click()


def select_instrument(page, symbol):
    search = page.locator("form").get_by_role("combobox", name="Instrument Search")
    search.fill(symbol)
    expect(page.get_by_role("option").first).to_contain_text(symbol)
    search.press("Enter")


def select_date(page, label, days_ago):
    now = datetime.now(UTC).date()
    date = now - timedelta(days=days_ago)
    page.get_by_role("button", name=f"{label}: Choose date").click()
    dialog = page.get_by_role("dialog", name=label)
    for _ in range((now.year - date.year) * 12 + now.month - date.month):
        dialog.get_by_role("button", name="Previous month").click()
    dialog.locator(f'[data-date="{date.isoformat()}"]').click()


def completed_job(page, name):
    with page.expect_response(lambda response: "/api/backtests/jobs/" in response.url and response.ok
                              and response.json()["stage"] in ("completed", "failed"), timeout=30_000) as response:
        page.get_by_role("button", name=name, exact=True).click()
    result = response.value.json()
    assert result["stage"] == "completed", result
    return result["result"]


def test_hourly_backtest_restores_active_job_and_cancels(page, site):
    page.goto(site + "/backtesting")
    select_instrument(page, "ETHUSDT")
    select_option(page, "Backtest Timeframe", "1H")
    with page.expect_response(lambda response: response.url.endswith("/api/backtests/jobs")) as accepted:
        page.get_by_role("button", name="Run Backtest", exact=True).click()
    assert accepted.value.status == 202
    identity = accepted.value.json()["id"]
    expect(page.get_by_role("button", name="Cancel Backtest", exact=True)).to_be_visible()
    page.reload()
    page.get_by_role("button", name="Cancel Backtest", exact=True).click()
    expect(page.get_by_text("Backtest cancelled", exact=True)).to_be_visible()
    expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_have_count(0)
    assert page.request.get(site + "/api/backtests/jobs/" + identity).json()["result"] is None


def test_dated_daily_archive_and_walk_forward(page, site):
    page.goto(site + "/backtesting")
    select_option(page, "Historical period", "3 months")
    result = completed_job(page, "Run Backtest")
    assert result["interval"] == "1d" and result["validation"]["status"] == "verified"
    assert result["requested_evaluation_start"]
    expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_be_visible()
    page.get_by_text("Trades ·", exact=False).first.click()
    page.get_by_role("button", name="Show saved price chart").click()
    expect(page.get_by_label("Saved backtest price chart")).to_be_visible()
    page.get_by_text("Research studies", exact=True).click()
    page.locator("#backtest-research").get_by_role("checkbox", name="BTCUSDT", exact=False).first.check()
    select_date(page, "First training cutoff (UTC)", 45)
    select_date(page, "Final holdout starts (UTC)", 20)
    select_option(page, "Training selection criterion", "Net return")
    page.get_by_label("Minimum training trades", exact=True).fill("0")
    study = completed_job(page, "Run study")
    assert any(row["stage"] == "holdout" for row in study["trials"]), study
    expect(page.get_by_role("region", name="Walk-forward trials")).to_be_visible()
    path = "/api/backtests/experiments/" + result["experiment_id"]
    assert page.request.get(site + path + "/export").headers["content-type"] == "application/gzip"


def test_indian_calendar_requires_explicit_exploratory_policy(page, site):
    page.goto(site + "/backtesting")
    select_instrument(page, "RELIANCE")
    expect(page.get_by_text("NSE session coverage includes estimates.", exact=False)).to_be_visible()
    expect(page.get_by_role("button", name="Run Backtest", exact=True)).to_be_disabled()
    select_option(page, "Historical Data Policy", "Exploratory · unverified")
    result = completed_job(page, "Run Backtest")
    assert result["market"] == "india" and result["validation"]["status"] == "exploratory"
    expect(page.get_by_text("The exchange calendar includes estimated sessions.", exact=True)).to_be_visible()


def test_four_hour_variant_keeps_its_own_configuration(page, site):
    page.goto(site + "/backtesting")
    select_option(page, "Backtest Timeframe", "4H")
    select_option(page, "Research variant", "Variant B · untested")
    result = completed_job(page, "Run Backtest")
    assert result["interval"] == "4h" and result["variant"] == "B"
    assert result["strategy_config"]["donchian_entry_period"] == 40


@pytest.mark.parametrize("width", [390, 1366])
def test_backtesting_responsive_layout(page, site, width):
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(site + "/backtesting")
    expect(page.get_by_role("heading", name="Backtesting", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
    capture = os.environ.get("TRADELY_MOTION_CAPTURE")
    if capture:
        target = Path(capture)
        target.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=target / f"backtesting-configuration-{width}.png", animations="disabled")
    completed_job(page, "Run Backtest")
    page.get_by_role("button", name="Hide configuration").click()
    expect(page.locator("#backtest-configuration-fields")).to_have_css("height", "0px")
    expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
    if capture:
        page.get_by_label("Backtest Equity Curve", exact=True).scroll_into_view_if_needed()
        page.screenshot(path=target / f"backtesting-result-{width}.png", animations="disabled")
