"""Authoritative candle storage inside the application database."""

from contextlib import closing
from dataclasses import astuple, dataclass
from typing import Any

import pandas as pd

CANDLE_SCHEMA = """
CREATE TABLE IF NOT EXISTS market_series (
    id INTEGER PRIMARY KEY, instrument_id TEXT NOT NULL, provider_id TEXT NOT NULL,
    provider_symbol TEXT NOT NULL, timeframe TEXT NOT NULL, adjustment_mode TEXT NOT NULL,
    session_policy TEXT NOT NULL, aggregation_version TEXT NOT NULL, schema_version INTEGER NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0, last_attempt TEXT, last_success TEXT, last_error TEXT,
    availability_start INTEGER, requested_start INTEGER, requested_end INTEGER,
    UNIQUE(instrument_id, provider_id, provider_symbol, timeframe, adjustment_mode,
           session_policy, aggregation_version, schema_version)
);
CREATE TABLE IF NOT EXISTS market_candles (
    series_id INTEGER NOT NULL REFERENCES market_series(id), opened INTEGER NOT NULL, closed INTEGER NOT NULL,
    open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL, volume REAL,
    volume_available INTEGER GENERATED ALWAYS AS (volume IS NOT NULL) VIRTUAL,
    is_final INTEGER NOT NULL DEFAULT 1 CHECK (is_final = 1), partial INTEGER NOT NULL,
    source TEXT NOT NULL, provider_observed INTEGER, retrieved_at TEXT NOT NULL, revision INTEGER NOT NULL,
    CHECK (closed > opened), PRIMARY KEY(series_id, opened)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS market_coverage (
    series_id INTEGER NOT NULL REFERENCES market_series(id), start INTEGER NOT NULL, end INTEGER NOT NULL,
    CHECK (start < end), PRIMARY KEY (series_id, start)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS market_corporate_actions (
    series_id INTEGER NOT NULL REFERENCES market_series(id), timestamp INTEGER NOT NULL,
    dividend REAL, split REAL, PRIMARY KEY(series_id,timestamp)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS market_coverage_issues (
    series_id INTEGER NOT NULL REFERENCES market_series(id),
    start INTEGER NOT NULL, end INTEGER NOT NULL, kind TEXT NOT NULL,
    observation_count INTEGER NOT NULL, detected_at TEXT NOT NULL,
    PRIMARY KEY(series_id,start,end,kind)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS market_history_targets (
    series_id INTEGER PRIMARY KEY REFERENCES market_series(id),
    days INTEGER NOT NULL CHECK(days BETWEEN 1 AND 3650)
);
CREATE TABLE IF NOT EXISTS market_series_dependencies (
    series_id INTEGER PRIMARY KEY REFERENCES market_series(id),
    source_series_id INTEGER NOT NULL REFERENCES market_series(id),
    source_revision INTEGER NOT NULL
);
"""

IDENTITY = ("instrument_id,provider_id,provider_symbol,timeframe,adjustment_mode,"
            "session_policy,aggregation_version,schema_version")
COLUMNS = ["open", "high", "low", "close", "volume"]


@dataclass(frozen=True)
class SeriesKey:
    instrument_id: str
    provider_id: str
    provider_symbol: str
    timeframe: str
    adjustment_mode: str
    session_policy: str
    aggregation_version: str
    schema_version: int = 1


def epoch(value: pd.Timestamp) -> int:
    return value.value // 1_000_000


def stamp(value: int) -> pd.Timestamp:
    return pd.Timestamp(value, unit="ms", tz="UTC")


class CandleRepository:
    def __init__(self, db: Any):
        self.db = db

    def series(self, key: SeriesKey) -> dict:
        params = astuple(key)
        where = " AND ".join(f"{column}=?" for column in IDENTITY.split(","))
        with closing(self.db.connect()) as con, con:
            row = con.execute(f"SELECT * FROM market_series WHERE {where}", params).fetchone()
            if row is None:
                con.execute(f"INSERT OR IGNORE INTO market_series ({IDENTITY}) VALUES (?,?,?,?,?,?,?,?)", params)
                row = con.execute(f"SELECT * FROM market_series WHERE {where}", params).fetchone()
        return dict(row)

    def coverage(self, series_id: int) -> list[tuple[int, int]]:
        with closing(self.db.connect()) as con:
            return [tuple(row) for row in con.execute(
                "SELECT start,end FROM market_coverage WHERE series_id=? ORDER BY start", (series_id,)
            )]

    def read(self, series_id: int, start: int, end: int) -> pd.DataFrame:
        with closing(self.db.connect()) as con:
            rows = con.execute(
                """SELECT opened,open,high,low,close,volume,partial,closed FROM market_candles
                   WHERE series_id=? AND opened>=? AND opened<? AND closed<=? ORDER BY opened""",
                (series_id, start, end, end),
            ).fetchall()
        return self._frame(rows)

    def recent(self, series_id: int, limit: int) -> pd.DataFrame:
        with closing(self.db.connect()) as con:
            rows = con.execute(
                """SELECT opened,open,high,low,close,volume,partial,closed FROM market_candles
                   WHERE series_id=? ORDER BY opened DESC LIMIT ?""", (series_id, limit)
            ).fetchall()
        return self._frame(rows[::-1])

    @staticmethod
    def _frame(rows) -> pd.DataFrame:
        frame = pd.DataFrame.from_records(rows, columns=["opened", *COLUMNS, "partial", "closed"])
        frame.index = pd.to_datetime(frame.pop("opened"), unit="ms", utc=True)
        frame.attrs["partial_times"] = [str(ts.isoformat()) for ts in frame.index[frame.pop("partial").astype(bool)]]
        closes = frame.pop("closed")
        if not frame.empty:
            frame.attrs["latest_close_at"] = stamp(int(closes.iloc[-1])).isoformat()
        return frame.astype(float)

    def bounds(self, series_id: int) -> tuple[int | None, int | None]:
        with closing(self.db.connect()) as con:
            return tuple(con.execute(
                "SELECT min(opened),max(opened) FROM market_candles WHERE series_id=?", (series_id,)
            ).fetchone())

    def request_history(self, series_id: int, days: int) -> None:
        with closing(self.db.connect()) as con, con:
            con.execute(
                """INSERT INTO market_history_targets VALUES(?,?)
                   ON CONFLICT(series_id) DO UPDATE SET days=max(days,excluded.days)""", (series_id, days),
            )

    def requested_history(self, series_id: int) -> int:
        with closing(self.db.connect()) as con:
            row = con.execute("SELECT days FROM market_history_targets WHERE series_id=?", (series_id,)).fetchone()
        return row[0] if row else 0

    def changed_source_range(self, series_id: int, source_id: int, since: int) -> tuple[int | None, int | None]:
        with closing(self.db.connect()) as con:
            return tuple(con.execute(
                """SELECT min(opened),max(closed) FROM market_candles
                   WHERE series_id=? AND opened>=? AND revision>coalesce((
                       SELECT source_revision FROM market_series_dependencies WHERE series_id=? AND source_series_id=?
                   ),0)""", (source_id, since, series_id, source_id),
            ).fetchone())

    def has_revised_split(self, series_id: int, actions: dict, earliest: int) -> bool:
        if not actions:
            return False
        with closing(self.db.connect()) as con:
            for timestamp, action in actions.items():
                split = action.get("stock_splits")
                opened = epoch(pd.Timestamp(timestamp))
                if not split or opened <= earliest:
                    continue
                row = con.execute("SELECT split FROM market_corporate_actions WHERE series_id=? AND timestamp=?",
                                  (series_id, opened)).fetchone()
                if row is None or row[0] != split:
                    return True
        return False

    def attempt(self, series_id: int, left: int, right: int, error: str | None = None) -> None:
        with closing(self.db.connect()) as con, con:
            con.execute(
                """UPDATE market_series SET last_attempt=?,requested_start=?,requested_end=?,last_error=?
                   WHERE id=?""", (pd.Timestamp.now(tz="UTC").isoformat(), left, right, error, series_id)
            )

    def merge(self, series_id: int, frame: pd.DataFrame, *, source: str,
              coverage: tuple[int, int] | None = None, available_start: int | None = None,
              dependency: tuple[int, int] | None = None,
              issues: tuple[tuple[int, int, str, int], ...] = ()) -> None:
        now = pd.Timestamp.now(tz="UTC").isoformat()
        attrs = frame.attrs
        close_times = attrs.get("close_times", {})
        observed = attrs.get("observation_timestamp")
        partial = set(attrs.get("partial_times", ()))
        with closing(self.db.connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            revision = con.execute("SELECT revision FROM market_series WHERE id=?", (series_id,)).fetchone()[0] + 1
            changes = con.total_changes
            con.executemany(
                """INSERT INTO market_candles
                   (series_id,opened,closed,open,high,low,close,volume,partial,source,
                    provider_observed,retrieved_at,revision) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(series_id,opened) DO UPDATE SET
                   closed=excluded.closed,open=excluded.open,high=excluded.high,low=excluded.low,
                   close=excluded.close,volume=excluded.volume,partial=excluded.partial,
                   provider_observed=excluded.provider_observed,retrieved_at=excluded.retrieved_at,
                   revision=excluded.revision
                   WHERE (market_candles.provider_observed IS NULL OR excluded.provider_observed IS NULL
                          OR excluded.provider_observed >= market_candles.provider_observed)
                     AND (market_candles.closed IS NOT excluded.closed OR market_candles.open IS NOT excluded.open
                       OR market_candles.high IS NOT excluded.high OR market_candles.low IS NOT excluded.low
                       OR market_candles.close IS NOT excluded.close OR market_candles.volume IS NOT excluded.volume
                       OR market_candles.partial IS NOT excluded.partial)""",
                ((series_id, epoch(ts), epoch(pd.Timestamp(close_times[ts.isoformat()])), op, hi, lo, cl,
                  None if pd.isna(vol) else vol, ts.isoformat() in partial, source, observed, now, revision)
                 for ts, op, hi, lo, cl, vol in frame[COLUMNS].itertuples(name=None)),
            )
            con.executemany(
                """INSERT INTO market_corporate_actions VALUES(?,?,?,?)
                   ON CONFLICT(series_id,timestamp) DO UPDATE SET
                   dividend=excluded.dividend,split=excluded.split
                   WHERE dividend IS NOT excluded.dividend OR split IS NOT excluded.split""",
                ((series_id, epoch(pd.Timestamp(ts)), action.get("dividends"), action.get("stock_splits"))
                 for ts, action in attrs.get("corporate_actions", {}).items()),
            )
            updated = con.total_changes != changes
            if coverage and coverage[0] < coverage[1]:
                left, right = coverage
                con.execute(
                    "DELETE FROM market_coverage_issues WHERE series_id=? AND start>=? AND end<=?",
                    (series_id, left, right),
                )
                con.executemany(
                    "INSERT OR REPLACE INTO market_coverage_issues VALUES(?,?,?,?,?,?)",
                    ((series_id, start, end, kind, count, now) for start, end, kind, count in issues),
                )
                bounds = con.execute(
                    "SELECT min(start),max(end) FROM market_coverage WHERE series_id=? AND start<=? AND end>=?",
                    (series_id, right, left),
                ).fetchone()
                con.execute("DELETE FROM market_coverage WHERE series_id=? AND start<=? AND end>=?",
                            (series_id, right, left))
                con.execute("INSERT INTO market_coverage VALUES(?,?,?)",
                            (series_id, min(left, bounds[0]) if bounds[0] is not None else left,
                             max(right, bounds[1]) if bounds[1] is not None else right))
            if coverage is None:
                con.execute("UPDATE market_series SET revision=revision+? WHERE id=?", (int(updated), series_id))
            else:
                con.execute(
                    """UPDATE market_series SET revision=revision+?,last_success=?,last_error=NULL,
                       availability_start=? WHERE id=?""", (int(updated), now, available_start, series_id)
                )

            if dependency:
                con.execute(
                    """INSERT INTO market_series_dependencies VALUES(?,?,?)
                       ON CONFLICT(series_id) DO UPDATE SET
                       source_series_id=excluded.source_series_id,source_revision=excluded.source_revision""",
                    (series_id, *dependency),
                )

    def quality(self, series_id: int, left: int, right: int) -> dict[str, int]:
        with closing(self.db.connect()) as con:
            return dict(con.execute(
                """SELECT kind,sum(observation_count) FROM market_coverage_issues
                   WHERE series_id=? AND start<? AND end>? GROUP BY kind""",
                (series_id, right, left),
            ).fetchall())

    def diagnostics(self) -> list[dict]:
        with closing(self.db.connect()) as con:
            return [dict(row) for row in con.execute(
                """SELECT s.*, min(c.opened) earliest_candle, max(c.opened) latest_candle,
                          max(c.closed) latest_completed_close, count(c.opened) candle_count
                   FROM market_series s LEFT JOIN market_candles c ON s.id=c.series_id
                   GROUP BY s.id ORDER BY s.instrument_id,s.timeframe"""
            )]
