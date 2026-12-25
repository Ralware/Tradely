"""Strategy plug-ins produce causal arrays on the full-duration signal index."""
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from pydantic import BaseModel, ValidationError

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
    diagnostics: dict[str, np.ndarray] = field(default_factory=dict)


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
    name: str = "Trend + Donchian"
    directions: tuple[str, ...] = ("long_only", "short_only", "long_short")
    requires_volume: Callable = lambda _: False
    conditional_fields: dict[str, tuple[str, ...]] = field(default_factory=dict)
    search_space: dict[str, tuple[int | float | bool | str, ...]] = field(default_factory=dict)
    constraints: tuple[tuple[str, str], ...] = ()

    def default_warmup(self) -> int | None:
        try:
            config = self.parameters.model_validate({})
        except ValidationError:
            return None
        return self.warmup(config)


STRATEGIES: dict[str, Strategy] = {}


def register(strategy: Strategy) -> None:
    if not strategy.id or strategy.id in STRATEGIES:
        raise ValueError("Strategy ID missing or already registered")
    STRATEGIES[strategy.id] = strategy


def required_warmup_bars(config: StrategyConfig) -> int:
    return max(config.sma_slow_period + 20, config.rsi_period + 1, config.adx_period * 2,
               config.atr_period + 1, config.donchian_entry_period + 1,
               config.donchian_exit_period + 1, config.rvol_period + 1 if config.use_volume_filter else 0)


def volume_issue(signals: pd.DataFrame, required: bool) -> str | None:
    if "volume" not in signals:
        return "Missing volume for relative volume signals" if required else None
    values = signals.volume.dropna().to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any():
        return "Invalid volume observations"
    if required and len(values) != len(signals):
        return "Missing volume for relative volume signals"
    if required and not (values > 0).any():
        return "Relative volume is undefined because all signal bars have zero volume"
    return None


def trend_decisions(signals, strategy_config, direction_mode, compute_indicators) -> Decisions:
    data = (compute_indicators(signals) if strategy_config == DEFAULT_STRATEGY_CONFIG
            else compute_indicators(signals, strategy_config=strategy_config))
    if not data.index.equals(signals.index):
        data = data.loc[signals.index]
    fast_sma = f"sma_{strategy_config.sma_fast_period}"
    slow_sma = f"sma_{strategy_config.sma_slow_period}"
    rsi_col = f"rsi_{strategy_config.rsi_period}"
    atr_col = f"atr_{strategy_config.atr_period}"
    entry_col = f"donchian_upper_{strategy_config.donchian_entry_period}"
    exit_col = f"donchian_lower_{strategy_config.donchian_exit_period}"
    rvol_col = f"rvol_{strategy_config.rvol_period}"
    # A channel uses only bars completed before its signal observation.
    slow_prior = data[slow_sma].shift(20)
    eligible = data[[fast_sma, slow_sma, rsi_col, "adx", atr_col, entry_col]].notna().all(axis=1) & slow_prior.notna()
    volume_ok = data[rvol_col] >= strategy_config.min_rvol if strategy_config.use_volume_filter else pd.Series(True, index=data.index)
    trend_long = ((direction_mode != "short_only") & (data["close"] > data[slow_sma])
                  & (data[fast_sma] > data[slow_sma]) & (data[slow_sma] > slow_prior))
    trend_short = ((direction_mode != "long_only") & (data["close"] < data[slow_sma])
                   & (data[fast_sma] < data[slow_sma]) & (data[slow_sma] < slow_prior))
    adx_ok = data["adx"] >= strategy_config.min_adx
    momentum_long = trend_long & adx_ok & (data[rsi_col] > strategy_config.rsi_threshold)
    momentum_short = trend_short & adx_ok & (data[rsi_col] < 100 - strategy_config.rsi_threshold)
    long_entries = (eligible & volume_ok & momentum_long & (data["close"] > data[entry_col])).to_numpy()
    short_entry_col = f"donchian_lower_{strategy_config.donchian_entry_period}"
    entry_lows = (data[short_entry_col] if short_entry_col in data else
                  data["low"].rolling(strategy_config.donchian_entry_period).min().shift(1))
    short_entries = (eligible & volume_ok & momentum_short & (data["close"] < entry_lows)).to_numpy()
    trend = trend_long | trend_short
    momentum = momentum_long | momentum_short
    diagnostics = {
        "eligible_signal_bars": eligible.to_numpy(),
        "rejected_by_volume": (eligible & ~volume_ok).to_numpy(),
        "rejected_by_trend": (eligible & volume_ok & ~trend).to_numpy(),
        "rejected_by_momentum": (eligible & volume_ok & trend & ~momentum).to_numpy(),
        "rejected_by_other_conditions": (eligible & volume_ok & momentum).to_numpy() & ~(long_entries | short_entries),
    }
    if strategy_config.use_volume_filter:
        diagnostics["undefined_relative_volume"] = data[rvol_col].isna().to_numpy()
    short_exit_col = f"donchian_upper_{strategy_config.donchian_exit_period}"
    exit_low = (data[exit_col] if exit_col in data else
                data["low"].rolling(strategy_config.donchian_exit_period).min().shift(1)).to_numpy()
    exit_high = (data[short_exit_col] if short_exit_col in data else
                 data["high"].rolling(strategy_config.donchian_exit_period).max().shift(1)).to_numpy()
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
                     f"donchian_{strategy_config.donchian_exit_period}_exit", strategy_indicators, diagnostics)


TREND = Strategy(
    "trend-donchian", "2.0.0", "Trend confirmation and prior-channel breakout with ATR stops",
    ("1d", "4h", "1h", "2h", "1wk"), ("normalized", "venue"), StrategyConfig,
    ("SMA", "RSI", "ATR", "ADX", "Donchian", "RVOL"), required_warmup_bars, trend_decisions,
    requires_volume=lambda config: config.use_volume_filter,
    conditional_fields={"use_volume_filter": ("rvol_period", "min_rvol")},
    search_space={"donchian_entry_period": (15, 20, 40), "donchian_exit_period": (7, 10, 20)},
    constraints=(("sma_fast_period", "sma_slow_period"),),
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
