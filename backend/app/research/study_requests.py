"""Validate bounded candidate searches and run them on saved, verified datasets."""
import sqlite3
from contextlib import closing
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
from app.research.registry import STRATEGIES, TREND
from app.research.studies import study
from app.research.validation import Plan, TrialBudget, planned_attempts


def research_dataset_root(database: Path) -> Path:
    return database.with_name(database.name + ".research-datasets")


def record_holdout(directory: Path, instrument: str, start: str, end: str, plan: str) -> str:
    """Record attempted reveals across overlapping periods for the same listing."""
    with closing(sqlite3.connect(directory / "holdout-reveals.db")) as db:
        db.execute("BEGIN IMMEDIATE")
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS reveals (
                instrument TEXT, start TEXT, end TEXT, plan TEXT,
                PRIMARY KEY (instrument, start, end, plan))""")
            found = db.execute("""SELECT 1 FROM reveals
                                 WHERE instrument=? AND start<? AND end>? LIMIT 1""",
                               (instrument, end, start)).fetchone()
            db.execute("INSERT OR IGNORE INTO reveals VALUES(?, ?, ?, ?)", (instrument, start, end, plan))
    return "reused_in_tradely" if found else "first_recorded_reveal"


class StudyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    experiments: list[str] = Field(default_factory=list, max_length=8)
    datasets: list[str] = Field(default_factory=list, max_length=8)
    reveal_holdout: bool | None = None
    strategy_id: str = TREND.id
    train_end: date
    holdout_start: date
    step_days: int = Field(ge=1, le=3650)
    training_days: int | None = Field(default=None, ge=1, le=3650)
    trial_budget: int = Field(ge=1, le=256)
    candidates: list[dict] = Field(default_factory=list, max_length=64)
    ranges: dict[str, list[int | float | bool | str]] = Field(default_factory=dict, max_length=32)
    search: Literal["explicit", "grid", "random"] = "explicit"
    random_candidates: int = Field(default=4, ge=1, le=64)
    seed: int = Field(default=42, ge=0, le=2**32 - 1)
    criterion: Literal["net_return_pct", "sharpe_annualized", "calmar_ratio"] = "sharpe_annualized"
    minimum_trades: int = Field(default=5, ge=0, le=1000)

    @model_validator(mode="after")
    def verify_plan(self):
        if self.train_end >= self.holdout_start:
            raise ValueError("Training must end before the final holdout starts")
        if not 1 <= len(self.experiments) + len(self.datasets) <= 8 or (
            len(set(self.experiments)) != len(self.experiments) or len(set(self.datasets)) != len(self.datasets)
        ):
            raise ValueError("Choose one to eight distinct study inputs")
        if self.search == "explicit" and (not self.candidates or self.ranges):
            raise ValueError("Explicit search requires named candidate configurations and no parameter grid")
        if self.search != "explicit" and (self.candidates or not self.ranges):
            raise ValueError("Grid and random searches require parameter ranges and no explicit candidates")
        return self

    def configurations(self) -> tuple[BaseModel, ...]:
        strategy = STRATEGIES.get(self.strategy_id)
        if strategy is None:
            raise ValueError("Unknown study strategy")
        parameters = strategy.parameters
        if self.search == "explicit":
            rows = self.candidates
        else:
            items = sorted(self.ranges.items())
            for name, values in items:
                if name not in parameters.model_fields or not 1 <= len(values) <= 20 or len(set(values)) != len(values):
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
        if any(set(row) - parameters.model_fields.keys() for row in rows):
            raise ValueError("Unknown strategy parameter")
        configs = tuple(parameters.model_validate(row) for row in rows)
        if len({config.model_dump_json() for config in configs}) != len(configs):
            raise ValueError("Candidate configurations must be distinct")
        if self.planned(len(configs)) > self.trial_budget:
            raise ValueError("Declared trial budget is below the maximum training and evaluation attempts")
        return configs

    def planned(self, candidates: int) -> int:
        folds = 1 + ceil((self.holdout_start - self.train_end).days / self.step_days)
        return planned_attempts(folds, len(self.experiments) + len(self.datasets), candidates)


def run_study(database: Path, payload: StudyRequest, configs: tuple[BaseModel, ...]) -> dict:
    plan = Plan(
        configs, pd.Timestamp(payload.train_end, tz="UTC"), pd.Timestamp(payload.holdout_start, tz="UTC"),
        payload.step_days, payload.trial_budget, payload.seed,
        alpha=.05 / (len(payload.experiments) + len(payload.datasets)),
        training_days=payload.training_days, selection_metric=payload.criterion, minimum_trades=payload.minimum_trades,
        strategy_id=payload.strategy_id,
    )
    outcomes, failures = [], []
    budget = TrialBudget(plan.trial_budget)
    seen: set[str] = set()
    studies = database.with_name(database.name + ".studies")
    exposure = {}
    for identity, registered in sorted([(identity, False) for identity in payload.experiments] +
                                       [(identity, True) for identity in payload.datasets]):
        check_cancelled("preparing")
        try:
            reveal = payload.reveal_holdout if payload.reveal_holdout is not None else not registered
            if registered:
                snapshot = load(research_dataset_root(database), identity)
                saved = snapshot["registered"]
                exposure[identity] = "sealed_in_tradely"
            else:
                saved = reopen(database, identity, verify_inputs=False)
                if not saved.get("dataset_id"):
                    raise ValueError("Experiment has no immutable observations")
                snapshot = load(directory(database) / "datasets", saved["dataset_id"])
                exposure[identity] = "previously_inspected_possible"
            if saved.get("data_quality_policy") != "strict_verified":
                raise ValueError("Study input requires strict historical data")
            if saved.get("interval") not in {"1d", "4h", "1h"}:
                raise ValueError("Studies support 1D, 4H, and 1H")
            instrument = saved["instrument"]["instrument_id"]
            if instrument in seen:
                raise ValueError("Choose a single input dataset per instrument")
            seen.add(instrument)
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
            holdout_end = pd.Timestamp(frame.expected_close_at.iloc[-1]).isoformat()

            def on_holdout(study_id: str) -> None:
                status = record_holdout(studies, instrument, plan.holdout.isoformat(), holdout_end, study_id)
                if registered:
                    exposure[identity] = status

            valid_stages = set()
            for trial in study(
                studies, {instrument: frame}, plan,
                tuple(f"Candidate {i}" for i in range(1, len(configs) + 1)), Event(), interval=saved["interval"],
                market=saved["market"], exchange=saved["exchange"], cost_bps_per_side=costs,
                execution_settings=settings, compact_trials=True,
                budget=budget, reveal_holdout=reveal, on_holdout=on_holdout, require_preregistration=registered and reveal,
            ):
                result = trial.pop("result", None)
                if result is not None:
                    valid_stages.add(trial["stage"])
                    trial["metrics"] = {key: result.get(key) for key in (
                        "net_return_pct", "max_drawdown_pct", "trade_count", "profit_factor",
                        "sharpe_annualized", "calmar_ratio", "effective_start", "effective_end", "trade_distribution",
                    )}
                outcomes.append({**trial, "currency": saved.get("currency"), "experiment_id": identity})
                record_trial(failed="error" in trial)
                check_cancelled("research_trials")
            expected_stage = "holdout" if reveal else "validation"
            if expected_stage not in valid_stages:
                failures.append({"experiment_id": identity,
                                 "message": f"No valid {expected_stage} result. Review training eligibility and trial errors."})
        except (OSError, EOFError, ValueError, KeyError) as exc:
            failures.append({"experiment_id": identity, "message": str(exc)})
    successful = [row for row in outcomes if "metrics" in row]
    valid_out_of_sample = any(row["stage"] != "train" for row in successful)
    failed_trials = sum("error" in row for row in outcomes)
    status = ("no_valid_trials" if not valid_out_of_sample else
              "partially_completed" if failures or failed_trials else "completed")
    reused = sum(row["checkpoint_reused"] for row in outcomes)
    executed = {stage: sum(row["stage"] == stage and not row["checkpoint_reused"] for row in outcomes)
                for stage in budget.counts}
    return {"kind": "study", "trials": outcomes, "failures": failures, "qualification": "untested",
            "criterion": payload.criterion, "trial_budget": payload.trial_budget, "study_status": status,
            "holdout_visibility": exposure, "trial_counts": budget.counts,
            "planned_trials": payload.planned(len(configs)), "executed_trials": len(outcomes) - reused,
            "executed_trial_counts": executed, "failed_trials": failed_trials, "reused_trials": reused}
