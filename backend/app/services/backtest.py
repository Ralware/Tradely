from __future__ import annotations

import math
from decimal import Decimal
from typing import Literal

import numpy as np
import pandas as pd

from app.core.fills import FeeSchedule
from app.core.models import RuleWindow, VenueAssumptions
from app.core.sessions import regular_session_schedule
from app.core.timeframes import INTERVAL_SECONDS
from app.research.registry import STRATEGIES, TREND, required_warmup_bars
from app.services.execution import size_order, stop_price
from app.services.indicators import compute_indicators
from app.services.observations import observations
from app.services.strategy_config import DEFAULT_STRATEGY_CONFIG, StrategyConfig


def warmup_calendar_days(config: StrategyConfig, market: str, interval: str) -> int:
    seconds = INTERVAL_SECONDS[interval]
    if market == "crypto":
        return math.ceil(required_warmup_bars(config) * seconds / 86400) + 2
    bars_per_session = max(1, (6 * 3600) // seconds)
    return math.ceil(required_warmup_bars(config) / bars_per_session * max(1, seconds / 86400) * 1.65) + 7


def run_trend_breakout_backtest(
    frame: pd.DataFrame,
    *,
    initial_capital: float = 1_000.0,
    risk_fraction: float = 0.005,
    cost_bps_per_side: float = 0.0,
    venue_rules: VenueAssumptions | None = None,
    rule_windows: tuple[RuleWindow, ...] = (),
    slippage_bps_per_side: float = 0.0,
    max_position_fraction: float = 0.95,
    market: str = "global",
    exchange: str | None = None,
    interval: str = "1d",
    direction_mode: Literal["long_only", "short_only", "long_short"] = "long_only",
    strategy_id: str = TREND.id,
    strategy_config: StrategyConfig = DEFAULT_STRATEGY_CONFIG,
    evaluation_start: pd.Timestamp | None = None,
) -> dict:
    """Single-instrument directional backtest.

    Signal is evaluated on a completed close; entry/market exit is next candle open.
    Existing protective stop is checked against the current bar's range. If the
    market gaps through the stop, fill is conservatively modelled at the open.
    Short exposure is a simulation only and is not an exchange order.
    """
    if not isinstance(frame.index, pd.DatetimeIndex) or not frame.index.is_monotonic_increasing or not frame.index.is_unique:
        raise ValueError("Backtest requires unique, chronological candle timestamps")
    strategy = STRATEGIES.get(strategy_id)
    if strategy is None or not isinstance(strategy_config, strategy.parameters):
        raise ValueError("Unknown strategy or incompatible parameters")
    if rule_windows:
        if venue_rules or len({w.rules.instrument_id for w in rule_windows}) != 1:
            raise ValueError("Expected a single instrument and one rule source")
        if any(a.effective_until > b.effective_from for a, b in zip(rule_windows, rule_windows[1:])):
            raise ValueError("Overlapping or unordered trading rules")
    static_rules = venue_rules
    window_index = 0
    if ("venue" if venue_rules or rule_windows else "normalized") not in strategy.modes:
        raise ValueError("Unsupported execution mode")
    indicator_warmup = strategy.warmup(strategy_config)
    if interval not in INTERVAL_SECONDS or interval not in strategy.intervals:
        raise ValueError(f"Unsupported backtest interval: {interval}")
    execution, signals, ends = observations(frame, interval, market)
    excluded_incomplete = len(execution) != len(frame)
    required_candles = max(indicator_warmup, 240) if evaluation_start is None else indicator_warmup
    if len(signals) < required_candles:
        raise ValueError(
            f"At least {required_candles} candles are required for this strategy backtest; "
            f"{len(signals)} completed candles are available for full-duration signals."
        )
    rejected = []
    if not math.isfinite(initial_capital) or initial_capital <= 0 or not 0 < risk_fraction <= 0.02:
        raise ValueError("Invalid initial capital or risk fraction")
    if not (math.isfinite(cost_bps_per_side) and 0 <= slippage_bps_per_side <= cost_bps_per_side) or not 0 < max_position_fraction <= 1:
        raise ValueError("Invalid cost or max position setting")
    if direction_mode not in ("long_only", "short_only", "long_short"):
        raise ValueError("Invalid direction_mode")
    ohlc = execution[["open", "high", "low", "close"]].to_numpy(dtype=float)
    if not np.isfinite(ohlc).all() or (ohlc <= 0).any():
        raise ValueError("Backtest requires finite positive OHLC prices")
    if (ohlc[:, 1] < ohlc.max(axis=1)).any() or (ohlc[:, 2] > ohlc.min(axis=1)).any():
        raise ValueError("Inconsistent execution OHLC range")
    decisions = strategy.decide(signals, strategy_config, direction_mode, compute_indicators)
    long_entries, short_entries = decisions.long_entries, decisions.short_entries
    # Each execution row maps to one signal row or -1. Never forward-fill a setup.
    signal_rows = signals.index.get_indexer(execution.index)
    data = execution
    trades: list[dict] = []
    equity = float(initial_capital)
    equity_curve: list[dict] = []
    position: dict | None = None
    pending_exit = False
    entry_cost_fraction = cost_bps_per_side / 10_000

    schedule = FeeSchedule(taker=(cost_bps_per_side - slippage_bps_per_side) / 10_000)

    def settle(open_position: dict, timestamp, price: float, reason: str) -> float:
        quantity = open_position["quantity"]
        if rule_windows and venue_rules:
            if Decimal(str(price)) % Decimal(str(venue_rules.price_tick)) or (
                Decimal(str(price)) * Decimal(str(quantity)) < Decimal(str(venue_rules.min_notional))
            ):
                raise ValueError("Exit violates dated tick or notional constraint")
        entry_price = open_position["entry"]
        entry = quantity * entry_price
        exit_value = quantity * price
        entry_fee = schedule.charge(quantity, entry_price, "taker")
        exit_fee = schedule.charge(quantity, price, "taker")
        slippage = (entry + exit_value) * slippage_bps_per_side / 10_000
        costs = entry_fee + exit_fee + slippage
        gross = _gross_pnl(open_position, price)
        net = gross - costs
        trade = _trade_record(open_position, timestamp, price, gross, costs, net, reason)
        trade.update(entry_notional=entry, exit_notional=exit_value, entry_fee=entry_fee,
                     exit_fee=exit_fee, maker_fees=0.0, taker_fees=entry_fee + exit_fee,
                     funding=0.0, entry_liquidity="taker", exit_liquidity="taker",
                     slippage=slippage, net_return_pct=100 * net / entry,
                     holding_hours=(timestamp - pd.Timestamp(open_position["entry_time"])).total_seconds() / 3600)
        for key in ("signal_close", "initial_stop", "initial_risk", "intended_risk", "risk_utilization"):
            trade[key] = open_position[key]
        trade["r_multiple"] = net / open_position["initial_risk"]
        trade["realized_loss"] = max(0.0, -net)
        trade["gap_excess_loss"] = (abs(price - open_position["stop"]) * quantity
                                    if reason == "protective_stop" else 0.0)
        trades.append(trade)
        return net

    warm = int(data.index.get_loc(signals.index[indicator_warmup - 1])) + 1
    requested_bar = warm if evaluation_start is None else int(data.index.searchsorted(evaluation_start))
    available = int((signal_rows[:requested_bar] >= 0).sum())
    first_bar = max(requested_bar, warm)
    if first_bar >= len(data):
        raise ValueError("No completed evaluation candles remain after indicator warm-up.")
    equity_curve.append({"timestamp": data.index[first_bar - 1].isoformat(), "equity": equity})
    for i in range(first_bar, len(data)):
        previous = signal_rows[i - 1]
        current = signal_rows[i]
        exited_this_bar = False
        ts = data.index[i]
        open_price, high, low, close = ohlc[i]
        if rule_windows:
            while window_index < len(rule_windows) and ts >= rule_windows[window_index].effective_until:
                window_index += 1
            if (window_index == len(rule_windows) or ts < rule_windows[window_index].effective_from
                    or ends[i] > rule_windows[window_index].effective_until):
                raise ValueError("Missing trading rules or intrabar rule change")
            active = rule_windows[window_index].rules
            if position and venue_rules != active:
                quantity = position["quantity"]
                if (Decimal(str(quantity)) % Decimal(str(active.quantity_step))
                        or not active.min_quantity <= quantity <= (active.max_quantity or math.inf)
                        or (position["direction"] == "SHORT" and not active.short_allowed)
                        or Decimal(str(position["stop"])) % Decimal(str(active.price_tick))
                        or Decimal(str(quantity)) * Decimal(str(position["stop"])) < Decimal(str(active.min_notional))):
                    raise ValueError("Rule change invalidates an outstanding position")
            venue_rules = active

        stop_hit = (
            position is not None
            and (
                low <= position["stop"]
                if position["direction"] == "LONG"
                else high >= position["stop"]
            )
        )
        # Check protective stop known before this candle. Gap-through stops fill at open.
        if stop_hit and position is not None and not pending_exit:
            stop = float(position["stop"])
            exit_price = _stop_fill(position, open_price, stop)
            equity += settle(position, ts, exit_price, "protective_stop")
            position = None
            pending_exit = False
            exited_this_bar = True

        # A close-based exit signal from the previous bar executes at this bar's open.
        elif position is not None and pending_exit:
            exit_price = open_price
            equity += settle(position, ts, exit_price, decisions.exit_reason)
            position = None
            pending_exit = False
            exited_this_bar = True

        # Enter at this bar's open if the prior completed bar generated a full setup.
        if position is None and not exited_this_bar and previous >= 0 and (long_entries[previous] or short_entries[previous]):
            distance = float(decisions.initial_distance[previous])
            direction = "LONG" if long_entries[previous] else "SHORT"
            stop = (
                open_price - distance
                if direction == "LONG"
                else open_price + distance
            )
            stop = stop_price(stop, direction, venue_rules)
            try:
                sizing = size_order(equity, risk_fraction, max_position_fraction, open_price,
                                    stop, entry_cost_fraction, direction, venue_rules)
            except ValueError as exc:
                rejected.append({"timestamp": ts.isoformat(), "reason": str(exc)})
            else:
                position = {
                    "entry_time": ts.isoformat(), "entry": open_price, **sizing,
                    "stop": stop, "direction": direction,
                    "signal_time": data.index[i - 1].isoformat(),
                    "signal_close": ends[i - 1].isoformat(),
                }

        entry_stop_hit = (
            position is not None
            and position["entry_time"] == ts.isoformat()
            and (
                low <= position["stop"]
                if position["direction"] == "LONG"
                else high >= position["stop"]
            )
        )
        if entry_stop_hit and position is not None:
            # Protective stop is active immediately after an entry at today's open.
            exit_price = _stop_fill(position, open_price, float(position["stop"]))
            equity += settle(position, ts, exit_price, "same_bar_protective_stop")
            position = None
            pending_exit = False
            exited_this_bar = True

        if position is not None:
            # Apply trailing stop only after today's close; it is effective from next bar.
            trailing_distance = decisions.trailing_distance[current] if current >= 0 else None
            if trailing_distance is not None and pd.notna(trailing_distance):
                if position["direction"] == "LONG":
                    candidate = close - float(trailing_distance)
                    position["stop"] = max(float(position["stop"]), stop_price(candidate, position["direction"], venue_rules))
                else:
                    candidate = close + float(trailing_distance)
                    position["stop"] = min(float(position["stop"]), stop_price(candidate, position["direction"], venue_rules))
            # Compute the configured prior-bar exit channel; current bar is excluded.
            pending_exit = current >= 0 and bool(decisions.long_exits[current] if position["direction"] == "LONG" else decisions.short_exits[current])
            # Entry and exit fees are recognised exactly once when a trade closes.
            unrealized = _gross_pnl(position, close) - (position["entry"] + close) * position["quantity"] * entry_cost_fraction
        else:
            unrealized = 0.0
        marked_equity = equity + unrealized
        equity_curve.append({"timestamp": ts.isoformat(), "equity": marked_equity})

    # Close an open position on the final available close so metrics are fully realised.
    if position is not None:
        last = data.iloc[-1]
        exit_price = float(last["close"])
        equity += settle(position, ends[-1], exit_price, "end_of_test")
        if equity_curve:
            equity_curve[-1]["equity"] = equity

    gross_values = [trade["gross_pnl"] for trade in trades]
    gross_gains = sum(max(0, v) for v in gross_values)
    gross_losses = sum(max(0, -v) for v in gross_values)
    pnls = [trade["net_pnl"] for trade in trades]
    winners = [value for value in pnls if value > 0]
    losers = [value for value in pnls if value < 0]
    gross_profit = sum(winners)
    gross_loss = abs(sum(losers))
    curve = pd.Series([point["equity"] for point in equity_curve], dtype=float)
    running_max = curve.cummax() if not curve.empty else pd.Series(dtype=float)
    drawdown = curve / running_max - 1 if not curve.empty else pd.Series(dtype=float)
    risk_equity = pd.Series(curve.to_numpy(), index=data.index[first_bar - 1:])
    returns, annualization, return_frequency = _risk_returns(risk_equity, market, exchange, interval)
    returns = returns.to_numpy(dtype=float)
    enough_returns = len(returns) >= 30 and (curve > 0).all()
    annualized_volatility = (
        float(np.sqrt(annualization) * returns.std(ddof=1))
        if annualization is not None and enough_returns else None
    )
    sharpe = None
    if annualization is not None and annualized_volatility:
        sharpe = float(annualization * returns.mean() / annualized_volatility)
    # Downside deviation is measured against a zero daily target across the
    # full return series; using only negative observations understates risk.
    downside = np.minimum(returns, 0.0)
    sortino = None
    downside_deviation = float(np.sqrt(np.mean(np.square(downside)))) if len(downside) else 0.0
    if annualization is not None and enough_returns and downside_deviation > 0:
        sortino = float(np.sqrt(annualization) * returns.mean() / downside_deviation)
    # Annualized growth is unstable for short samples, and undefined for
    # nonpositive ending equity. Report it only for a full calendar year.
    elapsed_days = (ends[-1] - data.index[first_bar]).total_seconds() / 86400
    cagr = ((equity / initial_capital) ** (365.2425 / elapsed_days) - 1
            if elapsed_days >= 365 and equity > 0 else None)
    max_drawdown = float(drawdown.min()) if not drawdown.empty else None
    drawdown_amount = float((running_max - curve).max())
    below_peak = drawdown.lt(0)
    drawdown_bars = int(below_peak.groupby((~below_peak).cumsum()).sum().max())
    mean_winner = float(np.mean(winners)) if winners else None
    mean_loser = float(np.mean(losers)) if losers else None
    consecutive_wins, consecutive_losses = _trade_streaks(pnls)
    first_open = float(ohlc[first_bar, 0])
    final_close = float(ohlc[-1, 3])
    benchmark_return = (final_close * (1 - entry_cost_fraction)
                        / (first_open * (1 + entry_cost_fraction)) - 1)
    limitations = [
        "Signals are evaluated on completed bars and executed at the next bar's "
        "open; intra-bar price paths and order-book depth are not modelled.",
        "Protective stops are checked against each bar's range, and gap-through "
        "stops fill at the bar open, but bar-level simulation cannot resolve the "
        "order of events inside a single candle.",
        "Fees and slippage use a flat per-side assumption. Funding, borrow costs, "
        "and taxes are excluded. Venue filters apply only under explicit assumptions.",
        "This is a historical simulation, not a brokerage order, and past "
        "performance does not indicate future results.",
    ]
    if direction_mode == "long_only":
        limitations.append(
            "Long-only mode never opens a short, so bearish breakout signals are "
            "ignored and the strategy cannot profit from downtrends."
        )
    elif direction_mode == "short_only":
        limitations.append(
            "Short-only mode never opens a long, so bullish breakout signals are "
            "ignored and the strategy cannot profit from uptrends."
        )
    else:
        limitations.append(
            "Long-short mode holds at most one position at a time and does not "
            "model simultaneous offsetting long and short exposure."
        )
    if excluded_incomplete:
        limitations.append("Unfinished candles were excluded from the simulation.")
    if first_bar > requested_bar:
        limitations.append(
            f"Only {available} completed candles preceded the requested start. "
            f"The evaluation began after {indicator_warmup} warm-up candles became available."
        )
    return {
        "cagr_pct": cagr * 100 if cagr is not None else None,
        "calmar_ratio": cagr / abs(max_drawdown) if cagr is not None and max_drawdown else None,
        "buy_hold_return_pct": 100 * benchmark_return,
        "excess_return_pct": 100 * (equity / initial_capital - 1 - benchmark_return),
        "two_way_turnover_over_starting_capital": sum(t["entry_notional"] + t["exit_notional"] for t in trades) / initial_capital,
        "trading_cost_pct_initial_capital": 100 * sum(t["total_costs"] for t in trades) / initial_capital,
        "effective_start": data.index[first_bar].isoformat(),
        "effective_bars": len(data) - first_bar,
        "required_warmup_bars": indicator_warmup,
        "available_warmup_bars": available,
        "effective_end": ends[-1].isoformat(),
        "signal_policy": "Final full-duration intraday bars or completed calendar periods. Next valid open.",
        "signal_bars": len(signals), "execution_bars": len(execution),
        "execution_mode": "venue" if venue_rules else "normalized",
        "theoretical_quantities": venue_rules is None,
        "venue_rules": static_rules.model_dump() if static_rules else None,
        "rule_windows": [w.model_dump(mode="json") for w in rule_windows],
        "rule_basis": "dated_assumptions" if rule_windows else "assumptions" if static_rules else "normalized",
        "rejected_entries": rejected,
        "requested_start": evaluation_start.isoformat() if evaluation_start is not None else None,
        "gross_pnl": sum(gross_values), "net_pnl": sum(pnls),
        "total_maker_fees": 0.0, "total_taker_fees": sum(t["taker_fees"] for t in trades),
        "total_fees": sum(t["taker_fees"] for t in trades),
        "total_slippage": sum(t["slippage"] for t in trades), "total_funding": 0.0,
        "funding_model": "UNAVAILABLE_EXCLUDED_ZERO" if market == "crypto" else "NOT_APPLICABLE",
        "gross_return_pct": 100 * sum(gross_values) / initial_capital,
        "gross_profit_factor": gross_gains / gross_losses if gross_losses else None,
        "gross_win_rate_pct": 100 * sum(v > 0 for v in gross_values) / len(trades) if trades else None,
        "average_duration_hours": np.mean([t["holding_hours"] for t in trades]) if trades else None,
        "direction_mode": direction_mode,
        "strategy_config": strategy_config.model_dump(mode="json"),
        "strategy_id": strategy.id, "strategy_revision": strategy.version,
        "strategy_indicators": decisions.indicators,
        "initial_capital": initial_capital,
        "final_equity": equity,
        "net_profit_loss": equity - initial_capital,
        "net_return_pct": (equity / initial_capital - 1) * 100,
        "trade_count": len(trades),
        "win_rate_pct": (len(winners) / len(trades) * 100) if trades else None,
        "average_winning_trade": mean_winner,
        "average_losing_trade": mean_loser,
        "payoff_ratio": mean_winner / abs(mean_loser) if mean_winner is not None and mean_loser else None,
        "profit_factor": gross_profit / gross_loss if gross_loss else None,
        "expectancy_per_trade": float(np.mean(pnls)) if pnls else None,
        "max_drawdown_pct": (float(drawdown.min()) * 100) if not drawdown.empty else None,
        "max_drawdown_bars": drawdown_bars,
        "recovery_factor": (equity - initial_capital) / drawdown_amount if drawdown_amount > 0 else None,
        "max_consecutive_wins": consecutive_wins,
        "max_consecutive_losses": consecutive_losses,
        "annualized_volatility_pct": annualized_volatility * 100 if annualized_volatility is not None else None,
        "sharpe_daily_annualized": sharpe,
        "sortino_daily_annualized": sortino,
        "cost_bps_per_side": cost_bps_per_side,
        "annualization_factor": annualization,
        "risk_return_frequency": return_frequency,
        "risk_return_observations": len(returns),
        "interval": interval,
        "risk_free_rate_annual": 0.0,
        "sortino_target_daily": 0.0,
        "trades": trades,
        "equity_curve": equity_curve,
        "limitations": limitations,
    }


def _trade_streaks(pnls: list[float]) -> tuple[int, int]:
    wins = losses = best_wins = best_losses = 0
    for pnl in pnls:
        wins = wins + 1 if pnl > 0 else 0
        losses = losses + 1 if pnl < 0 else 0
        best_wins = max(best_wins, wins)
        best_losses = max(best_losses, losses)
    return best_wins, best_losses


def _risk_returns(
    equity: pd.Series, market: str, exchange: str | None, interval: str,
) -> tuple[pd.Series, float | None, str]:
    bars_per_year = 365.2425 if market == "crypto" else 252.0
    if interval in {"3d", "1wk", "1mo"}:
        frequency, factor = {
            "3d": ("three-day", bars_per_year / 3),
            "1wk": ("weekly", 365.2425 / 7),
            "1mo": ("monthly", 12.0),
        }[interval]
        return equity.pct_change(fill_method=None).dropna(), factor, frequency
    opens = pd.to_datetime(equity.index, utc=True)
    if interval == "1d":
        labels = opens.normalize().tz_localize(None)
        daily = pd.Series(equity.to_numpy(), index=labels).groupby(level=0).last()
        if market == "crypto":
            daily = daily.asfreq("D")
        else:
            schedule = regular_session_schedule(market, exchange)
            if schedule is None:
                return pd.Series(dtype=float), None, "daily"
            daily = daily.reindex(schedule.loc[labels.min():labels.max()].index)
        return daily.pct_change(fill_method=None).dropna(), bars_per_year, "daily"

    duration = pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")
    if market == "crypto":
        dates = opens.normalize()
        closes = dates + pd.Timedelta(1, unit="D")
        at_close = opens + duration >= closes
        daily = pd.Series(equity.to_numpy()[at_close], index=dates[at_close])
        daily = daily.groupby(level=0).last().asfreq("D")
    else:
        schedule = regular_session_schedule(market, exchange)
        if schedule is None:
            return pd.Series(dtype=float), None, "daily"
        schedule = schedule.loc[opens.min().date():opens.max().date()]
        session_closes = pd.DatetimeIndex(schedule["close"])
        row = session_closes.searchsorted(opens, side="right")
        in_range = row < len(schedule)
        bar_opens = opens[in_range]
        row = row[in_range]
        at_close = ((bar_opens >= pd.DatetimeIndex(schedule["open"].iloc[row]))
                    & (bar_opens + duration >= session_closes[row]))
        daily = pd.Series(equity.to_numpy()[in_range][at_close], index=schedule.index[row[at_close]])
        daily = daily.groupby(level=0).last().reindex(schedule.index)
    return daily.pct_change(fill_method=None).dropna(), bars_per_year, "daily"


def _gross_pnl(position: dict, exit_price: float) -> float:
    price_change = (
        exit_price - position["entry"]
        if position["direction"] == "LONG"
        else position["entry"] - exit_price
    )
    return price_change * position["quantity"]


def _stop_fill(position: dict, open_price: float, stop: float) -> float:
    if position["direction"] == "LONG":
        return min(open_price, stop)
    return max(open_price, stop)


def _trade_record(position: dict, exit_time, exit_price: float, gross: float,
                  fees: float, net: float, reason: str) -> dict:
    return {
        "direction": position["direction"],
        "signal_time": position["signal_time"],
        "entry_time": position["entry_time"],
        "exit_time": exit_time.isoformat(),
        "entry_price": position["entry"],
        "exit_price": exit_price,
        "quantity": position["quantity"],
        "gross_pnl": gross,
        "total_costs": fees,
        "net_pnl": net,
        "exit_reason": reason,
    }
