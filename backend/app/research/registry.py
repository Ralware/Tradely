"""Strategy plug-ins produce causal arrays on the full-duration signal index."""
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd
from pydantic import BaseModel

from app.services.strategy_config import DEFAULT_STRATEGY_CONFIG, StrategyConfig


@dataclass(frozen=True)
class Decisions:
    long_entries: np.ndarray
    short_entries: np.ndarray
    long_exits: np.ndarray
    short_exits: np.ndarray
    initial_distance: np.ndarray
    trailing_distance: np.ndarray
    exit_reason: str
    indicators: dict


@dataclass(frozen=True)
class Strategy:
    id: str
    version: str
    description: str
    intervals: tuple[str, ...]
    modes: tuple[str, ...]
    parameters: type[BaseModel]
    requirements: tuple[str, ...]
    warmup: Callable
    decide: Callable


STRATEGIES: dict[str, Strategy] = {}


def register(strategy: Strategy) -> None:
    if not strategy.id or strategy.id in STRATEGIES:
        raise ValueError("Strategy ID missing or already registered")
    STRATEGIES[strategy.id] = strategy


def required_warmup_bars(config: StrategyConfig) -> int:
    return max(config.sma_slow_period + 20, config.rsi_period + 1, config.adx_period * 2,
               config.atr_period + 1, config.donchian_entry_period + 1,
               config.donchian_exit_period + 1, config.rvol_period + 1, 220)


def trend_decisions(signals, strategy_config, direction_mode, compute_indicators) -> Decisions:
    data = (compute_indicators(signals) if strategy_config == DEFAULT_STRATEGY_CONFIG
            else compute_indicators(signals, strategy_config=strategy_config))
    data = data.loc[signals.index]
    fast_sma = f"sma_{strategy_config.sma_fast_period}"
    slow_sma = f"sma_{strategy_config.sma_slow_period}"
    rsi_col = f"rsi_{strategy_config.rsi_period}"
    atr_col = f"atr_{strategy_config.atr_period}"
    entry_col = f"donchian_upper_{strategy_config.donchian_entry_period}"
    exit_col = f"donchian_lower_{strategy_config.donchian_exit_period}"
    rvol_col = f"rvol_{strategy_config.rvol_period}"
    # Rolling channels are computed on completed bars. Signal arrays are read
    # at i-1 when the simulator considers an entry at bar i's open.
    signal_columns = [fast_sma, slow_sma, rsi_col, "adx", atr_col, entry_col, rvol_col]
    eligible = data[signal_columns].notna().all(axis=1)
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
    latest = data.iloc[-1]
    strategy_indicators = {
        "sma_fast": latest.get(fast_sma), "sma_slow": latest.get(slow_sma),
        "rsi": latest.get(rsi_col), "adx": latest.get("adx"), "atr": latest.get(atr_col),
        "donchian_entry": latest.get(entry_col), "donchian_exit": latest.get(exit_col),
        "relative_volume": latest.get(rvol_col),
    }
    strategy_indicators = {key: (None if pd.isna(value) else float(value)) for key, value in strategy_indicators.items()}
    return Decisions(long_entries, short_entries, data.close.to_numpy() < exit_low,
                     data.close.to_numpy() > exit_high, atr * strategy_config.initial_stop_atr,
                     atr * strategy_config.trailing_stop_atr,
                     f"donchian_{strategy_config.donchian_exit_period}_exit", strategy_indicators)


TREND = Strategy(
    "trend-donchian", "2.0.0", "Trend confirmation and prior-channel breakout with ATR stops",
    ("1d", "4h", "1h", "2h", "1wk"), ("normalized", "venue"), StrategyConfig,
    ("SMA", "RSI", "ATR", "ADX", "Donchian", "RVOL"), required_warmup_bars, trend_decisions,
)
register(TREND)


def research_variants() -> dict[str, dict]:
    """Independent candidate parameters, with no claim of predictive performance."""
    candidates = {
        "A": (20, 10, "Baseline channel breakout"),
        "B": (40, 20, "Longer channels may reduce turnover"),
        "C": (15, 7, "Shorter channels may detect reversals sooner"),
    }
    return {
        f"{TREND.id}/{interval}/{name}": dict(
            strategy=TREND.id, version=TREND.version, interval=interval, hypothesis=hypothesis,
            parameters=StrategyConfig(donchian_entry_period=entry, donchian_exit_period=exit_period),
            data_quality_policy="strict_verified", trial_budget=1, qualification="untested",
            validation="Chronological walk-forward and one untouched holdout",
        )
        for interval in ("1d", "4h", "1h")
        for name, (entry, exit_period, hypothesis) in candidates.items()
    }
