import pandas as pd
import pytest
from app.core.models import RuleWindow, VenueAssumptions
from app.research.coverage import validate_history
from app.services.backtest import run_trend_breakout_backtest as run
from test_backtest import _bullish_flat_fixture


def series():
    return pd.DataFrame(dict(open=100., high=101., low=99., close=100., volume=200.),
                        index=pd.date_range("2024", periods=260, freq="D", tz="UTC"))


@pytest.mark.parametrize("gap", [0, 219, 220, 221, 222, 240, 259])
def test_required_execution_signal_and_warmup(gap):
    frame = series()
    index = frame.index
    frame = frame.drop(index[gap])
    args = (frame, "crypto", "BINANCE", "1d", index[220], index[-1]+pd.Timedelta(1, unit="D"), 220)
    with pytest.raises(ValueError, match="coverage"):
        validate_history(*args, True)
    _, report = validate_history(*args, False)
    assert report["status"] == "exploratory" and report["issues"]


def test_completed_history_and_forming_tail():
    frame = series()
    index = frame.index
    args = (frame, "crypto", "BINANCE", "1d", index[220], index[-1], 220, True)
    result, report = validate_history(*args)
    assert result.index[-1] == index[-2] and not report["missing_count"]
    frame.attrs["incomplete_times"] = [index[221].isoformat()]
    with pytest.raises(ValueError, match="missing"):
        validate_history(*args)


def test_holiday_and_short_session():
    frame = series().iloc[:3].copy()
    frame.index = pd.to_datetime(["2025-07-02", "2025-07-03", "2025-07-07"], utc=True)
    checked, report = validate_history(frame, "global", "NASDAQ", "1d", frame.index[1],
                                       pd.Timestamp("2025-07-08", tz="UTC"), 1, True)
    assert not report["issues"]
    assert checked.expected_close_at.iloc[1] == pd.Timestamp("2025-07-03T17:00Z")
    assert checked.execution_open.iloc[1] == pd.Timestamp("2025-07-03T13:30Z")


def test_stop_gap_reproduction_and_precision(monkeypatch):
    frame = _bullish_flat_fixture(monkeypatch, 245)
    frame.iloc[222, 2] = 90
    assert run(frame)["net_pnl"] == -5
    assert run(frame.drop(frame.index[222]))["net_pnl"] == 0
    frame.index = pd.date_range("2025", periods=len(frame), freq="D", tz="UTC")
    with pytest.raises(ValueError, match="missing"):
        validate_history(frame.drop(frame.index[222]), "crypto", "BINANCE", "1d", frame.index[220],
                         frame.index[-1], 220, True)
    frame = _bullish_flat_fixture(monkeypatch)
    frame.iloc[220, 2] = 90
    result = run(frame)
    stop = result["trades"][0]
    assert stop["exit_time"] is stop["holding_hours"] is None
    assert stop["entry_time"] == stop["exit_earliest"] < stop["exit_latest"]
    marks = [p["timestamp"] for p in result["equity_curve"]]
    assert marks == sorted(set(marks)) and marks[-1] == result["effective_end"]


@pytest.mark.parametrize("gap", [False, True])
def test_equivalent_impossible_exits(monkeypatch, gap):
    from app.services.execution import ExecutionIncomplete

    frame = _bullish_flat_fixture(monkeypatch)
    rules = VenueAssumptions(quantity_step=1, min_quantity=1, min_notional=190, fractional=False,
                             source="fixture", instrument_id="test", price_tick=.05, short_allowed=False)
    if gap:
        frame.iloc[222, [0, 2]] = 80
    else:
        frame.iloc[-1, 3] = 100.01
    window = RuleWindow(effective_from=frame.index[0], effective_until=frame.index[-1]+pd.Timedelta(1, unit="D"),
                        rules=rules)
    for kwargs in (dict(venue_rules=rules), dict(rule_windows=(window,))):
        with pytest.raises(ExecutionIncomplete, match="Unexecutable") as failed:
            run(frame, **kwargs)
        report = failed.value.report
        assert report["code"] == "incomplete_execution"
        assert report["event"] == ("protective_stop" if gap else "end_of_test")
        assert report["position"]["quantity"] == 2
        assert report["realized_equity"] == 1000
        assert report["marked_equity"] == pytest.approx(960 if gap else 1000.02)


def test_strategy_specific_columns_equal_full_calculation_and_preserve_prefix():
    import numpy as np
    from app.services.indicators import compute_indicators, trend_indicators
    from app.services.strategy_config import StrategyConfig

    rng = np.random.default_rng(161)
    frame = series()
    frame["close"] += rng.uniform(-1, 1, len(frame))
    for config in (StrategyConfig(), StrategyConfig(sma_fast_period=30, atr_period=9, rsi_period=8)):
        narrow = trend_indicators(frame, strategy_config=config)
        full = compute_indicators(frame, strategy_config=config)
        pd.testing.assert_frame_equal(narrow, full[narrow.columns])
        pd.testing.assert_frame_equal(narrow.iloc[:245], trend_indicators(frame.iloc[:245], strategy_config=config))


def test_volume_diagnostics_do_not_count_truncation_as_corruption():
    from app.providers.base import normalize_candles
    frame = series()
    frame["volume"] = frame.volume.astype(object)
    frame.iloc[-1, 4] = "invalid"
    result = normalize_candles(frame, max_candles=10)
    assert result.attrs["invalid_rows"] == 1 and result.attrs["history_truncated"]
    assert result.index[-1] == frame.index[-2]


def test_dated_equity_intraday_breaks_and_weekly_sampling():
    from app.research.coverage import windows
    from app.services.performance_metrics import _risk_returns

    start = pd.Timestamp("2025-07-02", tz="UTC")
    end = pd.Timestamp("2025-07-08", tz="UTC")
    hours = windows("global", "NASDAQ", "1h", start, end)
    hours = hours.loc[(hours.index >= start) & (hours.closed <= end)]
    assert len(hours) == 18
    assert hours.full.sum() == 15
    curve = pd.Series([100, 110, 165], index=pd.to_datetime(["2025-01-06", "2025-01-13", "2025-01-27"], utc=True))
    assert _risk_returns(curve, "crypto", "BINANCE", "1wk")[0].tolist() == pytest.approx([.1])


def test_randomized_cost_inclusive_risk_and_allocation():
    import random

    from app.services.execution import size_order

    randomizer = random.Random(417)
    for _ in range(200):
        entry = randomizer.uniform(2, 10000)
        capital = randomizer.uniform(500, 100000)
        risk = randomizer.uniform(.001, .02)
        allocation = randomizer.uniform(.1, 1)
        rate = randomizer.uniform(0, .05)
        direction = randomizer.choice(("LONG", "SHORT"))
        distance = randomizer.uniform(.001, .4) * entry
        stop = entry + (distance if direction == "SHORT" else -distance)
        size = size_order(capital, risk, allocation, entry, stop, rate, direction, None)
        q = size["quantity"]
        assert 0 < q * entry * (1 + rate) <= capital * allocation + 1e-8
        assert size["initial_risk"] == pytest.approx(q * (distance + rate * (entry + stop)))
        assert size["initial_risk"] <= capital * risk + 1e-8


@pytest.mark.parametrize("issue", ["unavailable_observations", "invalid_observations", "incomplete_aggregation"])
def test_unresolved_provider_repairs_block_strict(issue):
    frame = series()
    frame.attrs["coverage_quality"] = {issue: 1}
    with pytest.raises(ValueError, match="unresolved"):
        validate_history(frame, "crypto", "BINANCE", "1d", None, frame.index[-1], 220, True)


def test_unknown_and_estimated_session_policies():
    frame = series()
    with pytest.raises(ValueError, match="calendar unavailable"):
        validate_history(frame, "global", "unknown", "1d", None, frame.index[-1], 220, True)
    _, report = validate_history(frame, "global", "unknown", "1d", None, frame.index[-1], 220, False)
    assert report["issues"] == ["unknown calendar"]
    with pytest.raises(ValueError, match="estimated calendar"):
        validate_history(frame, "india", "NSE", "1d", None, frame.index[-1], 220, True)


def test_week_including_independence_day_ends_at_short_session():
    from app.research.coverage import windows

    left = pd.Timestamp("2025-06-30", tz="UTC")
    row = windows("global", "NASDAQ", "1wk", left, left + pd.Timedelta(7, unit="D")).loc[left]
    assert row.closed == pd.Timestamp("2025-07-03T17:00Z")
    assert row.opened == pd.Timestamp("2025-06-30T13:30Z")
