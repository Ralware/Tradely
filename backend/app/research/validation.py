"""Sequential, preregistered sensitivity trials and expanding walk-forward evaluation."""
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from threading import Event
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from app.research.coverage import validate_history
from app.research.jobs import check_cancelled, record_trial_start
from app.research.registry import STRATEGIES, TREND
from app.services.backtest import run_trend_breakout_backtest
from app.services.observations import observations


@dataclass(frozen=True)
class Plan:
    variants: tuple[BaseModel, ...]
    train_end: pd.Timestamp
    holdout: pd.Timestamp
    step_days: int
    trial_budget: int
    seed: int
    alpha: float = .05
    training_days: int | None = None
    selection_metric: Literal["net_return_pct", "sharpe_annualized", "calmar_ratio"] = "net_return_pct"
    minimum_trades: int = 0
    strategy_id: str = TREND.id


class TrialBudget:
    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.counts = dict(train=0, validation=0, holdout=0)

    def take(self, stage: str) -> None:
        if sum(self.counts.values()) >= self.limit:
            raise ValueError("Preregistered trial budget exceeded")
        record_trial_start()
        self.counts[stage] += 1


def planned_attempts(folds: int, instruments: int, candidates: int) -> int:
    return folds * instruments * (candidates + 1)


def resample(pnls: list[float], seed: int, draws: int = 1000) -> list[float] | None:
    """IID fixed-size net trade P&L bootstrap, no compounding or account resizing."""
    if not pnls:
        return None
    if not 1 <= draws <= 10000 or not np.isfinite(pnls).all():
        raise ValueError("Invalid bootstrap sample")
    rng = np.random.default_rng(seed)
    samples = [rng.choice(pnls, size=len(pnls)).sum() for _ in range(draws)]
    return np.quantile(samples, [.05, .5, .95]).tolist()


def walk_forward(universe: dict[str, pd.DataFrame], plan: Plan, cancel: Event,
                 run: Callable = run_trend_breakout_backtest, *,
                 budget: TrialBudget | None = None, reveal_holdout: bool = True,
                 on_holdout: Callable[[], None] | None = None, **settings) -> Iterator[dict]:
    """Score only training data and evaluate one selected configuration per out-of-sample window."""
    if not universe or not plan.variants or plan.train_end >= plan.holdout or plan.step_days < 1:
        raise ValueError("Invalid research windows or empty universe")
    if (not 0 < plan.alpha < 1 or not 1 <= plan.trial_budget <= 10000 or plan.minimum_trades < 0
            or (plan.training_days is not None and plan.training_days < 1)):
        raise ValueError("Invalid trial budget or family error rate")
    folds = 1 + int(np.ceil((plan.holdout - plan.train_end) / pd.Timedelta(plan.step_days, unit="D")))
    trials = folds * len(universe) * len(plan.variants)
    required = planned_attempts(folds, len(universe), len(plan.variants)) - (0 if reveal_holdout else len(universe))
    if required > plan.trial_budget:
        raise ValueError("Preregistered trial budget exceeded")
    budget = budget if budget is not None else TrialBudget(plan.trial_budget)
    variants = tuple(v.model_copy(deep=True) for v in plan.variants)
    strategy = STRATEGIES.get(plan.strategy_id)
    if strategy is None or not all(isinstance(config, strategy.parameters) for config in variants):
        raise ValueError("Unknown study strategy or incompatible parameters")
    if strategy is not TREND:
        settings["strategy_id"] = strategy.id
    common_warmup = max(map(strategy.warmup, variants))
    for identity, frame in universe.items():
        run_settings = {**settings, "cache_scope": identity} if run is run_trend_breakout_backtest else settings
        if not frame.index.is_monotonic_increasing or not frame.index.is_unique:
            raise ValueError("Expected unique chronological data")
        if "expected_close_at" not in frame:
            raise ValueError("Validation requires explicit closing times")
        closes = pd.to_datetime(frame.expected_close_at, utc=True)
        if closes.isna().any() or not closes.is_monotonic_increasing or (closes <= frame.index).any():
            raise ValueError("Invalid closing times")
        if run is run_trend_breakout_backtest:
            frame, _ = validate_history(frame, settings.get("market", "global"), settings.get("exchange"),
                                        settings.get("interval", "1d"), None, closes.iloc[-1], 0, True,
                                        require_volume=any(strategy.requires_volume(config) for config in variants))
            closes = pd.to_datetime(frame.expected_close_at, utc=True)
        decision_times = pd.to_datetime(frame.get("signal_available_at", closes), utc=True)
        if decision_times.isna().any() or (decision_times < closes).any() or not decision_times.is_monotonic_increasing:
            raise ValueError("Invalid study publication times")
        _, full_bars, _ = observations(frame, settings.get("interval", "1d"), settings.get("market", "crypto"),
                                        exchange=settings.get("exchange"))
        common_start = full_bars.index[common_warmup] if len(full_bars) > common_warmup else None
        boundary = plan.train_end
        for fold in range(folds):
            if cancel.is_set():
                return
            check_cancelled()
            final = boundary == plan.holdout
            end = decision_times.iloc[-1] if final else min(plan.holdout, boundary + pd.Timedelta(plan.step_days, unit="D"))
            info = dict(instrument_id=identity, fold=fold, boundary=boundary.isoformat(),
                        corrected_alpha=plan.alpha / trials, seed=plan.seed)
            scores = []
            for config in variants:
                if cancel.is_set():
                    return
                record = dict(**info, stage="train", config=config.model_dump())
                start = common_start
                if plan.training_days is not None:
                    rolling_start = boundary - pd.Timedelta(plan.training_days, unit="D")
                    start = max(rolling_start, start) if start is not None else rolling_start
                train = frame.loc[decision_times <= boundary]
                if start is None and len(variants) > 1 and run is run_trend_breakout_backtest:
                    yield {**record, "error": "Insufficient history for the longest configured lookback"}
                    continue
                budget.take("train")
                try:
                    result = run(train, strategy_config=config, **run_settings,
                                 **({"evaluation_start": start} if start is not None else {}))
                except ValueError as exc:
                    yield {**record, "error": str(exc)}
                else:
                    score = result.get(plan.selection_metric)
                    if score is not None and result.get("trade_count", 0) >= plan.minimum_trades:
                        scores.append((score, config, result["net_return_pct"]))
                    yield {**record, "result": result}
            if scores and not cancel.is_set() and (not final or reveal_holdout):
                score, selected, training_return = max(scores, key=lambda pair: pair[0])
                record = dict(**info, stage="holdout" if final else "validation", config=selected.model_dump(),
                              training_score=score, training_net_return_pct=training_return)
                budget.take(record["stage"])
                if final and on_holdout is not None:
                    on_holdout()
                try:
                    result = run(frame.loc[decision_times <= end].copy(), evaluation_start=boundary,
                                 strategy_config=selected, **run_settings)
                except ValueError as exc:
                    yield {**record, "error": str(exc)}
                else:
                    yield {**record, "result": result,
                           "out_of_sample_change_pct_points": result["net_return_pct"] - training_return,
                           "iid_net_pnl_quantiles": resample([trade["net_pnl"] for trade in result["trades"]], plan.seed)}
            boundary = end
