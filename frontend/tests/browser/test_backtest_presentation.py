"""Presentation checks use the real engine and disposable market history."""
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from playwright.sync_api import expect
from test_backtest_research import completed_job, select_option


def capture(page, name):
    if directory := os.getenv("TRADELY_BACKTEST_SCREENSHOTS"):
        page.locator(".bt-results").screenshot(path=Path(directory) / (name + ".png"))


def number(cell):
    return float(cell.inner_text().replace("−", "-").replace(",", "").strip("%R"))


@pytest.mark.parametrize(("direction", "cycle"), [
    ("Long Only", False), ("Short Only", False), ("Short Only", True), ("Long + Short", True),
])
def test_backtest_presentation(page, site, select_backtest_instrument, monkeypatch, direction, cycle):
    if cycle:
        from app import main
        market = main.app.state.market_service
        original = market.candles

        def history(symbol, **kwargs):
            frame, source = original(symbol, **kwargs)
            if not kwargs.get("repair_history") or symbol != "SOLUSDT":
                return frame, source
            dates = pd.date_range(end=frame.index[-1], periods=2920, freq="D")
            price = 100 + np.abs(np.arange(len(dates)) % 48 - 24) * .8
            data = pd.DataFrame({"open": price, "high": price + .3, "low": price - .3,
                                 "close": price, "volume": 2000.}, index=dates)
            data.attrs.update(frame.attrs)
            return data, source

        monkeypatch.setattr(market, "candles", history)
    page.goto(site + "/backtesting")
    select_backtest_instrument("SOLUSDT")
    select_option(page, "Strategy Direction", direction)
    page.get_by_text("Strategy Configuration", exact=False).first.click()
    for label, value in (
        ("Fast SMA Period", "4"), ("Slow SMA Period", "12"), ("ATR Period", "4"),
        ("Minimum ADX", "0"), ("RSI Period", "3"), ("Donchian Entry", "3"),
        ("Donchian Exit", "3"), ("Minimum Relative Volume", "0"),
    ):
        page.get_by_label(label, exact=True).fill(value)
    result = completed_job(page, "Run Backtest")
    if cycle:
        assert result["net_profit_loss"] > 0
        assert result["by_direction"]["SHORT"]["trade_count"] > 0
        if direction == "Long + Short":
            assert result["by_direction"]["LONG"]["trade_count"] > 0
            assert result["trade_count"] > 100
    elif direction == "Long Only":
        assert result["net_profit_loss"] < 0
    else:
        assert result["trade_count"] == 0
        expect(page.locator(".bt-overview dd").nth(9)).to_have_text("—")
    overview = page.locator(".bt-overview dd")
    expect(overview).to_have_count(12)
    for index, key in enumerate(("initial_capital", "final_equity", "net_profit_loss",
                                 "net_return_pct", "max_drawdown_pct", "total_execution_costs")):
        assert number(overview.nth(index)) == pytest.approx(result[key], abs=.005)
    if result["net_profit_loss"]:
        expect(overview.nth(2)).to_have_attribute(
            "data-tone", "positive" if result["net_profit_loss"] > 0 else "negative")
    plots = page.locator(".bt-results .plot")
    expect(plots).to_have_count(2)
    plots.first.hover(position={"x": 1, "y": 30})
    expect(page.locator(".bt-results .marker circle").last).to_have_attribute("opacity", "1")
    assert len(set(page.locator(".bt-results .marker circle").evaluate_all(
        "els => els.map(el => el.getAttribute('cx'))"))) == 1
    readouts = page.locator(".bt-readout")
    assert readouts.first.inner_text().split(" · ")[0] == readouts.last.inner_text().split(" · ")[0]
    sampled_time = readouts.first.inner_text().split(" UTC")[0].replace(" ", "T")
    sample = next(point for point in result["equity_curve"] if point["timestamp"].startswith(sampled_time))
    assert f'{sample["equity"]:,.2f}' in readouts.first.inner_text()
    assert f'{sample["benchmark_equity"]:,.2f}' in readouts.first.inner_text()
    assert f'{sample["drawdown_pct"]:.2f}%' in readouts.last.inner_text()
    assert "Buy & hold" in readouts.first.inner_text()
    page.get_by_role("button", name="Zoom in Backtest Equity Curve").click()
    dates = page.locator(".bt-results .dates").all_inner_texts()
    assert dates[0] == dates[1]
    page.get_by_role("button", name="Zoom out Backtest Equity Curve").click()
    select_option(page, "Returns by period", "Annual")
    expect(page.get_by_role("region", name="Annual return (%)")).to_be_visible()
    select_option(page, "Returns by period", "Monthly")
    monthly = page.get_by_role("region", name="Monthly return (%)").locator("..")
    expect(monthly.locator(".bt-axis span").nth(1)).to_contain_text("0.00%")
    bars = monthly.locator(".bt-bars [role=img]")
    bars.first.focus()
    bars.last.hover()
    page.mouse.move(0, 0)
    expect(monthly.locator("..").locator(".bt-heading span").first).to_contain_text(
        bars.first.get_attribute("aria-label").split(" · ")[0]
    )
    assert page.locator(".bt-heat td").all_text_contents().count("—") == (
        page.locator(".bt-heat tbody tr").count() * 13
        - len(result["monthly_returns"]) - len(result["annual_returns"]))
    for row in result["monthly_returns"]:
        year, month = row["period"].split("-")
        cell = page.locator(".bt-heat tbody tr").filter(has_text=year).locator("td").nth(int(month) - 1)
        assert number(cell) == pytest.approx(row["return_pct"], abs=.005)
    page.get_by_text("Detailed statistics", exact=True).click()
    expect(page.get_by_text("Drawdown duration", exact=True)).to_be_visible()
    if direction == "Long + Short":
        page.set_viewport_size({"width": 1536, "height": 950})
        capture(page, "desktop")
    if result["trade_count"]:
        with page.expect_response(lambda res: "/trades?" in res.url) as response:
            page.get_by_text(re.compile("^Trades ·")).click()
        trade = response.value.json()["trades"][0]
        cells = page.locator(".bt-ledger tbody tr").first.locator("td")
        expect(cells.first).to_have_text("1")
        for column, key in [(8, "gross_pnl"), (9, "total_costs"), (10, "net_pnl"),
                            (11, "net_return_pct"), (12, "r_multiple")]:
            assert number(cells.nth(column)) == pytest.approx(trade[key], abs=.005)
    else:
        expect(page.get_by_text("No completed trades in this evaluation.")).to_be_visible()
    if result["trade_count"] > 100:
        page.get_by_role("button", name="Next", exact=True).first.click()
        expect(page.locator(".bt-ledger tbody td").first).to_have_text("101")
    for width in (320, 390, 768, 1440):
        page.set_viewport_size({"width": width, "height": 850})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if direction == "Long + Short" and width in (390, 1440):
            capture(page, "ledger" + str(width))



def test_backtest_configuration_alignment_and_focus(page, site, select_backtest_instrument):
    archive_requests = []
    page.on("request", lambda req: archive_requests.append(req.url)
            if "/api/backtests/experiments" in req.url else None)
    page.goto(site + "/backtesting")
    search = page.locator("#backtest-instrument")
    for ticker, identity in (("AAPL", "global:NASDAQ:AAPL"), ("BTCUSDT", "crypto:BINANCE:BTCUSDT")):
        select_backtest_instrument(ticker)
        expect(search).to_have_value(ticker)
        expect(search).to_have_css("background-image", "none")
        expect(search).to_have_css("padding-inline-start", "12px")
        expect(page.locator("#backtest-configuration-fields")).not_to_contain_text(identity)
    expect(page.get_by_text("Recent experiments", exact=True)).to_have_count(0)
    page.get_by_label("Use venue constraints").focus()
    page.keyboard.press("Tab")
    strategy = page.locator("summary").filter(has_text="Strategy Configuration")
    expect(strategy).to_be_focused()
    expect(strategy).to_have_css("outline-style", "none")
    expect(strategy).to_have_css("text-decoration-line", "underline")
    page.keyboard.press("Enter")
    page.get_by_label("Use venue constraints").check()
    page.get_by_text("Research studies", exact=True).click()
    expect(page.get_by_role("button", name="Register selected history")).to_be_visible()
    capital = page.get_by_label("Initial Capital", exact=True)
    capital.focus()
    expect(capital).to_have_css("outline-color", "rgb(140, 140, 140)")
    for width in (320, 390, 768, 1024, 1440, 1850):
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.locator(".configuration-actions h2").evaluate("""el => {
            const icon = el.querySelector('svg').getBoundingClientRect()
            const title = el.getBoundingClientRect()
            return Math.abs(icon.top + icon.height/2 - title.top - title.height/2) < 1
        }""")
        if width >= 1440:
            for selector in [".configuration-actions > button", ".bt-capital input",
                             ".bt-preset-actions :is(input,button)"]:
                bounds = page.locator(selector).evaluate_all(
                    "els => els.map(el => Math.round(el.getBoundingClientRect().bottom))")
                assert len(bounds) > 1 and len(set(bounds)) == 1, (selector, bounds)
    assert not archive_requests
