"""Statistics on realized trades and close-marked account values."""
from math import fsum

import numpy as np
import pandas as pd

from app.core.sessions import regular_session_schedule
from app.core.timeframes import INTERVAL_SECONDS


def performance_metrics(*, trades: list[dict], equity_curve: list[dict], labels: pd.DatetimeIndex,
                        valuation_times: pd.DatetimeIndex,
                        initial_capital: float, equity: float, elapsed_days: float, market: str,
                        exchange: str | None, interval: str, first_open: float, final_close: float,
                        entry_cost_fraction: float) -> dict:
    # Session sampling uses provider labels, separate from public valuation times.
    gross_values = [trade["gross_pnl"] for trade in trades]
    gross_gains = sum(max(0, v) for v in gross_values)
    gross_losses = sum(max(0, -v) for v in gross_values)
    pnls = [trade["net_pnl"] for trade in trades]
    winners = [value for value in pnls if value > 0]
    losers = [value for value in pnls if value < 0]
    net_gains = fsum(winners)
    net_losses = -fsum(losers)
    curve = pd.Series([point["equity"] for point in equity_curve], dtype=float)
    running_max = curve.cummax() if not curve.empty else pd.Series(dtype=float)
    drawdown = curve / running_max - 1 if not curve.empty else pd.Series(dtype=float)
    risk_equity = pd.Series(curve.to_numpy(), index=labels)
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
    cagr = ((equity / initial_capital) ** (365.2425 / elapsed_days) - 1
            if elapsed_days >= 365 and equity > 0 else None)
    max_drawdown = float(drawdown.min()) if not drawdown.empty else None
    drawdown_amount = float((running_max - curve).max())
    below_peak = drawdown.lt(0)
    drawdown_bars = int(below_peak.groupby((~below_peak).cumsum()).sum().max())
    valuation = pd.Series(valuation_times)
    peak_times = valuation.where(~below_peak).ffill()
    drawdown_seconds = (valuation - peak_times).dt.total_seconds()
    mean_winner = float(np.mean(winners)) if winners else None
    mean_loser = float(np.mean(losers)) if losers else None
    consecutive_wins, consecutive_losses = _trade_streaks(pnls)
    benchmark_return = (final_close * (1 - entry_cost_fraction)
                        / (first_open * (1 + entry_cost_fraction)) - 1)
    costs = fsum(t["total_costs"] for t in trades)
    duration = elapsed_days * 24
    held = [(
        (pd.Timestamp(t["exit_earliest"]) - pd.Timestamp(t["entry_time"])).total_seconds() / 3600,
        (pd.Timestamp(t["exit_latest"]) - pd.Timestamp(t["entry_time"])).total_seconds() / 3600,
    ) for t in trades]
    exposure_min = fsum(low for low, _ in held)
    exposure_max = fsum(high for _, high in held)
    return {
        "cagr_pct": cagr * 100 if cagr is not None else None,
        "calmar_ratio": cagr / abs(max_drawdown) if cagr is not None and max_drawdown else None,
        "buy_hold_return_pct": 100 * benchmark_return,
        "excess_return_pct": 100 * (equity / initial_capital - 1 - benchmark_return),
        "two_way_turnover_over_starting_capital": sum(t["entry_notional"] + t["exit_notional"] for t in trades) / initial_capital,
        "trading_cost_pct_initial_capital": 100 * costs / initial_capital,
        "total_execution_costs": costs, "gross_pnl": fsum(gross_values), "net_pnl": fsum(pnls),
        "gross_profit": gross_gains, "gross_loss": gross_losses,
        "total_maker_fees": 0.0, "total_taker_fees": sum(t["taker_fees"] for t in trades),
        "total_fees": sum(t["taker_fees"] for t in trades),
        "total_slippage": sum(t["slippage"] for t in trades), "total_funding": 0.0,
        "funding_model": "UNAVAILABLE_EXCLUDED_ZERO" if market == "crypto" else "NOT_APPLICABLE",
        "gross_return_pct": 100 * sum(gross_values) / initial_capital,
        "gross_profit_factor": gross_gains / gross_losses if gross_losses else "infinite" if gross_gains else None,
        "gross_win_rate_pct": 100 * sum(v > 0 for v in gross_values) / len(trades) if trades else None,
        "average_duration_hours": np.mean([t["holding_hours"] for t in trades]) if trades and all(t["holding_hours"] is not None for t in trades) else None,
        "initial_capital": initial_capital,
        "final_equity": equity,
        "net_profit_loss": equity - initial_capital,
        "net_return_pct": (equity / initial_capital - 1) * 100,
        "trade_count": len(trades),
        "win_rate_pct": (len(winners) / len(trades) * 100) if trades else None,
        "average_winning_trade": mean_winner,
        "average_losing_trade": mean_loser,
        "payoff_ratio": mean_winner / abs(mean_loser) if mean_winner is not None and mean_loser else None,
        "profit_factor": net_gains / net_losses if net_losses else "infinite" if net_gains else None,
        "expectancy_per_trade": float(np.mean(pnls)) if pnls else None,
        "max_drawdown_pct": (float(drawdown.min()) * 100) if not drawdown.empty else None,
        "max_drawdown_amount": drawdown_amount,
        "loss_rate_pct": len(losers) * 100 / len(trades) if trades else None,
        "break_even_count": len(trades) - len(winners) - len(losers),
        "win_count": len(winners), "loss_count": len(losers),
        "exposure_pct_min": 100 * exposure_min / duration if duration > 0 else None,
        "exposure_pct_max": 100 * exposure_max / duration if duration > 0 else None,
        "by_direction": {
            direction: {"trade_count": len(subset), "net_pnl": fsum(t["net_pnl"] for t in subset)}
            for direction in ("LONG", "SHORT")
            for subset in ([t for t in trades if t["direction"] == direction],)
        },
        "trade_distribution": distribution(trades),
        "max_drawdown_bars": drawdown_bars,
        "max_drawdown_days": float(drawdown_seconds.max() / 86400),
        "monthly_returns": period_returns(risk_equity.iloc[1:], initial_capital, "M"),
        "annual_returns": period_returns(risk_equity.iloc[1:], initial_capital, "Y"),
        "recovery_factor": (equity - initial_capital) / drawdown_amount if drawdown_amount > 0 else None,
        "max_consecutive_wins": consecutive_wins,
        "max_consecutive_losses": consecutive_losses,
        "annualized_volatility_pct": annualized_volatility * 100 if annualized_volatility is not None else None,
        "sharpe_annualized": sharpe,
        "sortino_annualized": sortino,
        "sharpe_daily_annualized": sharpe,
        "sortino_daily_annualized": sortino,
        "annualization_factor": annualization,
        "risk_return_frequency": return_frequency,
        "risk_return_observations": len(returns),
    }


def period_returns(equity: pd.Series, capital: float, frequency: str) -> list[dict]:
    index = equity.index.tz_convert("UTC").tz_localize(None).to_period(frequency)
    last = pd.Series(equity.to_numpy(), index=index).groupby(level=0).last().sort_index()
    if last.empty:
        return []
    last = last.reindex(pd.period_range(last.index[0], last.index[-1], freq=frequency))
    returns = last.pct_change(fill_method=None)
    returns.iloc[0] = last.iloc[0] / capital - 1
    return [{"period": str(period), "return_pct": float(100 * value)} for period, value in returns.dropna().items()]


def distribution(trades: list[dict], exclude: int = 3) -> dict:
    if not trades:
        return {}
    winners = sorted((t["net_pnl"] for t in trades if t["net_pnl"] > 0), reverse=True)
    net = sum(t["net_pnl"] for t in trades)
    return {
        "percentiles": [5, 25, 50, 75, 95],
        **{key: np.percentile([t[key] for t in trades], [5, 25, 50, 75, 95]).tolist()
           for key in ("net_return_pct", "r_multiple")},
        "largest_gain": max(winners, default=None),
        "largest_loss": min((t["net_pnl"] for t in trades if t["net_pnl"] < 0), default=None),
        "top_share_positive_pnl": winners[0] / sum(winners) if winners else None,
        "net_without_largest": net - sum(winners[:1]),
        "excluded_winners": min(exclude, len(winners)),
        "net_without_top": net - sum(winners[:exclude]),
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
        changes = equity.pct_change(fill_method=None)
        if interval == "1wk":
            changes = changes.where(equity.index.to_series().diff().eq(pd.Timedelta(7, unit="D")))
        return changes.dropna(), factor, frequency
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
