"""Sequential, preregistered sensitivity trials and expanding walk-forward evaluation."""
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from threading import Event

import numpy as np
import pandas as pd

from app.research.coverage import validate_history
from app.services.backtest import run_trend_breakout_backtest
from app.services.strategy_config import StrategyConfig


@dataclass(frozen=True)
class Plan:
    variants: tuple[StrategyConfig, ...]
    train_end: pd.Timestamp
    holdout: pd.Timestamp
    step_days: int
    trial_budget: int
    seed: int
    alpha: float = .05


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
                 run: Callable = run_trend_breakout_backtest, **settings) -> Iterator[dict]:
    """Choose by train net return only. The final holdout is evaluated once per instrument."""
    if not universe or not plan.variants or plan.train_end >= plan.holdout or plan.step_days < 1:
        raise ValueError("Invalid research windows or empty universe")
    if not 0 < plan.alpha < 1 or not 1 <= plan.trial_budget <= 10000:
        raise ValueError("Invalid trial budget or family error rate")
    folds = 1 + int(np.ceil((plan.holdout - plan.train_end) / pd.Timedelta(plan.step_days, unit="D")))
    trials = folds * len(universe) * len(plan.variants)
    if trials > plan.trial_budget:
        raise ValueError("Preregistered trial budget exceeded")
    variants = tuple(v.model_copy(deep=True) for v in plan.variants)
    for identity, frame in universe.items():
        if not frame.index.is_monotonic_increasing or not frame.index.is_unique:
            raise ValueError("Expected unique chronological data")
        if "expected_close_at" not in frame:
            raise ValueError("Validation requires explicit closing times")
        closes = pd.to_datetime(frame.expected_close_at, utc=True)
        if closes.isna().any() or not closes.is_monotonic_increasing or (closes <= frame.index).any():
            raise ValueError("Invalid closing times")
        if run is run_trend_breakout_backtest:
            frame, _ = validate_history(frame, settings.get("market", "global"), settings.get("exchange"),
                                        settings.get("interval", "1d"), None, closes.iloc[-1], 0, True)
        boundary = plan.train_end
        for fold in range(folds):
            if cancel.is_set():
                return
            final = boundary == plan.holdout
            end = closes.iloc[-1] if final else min(plan.holdout, boundary + pd.Timedelta(plan.step_days, unit="D"))
            info = dict(instrument_id=identity, fold=fold, boundary=boundary.isoformat(),
                        corrected_alpha=plan.alpha / trials, seed=plan.seed)
            scores = []
            for config in variants:
                if cancel.is_set():
                    return
                record = dict(**info, stage="train", config=config.model_dump())
                try:
                    result = run(frame.loc[closes <= boundary].copy(), strategy_config=config, **settings)
                except ValueError as exc:
                    yield {**record, "error": str(exc)}
                else:
                    scores.append((result["net_return_pct"], config))
                    yield {**record, "result": result}
            if scores and not cancel.is_set():
                selected = max(scores, key=lambda pair: pair[0])[1]
                record = dict(**info, stage="holdout" if final else "validation", config=selected.model_dump())
                try:
                    result = run(frame.loc[closes <= end].copy(), evaluation_start=boundary,
                                 strategy_config=selected, **settings)
                except ValueError as exc:
                    yield {**record, "error": str(exc)}
                else:
                    yield {**record, "result": result, "iid_net_pnl_quantiles": resample(
                        [trade["net_pnl"] for trade in result["trades"]], plan.seed)}
            boundary = end
