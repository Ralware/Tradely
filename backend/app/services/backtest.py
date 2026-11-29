from __future__ import annotations

import math
from typing import Literal

import numpy as np
import pandas as pd

from app.core.fills import FeeSchedule
from app.providers.tradingview import INTERVAL_SECONDS
from app.services.indicators import compute_indicators
from app.services.strategy_config import DEFAULT_STRATEGY_CONFIG, StrategyConfig


def run_trend_breakout_backtest(
    frame: pd.DataFrame,
    *,
    initial_capital: float = 1_000.0,
    risk_fraction: float = 0.005,
    cost_bps_per_side: float = 2.0,
    slippage_bps_per_side: float = 0.0,
    max_position_fraction: float = 0.95,
    market: str = "global",
    interval: str = "1d",
    direction_mode: Literal["long_only", "short_only", "long_short"] = "long_only",
    strategy_config: StrategyConfig = DEFAULT_STRATEGY_CONFIG,
) -> dict:
    """Single-instrument directional backtest.

    Signal is evaluated on a completed close; entry/market exit is next candle open.
    Existing protective stop is checked against the current bar's range. If the
    market gaps through the stop, fill is conservatively modelled at the open.
    Short exposure is a simulation only and is not an exchange order.
    """
    if not isinstance(frame.index, pd.DatetimeIndex) or not frame.index.is_monotonic_increasing or not frame.index.is_unique:
        raise ValueError("Backtest requires unique, chronological candle timestamps")
    excluded_incomplete = False
    if "is_final" in frame.columns:
        final_mask = frame["is_final"].eq(True).fillna(False)
        excluded_incomplete = not bool(final_mask.all())
        frame = frame.loc[final_mask].copy()
    indicator_warmup = max(strategy_config.sma_slow_period + 20, strategy_config.rsi_period + 1,
                 strategy_config.adx_period * 2, strategy_config.atr_period + 1,
                 strategy_config.donchian_entry_period + 1,
                 strategy_config.donchian_exit_period + 1, strategy_config.rvol_period + 1, 220)
    if interval not in INTERVAL_SECONDS:
        raise ValueError(f"Unsupported backtest interval: {interval}")
    required_candles = max(indicator_warmup, 240)
    if len(frame) < required_candles:
        raise ValueError(
            f"At least {required_candles} candles are required for this strategy backtest; "
            f"{len(frame)} completed candles are available."
        )
    if not math.isfinite(initial_capital) or initial_capital <= 0 or not 0 < risk_fraction <= 0.02:
        raise ValueError("Invalid initial capital or risk fraction")
    if not (math.isfinite(cost_bps_per_side) and 0 <= slippage_bps_per_side <= cost_bps_per_side) or not 0 < max_position_fraction <= 1:
        raise ValueError("Invalid cost or max position setting")
    if direction_mode not in ("long_only", "short_only", "long_short"):
        raise ValueError("Invalid direction_mode")
    data = (compute_indicators(frame) if strategy_config == DEFAULT_STRATEGY_CONFIG
            else compute_indicators(frame, strategy_config=strategy_config))
    fast_sma = f"sma_{strategy_config.sma_fast_period}"
    slow_sma = f"sma_{strategy_config.sma_slow_period}"
    rsi_col = f"rsi_{strategy_config.rsi_period}"
    atr_col = f"atr_{strategy_config.atr_period}"
    entry_col = f"donchian_upper_{strategy_config.donchian_entry_period}"
    exit_col = f"donchian_lower_{strategy_config.donchian_exit_period}"
    rvol_col = f"rvol_{strategy_config.rvol_period}"
    ohlc = data[["open", "high", "low", "close"]].to_numpy(dtype=float)
    if not np.isfinite(ohlc).all() or (ohlc <= 0).any():
        raise ValueError("Backtest requires finite positive OHLC prices")
    # Rolling channels are computed on completed bars. Signal arrays are read
    # at i-1 when the simulator considers an entry at bar i's open.
    signal_columns = [fast_sma, slow_sma, rsi_col, "adx", atr_col, entry_col, rvol_col]
    eligible = data[signal_columns].notna().all(axis=1)
    if "is_final" in data.columns:
        eligible &= data["is_final"].eq(True)
    slow_prior = data[slow_sma].shift(20)
    common = eligible & (data["adx"] >= strategy_config.min_adx) & (data[rvol_col] >= strategy_config.min_rvol)
    long_entries = (common & (direction_mode != "short_only")
                    & (data["close"] > data[entry_col]) & (data["close"] > data[slow_sma])
                    & (data[fast_sma] > data[slow_sma]) & (data[slow_sma] > slow_prior)
                    & (data[rsi_col] > strategy_config.rsi_threshold)).to_numpy()
    entry_lows = data["low"].rolling(strategy_config.donchian_entry_period).min().shift(1)
    short_entries = (common & (direction_mode != "long_only")
                     & (data["close"] < entry_lows) & (data["close"] < data[slow_sma])
                     & (data[fast_sma] < data[slow_sma]) & (data[slow_sma] < slow_prior)
                     & (data[rsi_col] < 100 - strategy_config.rsi_threshold)).to_numpy()
    exit_low = data["low"].rolling(strategy_config.donchian_exit_period).min().shift(1).to_numpy()
    exit_high = data["high"].rolling(strategy_config.donchian_exit_period).max().shift(1).to_numpy()
    atr = data[atr_col].to_numpy()
    trades: list[dict] = []
    equity = float(initial_capital)
    equity_curve: list[dict] = []
    position: dict | None = None
    pending_exit = False
    entry_cost_fraction = cost_bps_per_side / 10_000

    schedule = FeeSchedule(taker=(cost_bps_per_side - slippage_bps_per_side) / 10_000)

    def settle(open_position: dict, timestamp, price: float, reason: str) -> float:
        quantity = open_position["quantity"]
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
        trades.append(trade)
        return net

    first_bar = max(220, indicator_warmup - 1)
    equity_curve.append({"timestamp": data.index[first_bar - 1].isoformat(), "equity": equity})
    for i in range(first_bar, len(data)):
        exited_this_bar = False
        ts = data.index[i]
        open_price, high, low, close = ohlc[i]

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
            equity += settle(position, ts, exit_price, "donchian_10_exit")
            position = None
            pending_exit = False
            exited_this_bar = True

        # Enter at this bar's open if the prior completed bar generated a full setup.
        if position is None and not exited_this_bar and (long_entries[i - 1] or short_entries[i - 1]):
            atr_value = float(atr[i - 1])
            direction = "LONG" if long_entries[i - 1] else "SHORT"
            stop = (
                open_price - strategy_config.initial_stop_atr * atr_value
                if direction == "LONG"
                else open_price + strategy_config.initial_stop_atr * atr_value
            )
            valid_stop = (
                direction == "LONG" and 0 < stop < open_price
            ) or (
                direction == "SHORT" and stop > open_price
            )
            if direction is not None and valid_stop:
                risk_budget = equity * risk_fraction
                risk_per_unit = abs(open_price - stop)
                # Fractional sizing keeps every positive capital usable and
                # makes results scale proportionally with the account size.
                # Flooring to whole units silently skipped entries whenever
                # the risk budget was smaller than one unit's stop distance.
                quantity_by_risk = risk_budget / risk_per_unit
                quantity_by_capital = (equity * max_position_fraction) / open_price
                quantity = min(quantity_by_risk, quantity_by_capital)
                # Round down to avoid ever exceeding either sizing cap.
                quantity = math.floor(quantity * 100_000_000) / 100_000_000
                if quantity > 0:
                    position = {
                        "entry_time": ts.isoformat(), "entry": open_price, "quantity": quantity,
                        "stop": stop, "direction": direction,
                        "signal_time": data.index[i - 1].isoformat(),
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
            atr_value = atr[i]
            if pd.notna(atr_value):
                if position["direction"] == "LONG":
                    candidate = close - strategy_config.trailing_stop_atr * float(atr_value)
                    position["stop"] = max(float(position["stop"]), candidate)
                else:
                    candidate = close + strategy_config.trailing_stop_atr * float(atr_value)
                    position["stop"] = min(float(position["stop"]), candidate)
            # Compute the configured prior-bar exit channel; current bar is excluded.
            pending_exit = bool(close < exit_low[i] if position["direction"] == "LONG" else close > exit_high[i])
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
        equity += settle(position, data.index[-1], exit_price, "end_of_test")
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
    returns = curve.pct_change().dropna() if not curve.empty else pd.Series(dtype=float)
    sharpe = None
    periods_per_calendar_year = (365.2425 * 86400) / INTERVAL_SECONDS[interval]
    annualization = periods_per_calendar_year if market == "crypto" else (252 * 86400) / INTERVAL_SECONDS[interval]
    if len(returns) > 1 and (curve > 0).all() and returns.std(ddof=1) > 0:
        sharpe = float(np.sqrt(annualization) * returns.mean() / returns.std(ddof=1))
    # Downside deviation is measured against a zero daily target across the
    # full return series; using only negative observations understates risk.
    downside = np.minimum(returns.to_numpy(dtype=float), 0.0)
    sortino = None
    downside_deviation = float(np.sqrt(np.mean(np.square(downside)))) if len(downside) else 0.0
    if len(returns) > 1 and (curve > 0).all() and downside_deviation > 0:
        sortino = float(np.sqrt(annualization) * returns.mean() / downside_deviation)
    # Annualized growth is unstable for short samples, and undefined for
    # nonpositive ending equity. Report it only for a full calendar year.
    elapsed_days = (data.index[-1] - data.index[first_bar - 1]).total_seconds() / 86400
    cagr = ((equity / initial_capital) ** (365.2425 / elapsed_days) - 1
            if elapsed_days >= 365 and equity > 0 else None)
    max_drawdown = float(drawdown.min()) if not drawdown.empty else None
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
        "taxes, and exchange-specific order filters are excluded.",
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
    latest = data.iloc[-1]
    strategy_indicators = {
        "sma_fast": latest.get(fast_sma), "sma_slow": latest.get(slow_sma),
        "rsi": latest.get(rsi_col), "adx": latest.get("adx"), "atr": latest.get(atr_col),
        "donchian_entry": latest.get(entry_col), "donchian_exit": latest.get(exit_col),
        "relative_volume": latest.get(rvol_col),
    }
    strategy_indicators = {key: (None if pd.isna(value) else float(value)) for key, value in strategy_indicators.items()}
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
        "gross_pnl": sum(gross_values), "net_pnl": sum(pnls),
        "total_maker_fees": 0.0, "total_taker_fees": sum(t["taker_fees"] for t in trades),
        "total_fees": sum(t["taker_fees"] for t in trades),
        "total_slippage": sum(t["slippage"] for t in trades), "total_funding": 0.0,
        "funding_model": "UNAVAILABLE_EXCLUDED_ZERO" if market == "crypto" else "NOT_APPLICABLE",
        "gross_return_pct": 100 * sum(gross_values) / initial_capital,
        "gross_profit_factor": gross_gains / gross_losses if gross_losses else ("infinite" if gross_gains else None),
        "gross_win_rate_pct": 100 * sum(v > 0 for v in gross_values) / len(trades) if trades else None,
        "average_duration_hours": np.mean([t["holding_hours"] for t in trades]) if trades else None,
        "direction_mode": direction_mode,
        "strategy_config": strategy_config.model_dump(mode="json"),
        "strategy_indicators": strategy_indicators,
        "initial_capital": initial_capital,
        "final_equity": equity,
        "net_profit_loss": equity - initial_capital,
        "net_return_pct": (equity / initial_capital - 1) * 100,
        "trade_count": len(trades),
        "win_rate_pct": (len(winners) / len(trades) * 100) if trades else None,
        "average_winning_trade": float(np.mean(winners)) if winners else None,
        "average_losing_trade": float(np.mean(losers)) if losers else None,
        "profit_factor": gross_profit / gross_loss if gross_loss else (None if not gross_profit else "infinite"),
        "expectancy_per_trade": float(np.mean(pnls)) if pnls else None,
        "max_drawdown_pct": (float(drawdown.min()) * 100) if not drawdown.empty else None,
        "sharpe_daily_annualized": sharpe,
        "sortino_daily_annualized": sortino,
        "cost_bps_per_side": cost_bps_per_side,
        "annualization_factor": annualization,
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
