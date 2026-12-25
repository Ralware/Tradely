"""Resumable, single-writer trials. Keep the ledger independent of research state."""
import hashlib
import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from threading import Event

import numpy as np
import pandas as pd
from pydantic import BaseModel

from app.core.timeframes import INTERVAL_SECONDS
from app.research.coverage import validate_history
from app.research.experiments import dataset, load, restore_frame, source_digest, store
from app.research.jobs import check_cancelled
from app.research.registry import STRATEGIES
from app.research.validation import Plan, TrialBudget, walk_forward
from app.services.backtest import run_trend_breakout_backtest


@lru_cache(maxsize=1)
def study_engine_digest() -> str:
    runner = Path(__file__)
    return hashlib.sha256(source_digest().encode() + runner.read_bytes()
                          + runner.with_name("validation.py").read_bytes()).hexdigest()


def _encode(value: object) -> str:
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _dataset(frame: pd.DataFrame) -> str:
    digest = hashlib.sha256(pd.util.hash_pandas_object(frame, index=True).values.tobytes())
    digest.update(_encode([list(frame.columns), list(map(str, frame.dtypes)), str(frame.index.dtype),
                           frame.attrs]).encode())
    return digest.hexdigest()


def study_inputs(directory: Path, identity: str) -> dict[str, pd.DataFrame]:
    """Verify the stored study and reconstruct its exact simulation universe."""
    import re

    if not re.fullmatch("[0-9a-f]{64}", identity):
        raise ValueError("Invalid study ID")
    path = directory / (identity + ".sqlite3")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        manifest = db.execute("SELECT manifest FROM plan WHERE id=1").fetchone()[0]
    if hashlib.sha256(manifest.encode()).hexdigest() != identity:
        raise ValueError("Study identity mismatch")
    plan = json.loads(manifest)
    if not plan.get("inputs"):
        raise ValueError("Legacy study lacks stored inputs")
    frames = {}
    for instrument, key in plan["inputs"].items():
        snapshot = load(directory / "inputs", key)
        frame = restore_frame(snapshot)
        frame.attrs.update(snapshot["metadata"])
        if _dataset(frame) != plan["datasets"][instrument]:
            raise ValueError("Study input mismatch")
        frames[instrument] = frame
    return frames


def study(directory: Path, universe: dict[str, pd.DataFrame], plan: Plan, names: tuple[str, ...],
          cancel: Event, *, interval: str = "1d", market: str = "crypto",
          exchange: str | None = None, cost_bps_per_side: float = 0,
          execution_settings: dict | None = None, compact_trials: bool = False,
          budget: TrialBudget | None = None, reveal_holdout: bool = True,
          on_holdout: Callable[[str], None] | None = None,
          require_preregistration: bool = False) -> Iterator[dict]:
    """Run or resume one immutable named family. Inputs must have JSON-compatible metadata."""
    strategy = STRATEGIES.get(plan.strategy_id)
    if (strategy is None or interval not in {"1d", "4h", "1h"} or interval not in strategy.intervals
            or "normalized" not in strategy.modes or len(names) != len(plan.variants) or any(not n.strip() for n in names)):
        raise ValueError("Expected one name per variant and a supported timeframe")
    variants = [_encode(v.model_dump()) for v in plan.variants]
    if len(set(names)) != len(names) or len(set(variants)) != len(variants):
        raise ValueError("Duplicate name or variant")
    frames = {key: universe[key].copy(deep=True) for key in sorted(universe)}
    width = pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    inputs = {}
    for instrument, frame in frames.items():
        check_cancelled()
        if frame.empty or "expected_close_at" not in frame or frame.index.tz is None:
            raise ValueError("Missing dated input")
        closes = pd.to_datetime(frame.expected_close_at, utc=True)
        duration = closes - frame.index
        if (duration.max() > width
                or not (frame.index >= plan.holdout).any() or not (closes <= plan.train_end).any()):
            raise ValueError("Timeframe mismatch or empty training/holdout window")
        checked, _ = validate_history(frame, market, exchange, interval, None, closes.iloc[-1], 0, True,
                                      require_volume=any(strategy.requires_volume(config) for config in plan.variants))
        if len(checked) != len(frame):
            raise ValueError("Study requires a fully confirmed input frame")
        if market != "crypto" and (frame.attrs.get("price_basis_status") != "verified"
                                   or frame.attrs.get("adjustment_mode") != "split_adjusted"):
            raise ValueError("Verified split-adjusted equity history required")
        snapshot = dataset(checked, dict(instrument=instrument, interval=interval,
                                         dataset_revision=frame.attrs.get("dataset_revision"),
                                         adjustment_mode=frame.attrs.get("adjustment_mode")))
        snapshot["metadata"] = {k: frame.attrs.get(k) for k in (
            "provider_id", "provider_symbol", "session_policy", "aggregation_version",
            "price_basis_status", "adjustment_mode", "action_basis_revision", "dataset_revision",
        ) if k in frame.attrs}
        inputs[instrument] = store(directory / "inputs", snapshot)
        frames[instrument] = restore_frame(snapshot)
        frames[instrument].attrs.update(snapshot["metadata"])
    manifest = dict(inputs=inputs, selection_metric=plan.selection_metric, minimum_trades=plan.minimum_trades,
                    training_days=plan.training_days, strategy=strategy.id, version=strategy.version, engine=study_engine_digest(),
                    pandas=pd.__version__, numpy=np.__version__, interval=interval, exchange=exchange,
                    market=market, cost_bps_per_side=cost_bps_per_side, execution_settings=execution_settings,
                    compact_trials=compact_trials,
                    datasets={key: _dataset(frame) for key, frame in frames.items()},
                    variants=list(zip(names, variants, strict=True)), train_end=plan.train_end.isoformat(),
                    holdout=plan.holdout.isoformat(), seed=plan.seed, step_days=plan.step_days,
                    trial_budget=plan.trial_budget, alpha=plan.alpha)
    encoded = _encode(manifest)
    identity = hashlib.sha256(encoded.encode()).hexdigest()
    with closing(sqlite3.connect(directory / (identity + ".sqlite3"))) as db:
        db.execute("CREATE TABLE IF NOT EXISTS plan (id INTEGER PRIMARY KEY, manifest TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS trials (id INTEGER PRIMARY KEY, outcome TEXT, checksum TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS preregistered (id INTEGER PRIMARY KEY CHECK (id=1))")
        with db:
            db.execute("INSERT OR IGNORE INTO plan VALUES (1, ?)", (encoded,))
        if db.execute("SELECT manifest FROM plan WHERE id=1").fetchone()[0] != encoded:
            raise ValueError("Study identity mismatch")
        if require_preregistration and not db.execute("SELECT id FROM preregistered").fetchone():
            raise ValueError("Complete the sealed study with this exact plan before revealing its final holdout")
        serial = 0
        reused = False

        def checkpoint(frame: pd.DataFrame, strategy_config: BaseModel, **settings) -> dict:
            nonlocal serial, reused
            check_cancelled()
            serial += 1
            db.execute("BEGIN IMMEDIATE")
            with db:
                row = db.execute("SELECT outcome, checksum FROM trials WHERE id=?", (serial,)).fetchone()
                reused = row is not None
                prefix = f"{identity}/{serial}/"
                if row:
                    if hashlib.sha256((prefix + row[0]).encode()).hexdigest() != row[1]:
                        raise RuntimeError("Corrupt trial checkpoint")
                    outcome = json.loads(row[0])
                else:
                    try:
                        result = run_trend_breakout_backtest(
                            frame, strategy_config=strategy_config, **{"cache_scope": identity, **settings},
                        )
                    except ValueError as error:
                        outcome = {"error": str(error)}
                    else:
                        if compact_trials:
                            keep = ("net_return_pct", "max_drawdown_pct", "trade_count", "profit_factor",
                                    "sharpe_annualized", "calmar_ratio", "effective_start", "effective_end",
                                    "trade_distribution")
                            result = {**{key: result[key] for key in keep},
                                      "trades": [{"net_pnl": trade["net_pnl"]} for trade in result["trades"]]}
                        outcome = {"result": result}
                    raw = _encode(outcome)
                    db.execute("INSERT INTO trials VALUES (?, ?, ?)",
                               (serial, raw, hashlib.sha256((prefix + raw).encode()).hexdigest()))
            if "error" in outcome:
                raise ValueError(outcome["error"])
            return outcome["result"]

        valid_validation = False
        for record in walk_forward(frames, plan, cancel, checkpoint, interval=interval, market=market,
                                   budget=budget, reveal_holdout=reveal_holdout,
                                   on_holdout=(lambda: on_holdout(identity)) if on_holdout else None,
                                   exchange=exchange, cost_bps_per_side=cost_bps_per_side, **(execution_settings or {})):
            if compact_trials:
                record["checkpoint_reused"] = reused
            valid_validation |= record["stage"] == "validation" and "result" in record
            yield dict(record, study_id=identity, trial=serial, interval=interval,
                       variant=names[variants.index(_encode(record["config"]))])
        if not reveal_holdout and not cancel.is_set() and valid_validation:
            with db:
                db.execute("INSERT OR IGNORE INTO preregistered VALUES (1)")
