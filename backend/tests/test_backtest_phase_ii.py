from dataclasses import replace
from threading import Event
from time import monotonic, sleep

import numpy as np
import pandas as pd
import pytest
from app.research.registry import STRATEGIES, TREND, Decisions
from app.services.backtest import run_trend_breakout_backtest


def history(count: int) -> pd.DataFrame:
    index = pd.date_range("2025-01-01", periods=count, freq="h", tz="UTC")
    return pd.DataFrame(dict(open=100., high=101., low=99., close=100., volume=100.),
                        index=index)


@pytest.mark.parametrize("direction", ["LONG", "SHORT"])
@pytest.mark.parametrize("delay", [0, 1, 2])
def test_delayed_exit_survives_later_publications(monkeypatch, direction, delay):
    frame = history(228)
    closes = frame.index + pd.Timedelta(hours=1)
    frame["signal_available_at"] = closes
    if delay:
        frame.loc[frame.index[221:221 + delay], "signal_available_at"] = closes[221 + delay]
    entries = np.arange(len(frame)) == 219
    exits = np.arange(len(frame)) == 221
    empty = np.zeros(len(frame), dtype=bool)
    distance = np.full(len(frame), 10.)
    decisions = Decisions(entries if direction == "LONG" else empty,
                          entries if direction == "SHORT" else empty,
                          exits if direction == "LONG" else empty,
                          exits if direction == "SHORT" else empty,
                          distance, distance, "strategy_exit", {})
    monkeypatch.setitem(STRATEGIES, TREND.id, replace(TREND, decide=lambda *_: decisions))
    result = run_trend_breakout_backtest(frame, market="crypto", interval="1h")
    trade, = result["trades"]
    assert trade["entry_time"] == frame.index[220].isoformat()
    assert trade["exit_time"] == frame.index[222 + delay].isoformat()
    assert trade["exit_reason"] == "strategy_exit"


def test_only_evaluation_bar_has_no_published_signal():
    frame = history(221)
    frame["signal_available_at"] = frame.index + pd.Timedelta(hours=1, minutes=20)
    with pytest.raises(ValueError, match="No causally available"):
        run_trend_breakout_backtest(frame, market="crypto", interval="1h")


def test_delayed_stop_ratchets_before_gap_and_prevents_same_open_reversal(monkeypatch):
    frame = history(228)
    closes = frame.index + pd.Timedelta(hours=1)
    frame["signal_available_at"] = closes
    frame.loc[frame.index[221], "signal_available_at"] = closes[222]
    frame.loc[frame.index[221], ["high", "close"]] = [109, 108]
    frame.loc[frame.index[223], ["open", "high", "low", "close"]] = [104, 105, 103, 104]
    rows = np.arange(len(frame))
    empty = np.zeros(len(rows), dtype=bool)
    decisions = Decisions(rows == 219, rows == 222, empty, empty, np.full(len(rows), 10.),
                          np.where(rows == 221, 2., 10.), "fixture_exit", {})
    monkeypatch.setitem(STRATEGIES, TREND.id, replace(TREND, decide=lambda *_: decisions))
    free = run_trend_breakout_backtest(frame, market="crypto", interval="1h", direction_mode="long_short")
    cost = run_trend_breakout_backtest(frame, market="crypto", interval="1h", direction_mode="long_short",
                                       cost_bps_per_side=10, slippage_bps_per_side=2)
    trade, = cost["trades"]
    assert trade["exit_reason"] == "protective_stop"
    assert trade["exit_time"] == closes[222].isoformat() and trade["exit_price"] == 104
    assert free["final_equity"] > cost["final_equity"]
    assert cost["final_equity"] == pytest.approx(1000 + (4 - .204) * trade["quantity"], abs=1e-8)
    assert cost["total_slippage"] == pytest.approx(.0408 * trade["quantity"])
    assert cost["total_fees"] == pytest.approx(.1632 * trade["quantity"])


def test_stale_entry_expires_when_two_signals_arrive_between_opens(monkeypatch):
    frame = history(225)
    closes = frame.index + pd.Timedelta(hours=1)
    frame["signal_available_at"] = closes + pd.Timedelta(minutes=15)
    frame.loc[frame.index[219], "signal_available_at"] = frame.loc[frame.index[220], "signal_available_at"]
    rows = np.arange(len(frame))
    empty = np.zeros(len(rows), dtype=bool)
    decisions = Decisions(rows == 219, empty, empty, empty, np.full(len(rows), 10.),
                          np.full(len(rows), 10.), "fixture_exit", {})
    monkeypatch.setitem(STRATEGIES, TREND.id, replace(TREND, decide=lambda *_: decisions))
    result = run_trend_breakout_backtest(frame, market="crypto", interval="1h")
    assert result["signal_diagnostics"]["generated_entry_signals"] == 1
    assert result["trade_count"] == 0


def test_financial_statistics_reconcile_with_independent_reference():
    from math import sqrt
    from statistics import mean, stdev

    from app.services.performance_metrics import performance_metrics

    labels = pd.date_range("2024-01-01", periods=367, freq="D", tz="UTC")
    marks = [1000., 1075.] + [1025.] * 365
    values = [(85., 75., 5., 5., 1.), (-45., -50., 2., 3., 2.)]
    trades = [
        dict(gross_pnl=gross, net_pnl=net, total_costs=fee + slip, taker_fees=fee, slippage=slip,
             entry_time=labels[0].isoformat(), exit_earliest=labels[int(days)].isoformat(),
             exit_latest=labels[int(days)].isoformat(), entry_notional=1000, exit_notional=1000 + gross,
             holding_hours=days * 24, direction=direction, r_multiple=net / 50, net_return_pct=net / 10)
        for (gross, net, fee, slip, days), direction in zip(values, ("LONG", "SHORT"), strict=True)
    ]
    result = performance_metrics(trades=trades, equity_curve=[{"equity": x} for x in marks], labels=labels,
                                 valuation_times=labels, initial_capital=1000, equity=1025,
                                 elapsed_days=366, market="crypto", exchange=None, interval="1d",
                                 first_open=100., final_close=110., entry_cost_fraction=.001)
    changes = [after / before - 1 for before, after in zip(marks[:-1], marks[1:], strict=True)]
    cagr = 1.025 ** (365.2425 / 366) - 1
    expected = {
        "gross_pnl": 40, "net_pnl": 25, "final_equity": 1025, "max_drawdown_pct": -5000 / 1075,
        "profit_factor": 1.5, "win_rate_pct": 50, "average_winning_trade": 75, "average_losing_trade": -50,
        "expectancy_per_trade": 12.5, "payoff_ratio": 1.5, "cagr_pct": cagr * 100,
        "calmar_ratio": cagr / (50 / 1075), "sharpe_annualized": sqrt(365.2425) * mean(changes) / stdev(changes),
        "sortino_annualized": sqrt(365.2425) * mean(changes) / sqrt(mean(min(x, 0)**2 for x in changes)),
        "buy_hold_return_pct": 100 * (110 * .999 / (100 * 1.001) - 1),
        "average_duration_hours": 36, "exposure_pct_min": 300 / 366, "total_fees": 7, "total_slippage": 8,
    }
    for key, value in expected.items():
        assert result[key] == pytest.approx(value, rel=1e-10, abs=1e-8), key


@pytest.mark.parametrize(("pnl", "factor", "win_rate", "drawdown"), [
    (None, None, None, 0), (10, "infinite", 100, 0),
    (0, None, 0, 0), (-120, 0, 0, -120),
])
def test_financial_statistics_distinguish_undefined_ratios_from_zero(pnl, factor, win_rate, drawdown):
    from app.services.performance_metrics import performance_metrics

    labels = pd.date_range("2024-01-01", periods=367, freq="D", tz="UTC")
    final_equity = 100 + (pnl or 0)
    marks = [100.] * 366 + [final_equity]
    trades = [] if pnl is None else [
        dict(gross_pnl=pnl, net_pnl=pnl, total_costs=0, taker_fees=0, slippage=0,
             entry_time=labels[-2].isoformat(), exit_earliest=labels[-1].isoformat(),
             exit_latest=labels[-1].isoformat(), entry_notional=100, exit_notional=100 + abs(pnl),
             holding_hours=24, direction="SHORT", r_multiple=pnl / 5, net_return_pct=pnl),
    ]
    result = performance_metrics(trades=trades, equity_curve=[{"equity": equity} for equity in marks], labels=labels,
                                 valuation_times=labels, initial_capital=100, equity=final_equity, elapsed_days=366,
                                 market="crypto", exchange=None, interval="1d", first_open=100., final_close=100.,
                                 entry_cost_fraction=0)
    assert result["profit_factor"] == factor
    assert result["win_rate_pct"] == win_rate
    assert result["max_drawdown_pct"] == pytest.approx(drawdown)
    assert result["final_equity"] == 100 + result["net_pnl"]
    assert result["sortino_annualized"] is None
    if pnl in (None, 0, -120):
        assert result["sharpe_annualized"] is None
    if pnl == -120:
        assert result["cagr_pct"] is None and result["calmar_ratio"] is None

def test_canonical_comparison_covers_publication_and_survives_reopen(monkeypatch):
    from app.main import app
    from conftest import loopback_client

    frame = history(240)
    frame.attrs.update(last_bar_confirmed=True, adjustment_mode="raw", price_basis_status="verified")
    monkeypatch.setattr(app.state.market_service, "candles", lambda *a, **kw: (frame.copy(), "fixture"))
    client = loopback_client(app)
    payload = {"instrument_id": "crypto:BINANCE:BTCUSDT", "interval": "1h", "evaluation_end": "2025-01-10"}
    first = client.post("/api/backtests/trend-breakout", json=payload).json()
    archived = client.get(f"/api/backtests/experiments/{first['experiment_id']}").json()
    assert first["comparison_hash"] == archived["comparison_hash"]
    frame["signal_available_at"] = frame.index + pd.Timedelta(minutes=61)
    second = client.post("/api/backtests/trend-breakout", json=payload).json()
    assert second["comparison_hash"] != first["comparison_hash"]


def test_queued_cancel_releases_capacity_immediately():
    from app.research.jobs import ResearchJobs

    jobs = ResearchJobs()
    running, release = Event(), Event()

    def block():
        running.set()
        assert release.wait(5)
        return {}

    try:
        jobs.start("running", "running", block)
        assert running.wait(5)
        queue = [jobs.start(str(i), str(i), lambda: {}) for i in range(3)]
        assert jobs.get(queue[1]["id"], cancel=True)["stage"] == "cancelled"
        assert jobs.start("replacement", "replacement", lambda: {})["stage"] == "queued"
    finally:
        release.set()
        jobs.close()


def test_accepted_request_is_idempotent_and_recoverable(tmp_path):
    from app.research.jobs import ResearchJobs

    identity = "a" * 32
    database = tmp_path / "market.sqlite"
    ran = Event()

    def run():
        ran.set()
        return {"experiment_id": "b" * 64}

    jobs = ResearchJobs(database)
    try:
        first = jobs.start("same", "BTCUSDT", run, request_id=identity)
        assert first["id"] == identity
        assert ran.wait(5)
        assert jobs.start("same", "BTCUSDT", run, request_id=identity)["id"] == identity
    finally:
        jobs.close()
    resumed = ResearchJobs(database)
    try:
        assert resumed.get(identity)["experiment_id"] == "b" * 64
    finally:
        resumed.close()


def test_public_api_accepts_independent_strategy_parameters(monkeypatch):
    from app.core.models import BacktestRequest
    from app.research.registry import Strategy
    from pydantic import BaseModel, Field

    class Parameters(BaseModel):
        period: int = Field(ge=2, le=15)

    def decisions(frame, config, *_):
        assert isinstance(config, Parameters)
        empty = np.zeros(len(frame), dtype=bool)
        return Decisions(empty, empty, empty, empty, empty, empty, "fixture_exit", {})

    monkeypatch.setitem(STRATEGIES, "independent", Strategy(
        "independent", "1", "Test independent schema", ("1h",), ("normalized",),
        Parameters, (), lambda config: config.period, decisions, name="Independent fixture",
    ))
    assert STRATEGIES["independent"].default_warmup() is None
    payload = BacktestRequest(strategy_id="independent", strategy_config={"period": 4})
    assert payload.model_dump()["strategy_config"] == {"period": 4}
    result = run_trend_breakout_backtest(history(12), market="crypto", interval="1h",
                                         strategy_id=payload.strategy_id, strategy_config=payload.strategy_config)
    assert result["trade_count"] == 0 and result["strategy_config"] == {"period": 4}


def test_direct_trial_budget_reserves_out_of_sample_attempts():
    from app.research.validation import Plan, walk_forward
    from app.services.strategy_config import StrategyConfig

    frame = history(30)
    frame["expected_close_at"] = frame.index + pd.Timedelta(hours=1)
    plan = Plan((StrategyConfig(),), frame.index[10], frame.index[20], 1, 2, 1)
    with pytest.raises(ValueError, match="trial budget"):
        list(walk_forward({"asset": frame}, plan, Event(), lambda *a, **kw: pytest.fail("trial was not funded")))


def test_corrupt_uncached_experiment_index_uses_authoritative_manifest(tmp_path):
    from app.research.experiments import index_record, store, write_index

    record = {"symbol": "BTCUSDT", "interval": "1d", "effective_start": "2025-01-01"}
    identity = store(tmp_path, record)
    write_index(tmp_path, identity, record)
    index = tmp_path / "index" / (identity + ".json")
    for content in (b"{", b'{"effective_start":42}'):
        index.write_bytes(content)
        assert index_record(tmp_path, identity) == record


def test_indian_cash_4h_replays_full_and_partial_buckets():
    from app.research.coverage import windows
    from app.services.aggregation import aggregate_candles
    from app.services.observations import observations

    start = pd.Timestamp("2025-01-06T03:45Z")
    finish = pd.Timestamp("2025-01-06T10:00Z")
    source = history(7).set_axis(pd.date_range(start, periods=7, tz="UTC", freq="h"))
    for exchange in ("NSE", "BSE"):
        bar = aggregate_candles(source, "india", exchange, "1h", "4h")
        execution, signals, ends = observations(bar, "4h", "india")
        expected = windows("india", exchange, "4h", start, finish).loc[start:finish]
        assert list(expected.full) == [True, False]
        assert bar.index.equals(expected.index)
        assert len(execution) == 2 and list(signals.index) == [start]
        assert list(ends) == [pd.Timestamp("2025-01-06T07:45Z"), finish]
        assert bar.volume.tolist() == [400, 300]


@pytest.mark.parametrize("exchange", ["NSE", "BSE"])
def test_indian_2025_muhurat_window_is_available_for_execution_only(exchange):
    from app.core.sessions import calendar_estimated
    from app.research.coverage import windows

    opens = pd.Timestamp("2025-10-21T08:15Z")
    closes = pd.Timestamp("2025-10-21T09:15Z")
    special = windows("india", exchange, "1h", opens, closes).loc[opens:closes]
    assert special.index.tolist() == [opens]
    assert special.closed.tolist() == [closes]
    assert special.full.tolist() == [False]
    assert calendar_estimated(exchange, opens + pd.Timedelta("1min"), closes)


def test_yahoo_repairs_short_session_using_only_verified_lower_bars(tmp_path, monkeypatch):
    from app.core.candle_repository import epoch, stamp
    from app.core.config import Settings
    from app.providers.base import ProviderError
    from app.services.market import MarketService

    service = MarketService(Settings(database_path=str(tmp_path / "market.db"), _env_file=None))
    today = pd.Timestamp.now(tz="UTC")
    from app.research.coverage import windows

    schedule = windows("global", "NASDAQ", "1h", today - pd.Timedelta(7, unit="D"), today)
    cut = schedule.loc[(~schedule.full) & (schedule.closed < today - pd.Timedelta(1, unit="D"))].iloc[-1]
    close = cut.closed
    opened = cut.opened
    start = opened - pd.Timedelta(1, unit="h")
    calls = []

    def fetch(key, market, exchange, left, right):
        calls.append((key.timeframe, left, right))
        if key.timeframe == "1h" and stamp(left) == opened:
            raise ProviderError("upstream hourly tail absent")
        if key.timeframe == "1h":
            interval = "1h"
            frame = history(1).set_axis(pd.DatetimeIndex([start]))
        else:
            interval = "15min"
            frame = history(2).set_axis(pd.date_range(opened, periods=2, freq=interval))
        frame.attrs.update(observed_at=today.isoformat(), close_times={
            ts.isoformat(): (ts + pd.Timedelta(interval)).isoformat() for ts in frame.index})
        return frame

    monkeypatch.setattr(service, "_fetch_window", fetch)
    try:
        result, _ = service.candles("AAPL", market="global", exchange="NASDAQ", interval="1h",
                                    start_at=start, end_at=close, repair_history=True)
        assert list(result.index) == [start, opened]
        assert result.loc[opened, "volume"] == 200
        assert result.attrs["partial_times"] == [opened.isoformat()]
        assert calls[-1] == ("15m", epoch(opened), epoch(close))
    finally:
        service.close()


def test_registered_study_is_sealed_then_revealed(monkeypatch):
    from app.main import app
    from conftest import loopback_client

    frame = history(24 * 22)
    frame.attrs.update(last_bar_confirmed=True, adjustment_mode="raw", price_basis_status="verified")
    monkeypatch.setattr(app.state.market_service, "candles", lambda *a, **kw: (frame.copy(), "fixture"))
    client = loopback_client(app)

    def submit(path, body):
        response = client.post("/api/backtests/" + path, json=body)
        assert response.status_code == 202, response.text
        location = "/api/backtests/jobs/" + response.json()["id"]
        deadline = monotonic() + 20
        while monotonic() < deadline:
            status = client.get(location).json()
            if status["stage"] in {"completed", "failed", "partially_completed"}:
                return status
            sleep(.02)
        pytest.fail(f"Job did not finish: {status}")

    saved = submit("research-datasets", {"instrument_id": "crypto:BINANCE:BTCUSDT", "interval": "1h",
                                         "evaluation_end": "2025-01-22"})
    assert saved["stage"] == "completed", saved
    identity = saved["result"]["dataset_id"]
    common = dict(datasets=[identity], train_end="2025-01-13", holdout_start="2025-01-18", step_days=10,
                  trial_budget=4, candidates=[{}], criterion="net_return_pct", minimum_trades=0)
    premature = submit("studies", {**common, "reveal_holdout": True})
    assert premature["stage"] == "failed" and premature["result"]["study_status"] == "no_valid_trials"
    assert "sealed study" in premature["result"]["failures"][0]["message"]
    sealed = submit("studies", common)
    assert sealed["stage"] == "completed", sealed
    assert [t["stage"] for t in sealed["result"]["trials"]] == ["train", "validation", "train"]
    assert sealed["result"]["holdout_visibility"][identity] == "sealed_in_tradely"
    revealed = submit("studies", {**common, "reveal_holdout": True})["result"]
    assert revealed["holdout_visibility"][identity] == "first_recorded_reveal"
    assert revealed["executed_trials"] == 1 and revealed["reused_trials"] == 3
    assert revealed["executed_trial_counts"] == {"train": 0, "validation": 0, "holdout": 1}
    assert revealed["trials"][-1]["stage"] == "holdout"
    repeated = submit("studies", {**common, "reveal_holdout": True})["result"]
    assert repeated["holdout_visibility"][identity] == "reused_in_tradely"
    partial = submit("studies", {**common, "datasets": [identity, "a" * 64], "trial_budget": 8})
    assert partial["stage"] == "partially_completed"


def test_hot_archive_queries_skip_gzip_and_respect_stable_order(tmp_path, monkeypatch):
    from app.research import read_index
    from app.research.coverage import validate_history
    from app.research.experiments import archive

    frame = history(240)
    prepared, _ = validate_history(frame, "crypto", "BINANCE", "1h", None,
                                   frame.index[-1] + pd.Timedelta(hours=1), 220, True)
    result = run_trend_breakout_backtest(prepared, market="crypto", interval="1h")
    trade = dict(direction="LONG", entry_time=frame.index[222].isoformat(), exit_time=frame.index[224].isoformat(),
                 exit_reason="strategy_exit", net_pnl=2., total_costs=0.5, quantity=2.)
    result["trades"] = [trade, {**trade, "direction": "SHORT"}, {**trade, "net_pnl": -2.}]
    database = tmp_path / "test.sqlite"
    identity = archive(database, result, {}, prepared)
    query = dict(offset=0, limit=2, direction=None, outcome=None, reason=None, start=None, end=None,
                 exit_start=None, exit_end=None, search="", sort="net_pnl", descending=True)
    assert read_index.trade_page(database, identity, **query)["trades"] == result["trades"][:2]
    window = read_index.price_window(database, identity, frame.index[110], 10)
    monkeypatch.setattr(read_index, "load", lambda *a: pytest.fail("decompressed hot archive"))
    assert read_index.price_window(database, identity, frame.index[110], 10) == window
    assert window[0]["timestamp"] == frame.index[105].isoformat()
    assert read_index.trade_page(database, identity, **{**query, "outcome": "loss"})["total"] == 1
    assert read_index.trade_page(database, identity, **{**query, "exit_start": "2026"})["total"] == 0
    assert read_index.compact_experiment(database, identity)["compact"]


def test_research_bundle_preserves_registration_and_prior_reveals(tmp_path):
    from app.research.experiments import load, store
    from app.research.recovery import export_bundle, restore_bundle
    from app.research.study_requests import record_holdout, research_dataset_root

    database = tmp_path / "original.db"
    studies = tmp_path / "original.db.studies"
    studies.mkdir()
    target = tmp_path / "research.bundle"
    restored = tmp_path / "restored.db"
    snapshot = {"registered": {"instrument": "asset"}, "labels": [], "columns": {}}
    identity = store(research_dataset_root(database), snapshot)
    assert record_holdout(studies, "asset", "2025-01-01", "2025-03-01", "f" * 64) == "first_recorded_reveal"
    export_bundle(database, target, studies)
    restore_bundle(restored, target, apply=True)
    assert load(research_dataset_root(restored), identity) == snapshot
    assert record_holdout(tmp_path / "restored.db.studies", "asset", "2025-02-01", "2025-04-01", "a" * 64) == "reused_in_tradely"
