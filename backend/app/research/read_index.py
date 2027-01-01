"""Regenerable SQLite views of integrity-checked immutable experiment files."""
import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

import pandas as pd

from app.research.experiments import INDEX_FIELDS, directory, encode, index_record, load, summary

SORT_COLUMNS = frozenset({"entry_time", "net_pnl", "quantity", "total_costs"})

SCHEMA = """
CREATE TABLE IF NOT EXISTS manifests (
    id TEXT PRIMARY KEY, stamp TEXT NOT NULL, dataset TEXT, currency TEXT, compact BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS trades (
    id TEXT NOT NULL, ordinal INTEGER NOT NULL, entry_time TEXT NOT NULL,
    exit_time TEXT NOT NULL, direction TEXT NOT NULL, outcome TEXT NOT NULL,
    reason TEXT NOT NULL, net_pnl REAL NOT NULL, quantity REAL NOT NULL, total_costs REAL NOT NULL,
    search TEXT NOT NULL, payload BLOB NOT NULL, PRIMARY KEY (id, ordinal)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS trades_entry ON trades (id, entry_time, ordinal);
CREATE INDEX IF NOT EXISTS trades_exit ON trades (id, exit_time);
CREATE INDEX IF NOT EXISTS trades_direction ON trades (id, direction, entry_time);
CREATE INDEX IF NOT EXISTS trades_outcome ON trades (id, outcome, entry_time);
CREATE INDEX IF NOT EXISTS trades_reason ON trades (id, reason);
CREATE INDEX IF NOT EXISTS trades_pnl ON trades (id, net_pnl, ordinal);
CREATE INDEX IF NOT EXISTS trades_quantity ON trades (id, quantity, ordinal);
CREATE INDEX IF NOT EXISTS trades_costs ON trades (id, total_costs, ordinal);
CREATE TABLE IF NOT EXISTS snapshots (id TEXT PRIMARY KEY, stamp TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS prices (
    id TEXT NOT NULL, time INTEGER NOT NULL, open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (id, time)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS metadata_state (key INTEGER PRIMARY KEY CHECK (key=1), stamp TEXT);
CREATE TABLE IF NOT EXISTS metadata (
    id TEXT PRIMARY KEY, stamp TEXT NOT NULL, updated INTEGER NOT NULL, interval TEXT, variant TEXT,
    strategy TEXT, start TEXT, end TEXT, search TEXT, payload BLOB NOT NULL, damaged INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS metadata_recent ON metadata (updated DESC, id);
CREATE INDEX IF NOT EXISTS metadata_scope ON metadata (interval, variant, strategy, updated DESC);
"""


def _stamp(folder: Path, identity: str) -> str:
    if not re.fullmatch("[0-9a-f]{64}", identity):
        raise ValueError("Invalid research ID")
    path = folder / f"{identity}.json.gz"
    if folder.is_symlink() or folder.parent.is_symlink() or path.is_symlink():
        raise ValueError("Linked research object")
    info = path.stat()
    return f"{info.st_dev}/{info.st_ino}/{info.st_size}/{info.st_mtime_ns}/{info.st_ctime_ns}"


@contextmanager
def _connect(folder: Path) -> Iterator[sqlite3.Connection]:
    cache = folder / ".read-cache"
    path = cache / "index.sqlite3"
    if cache.is_symlink() or path.is_symlink():
        raise ValueError("Linked experiment index")
    cache.mkdir(mode=0o700, exist_ok=True)
    # StreamingResponse may resume a single iterator on different worker threads.
    with closing(sqlite3.connect(path, check_same_thread=False)) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] < 2:
            db.executescript(SCHEMA + "PRAGMA user_version=2;")
        yield db


def _trade_rows(identity: str, trades: list[dict]) -> Iterator[tuple]:
    for ordinal, trade in enumerate(trades):
        entry, exit_time = trade.get("entry_time"), trade.get("exit_time")
        pnl = trade.get("net_pnl") or 0
        direction, reason = trade.get("direction") or "", trade.get("exit_reason") or ""
        yield (identity, ordinal, entry or "", exit_time or "", direction,
               "win" if pnl > 0 else "loss" if pnl < 0 else "even",
               reason, pnl, trade.get("quantity") or 0, trade.get("total_costs", 0),
               " ".join((direction, (entry or "")[:10], (exit_time or "")[:10], reason)).casefold(), encode(trade))


def _manifest(db: sqlite3.Connection, folder: Path, identity: str, stamp: str) -> tuple:
    sql = "SELECT dataset,currency,compact FROM manifests WHERE id=? AND stamp=?"
    params = (identity, stamp)
    if (current := db.execute(sql, params).fetchone()) is not None:
        return current
    record = load(folder, identity)
    dataset, currency = record.get("dataset_id"), record.get("currency")
    compact = encode(summary({**record, "experiment_id": identity}))
    with db:
        db.execute("BEGIN IMMEDIATE")
        if (current := db.execute(sql, params).fetchone()) is not None:
            return current
        if _stamp(folder, identity) != stamp:
            raise ValueError("Experiment changed while rebuilding its read index")
        db.execute("DELETE FROM trades WHERE id=?", (identity,))
        db.executemany("INSERT INTO trades VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", _trade_rows(identity, record["trades"]))
        db.execute("INSERT OR REPLACE INTO manifests VALUES(?,?,?,?,?)", (identity, stamp, dataset, currency, compact))
    return dataset, currency, compact


def compact_experiment(database: Path, identity: str) -> dict:
    folder = directory(database)
    stamp = _stamp(folder, identity)
    with _connect(folder) as db:
        return json.loads(_manifest(db, folder, identity, stamp)[2])


def _refresh_metadata(db: sqlite3.Connection, folder: Path) -> None:
    index = folder / "index"
    if index.is_symlink():
        raise ValueError("Linked experiment metadata")
    stamp = f"{folder.stat().st_mtime_ns}/{index.stat().st_mtime_ns if index.exists() else 0}"
    prior = db.execute("SELECT stamp FROM metadata_state WHERE key=1").fetchone()
    if prior == (stamp,):
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TEMP TABLE IF NOT EXISTS current_metadata (id TEXT PRIMARY KEY)")
        db.execute("DELETE FROM current_metadata")
        for path in folder.glob("*.json.gz"):
            if path.is_symlink():
                continue
            identity = path.name.removesuffix(".json.gz")
            if not re.fullmatch("[0-9a-f]{64}", identity):
                continue
            try:
                mtime = path.stat().st_mtime_ns
                source_stamp = _stamp(folder, identity)
                annotation = index / (identity + ".json")
                revision = f"{source_stamp}/{annotation.stat().st_mtime_ns if annotation.exists() else 0}"
            except FileNotFoundError:
                continue
            db.execute("INSERT INTO current_metadata VALUES(?)", (identity,))
            previous = db.execute("SELECT stamp FROM metadata WHERE id=?", (identity,)).fetchone()
            if previous == (revision,):
                continue
            damaged = False
            try:
                record = index_record(folder, identity)
            except (OSError, EOFError, ValueError):
                record, damaged = {}, True
            search = " ".join(str(record.get(key) or "") for key in ("title", "notes", "symbol", "strategy_id"))
            payload = ({"id": identity, "damaged": True} if damaged else
                       {"id": identity, **{key: record.get(key) for key in INDEX_FIELDS}})
            db.execute("INSERT OR REPLACE INTO metadata VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (identity, revision, mtime, record.get("interval"), record.get("variant", "A"),
                        record.get("strategy_id"), (record.get("effective_start") or "")[:10],
                        (record.get("effective_end") or "")[:10], search.casefold(), encode(payload), damaged))
        db.execute("DELETE FROM metadata WHERE id NOT IN (SELECT id FROM current_metadata)")
        # Opening the index can update the root directory, so record the stamp after connecting.
        db.execute("INSERT OR REPLACE INTO metadata_state VALUES(1,?)", (stamp,))


def experiment_list(database: Path, *, offset: int = 0, query: str = "", interval: str | None = None,
                    variant: str | None = None, strategy: str | None = None, start: str = "", end: str = "") -> dict:
    folder = directory(database)
    if not folder.exists():
        return {"items": [], "total": 0}
    if folder.is_symlink():
        raise ValueError("Linked experiment directory")
    filters = []
    values = []
    for predicate, value in (("instr(search,?)>0", query.casefold()), ("interval=?", interval), ("variant=?", variant),
                             ("strategy=?", strategy), ("start>=?", start), ("end<=?", end)):
        if value:
            filters.append(predicate)
            values.append(value)
    where = " WHERE damaged=0 AND " + " AND ".join(filters) if filters else ""
    with _connect(folder) as db:
        _refresh_metadata(db, folder)
        total = db.execute("SELECT count(*) FROM metadata" + where, values).fetchone()[0]
        rows = db.execute("SELECT payload FROM metadata" + where + " ORDER BY updated DESC, id LIMIT 30 OFFSET ?",
                          (*values, offset)).fetchall()
    return {"items": [json.loads(payload) for payload, in rows], "total": total}


def trade_page(database: Path, identity: str, *, offset: int, limit: int, direction: str | None,
               outcome: str | None, reason: str | None, start: str | None, end: str | None,
               exit_start: str | None, exit_end: str | None, search: str, sort: str, descending: bool) -> dict:
    if sort not in SORT_COLUMNS:
        raise ValueError("Invalid trade sort")
    criteria = ["id=?"]
    values = [identity]
    for condition, value in (
        ("direction=?", direction), ("outcome=?", outcome), ("reason=?", reason),
        ("entry_time>=?", start), ("entry_time<?", end), ("exit_time>=?", exit_start),
        ("exit_time<?", exit_end), ("instr(search,?)>0", search.casefold() or None),
    ):
        if value is not None:
            criteria.append(condition)
            values.append(value)
    where = " AND ".join(criteria)
    order = "DESC" if descending else "ASC"
    folder = directory(database)
    stamp = _stamp(folder, identity)
    with _connect(folder) as db:
        _manifest(db, folder, identity, stamp)
        total = db.execute(f"SELECT count(*) FROM trades WHERE {where}", values).fetchone()[0]
        rows = db.execute(f"SELECT payload FROM trades WHERE {where} ORDER BY {sort} {order}, ordinal LIMIT ? OFFSET ?",
                          (*values, limit, offset))
        records = [json.loads(raw) for raw, in rows]
        reasons = [reason for reason, in db.execute(
            "SELECT DISTINCT reason FROM trades WHERE id=? ORDER BY reason", (identity,))]
    return {"total": total, "trades": records, "exit_reasons": reasons}


@contextmanager
def trade_export(database: Path, identity: str) -> Iterator[tuple[str | None, sqlite3.Cursor]]:
    folder = directory(database)
    stamp = _stamp(folder, identity)
    with _connect(folder) as db:
        _, currency, _ = _manifest(db, folder, identity, stamp)
        yield currency, db.execute("SELECT payload FROM trades WHERE id=? ORDER BY ordinal", (identity,))


def _ensure_prices(db: sqlite3.Connection, folder: Path, identity: str) -> None:
    stamp = _stamp(folder, identity)
    query = "SELECT 1 FROM snapshots WHERE id=? AND stamp=?"
    if db.execute(query, (identity, stamp)).fetchone():
        return
    snapshot = load(folder, identity)
    fields = snapshot["columns"]
    labels = snapshot["labels"]
    volume = fields.get("volume", [None] * len(labels))
    rows = zip(labels, fields["open"], fields["high"], fields["low"], fields["close"], volume, strict=True)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(query, (identity, stamp)).fetchone():
            return
        if _stamp(folder, identity) != stamp:
            raise ValueError("Dataset changed while rebuilding its read index")
        db.execute("DELETE FROM prices WHERE id=?", (identity,))
        db.executemany("INSERT INTO prices VALUES(?,?,?,?,?,?,?)", ((identity, *row) for row in rows))
        db.execute("INSERT OR REPLACE INTO snapshots VALUES(?,?)", (identity, stamp))


def price_window(database: Path, identity: str, anchor: pd.Timestamp | None, limit: int) -> list[dict]:
    folder = directory(database)
    stamp = _stamp(folder, identity)
    with _connect(folder) as db:
        reference, _, _ = _manifest(db, folder, identity, stamp)
        if reference is None:
            raise ValueError("This legacy experiment has no saved price observations")
        _ensure_prices(db, folder / "datasets", reference)
        select = "SELECT time,open,high,low,close,volume FROM prices WHERE id=?"
        if anchor is None:
            rows = db.execute(select + " ORDER BY time DESC LIMIT ?", (reference, limit)).fetchall()[::-1]
        else:
            preceding = db.execute(select + " AND time<? ORDER BY time DESC LIMIT ?",
                                   (reference, anchor.value, limit)).fetchall()
            following = db.execute(select + " AND time>=? ORDER BY time LIMIT ?",
                                   (reference, anchor.value, limit)).fetchall()
            before = min(len(preceding), max(limit // 2, limit - len(following)))
            rows = preceding[:before][::-1] + following[:limit - before]
    return [{"timestamp": pd.Timestamp(ts, unit="ns", tz="UTC").isoformat(),
             "open": o, "high": h, "low": low, "close": c, "volume": v} for ts, o, h, low, c, v in rows]
