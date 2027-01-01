import numpy as np
import pandas as pd
import pytest
from app.services.backtest import _risk_returns, _trade_streaks, run_trend_breakout_backtest
from app.services.strategy_config import StrategyConfig


def test_intraday_us_equity_ratios_use_session_closes_including_an_early_close():
    index = pd.to_datetime([
        "2025-07-02T19:30Z", "2025-07-03T16:30Z", "2025-07-03T17:00Z",
        "2025-07-07T18:30Z", "2025-07-08T19:30Z", "2025-07-09T19:30Z",
    ])
    curve = pd.Series([100, 105, 900, 200, 110, 121], index=index)
    returns, annualization, frequency = _risk_returns(curve, "global", "NASDAQ", "1h")
    assert returns.tolist() == pytest.approx([0.05, 0.10])
    assert annualization == 252
    assert frequency == "daily"


def test_intraday_crypto_ratios_sample_utc_day_closes():
    index = pd.to_datetime(["2025-01-01T20:00Z", "2025-01-02T12:00Z", "2025-01-02T20:00Z"])
    curve = pd.Series([100, 90, 105], index=index)
    returns, annualization, frequency = _risk_returns(curve, "crypto", "BINANCE", "4h")
    assert returns.tolist() == pytest.approx([0.05])
    assert annualization == 365.2425
    assert frequency == "daily"


@pytest.mark.parametrize(
    ("market", "exchange", "dates", "factor"),
    [
        ("crypto", "BINANCE", ["2025-07-02", "2025-07-03", "2025-07-05", "2025-07-06"], 365.2425),
        ("global", "NASDAQ", ["2025-07-02", "2025-07-03", "2025-07-08", "2025-07-09"], 252),
    ],
)
def test_daily_ratios_exclude_returns_across_missing_days_or_sessions(market, exchange, dates, factor):
    curve = pd.Series([100, 110, 300, 330], index=pd.to_datetime(dates, utc=True))
    returns, annualization, frequency = _risk_returns(curve, market, exchange, "1d")
    assert returns.tolist() == pytest.approx([0.1, 0.1])
    assert (annualization, frequency) == (factor, "daily")


def test_break_even_trades_end_both_streaks():
    assert _trade_streaks([1, 1, 0, 1, -1, -2, -3, 0, -1]) == (2, 3)


def test_requested_window_uses_prior_candles_only_for_warmup():
    index = pd.date_range("2024-01-01", periods=285, freq="D", tz="UTC")
    frame = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0,
                          "close": 100.0, "volume": 1000.0}, index=index)
    complete = run_trend_breakout_backtest(frame, evaluation_start=index[250])
    assert complete["available_warmup_bars"] == 250
    assert complete["effective_start"] == index[250].isoformat()
    assert complete["effective_bars"] == 35
    incomplete = run_trend_breakout_backtest(frame, evaluation_start=index[150])
    assert incomplete["available_warmup_bars"] == 150
    assert incomplete["effective_start"] == index[220].isoformat()
    assert any("Only 150 completed candles" in warning for warning in incomplete["limitations"])


def test_backtest_requires_enough_history():
    index = pd.date_range("2025-01-01", periods=100, freq="B", tz="UTC")
    frame = pd.DataFrame({
        "open": np.arange(100) + 10.0,
        "high": np.arange(100) + 11.0,
        "low": np.arange(100) + 9.0,
        "close": np.arange(100) + 10.5,
        "volume": np.full(100, 100_000.0),
    }, index=index)
    with pytest.raises(ValueError, match="221 candles"):
        run_trend_breakout_backtest(frame)


def test_backtest_reports_configured_dynamic_warmup_requirement():
    index = pd.date_range("2025-01-01", periods=300, freq="B", tz="UTC")
    frame = pd.DataFrame({
        "open": 100.0, "high": 101.0, "low": 99.0,
        "close": 100.0, "volume": 1000.0,
    }, index=index)
    config = StrategyConfig(sma_fast_period=100, sma_slow_period=400)
    with pytest.raises(ValueError, match="421 candles are required.*300 completed candles"):
        run_trend_breakout_backtest(frame, strategy_config=config)


def test_backtest_returns_expected_metrics_and_cost_model():
    rows = 300
    close = np.linspace(100, 300, rows)
    index = pd.date_range("2024-01-01", periods=rows, freq="B", tz="UTC")
    frame = pd.DataFrame({
        "open": close - 0.1, "high": close + 0.2, "low": close - 0.5,
        "close": close, "volume": np.full(rows, 100_000.0),
    }, index=index)
    result = run_trend_breakout_backtest(frame, cost_bps_per_side=15)
    assert result["cost_bps_per_side"] == 15
    assert "max_drawdown_pct" in result
    assert "trades" in result
    assert result["limitations"]
    assert result["annualization_factor"] == 252
    for trade in result["trades"]:
        assert trade["net_pnl"] == pytest.approx(trade["gross_pnl"] - trade["total_costs"])
    assert result["final_equity"] == pytest.approx(
        result["initial_capital"] + sum(trade["net_pnl"] for trade in result["trades"])
    )


def test_backtest_charges_each_side_once_for_end_of_test_exit(monkeypatch):
    index = pd.date_range("2025-01-01", periods=241, freq="B", tz="UTC")
    frame = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000.0}, index=index)
    indicators = frame.copy()
    for column, value in {"sma_50": 99.0, "sma_200": 98.0, "rsi_14": 60.0, "adx": 25.0,
                          "atr_14": 1.0, "donchian_upper_20": 99.0, "rvol_20": 1.2}.items():
        indicators[column] = value
    indicators.loc[indicators.index[:201], "sma_200"] = 97.0
    monkeypatch.setattr("app.services.backtest.compute_indicators", lambda _: indicators)
    result = run_trend_breakout_backtest(frame, initial_capital=10_000, risk_fraction=0.01, cost_bps_per_side=10)
    assert result["trade_count"] == 1
    trade = result["trades"][0]
    expected_costs = (trade["entry_price"] + trade["exit_price"]) * trade["quantity"] * 0.001
    assert trade["total_costs"] == pytest.approx(expected_costs)
    assert trade["net_pnl"] == pytest.approx(trade["gross_pnl"] - expected_costs)


def test_long_short_backtest_opens_and_accounts_for_short_exposure(monkeypatch):
    index = pd.date_range("2025-01-01", periods=241, freq="B", tz="UTC")
    frame = pd.DataFrame(
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000.0},
        index=index,
    )
    frame.iloc[220, frame.columns.get_loc("open")] = 98.0
    frame.iloc[220, frame.columns.get_loc("high")] = 99.0
    frame.iloc[220, frame.columns.get_loc("low")] = 97.0
    frame.iloc[220, frame.columns.get_loc("close")] = 98.0
    frame.iloc[-1, frame.columns.get_loc("high")] = 101.0
    frame.iloc[-1, frame.columns.get_loc("low")] = 94.0
    frame.iloc[-1, frame.columns.get_loc("close")] = 95.0

    indicators = frame.copy()
    for column, value in {
        "sma_50": 101.0,
        "sma_200": 102.0,
        "rsi_14": 40.0,
        "adx": 25.0,
        "atr_14": 1.0,
        "donchian_upper_20": 101.0,
        "rvol_20": 1.2,
    }.items():
        indicators[column] = value
    indicators.loc[indicators.index[:201], "sma_200"] = 103.0
    monkeypatch.setattr("app.services.backtest.compute_indicators", lambda _: indicators)

    result = run_trend_breakout_backtest(
        frame,
        initial_capital=10_000,
        risk_fraction=0.01,
        cost_bps_per_side=10,
        direction_mode="long_short",
    )

    assert result["direction_mode"] == "long_short"
    assert result["trade_count"] == 1
    trade = result["trades"][0]
    assert trade["direction"] == "SHORT"
    assert trade["gross_pnl"] > 0
    assert trade["net_pnl"] == pytest.approx(trade["gross_pnl"] - trade["total_costs"])
    assert trade["exit_reason"] == "end_of_test"

    short_only = run_trend_breakout_backtest(
        frame,
        initial_capital=10_000,
        risk_fraction=0.01,
        cost_bps_per_side=10,
        direction_mode="short_only",
    )
    assert short_only["trade_count"] == 1
    assert short_only["trades"][0]["direction"] == "SHORT"

    frame.loc[index[222], ["open", "high", "low", "close"]] = [105.0, 106.0, 104.0, 105.0]
    stopped = run_trend_breakout_backtest(
        frame,
        initial_capital=10_000,
        risk_fraction=0.01,
        cost_bps_per_side=10,
        direction_mode="long_short",
    )
    stop_trade = stopped["trades"][0]
    assert stop_trade["direction"] == "SHORT"
    assert stop_trade["exit_reason"] == "protective_stop"
    assert stop_trade["exit_price"] == 105.0
    expected_costs = (stop_trade["entry_price"] + 105.0) * stop_trade["quantity"] * 0.001
    assert stop_trade["total_costs"] == pytest.approx(expected_costs)
    assert stop_trade["net_pnl"] == pytest.approx(
        stop_trade["gross_pnl"] - expected_costs
    )


def test_long_only_backtest_does_not_open_short_on_bearish_breakout(monkeypatch):
    index = pd.date_range("2025-01-01", periods=241, freq="B", tz="UTC")
    frame = pd.DataFrame(
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000.0},
        index=index,
    )
    frame.iloc[220, frame.columns.get_loc("open")] = 98.0
    frame.iloc[220, frame.columns.get_loc("high")] = 99.0
    frame.iloc[220, frame.columns.get_loc("low")] = 97.0
    frame.iloc[220, frame.columns.get_loc("close")] = 98.0
    indicators = frame.copy()
    for column, value in {
        "sma_50": 101.0,
        "sma_200": 102.0,
        "rsi_14": 40.0,
        "adx": 25.0,
        "atr_14": 1.0,
        "donchian_upper_20": 101.0,
        "rvol_20": 1.2,
    }.items():
        indicators[column] = value
    indicators.loc[indicators.index[:201], "sma_200"] = 103.0
    monkeypatch.setattr("app.services.backtest.compute_indicators", lambda _: indicators)

    result = run_trend_breakout_backtest(frame, direction_mode="long_only")

    assert result["direction_mode"] == "long_only"
    assert result["trade_count"] == 0
    assert any("never opens a short" in limitation for limitation in result["limitations"])


def test_backtest_ignores_unfinished_signal_candle(monkeypatch):
    index = pd.date_range("2025-01-01", periods=241, freq="B", tz="UTC")
    frame = pd.DataFrame(
        {
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "volume": 1000.0,
            "is_final": True,
        },
        index=index,
    )
    frame.iloc[220, frame.columns.get_loc("open")] = 98.0
    frame.iloc[220, frame.columns.get_loc("high")] = 99.0
    frame.iloc[220, frame.columns.get_loc("low")] = 97.0
    frame.iloc[220, frame.columns.get_loc("close")] = 98.0
    frame.iloc[220, frame.columns.get_loc("is_final")] = False
    indicators = frame.copy()
    for column, value in {
        "sma_50": 101.0,
        "sma_200": 102.0,
        "rsi_14": 40.0,
        "adx": 25.0,
        "atr_14": 1.0,
        "donchian_upper_20": 101.0,
        "rvol_20": 1.2,
    }.items():
        indicators[column] = value
    indicators.loc[indicators.index[:201], "sma_200"] = 103.0
    monkeypatch.setattr("app.services.backtest.compute_indicators", lambda _: indicators)

    result = run_trend_breakout_backtest(frame, direction_mode="long_short")

    assert result["trade_count"] == 0
    assert any("Unfinished candles were excluded" in item for item in result["limitations"])


def _bullish_flat_fixture(monkeypatch, rows: int = 241):
    index = pd.date_range("2025-01-01", periods=rows, freq="B", tz="UTC")
    frame = pd.DataFrame(
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1000.0},
        index=index,
    )
    indicators = frame.copy()
    for column, value in {
        "sma_50": 99.0,
        "sma_200": 98.0,
        "rsi_14": 60.0,
        "adx": 25.0,
        "atr_14": 1.0,
        "donchian_upper_20": 99.0,
        "rvol_20": 1.2,
    }.items():
        indicators[column] = value
    indicators.loc[indicators.index[:201], "sma_200"] = 97.0
    monkeypatch.setattr("app.services.backtest.compute_indicators", lambda _: indicators)
    return frame


@pytest.mark.parametrize("capital", [50.0, 1_000.0, 100_000.0])
def test_backtest_takes_trades_for_any_positive_capital(monkeypatch, capital):
    frame = _bullish_flat_fixture(monkeypatch)
    result = run_trend_breakout_backtest(
        frame, initial_capital=capital, risk_fraction=0.01, cost_bps_per_side=10,
    )
    assert result["trade_count"] == 1
    trade = result["trades"][0]
    assert 0 < trade["quantity"] <= (capital * 0.95) / 100.0
    assert result["final_equity"] == pytest.approx(
        result["initial_capital"] + sum(item["net_pnl"] for item in result["trades"])
    )


def test_backtest_returns_scale_consistently_across_capital(monkeypatch):
    frame = _bullish_flat_fixture(monkeypatch)
    small = run_trend_breakout_backtest(
        frame, initial_capital=500.0, risk_fraction=0.01, cost_bps_per_side=10,
    )
    large = run_trend_breakout_backtest(
        frame, initial_capital=500_000.0, risk_fraction=0.01, cost_bps_per_side=10,
    )
    assert small["trade_count"] == large["trade_count"] == 1
    assert small["net_return_pct"] == pytest.approx(large["net_return_pct"], rel=1e-6, abs=1e-9)


def test_flat_no_trade_benchmark_charges_both_sides_and_short_sample_has_no_cagr():
    index = pd.date_range("2025-01-01", periods=241, freq="D", tz="UTC")
    frame = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0,
                          "close": 100.0, "volume": 1000.0}, index=index)
    result = run_trend_breakout_backtest(frame, cost_bps_per_side=10)
    assert result["trade_count"] == 0
    expected = 100 * (0.999 / 1.001 - 1)
    assert result["buy_hold_return_pct"] == pytest.approx(expected)
    assert result["excess_return_pct"] == pytest.approx(-expected)
    assert result["cagr_pct"] is None
    assert result["calmar_ratio"] is None
    assert result["sortino_daily_annualized"] is None
    assert result["effective_bars"] == 21
    with pytest.raises(ValueError, match="chronological"):
        run_trend_breakout_backtest(frame.iloc[::-1])


@pytest.mark.parametrize("interval", ["1h", "2h", "4h"])
def test_shortened_entry_stop_and_missing_observations(monkeypatch, interval):
    frame = _bullish_flat_fixture(monkeypatch, 245)
    missing, partial = frame.index[220:222]
    frame.attrs.update(incomplete_times=[missing.isoformat()], partial_times=[partial.isoformat()])
    frame.loc[partial, "low"] = 90
    result = run_trend_breakout_backtest(frame, interval=interval, market="india", exchange="NSE",
                                         cost_bps_per_side=10, slippage_bps_per_side=2)
    trade = result["trades"][0]
    assert result["signal_bars"] == 243
    assert result["execution_bars"] == 244
    assert trade["entry_time"] == partial.isoformat()
    assert trade["exit_reason"] == "same_bar_protective_stop"
    assert trade["exit_price"] == 98
    assert trade["quantity"] == pytest.approx(5 / (2 + 0.001 * (100 + 98)))
    assert trade["initial_risk"] <= 5
    assert trade["r_multiple"] == pytest.approx(-1)
    assert trade["slippage"] == pytest.approx(0.0396 * trade["quantity"])
    assert trade["taker_fees"] == pytest.approx(0.1584 * trade["quantity"])


def test_shortened_prices_have_no_indicator_influence():
    index = pd.date_range("2024", periods=300, freq="h", tz="UTC")
    price = 100 + np.arange(300) * .1 + np.sin(np.arange(300))
    frame = pd.DataFrame(dict(open=price, high=price+1, low=price-1, close=price, volume=100), index=index)
    frame.attrs["partial_times"] = [index[-2].isoformat()]
    without = run_trend_breakout_backtest(frame.drop(index[-2]), interval="1h")
    frame.loc[index[-2]] = [400, 500, 10, 400, 100000]
    with_partial = run_trend_breakout_backtest(frame, interval="1h")
    assert with_partial["strategy_indicators"] == without["strategy_indicators"]


def test_explicit_lots_and_rejections(monkeypatch):
    from app.core.models import VenueAssumptions

    rules = VenueAssumptions(quantity_step=1, min_quantity=1, min_notional=10, fractional=False,
                             source="fixture", instrument_id="test", price_tick=.05, short_allowed=False)
    frame = _bullish_flat_fixture(monkeypatch)
    result = run_trend_breakout_backtest(frame, venue_rules=rules)
    assert result["trades"][0]["quantity"] == 2
    assert result["trades"][0]["initial_risk"] == 4
    assert result["total_fees"] == 0
    small = run_trend_breakout_backtest(frame, venue_rules=rules, initial_capital=100)
    assert small["trade_count"] == 0
    assert "minimum" in small["rejected_entries"][0]["reason"]


def test_short_session_does_not_ratchet_or_create_breakdown_exit(monkeypatch):
    frame = _bullish_flat_fixture(monkeypatch)
    frame.attrs["partial_times"] = [frame.index[221].isoformat()]
    frame.loc[frame.index[221], ["high", "close"]] = [151, 150]
    # A trailing stop computed on this outlier would exit at the next open.
    trade, = run_trend_breakout_backtest(frame, interval="4h")["trades"]
    assert trade["exit_reason"] == "end_of_test"
    assert trade["initial_stop"] == 98
    assert trade["holding_hours"] == (frame.index[-1] - frame.index[220]).total_seconds() / 3600 + 4
    frame.loc[frame.index[221], ["open", "high", "low", "close"]] = [100, 101, 98.25, 98.5]
    trade, = run_trend_breakout_backtest(frame, interval="4h")["trades"]
    assert trade["exit_reason"] == "end_of_test"


def test_configured_breakdown_exits_on_short_session_open(monkeypatch):
    frame = _bullish_flat_fixture(monkeypatch)
    frame.loc[frame.index[221], ["low", "close"]] = [98.25, 98.5]
    frame.attrs["partial_times"] = [frame.index[222].isoformat()]
    frame.loc[frame.index[222], ["open", "high", "low", "close"]] = [99, 100, 98, 99]
    from app.services import backtest

    indicators = backtest.compute_indicators(frame)
    indicators.loc[frame.index[221], ["low", "close"]] = [98.25, 98.5]
    monkeypatch.setattr(backtest, "compute_indicators", lambda data, **kw: indicators.loc[data.index])
    result = run_trend_breakout_backtest(frame, interval="4h", strategy_config=StrategyConfig(donchian_exit_period=7))
    trade = result["trades"][0]
    assert trade["exit_reason"] == "donchian_7_exit"
    assert trade["exit_price"] == 99 and trade["exit_time"] == frame.index[222].isoformat()


def test_gap_loss_and_drawdown_exceed_planned_initial_risk(monkeypatch):
    frame = _bullish_flat_fixture(monkeypatch)
    frame.loc[frame.index[221], ["open", "high", "low", "close"]] = [90, 91, 89, 90]
    frame.attrs["partial_times"] = [frame.index[221].isoformat()]
    result = run_trend_breakout_backtest(frame, interval="2h")
    trade = result["trades"][0]
    assert trade["quantity"] == 2.5
    assert trade["initial_risk"] == 5
    assert trade["gap_excess_loss"] == 20
    assert trade["realized_loss"] == 25
    assert trade["r_multiple"] == -5
    assert result["max_drawdown_pct"] == pytest.approx(-2.5)
    assert result["recovery_factor"] == -1
    assert result["profit_factor"] == 0


def test_dated_constraints(monkeypatch):
    from app.core.models import BacktestRequest, RuleWindow, VenueAssumptions

    frame = _bullish_flat_fixture(monkeypatch)
    rules = VenueAssumptions(quantity_step=1, min_quantity=1, min_notional=10, fractional=False,
                             source="fixture", instrument_id="test", price_tick=.05, short_allowed=False)
    left, right = frame.index[0], frame.index[-1] + pd.Timedelta(1, unit="D")

    def window(start, end, **changes):
        return RuleWindow(effective_from=start, effective_until=end, rules=rules.model_copy(update=changes))

    def simulate(*windows):
        return run_trend_breakout_backtest(frame, rule_windows=windows)

    change = frame.index[205]
    first = window(left, change, quantity_step=10)
    second = window(change, right)
    result = simulate(first, second)
    assert result["rule_basis"] == "dated_assumptions" and result["trades"][0]["quantity"] == 2
    assert result["rule_windows"][1]["rules"]["source"] == "fixture"
    with pytest.raises(ValueError, match="position"):
        simulate(window(left, frame.index[-1]), window(frame.index[-1], right, quantity_step=3))
    with pytest.raises(ValueError, match="Missing"):
        simulate(window(left, right - pd.Timedelta(1, unit="h")))
    with pytest.raises(ValueError, match="Overlapping"):
        simulate(window(left, right), second)
    with pytest.raises(ValueError, match="single instrument"):
        simulate(first, window(change, right, instrument_id="other"))
    with pytest.raises(ValueError):
        window(right, left)
    with pytest.raises(ValueError):
        BacktestRequest(execution_mode="venue", rule_windows=[first], venue_rules=rules)
    with pytest.raises(ValueError):
        BacktestRequest(execution_mode="historical")
    assert BacktestRequest(execution_mode="venue", rule_windows=[first]).rule_windows == [first]


@pytest.mark.parametrize("options", [
    {"strategy_id": "absent"}, {"interval": "5y"}, {"risk_fraction": 0},
    {"initial_capital": np.inf}, {"cost_bps_per_side": -1}, {"direction_mode": "invalid"},
    {"evaluation_start": pd.Timestamp("2030", tz="UTC")},
])
def test_reject_invalid_experiments(monkeypatch, options):
    with pytest.raises(ValueError):
        run_trend_breakout_backtest(_bullish_flat_fixture(monkeypatch), **options)


@pytest.mark.parametrize("high", [np.nan, 90])
def test_bad_execution_price(monkeypatch, high):
    frame = _bullish_flat_fixture(monkeypatch)
    frame.loc[frame.index[-1], "high"] = high
    with pytest.raises(ValueError, match="OHLC"):
        run_trend_breakout_backtest(frame)


def test_coarse_returns_and_unknown_calendar():
    from app.services.backtest import _risk_returns

    equity = pd.Series([100, 110, 99], index=pd.date_range("2025", periods=3, freq="MS", tz="UTC"))
    returns, factor, label = _risk_returns(equity, "crypto", None, "1mo")
    assert returns.tolist() == pytest.approx([.1, -.1])
    assert (factor, label) == (12, "monthly")
    for interval in ["1h", "1d"]:
        missing, factor, _ = _risk_returns(equity, "global", "UNKNOWN", interval)
        assert missing.empty and factor is None
