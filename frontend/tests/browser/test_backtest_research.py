import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect


def select_option(page, label, option):
    field = page.get_by_role("combobox", name=label, exact=True)
    choice = field.locator("option").filter(has_text=re.compile(rf"^{re.escape(option)}(?: — |$)"))
    field.select_option(value=choice.get_attribute("value"))


def select_date(page, label, days_ago):
    now = datetime.now(UTC).date()
    date = now - timedelta(days=days_ago)
    page.get_by_label(label, exact=True).fill(date.isoformat())


def completed_job(page, name):
    with page.expect_response(lambda response: "/api/backtests/jobs/" in response.url and response.ok
                              and response.json()["stage"] in ("completed", "failed"), timeout=30_000) as response:
        page.get_by_role("button", name=name, exact=True).click()
    result = response.value.json()
    assert result["stage"] == "completed", result
    return result["result"]


def test_hourly_backtest_restores_active_job_and_cancels(page, site, select_backtest_instrument):
    page.goto(site + "/backtesting")
    select_backtest_instrument("ETHUSDT")
    select_option(page, "Backtest Timeframe", "1H")
    with page.expect_response(lambda response: response.url.endswith("/api/backtests/jobs")
                              and response.request.method == "POST") as accepted:
        page.get_by_role("button", name="Run Backtest", exact=True).click()
    assert accepted.value.status == 202
    identity = accepted.value.json()["id"]
    expect(page.locator(".job-status")).to_have_attribute("aria-busy", "true")
    expect(page.get_by_role("button", name="Cancel Backtest", exact=True)).to_be_visible()
    page.reload()
    page.get_by_role("button", name="Cancel Backtest", exact=True).click()
    expect(page.get_by_text("Backtest cancelled", exact=True)).to_be_visible()
    expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_have_count(0)
    assert page.request.get(site + "/api/backtests/jobs/" + identity).json()["result"] is None


def test_dated_daily_backtest_keeps_results_focused(page, site, select_backtest_instrument):
    detail_requests = []
    page.on("request", lambda request: detail_requests.append(request.url)
            if "/api/backtests/experiments" in request.url or "kind=study" in request.url else None)
    page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
    select_option(page, "Historical period", "3 months")
    result = completed_job(page, "Run Backtest")
    assert result["interval"] == "1d" and result["validation"]["status"] == "verified"
    assert result["requested_evaluation_start"]
    expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_be_visible()
    for text in ("View selected result", "Reproduce from saved data", "Export experiment",
                 "Archive actions", "Performance and execution metrics", "Signal diagnostics"):
        expect(page.get_by_text(text, exact=True)).to_have_count(0)
    expect(page.get_by_role("navigation", name="Backtest result sections")).to_have_count(0)
    for label in (r"^Trades · ", "^Detailed statistics$", "^Research studies$"):
        disclosure = page.locator("summary").filter(has_text=re.compile(label))
        expect(disclosure).to_be_visible()
        assert disclosure.evaluate("(summary) => !summary.parentElement.open")
    expect(page.get_by_role("button", name="Register selected history")).to_have_count(0)
    assert not detail_requests
    path = "/api/backtests/experiments/" + result["experiment_id"]
    assert page.request.get(site + path + "/export").headers["content-type"] == "application/gzip"


def test_trade_ledger_filters_and_loads_saved_entry_and_exit_candles(page, site, select_backtest_instrument):
    page.goto(site + "/backtesting")
    select_backtest_instrument("SOLUSDT")
    select_option(page, "Backtest Timeframe", "1H")
    page.get_by_text("Strategy Configuration", exact=False).first.click()
    for label, value in (
        ("Fast SMA Period", "4"), ("Slow SMA Period", "12"), ("ATR Period", "4"),
        ("Minimum ADX", "0"), ("RSI Period", "3"), ("Donchian Entry", "3"),
        ("Donchian Exit", "3"), ("Minimum Relative Volume", "0"),
    ):
        page.get_by_label(label, exact=True).fill(value)
    result = completed_job(page, "Run Backtest")
    assert result["trade_count"] > 0
    page.get_by_text(re.compile(r"^Trades ·")).click()
    trades = page.get_by_role("table").filter(has=page.get_by_role("columnheader", name="Entry Price"))
    expect(trades).to_be_visible()
    with page.expect_response(lambda response: "/trades?" in response.url and "sort=net_pnl" in response.url) as response:
        select_option(page, "Sort trades by", "Net P&L")
    sorted_trades = response.value.json()["trades"]
    pnl = [trade["net_pnl"] for trade in sorted_trades]
    assert pnl and pnl == sorted(pnl)
    selection = next(((index, trade) for index, trade in enumerate(sorted_trades)
                      if trade["entry_observation"] != trade["exit_observation"]), None)
    assert selection is not None, "Fixture must contain a trade spanning distinct candles"
    index, inspected = selection

    def prices_at(response, anchor):
        return (response.ok and "/prices?" in response.url
                and parse_qs(urlsplit(response.url).query).get("anchor") == [anchor])

    with page.expect_response(lambda response: prices_at(response, inspected["exit_observation"])):
        with page.expect_response(lambda response: prices_at(response, inspected["entry_observation"])):
            trades.get_by_role("button").nth(index).click()
        expect(page.get_by_label("Saved backtest price chart", exact=True)).to_be_visible()
        exit_button = page.get_by_role("button", name="Show exit", exact=True)
        exit_button.click()
        expect(exit_button).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_label("Saved backtest price chart", exact=True)).to_be_visible()
    with page.expect_download() as csv:
        page.get_by_role("link", name="Export full trade CSV").click()
    assert csv.value.suggested_filename.endswith(".csv")
    with page.expect_response(lambda response: "/trades?" in response.url and "direction=SHORT" in response.url) as filtered:
        select_option(page, "Trade direction", "Short")
    assert filtered.value.json()["total"] == 0


def test_indian_calendar_requires_explicit_exploratory_policy(page, site, select_backtest_instrument):
    page.goto(site + "/backtesting")
    # Cold calendar initialization can outlast the UI assertion timeout.
    with page.expect_response(
        lambda response: response.url.endswith("/api/backtests/preflight")
        and response.request.post_data_json["instrument_id"] == "india:NSE:RELIANCE"
    ) as check:
        select_backtest_instrument("RELIANCE")
    assert check.value.ok
    expect(page.get_by_text("NSE session coverage includes estimates.", exact=False)).to_be_visible()
    expect(page.get_by_role("button", name="Run Backtest", exact=True)).to_be_disabled()
    select_option(page, "Historical Data Policy", "Exploratory · unverified")
    result = completed_job(page, "Run Backtest")
    assert result["market"] == "india" and result["validation"]["status"] == "exploratory"
    expect(page.get_by_text("The exchange calendar includes estimated sessions.", exact=True)).to_be_visible()


def test_four_hour_variant_keeps_its_own_configuration(page, site, select_backtest_instrument):
    with page.expect_response("**/api/backtests/strategies") as registry:
        page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
    assert registry.value.ok, registry.value.text()
    assert "trend-donchian/4h/B" in registry.value.json()["variants"]
    select_option(page, "Backtest Timeframe", "4H")
    options = page.get_by_role("combobox", name="Research variant")
    expect(options).to_contain_text("Variant B")
    options.select_option(label="Variant B · untested")
    result = completed_job(page, "Run Backtest")
    assert result["interval"] == "4h" and result["variant"] == "B"
    assert result["strategy_config"]["donchian_entry_period"] == 40


def test_latest_and_fixed_end_modes_survive_reload(page, site, select_backtest_instrument):
    page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
    expect(page.get_by_role("combobox", name="Evaluation end mode")).to_contain_text("Latest completed candle")
    select_option(page, "Evaluation end mode", "Fixed historical date")
    select_date(page, "Evaluation end (UTC)", 14)
    expected = (datetime.now(UTC).date() - timedelta(days=14)).isoformat()
    page.reload()
    expect(page.get_by_role("combobox", name="Evaluation end mode")).to_contain_text("Fixed historical date")
    with page.expect_response(lambda response: response.url.endswith("/api/backtests/preflight")) as check:
        select_option(page, "Historical period", "3 months")
    assert check.value.request.post_data_json["evaluation_end"] == expected
    select_option(page, "Evaluation end mode", "Latest completed candle")
    page.reload()
    expect(page.get_by_role("combobox", name="Evaluation end mode")).to_contain_text("Latest completed candle")
    with page.expect_response(lambda response: response.url.endswith("/api/backtests/preflight")) as check:
        select_option(page, "Historical period", "6 months")
    assert "evaluation_end" not in check.value.request.post_data_json


def test_lost_submission_response_recovers_accepted_job(page, site, select_backtest_instrument):
    accepted = []

    def drop_response(route):
        if route.request.method != "POST":
            route.continue_()
            return
        response = route.fetch()
        assert response.status == 202
        accepted.append(response.json()["id"])
        assert route.request.headers["x-tradely-request-id"] == accepted[-1]
        route.abort("failed")

    page.route("**/api/backtests/jobs", drop_response)
    page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
    page.get_by_role("button", name="Run Backtest", exact=True).click()
    expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_be_visible(timeout=20_000)
    assert len(accepted) == 1


def test_backtest_can_retry_history_after_preflight_connection_failure(page, site, select_backtest_instrument):
    preflight = "**/api/backtests/preflight"
    page.route(preflight, lambda route: route.fulfill(status=503, json={"detail": "History check unavailable"}))
    page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
    expect(page.get_by_text("History check unavailable", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Run Backtest", exact=True)).to_be_disabled()
    page.unroute(preflight)
    page.get_by_role("button", name="Retry history check").click()
    expect(page.get_by_role("button", name="Run Backtest", exact=True)).to_be_enabled()


def test_backtest_retries_busy_history_without_loading_the_archive(page, site, select_backtest_instrument):
    history_requests = []
    archive_requests = []
    page.on("request", lambda request: archive_requests.append(request.url)
            if "/api/backtests/experiments" in request.url else None)

    def busy_once(route):
        history_requests.append(route.request.url)
        if len(history_requests) == 1:
            route.fulfill(status=429, headers={"Retry-After": "1"},
                          json={"detail": "Too many concurrent API requests"})
        else:
            route.continue_()

    page.route("**/api/backtests/preflight", busy_once)
    page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
    expect(page.get_by_role("button", name="Run Backtest", exact=True)).to_be_enabled(timeout=10_000)
    assert len(history_requests) >= 2
    assert not archive_requests
    expect(page.get_by_text("Too many concurrent API requests", exact=True)).to_have_count(0)


@pytest.mark.parametrize("resume", [True, False])
def test_backtest_recovers_after_repeated_status_failures_without_resubmitting(page, site, resume, select_backtest_instrument):
    jobs = "**/api/backtests/jobs/*"
    failures = []
    submissions = []
    page.on("request", lambda request: submissions.append(request.url)
            if request.method == "POST" and request.url.endswith("/api/backtests/jobs") else None)

    def unavailable(route):
        failures.append(route.request.url)
        route.fulfill(status=503, json={"detail": "Research status unavailable"})

    page.route(jobs, unavailable)
    page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
    with page.expect_response(lambda response: response.url.endswith("/api/backtests/jobs")
                              and response.request.method == "POST") as accepted:
        page.get_by_role("button", name="Run Backtest", exact=True).click()
    assert accepted.value.status == 202
    retry = page.get_by_role("button", name="Retry job status", exact=True)
    expect(retry).to_be_visible(timeout=15_000)
    assert failures == [site + "/api/backtests/jobs/" + accepted.value.json()["id"]] * 3
    if resume:
        page.unroute(jobs, unavailable)
        retry.click()
        expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_be_visible()
    else:
        page.get_by_role("button", name="Stop tracking", exact=True).click()
        expect(page.get_by_text("Job tracking stopped in this tab.", exact=False)).to_be_visible()
        assert page.evaluate("localStorage.getItem('tradely.backtest.activeJob')") is None
    expect(page.get_by_role("button", name="Run Backtest", exact=True)).to_be_enabled()
    assert submissions == [site + "/api/backtests/jobs"]


@pytest.mark.parametrize(("status", "message"), [(404, "Experiment not found"), (422, "Invalid or damaged experiment")])
def test_unavailable_completed_backtest_archive_releases_run_button(page, site, status, message, select_backtest_instrument):
    experiment = "f" * 64
    identity = "e" * 32
    page.add_init_script(f"localStorage.setItem('tradely.backtest.activeJob', '{identity}')")
    page.route(f"**/api/backtests/jobs/{identity}", lambda route: route.fulfill(json={
        "id": identity, "stage": "completed", "label": "BTCUSDT", "elapsed_seconds": 1,
        "experiment_id": experiment, "error": None, "result": None,
    }))
    page.route(f"**/api/backtests/experiments/{experiment}?*", lambda route: route.fulfill(
        status=status, json={"detail": message},
    ))
    page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
    expect(page.get_by_text("The completed backtest could not be reopened. " + message)).to_be_visible()
    expect(page.get_by_role("button", name="Run Backtest", exact=True)).to_be_enabled()
    assert page.evaluate("localStorage.getItem('tradely.backtest.activeJob')") is None


@pytest.mark.parametrize(("code", "message"), [
    ("no_evaluable_signals", "No causally available evaluation signals."),
    ("incomplete_history", "Historical observations are missing."),
    ("historical_provider_unavailable", "Historical provider unavailable."),
])
def test_backtest_failure_never_mounts_a_successful_result(page, site, code, message, select_backtest_instrument):
    identity = "b" * 32
    job = dict(id=identity, stage="failed", label="BTCUSDT", elapsed_seconds=1, result=None,
               error={"status": 409, "detail": {"code": code, "message": message}})

    def submission(route):
        if route.request.method == "POST":
            route.fulfill(status=202, json={**job, "stage": "queued", "error": None})
        else:
            route.continue_()

    page.route("**/api/backtests/jobs", submission)
    page.route("**/api/backtests/jobs/" + identity, lambda route: route.fulfill(json=job))
    page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
    page.get_by_role("button", name="Run Backtest", exact=True).click()
    expect(page.get_by_text(message, exact=True)).to_be_visible()
    expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_have_count(0)


def test_valid_zero_trade_run_and_archived_comparison(page, site, select_backtest_instrument):
    page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
    page.get_by_text("Strategy Configuration", exact=False).first.click()
    threshold = page.get_by_label("Minimum ADX", exact=True)
    threshold.fill("100")
    zero = completed_job(page, "Run Backtest")
    assert zero["trade_count"] == 0 and zero["validation"]["evaluated_signal_bars"] > 0
    expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_be_visible()
    threshold.fill("90")
    second = completed_job(page, "Run Backtest")
    assert second["comparison_hash"] == zero["comparison_hash"]
    archived = page.request.get(site + "/api/backtests/experiments/" + zero["experiment_id"], params={"compact": "true"})
    assert archived.ok
    assert archived.json()["comparison_hash"] == second["comparison_hash"]
    expect(page.get_by_text("Backtest Comparison", exact=True)).to_be_visible()
    expect(page.get_by_text("The runs used different or unverified conditions.")).to_have_count(0)
    page.get_by_label("Initial Capital", exact=True).fill("2000")
    changed = completed_job(page, "Run Backtest")
    assert changed["comparison_hash"] != second["comparison_hash"]
    expect(page.get_by_text("The runs used different or unverified conditions.")).to_be_visible()


@pytest.mark.parametrize("width", [390, 1366])
def test_backtesting_responsive_layout(page, site, width, select_backtest_instrument):
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(site + "/backtesting")
    select_backtest_instrument("BTCUSDT")
    expect(page.get_by_role("heading", name="Backtesting", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
    capture = os.environ.get("TRADELY_MOTION_CAPTURE")
    if capture:
        target = Path(capture)
        target.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=target / f"backtesting-configuration-{width}.png", animations="disabled")
    completed_job(page, "Run Backtest")
    page.get_by_role("button", name="Hide configuration").click()
    expect(page.locator("#backtest-configuration-fields")).to_be_hidden()
    expect(page.get_by_label("Backtest Equity Curve", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
    if capture:
        page.get_by_label("Backtest Equity Curve", exact=True).scroll_into_view_if_needed()
        page.screenshot(path=target / f"backtesting-result-{width}.png", animations="disabled")
