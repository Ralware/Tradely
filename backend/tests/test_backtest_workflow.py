import asyncio
import sqlite3
from threading import Event
from time import monotonic, sleep

import pandas as pd
import pytest
from app.api import backtesting
from app.core.candle_repository import epoch
from app.core.config import Settings
from app.main import app
from app.research.coverage import CoverageError, validate_history, windows
from app.research.jobs import ResearchJobs, check_cancelled
from app.research.registry import required_warmup_bars
from app.research.study_requests import StudyRequest
from app.services.backtest import run_trend_breakout_backtest
from app.services.market import MarketService
from app.services.strategy_config import StrategyConfig
from conftest import loopback_client
from fastapi import HTTPException


def quotes(periods=230, *, volume=100.0):
    frame = pd.DataFrame(
        dict(open=100., high=101., low=99., close=100., volume=volume),
        index=pd.date_range("2025-01-01", freq="D", periods=periods, tz="UTC"),
    )
    frame.attrs.update(last_bar_confirmed=True, adjustment_mode="raw", price_basis_status="verified")
    return frame


def wait_for_job(read):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        state = read()
        if state["stage"] in ("completed", "failed", "cancelled"):
            return state
        sleep(0.02)
    pytest.fail("Research job did not reach a terminal state")


def test_230_daily_bars_preflight_simulation_and_reopen(monkeypatch):
    frame = quotes()
    calls = []

    def candles(*args, **kwargs):
        calls.append(kwargs)
        return frame.copy(), "fixture"

    monkeypatch.setattr(app.state.market_service, "candles", candles)
    client = loopback_client(app)
    end = (frame.index[-1]).date().isoformat()
    payload = {"instrument_id": "crypto:BINANCE:BTCUSDT", "evaluation_end": end}
    preflight = client.post("/api/backtests/preflight", json=payload).json()
    assert preflight["runnable"] and preflight["minimum_observations"] == 221
    assert not calls
    accepted = client.post("/api/backtests/jobs", json=payload)
    assert accepted.status_code == 202, accepted.text
    identity = accepted.json()["id"]
    job = wait_for_job(lambda: client.get(f"/api/backtests/jobs/{identity}").json())
    assert job["stage"] == "completed", job
    result = job["result"]
    assert result["request_fingerprint"] == preflight["request_fingerprint"]
    assert result["request_fingerprint"] not in (result["dataset_id"], result["comparison_hash"])
    assert result["validation"]["available_warmup"] == 220
    assert result["effective_bars"] == 10
    assert result["initial_capital"] == result["final_equity"]
    assert result["compact"] and calls[0]["repair_history"]
    experiment = "/api/backtests/experiments/" + result["experiment_id"]
    assert client.get(experiment, params={"compact": True}).json()["request_fingerprint"] == result["request_fingerprint"]
    assert client.get(experiment + "/trades").json() == {"total": 0, "trades": [], "exit_reasons": []}
    assert len(client.get(experiment + "/prices", params={"limit": 60}).json()["candles"]) == 60
    assert client.get(experiment + "/trades.csv").headers["content-type"].startswith("text/csv")
    assert client.post(experiment + "/reproduce").json()["matches"]
    annotated = client.post(experiment + "/metadata", json={"title": "Baseline daily", "notes": "Retest a fixed window"})
    assert annotated.status_code == 200
    matching = client.get("/api/backtests/experiments", params={"query": "baseline daily"}).json()
    assert matching["items"][0]["id"] == result["experiment_id"]
    assert any(item["id"] == result["experiment_id"]
               for item in client.get("/api/backtests/experiments").json()["items"])


def test_job_submission_does_not_wait_for_history_preflight(monkeypatch):
    entered = Event()
    release = Event()

    def blocked_history(*args):
        entered.set()
        assert release.wait(5), "Submission waited for the history check"
        return {"runnable": False, "blocking_issues": ["History is unavailable"], "recommended_start": None}

    monkeypatch.setattr(backtesting, "preflight", blocked_history)
    client = loopback_client(app)
    try:
        accepted = client.post("/api/backtests/jobs", json={"instrument_id": "crypto:BINANCE:BTCUSDT"})
        assert accepted.status_code == 202, accepted.text
        assert entered.wait(5)
        identity = accepted.json()["id"]
        assert client.get(f"/api/backtests/jobs/{identity}").json()["stage"] == "preparing"
    finally:
        release.set()
    failed = wait_for_job(lambda: client.get(f"/api/backtests/jobs/{identity}").json())
    assert failed["stage"] == "failed"
    assert failed["error"]["detail"]["code"] == "historical_preflight_rejected"


@pytest.mark.parametrize("volume,text", [(float("nan"), "Missing volume"), (0., "zero volume")])
@pytest.mark.parametrize("strict", [False, True])
def test_strategy_volume_policy_applies_in_both_modes(volume, text, strict):
    frame = quotes(volume=volume)
    cutoff = frame.index[-1] + pd.Timedelta(1, unit="D")
    args = (frame, "crypto", "BINANCE", "1d", None, cutoff, 220, strict)
    with pytest.raises(CoverageError, match=text):
        validate_history(*args)
    with pytest.raises(ValueError, match=text):
        run_trend_breakout_backtest(frame, market="crypto")
    config = StrategyConfig(use_volume_filter=False)
    checked, _ = validate_history(*args, require_volume=False)
    assert run_trend_breakout_backtest(checked, market="crypto", strategy_config=config)["trade_count"] == 0


def test_publication_window_excludes_recent_closed_bar_before_expectation():
    now = pd.Timestamp("2025-01-07T16:10Z")
    bars = windows("global", "NASDAQ", "1h", now - pd.Timedelta(1, unit="D"), now)
    labels = bars.index[(bars.index.date == now.date()) & (bars.closed < now - pd.Timedelta(20, unit="min"))]
    frame = quotes(len(labels))
    frame.index = labels
    frame.attrs["provider_id"] = "yahoo_finance"
    checked, report = validate_history(frame, "global", "NASDAQ", "1h", None, now, 0, True, now=now)
    assert report["missing_count"] == 0
    assert checked.signal_available_at.iloc[-1] == pd.Timestamp("2025-01-07T15:50Z")


def test_signal_waits_for_delayed_availability(monkeypatch):
    from test_backtest import _bullish_flat_fixture

    frame = _bullish_flat_fixture(monkeypatch)
    frame["signal_available_at"] = frame.index + pd.Timedelta(1, unit="D") + pd.Timedelta(20, unit="min")
    result = run_trend_breakout_backtest(frame, market="crypto")
    first = result["trades"][0]
    assert first["signal_close"] == frame.index[220].isoformat()
    assert first["entry_time"] == frame.index[221].isoformat()
    assert first["signal_close"] < first["signal_available_at"] < first["entry_time"]


def test_same_requested_period_comparison_depends_on_effective_window(monkeypatch):
    frame = quotes(320)
    monkeypatch.setattr(app.state.market_service, "candles", lambda *args, **kwargs: (frame.copy(), "fixture"))
    client = loopback_client(app)
    endpoint = "/api/backtests/trend-breakout"
    base = dict(instrument_id="crypto:BINANCE:BTCUSDT", evaluation_end=str(frame.index[-1].date()))
    long = dict(strategy_config={"sma_slow_period": 250})
    undated = [client.post(endpoint, json={**base, **extra}).json() for extra in ({}, long)]
    assert undated[0]["comparison_identity"] != undated[1]["comparison_identity"]
    start = str(frame.index[280].date())
    dated = [client.post(endpoint, json={**base, **extra, "evaluation_start": start}).json() for extra in ({}, long)]
    assert dated[0]["comparison_identity"] == dated[1]["comparison_identity"]
    assert dated[0]["effective_start"] == dated[1]["effective_start"]


def test_jobs_coalesce_queue_and_cancel_without_running_queued_work():
    jobs = ResearchJobs()
    started, release = Event(), Event()
    runs = []

    def active():
        started.set()
        release.wait(5)
        check_cancelled()
        return {}

    try:
        first = jobs.start("a", "BTCUSDT", active)
        assert started.wait(5)
        assert jobs.start("a", "BTCUSDT", active)["id"] == first["id"]
        second = jobs.start("b", "ETHUSDT", lambda: runs.append("queued") or {})
        assert second["stage"] == "queued"
        jobs.get(second["id"], cancel=True)
        jobs.get(first["id"], cancel=True)
        release.set()
        assert wait_for_job(lambda: jobs.get(first["id"]))["stage"] == "cancelled"
        assert wait_for_job(lambda: jobs.get(second["id"]))["stage"] == "cancelled"
        assert not runs
    finally:
        release.set()
        jobs.close()


def test_lost_duplicate_submission_can_poll_its_original_id_after_restart(tmp_path):
    database = tmp_path / "portfolio.sqlite3"
    jobs = ResearchJobs(database)
    started, release = Event(), Event()
    primary, alias = "a" * 32, "b" * 32

    def run():
        started.set()
        assert release.wait(5)
        return {"experiment_id": "c" * 64}

    try:
        jobs.start("request", "BTCUSDT", run, request_id=primary)
        assert started.wait(5)
        accepted = jobs.start("request", "BTCUSDT", lambda: pytest.fail("duplicate work"), request_id=alias)
        assert accepted["id"] == alias
        assert [job["id"] for job in jobs.active()] == [primary]
        with pytest.raises(HTTPException, match="different configuration"):
            jobs.start("different", "BTCUSDT", run, request_id=alias)
        release.set()
        assert wait_for_job(lambda: jobs.get(alias))["result"]["experiment_id"] == "c" * 64
    finally:
        release.set()
        jobs.close()
    restarted = ResearchJobs(database)
    try:
        assert restarted.get(alias)["id"] == alias
        assert restarted.get(alias)["experiment_id"] == "c" * 64
        assert restarted.start("request", "BTCUSDT", run, request_id=alias)["stage"] == "completed"
    finally:
        restarted.close()


def test_completion_journal_failure_is_visible(monkeypatch, tmp_path):
    jobs = ResearchJobs(tmp_path / "portfolio.sqlite3")
    record = jobs._record

    def fail_completed(job):
        if job.stage == "completed":
            raise sqlite3.OperationalError("fixture disk write failure")
        record(job)

    monkeypatch.setattr(jobs, "_record", fail_completed)
    try:
        accepted = jobs.start("request", "BTCUSDT", lambda: {"experiment_id": "c" * 64})
        finished = wait_for_job(lambda: jobs.get(accepted["id"]))
        assert finished["stage"] == "failed"
        assert finished["result"] is None
        assert finished["error"]["detail"]["code"] == "research_journal_unavailable"
    finally:
        jobs.close()


def test_compatibility_simulation_cannot_bypass_worker_and_cancels_when_disconnected():
    async def scenario():
        jobs = ResearchJobs()
        release = Event()
        entered = Event()

        def backtest():
            entered.set()
            assert release.wait(5)
            return {}

        async def disconnected():
            return True

        try:
            active = jobs.start("request", "BTCUSDT", backtest)
            assert await asyncio.to_thread(entered.wait, 5)
            with pytest.raises(HTTPException) as dropped:
                await jobs.run_compatibility(lambda: pytest.fail("ran around the occupied worker"), disconnected)
            assert dropped.value.status_code == 499
            release.set()
            assert (await asyncio.to_thread(wait_for_job, lambda: jobs.get(active["id"])))["stage"] == "completed"
        finally:
            release.set()
            await asyncio.to_thread(jobs.close)

    asyncio.run(scenario())


def test_seeded_study_grid_is_bounded_and_deterministic():
    plan = StudyRequest(experiments=["a" * 64], train_end="2025-01-01", holdout_start="2025-02-01",
                        step_days=31, trial_budget=10, search="random", random_candidates=4,
                        ranges={"sma_slow_period": [200, 250, 300], "rsi_period": [10, 12, 15]})
    assert plan.configurations() == plan.configurations()
    assert len(plan.configurations()) == 4
    assert required_warmup_bars(StrategyConfig(sma_slow_period=250)) == 270
    with pytest.raises(ValueError, match="trial budget"):
        plan.model_copy(update={"trial_budget": 9}).configurations()


def test_strict_intraday_equity_uses_retained_rows_beyond_remote_window(tmp_path, monkeypatch):
    market = MarketService(Settings(database_path=str(tmp_path / "retained.db"), _env_file=None))
    key = market.key("MSFT", "global", "NASDAQ", "1h")
    start, end = pd.Timestamp("2023-06-01", tz="UTC"), pd.Timestamp("2023-10-01", tz="UTC")
    scheduled = windows("global", "NASDAQ", "1h", start, end)
    scheduled = scheduled.loc[(scheduled.index >= start) & (scheduled.closed <= end)]
    fixture = quotes(len(scheduled))
    fixture.index = scheduled.index
    fixture.attrs.update(close_times={ts.isoformat(): close.isoformat() for ts, close in scheduled.closed.items()},
                         partial_times=[ts.isoformat() for ts in scheduled.index[~scheduled.full]])
    series = market.repository.series(key)["id"]
    market.repository.merge(series, fixture, source="fixture", coverage=(epoch(start), epoch(end)))
    monkeypatch.setattr(market, "_fetch_window", lambda *args: pytest.fail("Expired history must never be requested"))
    monkeypatch.setitem(app.state._state, "market_service", market)
    try:
        client = loopback_client(app)
        payload = dict(instrument_id="global:NASDAQ:MSFT", interval="1h", evaluation_start="2023-08-01",
                       evaluation_end="2023-09-29")
        check = client.post("/api/backtests/preflight", json=payload)
        assert check.json()["runnable"], check.text
        result = client.post("/api/backtests/trend-breakout", json=payload)
        assert result.status_code == 200, result.text
        assert result.json()["validation"]["provider_retention_start"] > "2023-10-01"
    finally:
        market.close()


def test_backtest_history_repairs_only_newly_discovered_gap(tmp_path, monkeypatch):
    service = MarketService(Settings(database_path=str(tmp_path / "repair.db"), _env_file=None))
    fixture = quotes(3)
    delta = pd.Timedelta(1, unit="D")
    fixture.attrs.update(observed_at="2025-01-05T00:00:00Z",
                         close_times={ts.isoformat(): (ts + delta).isoformat() for ts in fixture.index})
    first, missing, last = fixture.index
    windows_requested = []

    def fetch(key, market, exchange, start, stop):
        windows_requested.append((start, stop))
        return fixture.drop(missing) if len(windows_requested) == 1 else fixture.loc[[missing]]

    monkeypatch.setattr(service, "_fetch_window", fetch)
    try:
        result, _ = service.candles("BTCUSDT", market="crypto", exchange="BINANCE", interval="1d",
                                    start_at=first, end_at=last + delta, repair_history=True)
        assert result.index.equals(fixture.index)
        assert windows_requested == [(epoch(first), epoch(last + delta)), (epoch(missing), epoch(missing + delta))]
        assert result.attrs["gap_repair_status"]["repaired"] == 1
    finally:
        service.close()


@pytest.mark.parametrize(("interval", "complete"), [("1h", True), ("4h", True), ("1h", False)])
def test_yahoo_tries_alternate_source_once_for_exhausted_gap(tmp_path, monkeypatch, interval, complete):
    from app.core.candle_repository import stamp

    service = MarketService(Settings(database_path=str(tmp_path / "retry.db"), _env_file=None))
    now = pd.Timestamp.now(tz="UTC")
    schedule = windows("global", "NASDAQ", "1h", now - pd.Timedelta(days=9), now)
    tails = schedule.loc[(~schedule.full) & (schedule.closed < now - pd.Timedelta(days=1))
                         & (schedule.closed - schedule.opened == pd.Timedelta(minutes=30))]
    tail = tails.iloc[-1]
    opened, closed = tail.opened, tail.closed
    start = closed - pd.Timedelta(hours=6, minutes=30)
    prior = quotes(6).set_axis(pd.date_range(start, opened, freq="h", inclusive="left"))
    prior.attrs["close_times"] = {ts.isoformat(): (ts + pd.Timedelta(hours=1)).isoformat() for ts in prior.index}
    native = service.repository.series(service.key("AAPL", "global", "NASDAQ", "1h"))["id"]
    repo = service.repository
    repo.merge(native, prior, source="fixture", coverage=(epoch(start), epoch(closed)),
               issues=((epoch(opened), epoch(closed), "missing_observations", 1),), repair_immediately=True)
    native_key = service.key("AAPL", "global", "NASDAQ", "1h")
    last_success = repo.series(native_key)["last_success"]
    gap, = repo.due_repairs(native, epoch(start), epoch(closed), epoch(now) + 1000, None)
    for attempts in range(4):
        repo.attempt_repair({**gap, "attempts": attempts}, epoch(now))
    calls = []

    def fetch(key, market, exchange, left, right):
        assert (key.timeframe, stamp(left), stamp(right)) == ("15m", opened, closed)
        calls.append(left)
        frame = quotes(2 if complete else 1).set_axis(pd.date_range(opened, periods=2 if complete else 1, freq="15min"))
        frame.attrs.update(observed_at=now.isoformat(), close_times={
            ts.isoformat(): (ts + pd.Timedelta(minutes=15)).isoformat() for ts in frame.index})
        return frame

    monkeypatch.setattr(service, "_fetch_window", fetch)
    try:
        for _ in range(2):
            result, _ = service.candles("AAPL", market="global", exchange="NASDAQ", interval=interval,
                                        start_at=start, end_at=closed, repair_history=True)
            if complete:
                assert result.attrs["latest_close_at"] == closed.isoformat()
                assert not result.attrs["coverage_quality"]
            else:
                assert result.index[-1] < opened
                assert result.attrs["coverage_quality"] == {"missing_observations": 1}
        assert len(calls) == 1
        assert repo.series(native_key)["last_success"] == last_success
    finally:
        service.close()
