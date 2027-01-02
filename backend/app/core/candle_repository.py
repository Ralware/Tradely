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
    action_basis INTEGER NOT NULL DEFAULT 0,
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
CREATE TABLE IF NOT EXISTS market_gap_repairs (
    series_id INTEGER NOT NULL REFERENCES market_series(id),
    start INTEGER NOT NULL, end INTEGER NOT NULL, expected_count INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
    retry_at INTEGER NOT NULL, last_error TEXT,
    PRIMARY KEY(series_id,start,end)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_market_gap_due ON market_gap_repairs(series_id,status,retry_at);
CREATE TABLE IF NOT EXISTS market_gap_alternate_attempts (
    series_id INTEGER NOT NULL REFERENCES market_series(id),
    start INTEGER NOT NULL, end INTEGER NOT NULL,
    PRIMARY KEY(series_id,start,end)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS market_action_revisions (
    id INTEGER PRIMARY KEY, instrument_id TEXT NOT NULL, session_date TEXT NOT NULL,
    kind TEXT NOT NULL, value REAL NOT NULL, observed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_market_action_revisions ON market_action_revisions(instrument_id,kind,session_date,id);
CREATE TABLE IF NOT EXISTS market_price_basis (
    series_id INTEGER PRIMARY KEY REFERENCES market_series(id),
    action_revision INTEGER NOT NULL, status TEXT NOT NULL, reason TEXT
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

    def series(self, key: SeriesKey, connection=None) -> dict:
        if connection is None:
            with closing(self.db.connect()) as con, con:
                return self.series(key, con)
        params = astuple(key)
        where = " AND ".join(f"{column}=?" for column in IDENTITY.split(","))
        row = connection.execute(f"SELECT * FROM market_series WHERE {where}", params).fetchone()
        if row is None:
            connection.execute(f"INSERT OR IGNORE INTO market_series ({IDENTITY}) VALUES (?,?,?,?,?,?,?,?)", params)
            row = connection.execute(f"SELECT * FROM market_series WHERE {where}", params).fetchone()
        return dict(row)

    def coverage(self, series_id: int) -> list[tuple[int, int]]:
        with closing(self.db.connect()) as con:
            return [tuple(row) for row in con.execute(
                "SELECT start,end FROM market_coverage WHERE series_id=? ORDER BY start", (series_id,)
            )]

    def due_repairs(self, series_id: int, left: int, right: int, instant: int,
                    availability: int | None) -> list[dict]:
        with closing(self.db.connect()) as con, con:
            if availability is not None:
                con.execute(
                    """UPDATE market_gap_repairs SET status='unavailable',last_error='Outside provider retention'
                       WHERE series_id=? AND status IN ('pending','exhausted') AND start<?""",
                    (series_id, availability),
                )
            return [dict(row) for row in con.execute(
                """SELECT * FROM market_gap_repairs WHERE series_id=? AND status='pending'
                   AND start>=? AND end<=? AND retry_at<=? ORDER BY retry_at,start LIMIT 4""",
                (series_id, left, right, instant),
            )]

    def attempt_repair(self, gap: dict, instant: int) -> None:
        attempts = gap["attempts"] + 1
        with closing(self.db.connect()) as con, con:
            con.execute(
                """UPDATE market_gap_repairs SET attempts=?,retry_at=?,status=?
                   WHERE series_id=? AND start=? AND end=? AND status='pending'""",
                (attempts, instant + min(86_400_000, 120_000 * 4 ** attempts),
                 "exhausted" if attempts >= 4 else "pending", gap["series_id"], gap["start"], gap["end"]),
            )

    def repair_failure(self, gap: dict, error: str) -> None:
        with closing(self.db.connect()) as con, con:
            con.execute("UPDATE market_gap_repairs SET last_error=? WHERE series_id=? AND start=? AND end=?",
                        (error, gap["series_id"], gap["start"], gap["end"]))

    def exhausted_hourly_repairs(self, series_id: int, left: int, right: int) -> list[dict]:
        with closing(self.db.connect()) as con:
            return [dict(row) for row in con.execute(
                """SELECT gap.* FROM market_gap_repairs AS gap
                   LEFT JOIN market_gap_alternate_attempts AS alternate USING(series_id,start,end)
                   WHERE gap.series_id=? AND gap.status='exhausted' AND gap.expected_count=1
                     AND gap.start>=? AND gap.end<=? AND gap.end-gap.start<=3600000 AND alternate.series_id IS NULL
                   ORDER BY gap.start DESC LIMIT 4""", (series_id, left, right),
            )]

    def claim_alternate_repair(self, gap: dict) -> bool:
        with closing(self.db.connect()) as con, con:
            return bool(con.execute(
                "INSERT OR IGNORE INTO market_gap_alternate_attempts VALUES (?,?,?)",
                (gap["series_id"], gap["start"], gap["end"]),
            ).rowcount)

    def repair_status(self, series_id: int) -> dict[str, int]:
        with closing(self.db.connect()) as con:
            return dict(con.execute(
                "SELECT status,count(*) FROM market_gap_repairs WHERE series_id=? GROUP BY status", (series_id,)
            ).fetchall())

    def read(self, series_id: int, start: int, end: int) -> pd.DataFrame:
        with closing(self.db.connect()) as con:
            rows = con.execute(
                """SELECT opened,open,high,low,close,volume,partial,closed,provider_observed FROM market_candles
                   WHERE market_candles.series_id=? AND opened>=? AND opened<? AND closed<=?
                     AND action_basis=coalesce((SELECT action_revision FROM market_price_basis WHERE series_id=market_candles.series_id),0)
                   ORDER BY opened""",
                (series_id, start, end, end),
            ).fetchall()
        return self._frame(rows)

    def revised_opens(self, series_id: int, after: int, through: int) -> list[int] | None:
        """Do not serve a delta if a newer write overtook the requested snapshot."""
        with closing(self.db.connect()) as con:
            con.execute("BEGIN")
            if con.execute("SELECT revision FROM market_series WHERE id=?", (series_id,)).fetchone()[0] != through:
                return None
            return [r[0] for r in con.execute(
                "SELECT opened FROM market_candles WHERE series_id=? AND revision>?", (series_id, after)
            )]

    def recent(self, series_id: int, limit: int) -> pd.DataFrame:
        with closing(self.db.connect()) as con:
            rows = con.execute(
                """SELECT opened,open,high,low,close,volume,partial,closed,provider_observed FROM market_candles
                   WHERE market_candles.series_id=?
                     AND action_basis=coalesce((SELECT action_revision FROM market_price_basis WHERE series_id=market_candles.series_id),0)
                   ORDER BY opened DESC LIMIT ?""", (series_id, limit)
            ).fetchall()
        return self._frame(rows[::-1])

    @staticmethod
    def _frame(rows) -> pd.DataFrame:
        frame = pd.DataFrame.from_records(rows, columns=["opened", *COLUMNS, "partial", "closed", "provider_observed"])
        frame.index = pd.to_datetime(frame.pop("opened"), unit="ms", utc=True)
        frame.attrs["partial_times"] = [str(ts.isoformat()) for ts in frame.index[frame.pop("partial").astype(bool)]]
        closes = frame.pop("closed")
        observed = frame.pop("provider_observed").dropna()
        if not frame.empty:
            frame.attrs["latest_close_at"] = stamp(int(closes.iloc[-1])).isoformat()
            frame.attrs["closed_epochs"] = dict(zip(frame.index.as_unit("ns").asi8.tolist(), closes.tolist(), strict=True))
            if len(observed):
                frame.attrs["provider_observed_epochs"] = dict(
                    zip(observed.index.as_unit("ns").asi8.tolist(), observed.astype("int64").tolist(), strict=True))
        return frame.astype(float)

    def bounds(self, series_id: int) -> tuple[int | None, int | None]:
        with closing(self.db.connect()) as con:
            return tuple(con.execute(
                "SELECT min(opened),max(opened) FROM market_candles WHERE series_id=?", (series_id,)
            ).fetchone())

    def record_actions(self, instrument_id: str, actions: dict, timezone: str, daily_labels: bool) -> None:
        if not actions:
            return
        observed = pd.Timestamp.now(tz="UTC").isoformat()
        with closing(self.db.connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            for timestamp, action in actions.items():
                date = pd.Timestamp(timestamp) if daily_labels else pd.Timestamp(timestamp).tz_convert(timezone)
                for kind, value in action.items():
                    if kind not in {"stock_splits", "dividends"} or not 0 < value < float("inf"):
                        continue
                    identity = (instrument_id, date.date().isoformat(), kind)
                    previous = con.execute(
                        """SELECT value FROM market_action_revisions WHERE instrument_id=?
                           AND session_date=? AND kind=? ORDER BY id DESC LIMIT 1""", identity,
                    ).fetchone()
                    if previous is None or previous[0] != value:
                        con.execute(
                            """INSERT INTO market_action_revisions(instrument_id,session_date,kind,value,observed_at)
                               VALUES(?,?,?,?,?)""", (*identity, value, observed),
                        )

    def latest_split(self, instrument_id: str) -> tuple[int, str | None]:
        with closing(self.db.connect()) as con:
            row = con.execute(
                """SELECT id,session_date FROM market_action_revisions WHERE instrument_id=? AND kind='stock_splits'
                   ORDER BY id DESC LIMIT 1""", (instrument_id,),
            ).fetchone()
        return tuple(row) if row else (0, None)

    def basis(self, series_id: int) -> tuple[int, str, str | None]:
        with closing(self.db.connect()) as con:
            row = con.execute("SELECT action_revision,status,reason FROM market_price_basis WHERE series_id=?",
                              (series_id,)).fetchone()
        return tuple(row) if row else (0, "verified", None)

    def quarantine(self, series_id: int, action_revision: int) -> None:
        with closing(self.db.connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            updated = con.execute(
                """INSERT INTO market_price_basis VALUES (?,?,'pending','Rebuilding after a verified split')
                   ON CONFLICT(series_id) DO UPDATE SET action_revision=excluded.action_revision,
                   status='pending',reason=excluded.reason
                   WHERE market_price_basis.action_revision < excluded.action_revision""",
                (series_id, action_revision),
            )
            if updated.rowcount:
                con.execute("UPDATE market_series SET revision=revision+1 WHERE id=?", (series_id,))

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

    def attempt(self, series_id: int, left: int, right: int, error: str | None = None) -> None:
        with closing(self.db.connect()) as con, con:
            con.execute(
                """UPDATE market_series SET last_attempt=?,requested_start=?,requested_end=?,last_error=?
                   WHERE id=?""", (pd.Timestamp.now(tz="UTC").isoformat(), left, right, error, series_id)
            )

    def merge(self, series_id: int, frame: pd.DataFrame, *, source: str,
              coverage: tuple[int, int] | None = None, available_start: int | None = None,
              dependency: tuple[int, int] | None = None,
              issues: tuple[tuple[int, int, str, int], ...] = (), action_basis: int = 0,
              basis_reason: str | None = None, repair_immediately: bool = False) -> None:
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
                    provider_observed,retrieved_at,revision,action_basis) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(series_id,opened) DO UPDATE SET
                   closed=excluded.closed,open=excluded.open,high=excluded.high,low=excluded.low,
                   close=excluded.close,volume=excluded.volume,partial=excluded.partial,
                   provider_observed=excluded.provider_observed,retrieved_at=excluded.retrieved_at,
                   revision=excluded.revision,action_basis=excluded.action_basis
                   WHERE (market_candles.provider_observed IS NULL OR excluded.provider_observed IS NULL
                          OR excluded.provider_observed >= market_candles.provider_observed)
                     AND (market_candles.closed IS NOT excluded.closed OR market_candles.open IS NOT excluded.open
                       OR market_candles.high IS NOT excluded.high OR market_candles.low IS NOT excluded.low
                       OR market_candles.close IS NOT excluded.close OR market_candles.volume IS NOT excluded.volume
                       OR market_candles.partial IS NOT excluded.partial
                       OR market_candles.action_basis IS NOT excluded.action_basis)""",
                ((series_id, epoch(ts), epoch(pd.Timestamp(close_times[ts.isoformat()])), op, hi, lo, cl,
                  None if pd.isna(vol) else vol, ts.isoformat() in partial, source, observed, now, revision, action_basis)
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
            if action_basis and len(frame):
                con.execute(
                    """UPDATE market_price_basis SET
                       status=CASE WHEN ? IS NOT NULL OR status='incomplete' THEN 'incomplete' ELSE 'verified' END,
                       reason=coalesce(?,CASE WHEN status='incomplete' THEN reason END)
                       WHERE series_id=? AND action_revision=?""",
                    (basis_reason, basis_reason, series_id, action_basis),
                )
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
                con.executemany(
                    """INSERT INTO market_gap_repairs (series_id,start,end,expected_count,retry_at)
                       VALUES (?,?,?,?,?) ON CONFLICT(series_id,start,end) DO UPDATE SET
                       expected_count=excluded.expected_count,status='pending',attempts=0,retry_at=excluded.retry_at
                       WHERE market_gap_repairs.status='repaired'""",
                    ((series_id, start, end, count, epoch(pd.Timestamp(now)) + (0 if repair_immediately else 120_000))
                     for start, end, kind, count in issues
                     if kind in {"missing_observations", "incomplete_aggregation"} and start < end and count),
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
            if len(frame):
                first = epoch(frame.index[0])
                last = epoch(frame.index[-1])
                if updated:
                    # Limit correction checks to the merge window. A live append
                    # should never scan historical event windows or reschedule them.
                    con.execute(
                        """UPDATE event_instruments SET due=0 WHERE retired IS NULL AND
                           (event_id,instrument_id) IN (
                             SELECT d.event_id,d.instrument_id FROM event_dependencies d
                             WHERE d.series_id=? AND d.stop>? AND d.start<=?
                             AND EXISTS (SELECT 1 FROM market_candles
                               WHERE series_id=d.series_id AND opened>=max(?,d.start)
                                 AND opened<min(?,d.stop) AND revision=?))""",
                        (series_id, first, last, first, last+1, revision),
                    )
                con.execute(
                    """UPDATE market_gap_repairs AS gap SET status='repaired',last_error=NULL
                       WHERE gap.series_id=? AND gap.status!='repaired' AND gap.end>? AND gap.start<=?
                       AND (SELECT count(*) FROM market_candles AS candle
                            WHERE candle.series_id=gap.series_id AND candle.opened>=gap.start
                            AND candle.opened<gap.end
                            AND candle.action_basis=?)>=gap.expected_count""",
                    (series_id, first, last, action_basis),
                )
                con.execute(
                    """DELETE FROM market_gap_alternate_attempts WHERE series_id=? AND EXISTS (
                        SELECT 1 FROM market_gap_repairs AS gap
                        WHERE gap.series_id=market_gap_alternate_attempts.series_id
                          AND gap.start=market_gap_alternate_attempts.start
                          AND gap.end=market_gap_alternate_attempts.end AND gap.status='repaired')""",
                    (series_id,),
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
            result = dict(con.execute(
                """SELECT kind,sum(observation_count) FROM market_coverage_issues
                   WHERE series_id=? AND start<? AND end>?
                   AND kind NOT IN ('missing_observations','incomplete_aggregation') GROUP BY kind""",
                (series_id, right, left),
            ).fetchall())
            for status, count in con.execute(
                """SELECT status,sum(expected_count) FROM market_gap_repairs
                   WHERE series_id=? AND start<? AND end>? AND status!='repaired' GROUP BY status""",
                (series_id, right, left),
            ):
                key = "unavailable_observations" if status == "unavailable" else "missing_observations"
                result[key] = result.get(key, 0) + count
            return result

    def diagnostics(self, *, instruments: tuple[str, ...] | None = None, summary: bool = False) -> list[dict]:
        if instruments == ():
            return []
        where = f"WHERE s.instrument_id IN ({','.join('?' for _ in instruments)})" if instruments else ""
        if summary:
            candles = """EXISTS (SELECT 1 FROM market_candles c WHERE c.series_id=s.id
                                  AND c.action_basis=coalesce(b.action_revision,0)) candle_count"""
            join = group = ""
        else:
            candles = "min(c.opened) earliest_candle,max(c.opened) latest_candle,max(c.closed) latest_completed_close,count(c.opened) candle_count"
            join = "LEFT JOIN market_candles c ON s.id=c.series_id AND c.action_basis=coalesce(b.action_revision,0)"
            group = "GROUP BY s.id"
        with closing(self.db.connect()) as con:
            return [dict(row) for row in con.execute(
                f"""SELECT s.*, CASE WHEN coalesce(a.latest,0)>coalesce(b.action_revision,0)
                          THEN 'pending' ELSE coalesce(b.status,'verified') END price_basis_status,
                          coalesce(b.action_revision,0) action_basis_revision,{candles}
                   FROM market_series s LEFT JOIN market_price_basis b ON b.series_id=s.id
                   LEFT JOIN (SELECT instrument_id,max(id) latest FROM market_action_revisions
                              WHERE kind='stock_splits' GROUP BY instrument_id) a
                     ON a.instrument_id=s.instrument_id AND s.provider_id='yahoo_finance'
                   {join} {where} {group} ORDER BY s.instrument_id,s.timeframe""", instruments or (),
            )]
