"""Resumable, single-writer trials. Keep the ledger independent of research state."""
import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from threading import Event

import numpy as np
import pandas as pd

from app.core.timeframes import INTERVAL_SECONDS
from app.research.experiments import source_digest
from app.research.registry import TREND
from app.research.validation import Plan, walk_forward
from app.services.backtest import run_trend_breakout_backtest
from app.services.strategy_config import StrategyConfig


def _encode(value: object) -> str:
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _dataset(frame: pd.DataFrame) -> str:
    digest = hashlib.sha256(pd.util.hash_pandas_object(frame, index=True).values.tobytes())
    digest.update(_encode([list(frame.columns), list(map(str, frame.dtypes)), str(frame.index.dtype),
                           frame.attrs]).encode())
    return digest.hexdigest()


def study(directory: Path, universe: dict[str, pd.DataFrame], plan: Plan, names: tuple[str, ...],
          cancel: Event, *, interval: str = "1d", market: str = "crypto",
          exchange: str | None = None, cost_bps_per_side: float = 0) -> Iterator[dict]:
    """Run or resume one immutable named family. Inputs must have JSON-compatible metadata."""
    if interval not in {"1d", "4h", "1h"} or len(names) != len(plan.variants) or any(not n.strip() for n in names):
        raise ValueError("Expected one name per variant and a supported timeframe")
    variants = [_encode(v.model_dump()) for v in plan.variants]
    if len(set(names)) != len(names) or len(set(variants)) != len(variants):
        raise ValueError("Duplicate name or variant")
    frames = {key: universe[key].copy(deep=True) for key in sorted(universe)}
    width = pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")
    for frame in frames.values():
        if frame.empty or "expected_close_at" not in frame or frame.index.tz is None:
            raise ValueError("Missing dated input")
        closes = pd.to_datetime(frame.expected_close_at, utc=True)
        duration = closes - frame.index
        if (duration.max() > width or (market == "crypto" and not duration.eq(width).all())
                or not (frame.index >= plan.holdout).any() or not (closes <= plan.train_end).any()):
            raise ValueError("Timeframe mismatch or empty training/holdout window")
    manifest = dict(strategy=TREND.id, version=TREND.version, engine=source_digest(),
                    pandas=pd.__version__, numpy=np.__version__, interval=interval, exchange=exchange,
                    market=market, cost_bps_per_side=cost_bps_per_side,
                    datasets={key: _dataset(frame) for key, frame in frames.items()},
                    variants=list(zip(names, variants, strict=True)), train_end=plan.train_end.isoformat(),
                    holdout=plan.holdout.isoformat(), seed=plan.seed, step_days=plan.step_days,
                    trial_budget=plan.trial_budget, alpha=plan.alpha)
    encoded = _encode(manifest)
    identity = hashlib.sha256(encoded.encode()).hexdigest()
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    with closing(sqlite3.connect(directory / (identity + ".sqlite3"))) as db:
        db.execute("CREATE TABLE IF NOT EXISTS plan (id INTEGER PRIMARY KEY, manifest TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS trials (id INTEGER PRIMARY KEY, outcome TEXT, checksum TEXT)")
        with db:
            db.execute("INSERT OR IGNORE INTO plan VALUES (1, ?)", (encoded,))
        if db.execute("SELECT manifest FROM plan WHERE id=1").fetchone()[0] != encoded:
            raise ValueError("Study identity mismatch")
        serial = 0

        def checkpoint(frame: pd.DataFrame, strategy_config: StrategyConfig, **settings) -> dict:
            nonlocal serial
            serial += 1
            db.execute("BEGIN IMMEDIATE")
            with db:
                row = db.execute("SELECT outcome, checksum FROM trials WHERE id=?", (serial,)).fetchone()
                prefix = f"{identity}/{serial}/"
                if row:
                    if hashlib.sha256((prefix + row[0]).encode()).hexdigest() != row[1]:
                        raise RuntimeError("Corrupt trial checkpoint")
                    outcome = json.loads(row[0])
                else:
                    try:
                        result = run_trend_breakout_backtest(frame, strategy_config=strategy_config, **settings)
                    except ValueError as error:
                        outcome = {"error": str(error)}
                    else:
                        outcome = {"result": result}
                    raw = _encode(outcome)
                    db.execute("INSERT INTO trials VALUES (?, ?, ?)",
                               (serial, raw, hashlib.sha256((prefix + raw).encode()).hexdigest()))
            if "error" in outcome:
                raise ValueError(outcome["error"])
            return outcome["result"]

        for record in walk_forward(frames, plan, cancel, checkpoint, interval=interval, market=market,
                                   exchange=exchange, cost_bps_per_side=cost_bps_per_side):
            yield dict(record, study_id=identity, trial=serial, interval=interval,
                       variant=names[variants.index(_encode(record["config"]))])
