"""Validate bounded candidate searches and run them on saved, verified datasets."""
from datetime import date
from math import ceil, prod
from pathlib import Path
from random import Random
from threading import Event
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.research.experiments import directory, load, reopen, restore_frame
from app.research.jobs import check_cancelled, record_trial
from app.research.studies import study
from app.research.validation import Plan
from app.services.strategy_config import StrategyConfig


class StudyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    experiments: list[str] = Field(min_length=1, max_length=8)
    train_end: date
    holdout_start: date
    step_days: int = Field(ge=1, le=3650)
    training_days: int | None = Field(default=None, ge=1, le=3650)
    trial_budget: int = Field(ge=1, le=256)
    candidates: list[dict] = Field(default_factory=list, max_length=64)
    ranges: dict[str, list[int | float | bool]] = Field(default_factory=dict, max_length=14)
    search: Literal["explicit", "grid", "random"] = "explicit"
    random_candidates: int = Field(default=4, ge=1, le=64)
    seed: int = Field(default=42, ge=0, le=2**32 - 1)
    criterion: Literal["net_return_pct", "sharpe_annualized", "calmar_ratio"] = "sharpe_annualized"
    minimum_trades: int = Field(default=5, ge=0, le=1000)

    @model_validator(mode="after")
    def verify_plan(self):
        if self.train_end >= self.holdout_start:
            raise ValueError("Training must end before the untouched holdout starts")
        if len(set(self.experiments)) != len(self.experiments):
            raise ValueError("Choose each input experiment once")
        if self.search == "explicit" and (not self.candidates or self.ranges):
            raise ValueError("Explicit search requires named candidate configurations and no parameter grid")
        if self.search != "explicit" and (self.candidates or not self.ranges):
            raise ValueError("Grid and random searches require parameter ranges and no explicit candidates")
        return self

    def configurations(self) -> tuple[StrategyConfig, ...]:
        if self.search == "explicit":
            rows = self.candidates
        else:
            items = sorted(self.ranges.items())
            for name, values in items:
                if name not in StrategyConfig.model_fields or not 1 <= len(values) <= 20 or len(set(values)) != len(values):
                    raise ValueError("Each parameter axis needs a known field and 1 to 20 distinct values")
            count = prod(len(values) for _, values in items)
            if self.search == "grid" and count > 64:
                raise ValueError("Grid exceeds 64 candidates. Reduce the grid or use a seeded sample")
            if self.search == "random" and self.random_candidates > count:
                raise ValueError("Random candidate count exceeds the number of grid combinations")
            indices = range(count) if self.search == "grid" else sorted(Random(self.seed).sample(range(count), self.random_candidates))
            rows = []
            for index in indices:
                row = {}
                for name, values in reversed(items):
                    index, offset = divmod(index, len(values))
                    row[name] = values[offset]
                rows.append(row)
        if any(set(row) - StrategyConfig.model_fields.keys() for row in rows):
            raise ValueError("Unknown strategy parameter")
        configs = tuple(StrategyConfig.model_validate(row) for row in rows)
        if len({config.model_dump_json() for config in configs}) != len(configs):
            raise ValueError("Candidate configurations must be distinct")
        folds = 1 + ceil((self.holdout_start - self.train_end).days / self.step_days)
        if folds * len(self.experiments) * (len(configs) + 1) > self.trial_budget:
            raise ValueError("Declared trial budget is below the maximum training and evaluation attempts")
        return configs


def run_study(database: Path, payload: StudyRequest, configs: tuple[StrategyConfig, ...]) -> dict:
    plan = Plan(
        configs, pd.Timestamp(payload.train_end, tz="UTC"), pd.Timestamp(payload.holdout_start, tz="UTC"),
        payload.step_days, payload.trial_budget, payload.seed,
        alpha=.05 / len(payload.experiments),
        training_days=payload.training_days, selection_metric=payload.criterion, minimum_trades=payload.minimum_trades,
    )
    outcomes, failures = [], []
    seen: set[str] = set()
    for identity in sorted(payload.experiments):
        check_cancelled("preparing")
        try:
            saved = reopen(database, identity, verify_inputs=False)
            if saved.get("data_quality_policy") != "strict_verified" or not saved.get("dataset_id"):
                raise ValueError("Study input requires a strict saved experiment with immutable observations")
            if saved.get("interval") not in {"1d", "4h", "1h"}:
                raise ValueError("Studies support 1D, 4H, and 1H")
            instrument = saved["instrument"]["instrument_id"]
            if instrument in seen:
                raise ValueError("Choose a single input dataset per instrument")
            seen.add(instrument)
            snapshot = load(directory(database) / "datasets", saved["dataset_id"])
            frame = restore_frame(snapshot)
            frame.attrs.update(saved.get("dataset_policy", {}), adjustment_mode=saved["adjustment_mode"],
                               dataset_revision=saved["dataset_revision"])
            costs = saved["execution_assumptions"]["cost_bps_per_side"]
            if saved.get("execution_mode") != "normalized":
                raise ValueError("Studies use saved experiments with normalized execution")
            assumptions = saved["execution_assumptions"]
            settings = {key: assumptions[key] for key in (
                "initial_capital", "risk_fraction", "max_position_fraction", "slippage_bps_per_side",
            ) if key in assumptions}
            settings["direction_mode"] = saved["direction_mode"]
            for trial in study(
                database.with_name(database.name + ".studies"), {instrument: frame}, plan,
                tuple(f"Candidate {i}" for i in range(1, len(configs) + 1)), Event(), interval=saved["interval"],
                market=saved["market"], exchange=saved["exchange"], cost_bps_per_side=costs,
                execution_settings=settings, compact_trials=True,
            ):
                result = trial.pop("result", None)
                if result is not None:
                    trial["metrics"] = {key: result.get(key) for key in (
                        "net_return_pct", "max_drawdown_pct", "trade_count", "profit_factor",
                        "sharpe_annualized", "calmar_ratio", "effective_start", "effective_end", "trade_distribution",
                    )}
                outcomes.append({**trial, "currency": saved.get("currency"), "experiment_id": identity})
                record_trial()
                check_cancelled("research_trials")
        except (OSError, EOFError, ValueError, KeyError) as exc:
            failures.append({"experiment_id": identity, "message": str(exc)})
    return {"kind": "study", "trials": outcomes, "failures": failures, "qualification": "untested",
            "criterion": payload.criterion, "trial_budget": payload.trial_budget}
