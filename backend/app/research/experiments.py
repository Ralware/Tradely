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
from threading import Lock

import pandas as pd

from app.core.models import BacktestRequest
from app.services.backtest import run_trend_breakout_backtest
from app.services.technical_rating_cache import SnapshotCalculationCache

ENGINE_VERSION = "2.2.0"
LIMIT = 128 * 1024 * 1024
INDEX_FIELDS = ("symbol", "interval", "variant", "effective_start", "effective_end", "executed_at",
                "trade_count", "strategy_id", "strategy_version", "dataset_id", "title", "notes")
_index_write = Lock()
_dataset_refs = SnapshotCalculationCache(max_entries=32, clone=dict)
DATASET_FIELDS = ("instrument", "source", "interval", "dataset_policy", "dataset_revision",
                  "adjustment_mode", "fingerprint", "coverage_quality")


@lru_cache(maxsize=1)
def source_digest() -> str:
    root = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    simulation_sources = (
        "services/backtest.py", "services/execution.py", "services/observations.py",
        "services/indicators.py", "services/performance_metrics.py", "services/strategy_config.py",
        "core/fills.py", "core/models.py", "core/timeframes.py", "core/sessions.py",
        "core/trading_rules.py", "research/registry.py",
    )
    for path in sorted(root / name for name in simulation_sources):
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
               ("open", "high", "low", "close", "is_final", "is_partial_duration")}
    if "volume" in frame:
        volume = frame.volume
        columns["volume"] = volume.astype(object).where(volume.notna(), None).tolist() if volume.hasnans else volume.tolist()
    for name in ("expected_close_at", "execution_open", "signal_available_at"):
        if name in frame:
            if name != "signal_available_at" or "expected_close_at" not in frame or not frame[name].equals(frame.expected_close_at):
                columns[name] = pd.DatetimeIndex(frame[name]).as_unit("ns").asi8.tolist()
    return dict(schema=1, labels=frame.index.as_unit("ns").asi8.tolist(), columns=columns,
                identity={key: result.get(key) for key in DATASET_FIELDS})


def store_dataset(folder: Path, frame: pd.DataFrame, result: dict) -> str:
    if not result.get("fingerprint") or not result.get("availability_digest"):
        return store(folder, dataset(frame, result))
    scope = str(folder.resolve())
    key = (scope, encode({field: result.get(field) for field in DATASET_FIELDS}), result["availability_digest"])

    def save():
        identity = store(folder, dataset(frame, result))
        info = (folder / f"{identity}.json.gz").stat()
        return {"id": identity, "stamp": (info.st_mtime_ns, info.st_size)}

    reference, hit = _dataset_refs.get_or_compute(key=key, scope=scope, ttl_seconds=600, compute=save)
    if hit:
        path = folder / f"{reference['id']}.json.gz"
        if not path.exists():
            _dataset_refs.invalidate(scope)
            return save()["id"]
        info = path.stat()
        if path.is_symlink() or folder.is_symlink() or (info.st_mtime_ns, info.st_size) != reference["stamp"]:
            load(folder, reference["id"])
    return reference["id"]


def archive(database: Path, result: dict, parameters: dict, frame=None) -> str:
    folder = directory(database)
    result.update(engine_version=ENGINE_VERSION, source_digest=source_digest(),
                  parameters=parameters, random_seed=None, dependencies=dependencies())
    if frame is not None:
        result["dataset_id"] = store_dataset(folder / "datasets", frame, result)
    if "comparison_identity" in result:
        result["comparison_identity"]["engine_version"] = ENGINE_VERSION
        result["comparison_identity"]["engine_digest"] = result["source_digest"]
    stable = {k: v for k, v in result.items() if k not in ("cache_hit", "executed_at", "validation")}
    result["result_id"] = hashlib.sha256(encode(stable)).hexdigest()
    identity = store(folder, result)
    # The archive remains authoritative. A missing index entry can be rebuilt
    # by loading just the experiment, without reading its candle snapshot.
    write_index(folder, identity, result)
    return identity


def write_index(folder: Path, identity: str, result: dict) -> None:
    index = folder / "index"
    index.mkdir(mode=0o700, exist_ok=True)
    if index.is_symlink():
        raise ValueError("Invalid research index")
    metadata = {key: result.get(key) for key in INDEX_FIELDS}
    with tempfile.NamedTemporaryFile(dir=index, delete=False) as stream:
        stream.write(encode(metadata))
        temporary = Path(stream.name)
    try:
        os.replace(temporary, index / (identity + ".json"))
    finally:
        temporary.unlink(missing_ok=True)


def reopen(database: Path, identity: str, *, verify_inputs: bool = True) -> dict:
    folder = directory(database)
    record = load(folder, identity)
    if verify_inputs and "dataset_id" in record:
        load(folder / "datasets", record["dataset_id"])
    return {**record, "experiment_id": identity}


def index_record(root: Path, identity: str) -> dict:
    index = root / "index" / (identity + ".json")
    if index.is_file() and not index.is_symlink() and not index.parent.is_symlink() and index.stat().st_size <= 16384:
        data = json.loads(index.read_bytes())
        if isinstance(data, dict):
            return data
    return load(root, identity)


def update_experiment_metadata(database: Path, identity: str, title: str, notes: str) -> dict:
    root = directory(database)
    with _index_write:
        record = load(root, identity)
        write_index(root, identity, {**record, "title": title.strip(), "notes": notes.strip()})
    return {"id": identity, "title": title.strip(), "notes": notes.strip()}


def experiment_list(database: Path, *, offset: int = 0, query: str = "", interval: str | None = None,
                    variant: str | None = None, strategy: str | None = None, start: str = "", end: str = "") -> dict:
    root = directory(database)
    if root.is_symlink() or (root / "index").is_symlink():
        raise ValueError("Invalid research directory")
    items: list[dict] = []
    paths = [path for path in root.glob("*.json.gz") if not path.is_symlink()]
    paths.sort(key=lambda item: item.stat().st_mtime_ns if item.exists() else 0, reverse=True)
    filtered = bool(query or interval or variant or strategy or start or end)
    total = 0 if filtered else len(paths)
    for path in paths if filtered else paths[offset:offset + 30]:
        identity = path.name.removesuffix(".json.gz")
        try:
            record = index_record(root, identity)
        except (OSError, EOFError, ValueError):
            if not filtered:
                items.append({"id": identity, "damaged": True})
        else:
            if filtered:
                text = " ".join(str(record.get(field) or "") for field in ("title", "notes", "symbol", "strategy_id"))
                if (query.casefold() not in text.casefold() or (interval and record.get("interval") != interval)
                        or (variant and record.get("variant", "A") != variant)
                        or (strategy and record.get("strategy_id") != strategy)
                        or (start and (record.get("effective_start") or "")[:10] < start)
                        or (end and (record.get("effective_end") or "")[:10] > end)):
                    continue
                total += 1
                if total <= offset or len(items) >= 30:
                    continue
            items.append({"id": identity, **{key: record.get(key) for key in INDEX_FIELDS}})
    return {"items": items, "total": total}


def export_experiment(database: Path, identity: str) -> bytes:
    folder = directory(database)
    record = load(folder, identity)
    snapshots = {}
    if "dataset_id" in record:
        dataset_id = record["dataset_id"]
        snapshots[dataset_id] = load(folder / "datasets", dataset_id)
    metadata = index_record(folder, identity)
    annotation = {key: str(metadata.get(key) or "") for key in ("title", "notes")}
    data = encode({"version": 1, "experiments": {identity: record}, "datasets": snapshots,
                   "studies": {}, "annotations": {identity: annotation}})
    if len(data) > LIMIT:
        raise ValueError("Research bundle exceeds the restore size limit")
    return gzip.compress(hashlib.sha256(data).hexdigest().encode() + data, compresslevel=3, mtime=0)


def price_window(database: Path, identity: str, anchor: pd.Timestamp | None, limit: int) -> list[dict]:
    folder = directory(database)
    record = load(folder, identity)
    reference = record.get("dataset_id")
    if reference is None:
        raise ValueError("This legacy experiment has no saved price observations")
    snapshot = load(folder / "datasets", reference)
    labels = snapshot["labels"]
    from bisect import bisect_left

    if anchor is None:
        start = max(0, len(labels) - limit)
    else:
        start = min(max(0, bisect_left(labels, anchor.value) - limit // 2), max(0, len(labels) - limit))
    fields = snapshot["columns"]
    return [
        {"timestamp": pd.Timestamp(labels[i], unit="ns", tz="UTC").isoformat(),
         **{key: fields[key][i] for key in ("open", "high", "low", "close")},
         "volume": fields["volume"][i] if "volume" in fields else None}
        for i in range(start, min(start + limit, len(labels)))
    ]


def remove_experiment(database: Path, identity: str) -> None:
    folder = directory(database)
    load(folder, identity)
    removed = folder / "removed"
    removed.mkdir(mode=0o700, exist_ok=True)
    if removed.is_symlink():
        raise ValueError("Invalid removed experiments directory")
    name = identity + ".json.gz"
    # Retain both the removed manifest and shared candle snapshots for recovery.
    os.replace(folder / name, removed / name)


def summary(result: dict) -> dict:
    """Select equity and drawdown extrema for display while keeping exact ledgers on disk."""
    equity = result["equity_curve"]
    peak = result["initial_capital"]
    drawdown = []
    for point in equity:
        peak = max(peak, point["equity"])
        drawdown.append(100 * (point["equity"] / peak - 1))
    step = max(1, (len(equity) + 399) // 400)
    selected = {0, len(equity) - 1}
    for start in range(0, len(equity), step):
        bucket = range(start, min(start + step, len(equity)))
        selected.update((min(bucket, key=lambda i: equity[i]["equity"]),
                         max(bucket, key=lambda i: equity[i]["equity"]),
                         min(bucket, key=drawdown.__getitem__), max(bucket, key=drawdown.__getitem__)))
        if "benchmark_equity" in equity[start]:
            selected.update((min(bucket, key=lambda i: equity[i]["benchmark_equity"]),
                             max(bucket, key=lambda i: equity[i]["benchmark_equity"])))
    return {**{key: value for key, value in result.items()
               if key not in {"equity_curve", "trades", "rejected_entries"}},
            "compact": True, "trades": [], "rejected_entries": result.get("rejected_entries", [])[:100],
            "equity_curve": [{**equity[i], "drawdown_pct": drawdown[i]} for i in sorted(selected)]}


def simulate(frame, payload: BacktestRequest, market, exchange, start, *, cache_scope=None):
    commission = payload.commission_bps_per_side
    return run_trend_breakout_backtest(
        frame, venue_rules=payload.venue_rules, rule_windows=tuple(payload.rule_windows),
        initial_capital=float(payload.initial_capital), risk_fraction=payload.risk_fraction,
        cost_bps_per_side=float(payload.cost_bps_per_side if commission is None else commission) + float(payload.slippage_bps_per_side),
        slippage_bps_per_side=payload.slippage_bps_per_side,
        max_position_fraction=payload.max_position_fraction, market=market, exchange=exchange,
        interval=payload.interval, direction_mode=payload.direction_mode,
        strategy_id=payload.strategy_id, strategy_config=payload.strategy_config, evaluation_start=start,
        cache_scope=cache_scope,
    )


def restore_frame(inputs: dict) -> pd.DataFrame:
    if inputs.get("schema") != 1:
        raise ValueError("Unsupported dataset schema")
    columns = dict(sorted(inputs["columns"].items()))
    for name in ("expected_close_at", "execution_open", "signal_available_at"):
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
