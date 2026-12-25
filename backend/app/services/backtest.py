from __future__ import annotations

import math
from decimal import Decimal
from functools import partial
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from app.core.fills import FeeSchedule
from app.core.models import RuleWindow, VenueAssumptions
from app.core.timeframes import INTERVAL_SECONDS
from app.research.jobs import check_cancelled
from app.research.registry import STRATEGIES, TREND, required_warmup_bars, volume_issue
from app.services.execution import ExecutionIncomplete, size_order, stop_price, validate_fill
from app.services.indicators import trend_indicators as default_indicators
from app.services.observations import (
    NoEvaluableSignals,
    execution_prices,
    observations,
    publication_schedule,
)
from app.services.performance_metrics import _risk_returns as _risk_returns
from app.services.performance_metrics import _trade_streaks as _trade_streaks
from app.services.performance_metrics import performance_metrics
from app.services.strategy_config import DEFAULT_STRATEGY_CONFIG, StrategyConfig
from app.services.technical_rating_cache import SnapshotCalculationCache
from app.services.tv_technical_rating import ohlcv_fingerprint

compute_indicators = default_indicators
decision_cache = SnapshotCalculationCache(
    max_entries=16, clone=dict, max_weight=32 * 1024 * 1024, weight=lambda entry: entry["bytes"],
)


def warmup_calendar_days(config: StrategyConfig | int, market: str, interval: str) -> int:
    bars = config if isinstance(config, int) else required_warmup_bars(config)
    seconds = INTERVAL_SECONDS[interval]
    if market == "crypto":
        return math.ceil(bars * seconds / 86400) + 2
    bars_per_session = max(1, (6 * 3600) // seconds)
    return math.ceil(bars / bars_per_session * max(1, seconds / 86400) * 1.65) + 7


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
    strategy_config: BaseModel | None = None,
    evaluation_start: pd.Timestamp | None = None,
    cache_scope: str | None = None,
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
    if strategy is None:
        raise ValueError("Unknown strategy")
    if strategy_config is None:
        strategy_config = DEFAULT_STRATEGY_CONFIG if strategy is TREND else strategy.parameters.model_validate({})
    if not isinstance(strategy_config, strategy.parameters):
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
    if indicator_warmup < 1:
        raise ValueError("A strategy requires at least one completed lookback observation")
    if interval not in INTERVAL_SECONDS or interval not in strategy.intervals:
        raise ValueError(f"Unsupported backtest interval: {interval}")
    execution, signals, ends = observations(frame, interval, market, exchange=exchange)
    excluded_incomplete = len(execution) != len(frame)
    required_candles = indicator_warmup + int(evaluation_start is None)
    if len(signals) < indicator_warmup or len(execution) < required_candles:
        raise ValueError(
            f"At least {required_candles} candles are required for this strategy backtest; "
            f"{len(signals)} completed candles are available for full-duration signals."
        )
    rejected = []
    if not math.isfinite(initial_capital) or initial_capital <= 0 or not 0 < risk_fraction <= 0.02:
        raise ValueError("Invalid initial capital or risk fraction")
    if not (math.isfinite(cost_bps_per_side) and 0 <= slippage_bps_per_side <= cost_bps_per_side) or not 0 < max_position_fraction <= 1:
        raise ValueError("Invalid cost or max position setting")
    if direction_mode not in strategy.directions:
        raise ValueError("Invalid direction_mode")
    ohlc = execution_prices(execution)
    if "volume" in execution:
        volume = execution.volume.dropna().to_numpy(dtype=float)
        if not np.isfinite(volume).all() or (volume < 0).any():
            raise ValueError("Invalid execution volume")
    issue = volume_issue(signals, strategy.requires_volume(strategy_config))
    if issue:
        raise ValueError(issue)
    check_cancelled("calculating_indicators")
    if cache_scope is None:
        decisions = strategy.decide(signals, strategy_config, direction_mode, compute_indicators)
    else:
        fingerprint = ohlcv_fingerprint(signals if "volume" in signals else signals.assign(volume=float("nan")))
        decision_key = (cache_scope, (interval, strategy_config.model_dump_json(), direction_mode),
                        strategy.id, strategy.version, fingerprint)

        def calculate():
            indicators = (partial(default_indicators, cache_key=(cache_scope, strategy.version, fingerprint))
                          if compute_indicators is default_indicators else compute_indicators)
            value = strategy.decide(signals, strategy_config, direction_mode, indicators)
            arrays = (value.long_entries, value.short_entries, value.long_exits, value.short_exits,
                      value.initial_distance, value.trailing_distance, *value.diagnostics.values())
            for array in arrays:
                array.setflags(write=False)
            return {"value": value, "bytes": sum(array.nbytes for array in arrays)}

        cached, _ = decision_cache.get_or_compute(
            key=decision_key, scope=cache_scope, ttl_seconds=600, compute=calculate,
        )
        decisions = cached["value"]
    long_entries, short_entries = decisions.long_entries, decisions.short_entries
    # Each execution row maps to one signal row or -1. Never forward-fill a setup.
    signal_rows = signals.index.get_indexer(execution.index)
    data = execution
    trades: list[dict] = []
    equity = float(initial_capital)
    equity_curve: list[dict] = []
    position: dict | None = None
    entry_cost_fraction = cost_bps_per_side / 10_000

    schedule = FeeSchedule(taker=(cost_bps_per_side - slippage_bps_per_side) / 10_000)

    def settle(open_position: dict, timestamp, price: float, reason: str, bar: int, uncertain=False) -> float:
        quantity = open_position["quantity"]
        if venue_rules:
            try:
                validate_fill(price, quantity, open_position["direction"], venue_rules)
            except ValueError as error:
                raise incomplete(str(error), timestamp, reason, open_position, price) from error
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
        trade.update(exit_observation=data.index[bar].isoformat(),
                     entry_observation=open_position["entry_observation"],
                     exit_earliest=timestamp.isoformat(),
                     exit_latest=(ends[bar] if uncertain else timestamp).isoformat(),
                     exit_precision="intrabar" if uncertain else "close" if reason == "end_of_test" else "open")
        if uncertain:
            trade.update(exit_time=None, holding_hours=None)
        for key in ("signal_close", "signal_available_at", "order_scheduled_at",
                    "decision_at", "initial_stop", "initial_risk", "intended_risk", "risk_utilization"):
            trade[key] = open_position[key]
        trade["r_multiple"] = net / open_position["initial_risk"]
        trade["realized_loss"] = max(0.0, -net)
        trade["gap_excess_loss"] = (abs(price - open_position["stop"]) * quantity
                                    if reason == "protective_stop" else 0.0)
        trades.append(trade)
        return net

    def incomplete(reason, timestamp, event, open_position, price):
        marked = equity
        if open_position is not None:
            marked += _gross_pnl(open_position, price) - (
                (open_position["entry"] + price) * open_position["quantity"] * entry_cost_fraction)
        return ExecutionIncomplete(
            reason, timestamp=timestamp.isoformat(), event=event, position=open_position,
            realized_equity=equity, marked_equity=marked,
        )

    warm = int(data.index.get_loc(signals.index[indicator_warmup - 1])) + 1
    requested_bar = warm if evaluation_start is None else int(data.index.searchsorted(evaluation_start))
    available = int((signal_rows[:requested_bar] >= 0).sum())
    first_bar = max(requested_bar, warm)
    if first_bar >= len(data):
        raise ValueError("No completed evaluation candles remain after indicator warm-up.")
    opens = pd.DatetimeIndex(data.execution_open) if "execution_open" in data else data.index
    if (opens >= ends).any() or (ends[:-1] > opens[1:]).any():
        raise ValueError("Invalid execution window")
    availability = pd.DatetimeIndex(data.signal_available_at) if "signal_available_at" in data else ends
    if availability.hasnans or (availability < ends).any() or not availability.is_monotonic_increasing:
        raise ValueError("Invalid signal availability")
    full_rows = np.flatnonzero(signal_rows >= 0)
    cursors, evaluated = publication_schedule(opens, availability[full_rows], first_bar, indicator_warmup)
    if not len(evaluated):
        raise NoEvaluableSignals()
    if ("undefined_relative_volume" in decisions.diagnostics and len(evaluated)
            and decisions.diagnostics["undefined_relative_volume"][evaluated].all()):
        raise ValueError("Relative volume is undefined throughout the evaluation window")
    diagnostics = {key: int(values[evaluated].sum()) for key, values in decisions.diagnostics.items()}
    diagnostics.update(evaluated_signal_bars=len(evaluated),
                       generated_entry_signals=int((long_entries[evaluated] | short_entries[evaluated]).sum()),
                       executed_entries=0)
    check_cancelled("simulating")
    benchmark_basis = float(ohlc[first_bar, 0]) * (1 + entry_cost_fraction)
    equity_curve.append({"timestamp": opens[first_bar].isoformat(), "equity": equity, "benchmark_equity": equity})
    for i, close_time in enumerate(ends[first_bar:], first_bar):
        if i % 256 == 0:
            check_cancelled()
        begin, end = cursors[i - 1], cursors[i]
        previous = end - 1 if end > begin else -1
        exited_this_bar = False
        open_price, high, low, close = ohlc[i]
        if rule_windows:
            ts = opens[i]
            while window_index < len(rule_windows) and ts >= rule_windows[window_index].effective_until:
                window_index += 1
            if (window_index == len(rule_windows) or ts < rule_windows[window_index].effective_from
                    or ends[i] > rule_windows[window_index].effective_until):
                raise incomplete("Missing trading rules or intrabar rule change", ts, "venue_rules", position, open_price)
            active = rule_windows[window_index].rules
            if position and venue_rules != active:
                quantity = position["quantity"]
                if (Decimal(str(quantity)) % Decimal(str(active.quantity_step))
                        or not active.min_quantity <= quantity <= (active.max_quantity or math.inf)
                        or (position["direction"] == "SHORT" and not active.short_allowed)
                        or Decimal(str(position["stop"])) % Decimal(str(active.price_tick))
                        or Decimal(str(quantity)) * Decimal(str(position["stop"])) < Decimal(str(active.min_notional))):
                    raise incomplete("Rule change invalidates an outstanding position", ts, "venue_rules", position, open_price)
            venue_rules = active

        exit_signal = None
        if position is not None and end > begin:
            long_position = position["direction"] == "LONG"
            exit_flags = decisions.long_exits if long_position else decisions.short_exits
            ratchet = max if long_position else min
            for signal in range(begin, end):
                signal_bar = full_rows[signal]
                if signal_bar < position["entry_bar"]:
                    continue
                if exit_flags[signal]:
                    exit_signal = signal_bar
                    break
                distance = decisions.trailing_distance[signal]
                if pd.notna(distance):
                    candidate = ohlc[signal_bar, 3] + (-distance if long_position else distance)
                    position["stop"] = ratchet(position["stop"], stop_price(candidate, position["direction"], venue_rules))

        stop_hit = (
            position is not None
            and (
                low <= position["stop"]
                if position["direction"] == "LONG"
                else high >= position["stop"]
            )
        )
        # Check protective stop known before this candle. Gap-through stops fill at open.
        if stop_hit and position is not None and exit_signal is None:
            stop = float(position["stop"])
            exit_price = _stop_fill(position, open_price, stop)
            equity += settle(position, opens[i], exit_price, "protective_stop", i, exit_price != open_price)
            position = None
            exited_this_bar = True

        # A published market exit executes at the current open, ahead of intrabar protection.
        elif position is not None and exit_signal is not None:
            exit_price = open_price
            equity += settle(position, opens[i], exit_price, decisions.exit_reason, i)
            trades[-1].update(exit_signal_time=data.index[exit_signal].isoformat(),
                              exit_signal_available_at=availability[exit_signal].isoformat(),
                              exit_decision_at=opens[i].isoformat())
            position = None
            exited_this_bar = True

        # Enter at this bar's open if the prior completed bar generated a full setup.
        if (position is None and not exited_this_bar and previous >= indicator_warmup - 1
                and (long_entries[previous] or short_entries[previous])):
            signal_bar = full_rows[previous]
            ts = opens[i]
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
                diagnostics["executed_entries"] += 1
                position = {
                    "entry_time": ts.isoformat(), "entry_bar": i, "entry": open_price, **sizing,
                    "entry_observation": data.index[i].isoformat(),
                    "stop": stop, "direction": direction,
                    "signal_time": data.index[signal_bar].isoformat(),
                    "signal_close": ends[signal_bar].isoformat(),
                    "signal_available_at": availability[signal_bar].isoformat(),
                    "order_scheduled_at": availability[signal_bar].isoformat(),
                    "decision_at": ts.isoformat(),
                }

        entry_stop_hit = (
            position is not None
            and position["entry_bar"] == i
            and (
                low <= position["stop"]
                if position["direction"] == "LONG"
                else high >= position["stop"]
            )
        )
        if entry_stop_hit and position is not None:
            # Protective stop is active immediately after an entry at today's open.
            exit_price = _stop_fill(position, open_price, float(position["stop"]))
            equity += settle(position, opens[i], exit_price, "same_bar_protective_stop", i, True)
            position = None

        if position is not None:
            # Entry and exit fees are recognised exactly once when a trade closes.
            unrealized = _gross_pnl(position, close) - (position["entry"] + close) * position["quantity"] * entry_cost_fraction
        else:
            unrealized = 0.0
        marked_equity = equity + unrealized
        if marked_equity <= 0:
            raise incomplete("Account equity became nonpositive", close_time, "equity", position, close)
        equity_curve.append({"timestamp": close_time.isoformat(), "equity": marked_equity,
                             "benchmark_equity": initial_capital * float(close) * (1 - entry_cost_fraction) / benchmark_basis})

    # Close an open position on the final available close so metrics are fully realised.
    if position is not None:
        exit_price = float(ohlc[-1, 3])
        equity += settle(position, ends[-1], exit_price, "end_of_test", len(data) - 1)
        if equity_curve:
            equity_curve[-1]["equity"] = equity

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
    check_cancelled("calculating_statistics")
    diagnostics["rejected_entries"] = len(rejected)
    metrics = performance_metrics(
        trades=trades, equity_curve=equity_curve, labels=data.index[first_bar - 1:],
        valuation_times=opens[first_bar:first_bar + 1].append(ends[first_bar:]),
        initial_capital=initial_capital, equity=equity, market=market, exchange=exchange,
        elapsed_days=(ends[-1] - opens[first_bar]).total_seconds() / 86400,
        interval=interval, first_open=float(ohlc[first_bar, 0]), final_close=float(ohlc[-1, 3]),
        entry_cost_fraction=entry_cost_fraction,
    )
    tolerance = {"rel_tol": 1e-10, "abs_tol": 1e-8}
    if not (
        math.isclose(initial_capital + metrics["net_pnl"], equity, **tolerance)
        and math.isclose(metrics["gross_pnl"] - metrics["total_execution_costs"], metrics["net_pnl"], **tolerance)
        and math.isclose(equity_curve[-1]["equity"], equity, **tolerance)
    ):
        raise ValueError("Simulation accounting failed reconciliation")
    return {
        **metrics,
        "effective_start": opens[first_bar].isoformat(),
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
        "signal_diagnostics": diagnostics,
        "evaluation_status": ("traded" if trades else "entries_rejected" if rejected else
                              "signals_filtered" if not diagnostics["generated_entry_signals"] else "no_trades"),
        "requested_start": evaluation_start.isoformat() if evaluation_start is not None else None,
        "direction_mode": direction_mode,
        "strategy_config": strategy_config.model_dump(mode="json"),
        "strategy_id": strategy.id, "strategy_revision": strategy.version,
        "strategy_indicators": decisions.indicators,
        "cost_bps_per_side": cost_bps_per_side,
        "interval": interval,
        "risk_free_rate_annual": 0.0,
        "sortino_target_daily": 0.0,
        "trades": trades,
        "equity_curve": equity_curve,
        "limitations": limitations,
    }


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
