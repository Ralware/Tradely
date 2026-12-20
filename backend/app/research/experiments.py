"""Local, immutable compressed research records, independent of the portfolio schema."""
import gzip
import hashlib
import json
import os
import re
import tempfile
import zlib
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path

import pandas as pd

from app.core.models import BacktestRequest
from app.services.backtest import run_trend_breakout_backtest

ENGINE_VERSION = "2.1.0"
LIMIT = 128 * 1024 * 1024


@lru_cache(maxsize=1)
def source_digest() -> str:
    root = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def directory(database: Path) -> Path:
    return database.with_name(database.name + ".experiments")


def dependencies():
    return {name: version(name) for name in ("pandas", "numpy", "exchange-calendars", "pydantic")}


def encode(record):
    return json.dumps(record, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def store(folder: Path, record: dict) -> str:
    data = encode(record)
    if len(data) > LIMIT:
        raise ValueError("Research object exceeds storage limit")
    identity = hashlib.sha256(data).hexdigest()
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.parent.is_symlink():
        raise ValueError("Invalid research directory")
    target = folder / (identity + ".json.gz")
    if target.exists():
        load(folder, identity)
        return identity
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as temp:
        path = Path(temp.name)
    try:
        with gzip.open(path, "wb", compresslevel=3) as stream:
            stream.write(data)
        os.replace(path, target)
    finally:
        path.unlink(missing_ok=True)
    return identity


def load(folder: Path, identity: str) -> dict:
    if not isinstance(identity, str) or not re.fullmatch("[0-9a-f]{64}", identity):
        raise ValueError("Invalid research ID")
    path = folder / (identity + ".json.gz")
    if path.is_symlink() or folder.is_symlink():
        raise ValueError("Linked research object")
    try:
        with gzip.open(path, "rb") as stream:
            data = stream.read(LIMIT + 1)
    except zlib.error as exc:
        raise ValueError("Invalid compressed research data") from exc
    if len(data) > LIMIT or hashlib.sha256(data).hexdigest() != identity:
        raise ValueError("Research object integrity failure")
    return json.loads(data)


def dataset(frame, result):
    columns = {name: frame[name].tolist() for name in
               ("open", "high", "low", "close", "volume", "is_final", "is_partial_duration")}
    for name in ("expected_close_at", "execution_open"):
        if name in frame:
            columns[name] = pd.DatetimeIndex(frame[name]).as_unit("ns").asi8.tolist()
    return dict(schema=1, labels=frame.index.as_unit("ns").asi8.tolist(), columns=columns,
                identity={k: result.get(k) for k in ("instrument", "source", "interval", "dataset_policy",
                          "dataset_revision", "adjustment_mode", "fingerprint", "coverage_quality")})


def archive(database: Path, result: dict, parameters: dict, frame=None) -> str:
    folder = directory(database)
    result.update(engine_version=ENGINE_VERSION, source_digest=source_digest(),
                  parameters=parameters, random_seed=None, dependencies=dependencies())
    if frame is not None:
        result["dataset_id"] = store(folder / "datasets", dataset(frame, result))
    stable = {k: v for k, v in result.items() if k not in ("cache_hit", "executed_at", "validation")}
    result["result_id"] = hashlib.sha256(encode(stable)).hexdigest()
    return store(folder, result)


def reopen(database: Path, identity: str) -> dict:
    folder = directory(database)
    record = load(folder, identity)
    if "dataset_id" in record:
        load(folder / "datasets", record["dataset_id"])
    return {**record, "experiment_id": identity}


def simulate(frame, payload: BacktestRequest, market, exchange, start):
    commission = payload.commission_bps_per_side
    return run_trend_breakout_backtest(
        frame, venue_rules=payload.venue_rules, rule_windows=tuple(payload.rule_windows),
        initial_capital=float(payload.initial_capital), risk_fraction=payload.risk_fraction,
        cost_bps_per_side=float(payload.cost_bps_per_side if commission is None else commission) + float(payload.slippage_bps_per_side),
        slippage_bps_per_side=payload.slippage_bps_per_side,
        max_position_fraction=payload.max_position_fraction, market=market, exchange=exchange,
        interval=payload.interval, direction_mode=payload.direction_mode,
        strategy_config=payload.strategy_config, evaluation_start=start,
    )


def restore_frame(inputs: dict) -> pd.DataFrame:
    if inputs.get("schema") != 1:
        raise ValueError("Unsupported dataset schema")
    columns = dict(sorted(inputs["columns"].items()))
    for name in ("expected_close_at", "execution_open"):
        if name in columns:
            columns[name] = pd.to_datetime(columns[name], unit="ns", utc=True)
    return pd.DataFrame(columns, index=pd.to_datetime(inputs["labels"], unit="ns", utc=True))


def reproduce(database: Path, identity: str) -> dict:
    folder = directory(database)
    saved = load(folder, identity)
    if "dataset_id" not in saved:
        raise ValueError("Legacy experiment lacks immutable inputs")
    if (saved["engine_version"] != ENGINE_VERSION or saved["source_digest"] != source_digest()
            or saved["dependencies"] != dependencies()):
        raise ValueError("Experiment requires its original engine and dependencies")
    inputs = load(folder / "datasets", saved["dataset_id"])
    frame = restore_frame(inputs)
    start = saved["requested_start"]
    actual = simulate(frame, BacktestRequest.model_validate(saved["parameters"]), saved["market"],
                      saved["exchange"], pd.Timestamp(start) if start else None)
    differences = [key for key, value in actual.items() if key not in saved or encode(value) != encode(saved[key])]
    return dict(experiment_id=identity, dataset_id=saved["dataset_id"], matches=not differences,
                differences=differences)
