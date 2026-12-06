from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from threading import Lock
from typing import Any

from app.core.candle_repository import CANDLE_SCHEMA
from app.core.instruments import (
    canonical_instrument,
    instrument_id_for,
    parse_instrument_id,
    provider_for,
    provider_symbol_for,
)
from app.core.models import (
    HOLDING_QUANTITY_TOLERANCE,
    POSITION_OPERATIONS,
    HoldingTransaction,
    Instrument,
    WatchlistItem,
)
from app.services.portfolio import Ledger, build_ledger

SCHEMA_VERSION = 16
# Persisted accounting values are duplicated as canonical decimal strings. The
# original REAL columns remain in place for backwards compatibility, but every
# new read/write of quantity, price, fees and notional uses the exact text form.
_DECIMAL_COLUMNS = ("quantity", "price", "fees", "amount", "actual_amount")


def _canonical_decimal(value: Any) -> str | None:
    """Return a non-exponential decimal string without binary float noise."""
    if value is None or value == "":
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not number.is_finite():
        return None
    text = format(number, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in {"", "-0"}:
        return "0"
    return text


def _decimal_total(rows: list[dict[str, Any]], column: str) -> Decimal:
    total = Decimal(0)
    for row in rows:
        value = row.get(column)
        if value in (None, ""):
            continue
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError):
            continue
        if number.is_finite():
            total += number
    return total
_CATALOGUE_COLUMNS: dict[str, str] = {
    "display_name": "TEXT NOT NULL DEFAULT ''",
    "base_currency": "TEXT NOT NULL DEFAULT ''",
    "quote_currency": "TEXT NOT NULL DEFAULT ''",
    "settlement_currency": "TEXT NOT NULL DEFAULT ''",
    "trading_pair": "TEXT NOT NULL DEFAULT ''",
    "provider_instrument_id": "TEXT NOT NULL DEFAULT ''",
    "supported_intervals": "TEXT NOT NULL DEFAULT ''",
    "status": "TEXT NOT NULL DEFAULT 'active'",
    "catalogue_source": "TEXT NOT NULL DEFAULT ''",
    "catalogue_updated_at": "TEXT",
    "is_catalogue": "INTEGER NOT NULL DEFAULT 0",
}


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _parse_utc_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    try:
        return parsed.astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def _timestamp_microseconds(value: Any) -> int | None:
    parsed = _parse_utc_datetime(value)
    if parsed is None:
        return None
    delta = parsed - datetime(1970, 1, 1, tzinfo=UTC)
    return (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds


def _normalized_news_timestamp(value: Any) -> str | None:
    parsed = _parse_utc_datetime(value)
    if parsed is not None:
        return parsed.isoformat()
    return value if isinstance(value, str) and value else None


def _news_date_filters(date_from: str | None, date_to: str | None) -> tuple[str, list[int]]:
    clauses: list[str] = []
    values: list[int] = []
    if date_from:
        start = _timestamp_microseconds(date_from)
        if start is None:
            raise ValueError("Invalid news date_from timestamp")
        clauses.append("a.published_at_us>=?")
        values.append(start)
    if date_to:
        end = _timestamp_microseconds(date_to)
        if end is None:
            raise ValueError("Invalid news date_to timestamp")
        clauses.append("a.published_at_us<=?")
        values.append(end)
    return (" AND " + " AND ".join(clauses) if clauses else ""), values


def _instrument_from_row(row: dict[str, Any]) -> Instrument:
    payload = dict(row)
    intervals = payload.get("supported_intervals")
    if isinstance(intervals, str):
        try:
            parsed = json.loads(intervals)
            payload["supported_intervals"] = parsed if isinstance(parsed, list) else []
        except (TypeError, ValueError):
            payload["supported_intervals"] = [item for item in intervals.split(",") if item]
    payload["is_catalogue"] = bool(payload.get("is_catalogue"))
    allowed = set(Instrument.model_fields)
    return Instrument(**{key: value for key, value in payload.items() if key in allowed})



def _execute_schema_sql(connection: sqlite3.Connection, script: str) -> None:
    # sqlite3.executescript commits an open transaction before executing.
    statement = ""
    for line in script.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            connection.execute(statement)
            statement = ""
    if statement.strip():
        raise ValueError("Incomplete schema statement")


class LedgerRevisionChanged(ValueError):
    """A confirmed preview was made against a different ledger."""


class TransactionCancelled(ValueError):
    """The transaction identity was cancelled before it could commit."""


class Database:
    """SQLite persistence for the private single-owner installation.

    Migrations are additive: existing watchlist and ledger rows are preserved,
    canonical instrument columns are backfilled, and no table is recreated.
    """

    def __init__(self, file_path: Path):
        self._ledger_lock = Lock()
        self._ledger_cache: tuple[int, Ledger, list[dict[str, Any]]] | None = None
        self.file_path = file_path
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.file_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def initialize(self) -> None:
        existed = self.file_path.exists() and self.file_path.stat().st_size > 0
        previous_version = 0
        if existed:
            with closing(self.connect()) as connection, connection:
                row = connection.execute("PRAGMA user_version").fetchone()
                previous_version = int(row[0] if row else 0)
        if previous_version > SCHEMA_VERSION:
            raise ValueError(f"Database schema {previous_version} requires a newer version of Tradely")
        if existed and previous_version < SCHEMA_VERSION:
            self._backup_before_migration(previous_version)
        with closing(self.connect()) as connection, connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("BEGIN IMMEDIATE")
            _execute_schema_sql(connection,
                """
                CREATE TABLE IF NOT EXISTS instruments (
                    instrument_id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    name TEXT NOT NULL,
                    market TEXT NOT NULL,
                    exchange TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    asset_type TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    provider_symbol TEXT NOT NULL,
                    display_name TEXT NOT NULL DEFAULT '',
                    base_currency TEXT NOT NULL DEFAULT '',
                    quote_currency TEXT NOT NULL DEFAULT '',
                    settlement_currency TEXT NOT NULL DEFAULT '',
                    trading_pair TEXT NOT NULL DEFAULT '',
                    provider_instrument_id TEXT NOT NULL DEFAULT '',
                    supported_intervals TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active',
                    catalogue_source TEXT NOT NULL DEFAULT '',
                    catalogue_updated_at TEXT,
                    is_catalogue INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS instrument_aliases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    alias TEXT NOT NULL,
                    instrument_id TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'alias',
                    created_at TEXT NOT NULL,
                    UNIQUE(alias, instrument_id)
                );
                CREATE INDEX IF NOT EXISTS idx_instrument_aliases_alias
                    ON instrument_aliases(alias);
                CREATE TABLE IF NOT EXISTS catalogue_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS watchlist (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    market TEXT NOT NULL,
                    exchange TEXT NOT NULL DEFAULT '',
                    display_name TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    instrument_id TEXT NOT NULL DEFAULT '',
                    currency TEXT NOT NULL DEFAULT '',
                    asset_type TEXT NOT NULL DEFAULT '',
                    provider TEXT NOT NULL DEFAULT '',
                    provider_symbol TEXT NOT NULL DEFAULT '',
                    resolution_status TEXT NOT NULL DEFAULT 'resolved',
                    UNIQUE(symbol, market, exchange)
                );
                CREATE TABLE IF NOT EXISTS holding_transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    market TEXT NOT NULL,
                    side TEXT NOT NULL CHECK(side IN ('BUY','SELL')),
                    intent TEXT NOT NULL DEFAULT '',
                    quantity REAL NOT NULL CHECK(quantity > 0),
                    price REAL NOT NULL CHECK(price > 0),
                    trade_time TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    fees REAL NOT NULL DEFAULT 0,
                    notes TEXT,
                    instrument_id TEXT NOT NULL DEFAULT '',
                    instrument_name TEXT NOT NULL DEFAULT '',
                    exchange TEXT NOT NULL DEFAULT '',
                    asset_type TEXT NOT NULL DEFAULT '',
                    provider TEXT NOT NULL DEFAULT '',
                    provider_symbol TEXT NOT NULL DEFAULT '',
                    amount REAL NOT NULL DEFAULT 0,
                    actual_amount REAL NOT NULL DEFAULT 0,
                    quote_provider TEXT NOT NULL DEFAULT '',
                    quote_time TEXT,
                    quote_type TEXT NOT NULL DEFAULT '',
                    quote_status TEXT NOT NULL DEFAULT '',
                    quote_currency TEXT NOT NULL DEFAULT '',
                    idempotency_key TEXT NOT NULL DEFAULT '',
                    resolution_status TEXT NOT NULL DEFAULT 'resolved'
                );
                CREATE INDEX IF NOT EXISTS idx_transactions_symbol
                    ON holding_transactions(symbol, market, trade_time);
                CREATE TABLE IF NOT EXISTS quote_snapshots (
                    instrument_id TEXT PRIMARY KEY,
                    quote_json TEXT NOT NULL,
                    quote_time TEXT,
                    retrieved_at TEXT NOT NULL
                );
                """
            )
            legacy_snapshots = previous_version < 14 and connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_analytics_snapshots'"
            ).fetchone()
            if legacy_snapshots:
                connection.execute("DROP INDEX IF EXISTS idx_analytics_latest")
                connection.execute("ALTER TABLE market_analytics_snapshots RENAME TO prior_market_analytics_snapshots")
            self._migrate(connection)
            if legacy_snapshots:
                connection.execute("INSERT INTO market_analytics_snapshots SELECT * FROM prior_market_analytics_snapshots")
                connection.execute("DROP TABLE prior_market_analytics_snapshots")
            _execute_schema_sql(connection, CANDLE_SCHEMA)
            if previous_version < 15:
                self._add_column(connection, "market_candles", "action_basis", "INTEGER NOT NULL DEFAULT 0")
                connection.execute(
                    """INSERT OR IGNORE INTO market_gap_repairs (series_id,start,end,expected_count,retry_at)
                       SELECT series_id,start,end,observation_count,0 FROM market_coverage_issues
                       WHERE kind IN ('missing_observations','incomplete_aggregation') AND observation_count>0
                       AND start<end"""
                )
            if previous_version < 14:
                from app.core.timeframes import BINANCE_TIMEFRAMES, YAHOO_TIMEFRAMES

                for row in connection.execute("SELECT instrument_id,symbol,market,exchange FROM instruments").fetchall():
                    market, exchange, symbol = row["market"], row["exchange"], row["symbol"]
                    provider = provider_for(market, exchange)
                    provider_symbol = provider_symbol_for(symbol, market, exchange)
                    intervals = json.dumps(list(BINANCE_TIMEFRAMES if market == "crypto" else YAHOO_TIMEFRAMES))
                    connection.execute(
                        "UPDATE instruments SET provider=?,provider_symbol=?,provider_instrument_id=?,supported_intervals=? "
                        "WHERE instrument_id=?", (provider, provider_symbol, provider_symbol, intervals, row["instrument_id"]),
                    )
                    connection.execute(
                        "UPDATE watchlist SET provider=?,provider_symbol=? WHERE instrument_id=?",
                        (provider, provider_symbol, row["instrument_id"]),
                    )

            if previous_version < 16:
                from app.core.timeframes import DEFAULT_PERSISTENT_INTERVALS, WATCHLIST_JOB_TYPES

                job_slots = ",".join("?" for _ in WATCHLIST_JOB_TYPES)
                interval_slots = ",".join("?" for _ in DEFAULT_PERSISTENT_INTERVALS)
                connection.execute(
                    "UPDATE analytics_jobs SET status='CANCELLED',lease_until=NULL "
                    f"WHERE status='QUEUED' AND job_type IN ({job_slots}) AND interval NOT IN ({interval_slots})",
                    (*WATCHLIST_JOB_TYPES, *DEFAULT_PERSISTENT_INTERVALS),
                )

            connection.execute("CREATE TABLE IF NOT EXISTS indicator_preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            connection.execute("CREATE TABLE IF NOT EXISTS portfolio_revision "
                               "(singleton INTEGER PRIMARY KEY CHECK(singleton=1), revision INTEGER NOT NULL)")
            connection.execute("INSERT OR IGNORE INTO portfolio_revision VALUES(1,0)")
            connection.execute("CREATE TABLE IF NOT EXISTS cancelled_transaction_requests "
                               "(idempotency_key TEXT PRIMARY KEY NOT NULL)")
            for operation in ("INSERT", "DELETE", "UPDATE"):
                connection.execute(f"""CREATE TRIGGER IF NOT EXISTS ledger_revision_{operation}
                    AFTER {operation} ON holding_transactions BEGIN
                    UPDATE portfolio_revision SET revision = revision + 1 WHERE singleton=1;
                    END""")
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def _backup_before_migration(self, previous_version: int) -> Path:
        """Create a consistent backup before an additive schema migration."""
        backup_dir = self.file_path.parent / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        target = backup_dir / f"{self.file_path.stem}-v{previous_version}-{stamp}.sqlite3"
        source = sqlite3.connect(self.file_path)
        destination = sqlite3.connect(target)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        return target

    def latest_backup(self) -> Path | None:
        backup_dir = self.file_path.parent / "backups"
        if not backup_dir.is_dir():
            return None
        backups = sorted(backup_dir.glob(f"{self.file_path.stem}-*.sqlite3"))
        return backups[-1] if backups else None

    def save_news_refresh(
        self,
        *,
        instrument_id: str,
        symbol: str,
        articles: list[dict[str, Any]],
        attempted_at: str,
        expires_at: str,
    ) -> None:
        """Upsert normalized Yahoo articles and associate them with one canonical instrument."""
        with self.connect() as connection:
            for article in articles:
                yahoo_id = article.get("yahoo_id")
                canonical_url = article.get("canonical_url")
                existing = None
                if yahoo_id:
                    existing = connection.execute(
                        "SELECT article_id FROM news_articles WHERE yahoo_id=? LIMIT 1", (yahoo_id,)
                    ).fetchone()
                if existing is None and canonical_url:
                    existing = connection.execute(
                        "SELECT article_id FROM news_articles WHERE canonical_url=? LIMIT 1", (canonical_url,)
                    ).fetchone()
                article_id = str(existing["article_id"]) if existing else str(article.get("article_id") or "")
                published_raw = article.get("published_at")
                published_at = _normalized_news_timestamp(published_raw)
                published_at_us = _timestamp_microseconds(published_at)
                timestamp_supplied = published_raw is not None
                if not article_id:
                    seed = f"yahoo:{yahoo_id}" if yahoo_id else f"url:{canonical_url}" if canonical_url else f"fingerprint:{article.get('fingerprint', '')}"
                    article_id = hashlib.sha256(seed.encode("utf-8")).hexdigest()
                now = attempted_at
                if existing:
                    connection.execute(
                        """UPDATE news_articles SET
                           yahoo_id=COALESCE(yahoo_id,?), title=?,
                           summary=COALESCE(?,summary), publisher=COALESCE(?,publisher),
                           published_at=COALESCE(?,published_at),
                           published_at_us=CASE WHEN ? THEN ? ELSE published_at_us END,
                           article_url=?,
                           canonical_url=COALESCE(?,canonical_url),
                           thumbnail_url=COALESCE(?,thumbnail_url), related_symbols_json=?,
                           primary_symbol=COALESCE(primary_symbol,?), source=?, last_updated_at=?
                           WHERE article_id=?""",
                        (yahoo_id, article["title"], article.get("summary"), article.get("publisher"),
                         published_at, int(timestamp_supplied), published_at_us, article["article_url"], canonical_url,
                         article.get("thumbnail_url"), json.dumps(article.get("related_symbols") or []),
                         symbol, article.get("source") or "Yahoo Finance", now, article_id),
                    )
                else:
                    connection.execute(
                        """INSERT INTO news_articles
                           (article_id,yahoo_id,title,summary,publisher,published_at,published_at_us,article_url,
                            canonical_url,thumbnail_url,related_symbols_json,primary_symbol,source,
                            first_seen_at,last_updated_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (article_id, yahoo_id, article["title"], article.get("summary"),
                         article.get("publisher"), published_at, published_at_us, article["article_url"],
                         canonical_url, article.get("thumbnail_url"),
                         json.dumps(article.get("related_symbols") or []), symbol,
                         article.get("source") or "Yahoo Finance", now, now),
                    )
                connection.execute(
                    """INSERT INTO news_article_symbols
                       (article_id,instrument_id,symbol,associated_at) VALUES(?,?,?,?)
                       ON CONFLICT(article_id,instrument_id) DO UPDATE SET
                         symbol=excluded.symbol,associated_at=excluded.associated_at""",
                    (article_id, instrument_id, symbol, now),
                )
            connection.execute(
                """INSERT INTO news_symbol_cache
                   (instrument_id,symbol,last_attempt_at,last_success_at,expires_at,status,
                    provider_status,error_code,failure_count)
                   VALUES(?,?,?,? ,?,'ok','available',NULL,0)
                   ON CONFLICT(instrument_id) DO UPDATE SET
                     symbol=excluded.symbol,last_attempt_at=excluded.last_attempt_at,
                     last_success_at=excluded.last_success_at,expires_at=excluded.expires_at,
                     status='ok',provider_status='available',error_code=NULL,failure_count=0""",
                (instrument_id, symbol, attempted_at, attempted_at, expires_at),
            )
            # Retain at most 500 recent article links for each canonical instrument.
            connection.execute(
                """DELETE FROM news_article_symbols WHERE instrument_id=? AND article_id IN (
                   SELECT article_id FROM news_article_symbols WHERE instrument_id=?
                   ORDER BY associated_at DESC LIMIT -1 OFFSET 500)""",
                (instrument_id, instrument_id),
            )
            connection.execute(
                """DELETE FROM news_articles WHERE article_id NOT IN
                   (SELECT article_id FROM news_article_symbols)"""
            )

    def begin_news_refresh(self, *, instrument_id: str, symbol: str, attempted_at: str) -> None:
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO news_symbol_cache
                   (instrument_id,symbol,last_attempt_at,last_success_at,expires_at,status,
                    provider_status,error_code,failure_count)
                   VALUES(?,?,?,NULL,NULL,'refreshing','pending',NULL,0)
                   ON CONFLICT(instrument_id) DO UPDATE SET
                     symbol=excluded.symbol,last_attempt_at=excluded.last_attempt_at,
                     status='refreshing',provider_status='pending',error_code=NULL""",
                (instrument_id, symbol, attempted_at),
            )

    def mark_news_refresh_failure(
        self, *, instrument_id: str, symbol: str, attempted_at: str,
        provider_status: str, error_code: str,
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """INSERT INTO news_symbol_cache
                   (instrument_id,symbol,last_attempt_at,last_success_at,expires_at,status,
                    provider_status,error_code,failure_count)
                   VALUES(?,?,?,NULL,NULL,'error',?,?,1)
                   ON CONFLICT(instrument_id) DO UPDATE SET
                     symbol=excluded.symbol,last_attempt_at=excluded.last_attempt_at,
                     status='error',provider_status=excluded.provider_status,
                     error_code=excluded.error_code,failure_count=news_symbol_cache.failure_count+1""",
                (instrument_id, symbol, attempted_at, provider_status, error_code[:80]),
            )

    def news_cache_state(self, instrument_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM news_symbol_cache WHERE instrument_id=?", (instrument_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_news(
        self, *, instrument_id: str | None = None, symbol: str | None = None,
        query: str | None = None, date_from: str | None = None, date_to: str | None = None,
        limit: int = 50, offset: int = 0,
    ) -> list[dict[str, Any]]:
        sql = "SELECT DISTINCT a.* FROM news_articles a JOIN news_article_symbols s USING(article_id) WHERE 1=1"
        values: list[Any] = []
        if instrument_id:
            sql += " AND s.instrument_id=?"
            values.append(instrument_id)
        elif symbol:
            sql += " AND UPPER(s.symbol)=UPPER(?)"
            values.append(symbol)
        if query:
            sql += " AND (a.title LIKE ? OR COALESCE(a.summary,'') LIKE ? OR COALESCE(a.publisher,'') LIKE ?)"
            pattern = f"%{query}%"
            values.extend((pattern, pattern, pattern))
        date_clause, date_values = _news_date_filters(date_from, date_to)
        sql += date_clause
        values.extend(date_values)
        sql += " ORDER BY a.published_at_us IS NULL ASC, a.published_at_us DESC, a.first_seen_at DESC LIMIT ? OFFSET ?"
        values.extend((limit, offset))
        with self.connect() as connection:
            rows = connection.execute(sql, values).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["related_symbols"] = json.loads(item.pop("related_symbols_json") or "[]")
            except (TypeError, ValueError):
                item["related_symbols"] = []
            result.append(item)
        return result

    def count_news(
        self, *, instrument_id: str | None = None, symbol: str | None = None,
        query: str | None = None, date_from: str | None = None, date_to: str | None = None,
    ) -> int:
        sql = "SELECT COUNT(DISTINCT a.article_id) FROM news_articles a JOIN news_article_symbols s USING(article_id) WHERE 1=1"
        values: list[Any] = []
        if instrument_id:
            sql += " AND s.instrument_id=?"
            values.append(instrument_id)
        elif symbol:
            sql += " AND UPPER(s.symbol)=UPPER(?)"
            values.append(symbol)
        if query:
            sql += " AND (a.title LIKE ? OR COALESCE(a.summary,'') LIKE ? OR COALESCE(a.publisher,'') LIKE ?)"
            pattern = f"%{query}%"
            values.extend((pattern, pattern, pattern))
        date_clause, date_values = _news_date_filters(date_from, date_to)
        sql += date_clause
        values.extend(date_values)
        with self.connect() as connection:
            row = connection.execute(sql, values).fetchone()
        return int(row[0] if row else 0)

    def list_news_cache_states(self) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM news_symbol_cache ORDER BY last_attempt_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]


    # ------------------------------------------------------------------
    # Migrations
    # ------------------------------------------------------------------
    def _columns(self, connection: sqlite3.Connection, table: str) -> set[str]:
        return {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}

    def _add_column(self, connection: sqlite3.Connection, table: str, column: str, definition: str) -> None:
        if column not in self._columns(connection, table):
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def _backfill_transaction_decimals(self, connection: sqlite3.Connection) -> None:
        """Copy legacy REAL accounting values into canonical decimal strings.

        The migration is idempotent: only rows with a missing exact value are
        touched. Totals are compared before and after the backfill and the
        surrounding transaction is rolled back if any value cannot be
        represented faithfully.
        """
        columns = ", ".join(f"{column}_decimal" for column in _DECIMAL_COLUMNS)
        missing = " OR ".join(f"({column}_decimal IS NULL OR {column}_decimal='')"
                              for column in _DECIMAL_COLUMNS)
        rows = [dict(row) for row in connection.execute(
            f"SELECT id, {', '.join(_DECIMAL_COLUMNS)}, {columns} "
            f"FROM holding_transactions WHERE {missing} ORDER BY id"
        )]
        if not rows:
            return
        before = {column: _decimal_total(rows, column) for column in _DECIMAL_COLUMNS}
        updates: list[tuple[str, ...]] = []
        for row in rows:
            values = [_canonical_decimal(row.get(column)) for column in _DECIMAL_COLUMNS]
            if any(value is None for value in values):
                raise ValueError(
                    f"Transaction {row['id']} contains a value that cannot be "
                    "represented as an exact decimal"
                )
            # Derived notionals are the exact product of the persisted quantity
            # and price. Replacing the float product removes binary noise while
            # leaving genuinely different user-entered amounts untouched.
            expected = Decimal(values[0]) * Decimal(values[1])
            for index, column in ((3, "amount"), (4, "actual_amount")):
                legacy = Decimal(str(row[column]))
                tolerance = max(Decimal("1e-12"), abs(expected) * Decimal("1e-12"))
                if abs(legacy - expected) <= tolerance:
                    values[index] = _canonical_decimal(expected)
            updates.append(tuple(values) + (row["id"],))
        assignments = ", ".join(f"{column}_decimal=?" for column in _DECIMAL_COLUMNS)
        connection.executemany(
            f"UPDATE holding_transactions SET {assignments} WHERE id=?", updates
        )
        placeholders = ",".join("?" for _ in rows)
        after_rows = [dict(row) for row in connection.execute(
            f"SELECT {columns} FROM holding_transactions "
            f"WHERE id IN ({placeholders}) ORDER BY id",
            [row["id"] for row in rows],
        )]
        for column in _DECIMAL_COLUMNS:
            after = _decimal_total(after_rows, f"{column}_decimal")
            tolerance = max(Decimal("1e-12"), abs(before[column]) * Decimal("1e-12"))
            if abs(after - before[column]) > tolerance:
                raise ValueError(
                    f"Decimal backfill changed the {column} total "
                    f"({before[column]} -> {after})"
                )

    def _migrate(self, connection: sqlite3.Connection) -> None:
        # Signal generation and audit persistence were removed in schema v7.
        connection.execute("DROP TABLE IF EXISTS signal_audit")
        connection.execute("DROP TABLE IF EXISTS strategy_snapshots")
        _execute_schema_sql(connection,
            """
            CREATE TABLE IF NOT EXISTS market_bars (
                instrument_id TEXT NOT NULL, interval TEXT NOT NULL, timestamp TEXT NOT NULL,
                open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL,
                volume REAL NOT NULL, source TEXT NOT NULL, adjustment_status TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(instrument_id, interval, timestamp, adjustment_status, source)
            );
            CREATE INDEX IF NOT EXISTS idx_market_bars_range
                ON market_bars(instrument_id, interval, timestamp);
            CREATE TABLE IF NOT EXISTS market_analytics_snapshots (
                snapshot_id TEXT PRIMARY KEY, instrument_id TEXT NOT NULL, interval TEXT NOT NULL,
                ohlcv_fingerprint TEXT NOT NULL, indicator_version TEXT NOT NULL,
                indicator_dependency_version TEXT NOT NULL, rating_version TEXT NOT NULL,
                provider_identity TEXT NOT NULL, source_identity TEXT NOT NULL,
                adjustment_status TEXT NOT NULL, latest_candle_at TEXT NOT NULL,
                candle_count INTEGER NOT NULL, generated_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                schema_version INTEGER NOT NULL, status TEXT NOT NULL, payload BLOB NOT NULL,
                payload_checksum TEXT NOT NULL,
                UNIQUE(instrument_id, interval, provider_identity, adjustment_status, ohlcv_fingerprint, schema_version)
            );
            CREATE INDEX IF NOT EXISTS idx_analytics_latest
                ON market_analytics_snapshots(instrument_id, interval, status, generated_at);
            CREATE TABLE IF NOT EXISTS analytics_jobs (
                job_id TEXT PRIMARY KEY, instrument_id TEXT NOT NULL, interval TEXT NOT NULL,
                job_type TEXT NOT NULL, priority INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'QUEUED', scheduled_at TEXT NOT NULL,
                started_at TEXT, completed_at TEXT, attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 5, lease_until TEXT, worker_id TEXT,
                last_error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_analytics_jobs_dispatch
                ON analytics_jobs(status, scheduled_at, priority DESC, created_at);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_analytics_jobs_active_identity
                ON analytics_jobs(instrument_id, interval, job_type)
                WHERE status IN ('QUEUED','RUNNING');
            CREATE TABLE IF NOT EXISTS news_articles (
                article_id TEXT PRIMARY KEY, yahoo_id TEXT UNIQUE, title TEXT NOT NULL,
                summary TEXT, publisher TEXT, published_at TEXT, published_at_us INTEGER, article_url TEXT NOT NULL,
                canonical_url TEXT UNIQUE, thumbnail_url TEXT, related_symbols_json TEXT NOT NULL DEFAULT '[]',
                primary_symbol TEXT, source TEXT NOT NULL, first_seen_at TEXT NOT NULL,
                last_updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_news_published ON news_articles(published_at DESC);
            CREATE INDEX IF NOT EXISTS idx_news_article_yahoo ON news_articles(yahoo_id);
            CREATE TABLE IF NOT EXISTS news_article_symbols (
                article_id TEXT NOT NULL REFERENCES news_articles(article_id) ON DELETE CASCADE,
                instrument_id TEXT NOT NULL, symbol TEXT NOT NULL, associated_at TEXT NOT NULL,
                PRIMARY KEY(article_id,instrument_id)
            );
            CREATE INDEX IF NOT EXISTS idx_news_symbol_date
                ON news_article_symbols(instrument_id,associated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_news_symbol_text ON news_article_symbols(symbol);
            CREATE TABLE IF NOT EXISTS news_symbol_cache (
                instrument_id TEXT PRIMARY KEY, symbol TEXT NOT NULL, last_attempt_at TEXT,
                last_success_at TEXT, expires_at TEXT, status TEXT NOT NULL,
                provider_status TEXT NOT NULL, error_code TEXT, failure_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_news_cache_expiry ON news_symbol_cache(expires_at);
            """
        )
        self._add_column(connection, "news_articles", "published_at_us", "INTEGER")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_news_published_us ON news_articles(published_at_us DESC)")
        for row in connection.execute(
            "SELECT article_id,published_at FROM news_articles WHERE published_at_us IS NULL AND published_at IS NOT NULL"
        ).fetchall():
            timestamp_us = _timestamp_microseconds(row["published_at"])
            if timestamp_us is not None:
                connection.execute(
                    "UPDATE news_articles SET published_at_us=? WHERE article_id=?",
                    (timestamp_us, row["article_id"]),
                )

        for column, definition in _CATALOGUE_COLUMNS.items():
            self._add_column(connection, "instruments", column, definition)

        watchlist_columns = {
            "instrument_id": "TEXT NOT NULL DEFAULT ''",
            "currency": "TEXT NOT NULL DEFAULT ''",
            "asset_type": "TEXT NOT NULL DEFAULT ''",
            "provider": "TEXT NOT NULL DEFAULT ''",
            "provider_symbol": "TEXT NOT NULL DEFAULT ''",
            "resolution_status": "TEXT NOT NULL DEFAULT 'resolved'",
        }
        for column, definition in watchlist_columns.items():
            self._add_column(connection, "watchlist", column, definition)

        transaction_columns = {
            "instrument_id": "TEXT NOT NULL DEFAULT ''",
            "instrument_name": "TEXT NOT NULL DEFAULT ''",
            "exchange": "TEXT NOT NULL DEFAULT ''",
            "asset_type": "TEXT NOT NULL DEFAULT ''",
            "provider": "TEXT NOT NULL DEFAULT ''",
            "provider_symbol": "TEXT NOT NULL DEFAULT ''",
            "amount": "REAL NOT NULL DEFAULT 0",
            "actual_amount": "REAL NOT NULL DEFAULT 0",
            # Exact accounting copies of the REAL columns above. They are
            # nullable so an interrupted migration can resume safely.
            "quantity_decimal": "TEXT",
            "price_decimal": "TEXT",
            "fees_decimal": "TEXT",
            "amount_decimal": "TEXT",
            "actual_amount_decimal": "TEXT",
            "quote_provider": "TEXT NOT NULL DEFAULT ''",
            "quote_time": "TEXT",
            "quote_type": "TEXT NOT NULL DEFAULT ''",
            "quote_status": "TEXT NOT NULL DEFAULT ''",
            "quote_currency": "TEXT NOT NULL DEFAULT ''",
            "idempotency_key": "TEXT NOT NULL DEFAULT ''",
            "request_fingerprint": "TEXT NOT NULL DEFAULT ''",
            "resolution_status": "TEXT NOT NULL DEFAULT 'resolved'",
            "intent": "TEXT NOT NULL DEFAULT ''",
            "direction": "TEXT NOT NULL DEFAULT '' CHECK(direction IN ('', 'LONG', 'SHORT'))",
            "action": "TEXT NOT NULL DEFAULT '' CHECK(action IN ('', 'OPEN', 'CLOSE'))",
            # Nullable by design: legacy native P&L/fees are not backfilled
            # with today's FX rate and remain explicitly unresolved in USD.
            "fees_usd": "REAL",
            "fee_fx_rate": "REAL",
            "fee_fx_pair": "TEXT",
            "fee_fx_provider": "TEXT",
            "fee_fx_quote_time": "TEXT",
            "fee_fx_status": "TEXT",
            "realised_pnl_usd": "REAL",
            "realised_fx_rate": "REAL",
            "realised_fx_pair": "TEXT",
            "realised_fx_provider": "TEXT",
            "realised_fx_quote_time": "TEXT",
            "realised_fx_status": "TEXT",
        }
        for column, definition in transaction_columns.items():
            self._add_column(connection, "holding_transactions", column, definition)

        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_transactions_instrument "
            "ON holding_transactions(instrument_id, trade_time)"
        )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_idempotency "
            "ON holding_transactions(idempotency_key) WHERE idempotency_key <> ''"
        )
        connection.execute(
            """UPDATE holding_transactions
               SET amount = CASE WHEN amount = 0 THEN quantity * price ELSE amount END,
                   actual_amount = CASE
                     WHEN actual_amount = 0 THEN quantity * price ELSE actual_amount
                   END
               WHERE amount = 0 OR actual_amount = 0"""
        )
        connection.execute(
               "UPDATE holding_transactions SET intent=side WHERE intent=''"
        )
        for intent, (direction, action) in POSITION_OPERATIONS.items():
            connection.execute(
                "UPDATE holding_transactions SET direction=?, action=? "
                "WHERE intent=? AND (direction='' OR action='')",
                (direction, action, intent),
            )
        self._backfill_transaction_decimals(connection)
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_watchlist_instrument "
            "ON watchlist(instrument_id) WHERE instrument_id <> ''"
        )

        # Backfill canonical identity without deleting or rewriting financial data.
        for row in connection.execute(
            "SELECT * FROM watchlist WHERE instrument_id = '' OR instrument_id IS NULL"
        ).fetchall():
            try:
                instrument = canonical_instrument(
                    row["symbol"], row["market"], exchange=row["exchange"] or None,
                    name=row["display_name"] or None,
                )
            except ValueError:
                continue
            self._upsert_instrument(connection, instrument)
            connection.execute(
                """UPDATE watchlist
                   SET instrument_id=?, currency=?, asset_type=?, provider=?, provider_symbol=?,
                       display_name=CASE WHEN display_name='' THEN ? ELSE display_name END
                   WHERE id=?""",
                (instrument.instrument_id, instrument.currency, instrument.asset_type,
                 instrument.provider, instrument.provider_symbol, instrument.name, row["id"]),
            )

        for row in connection.execute(
            "SELECT * FROM holding_transactions WHERE instrument_id = '' OR instrument_id IS NULL"
        ).fetchall():
            try:
                instrument = canonical_instrument(
                    row["symbol"], row["market"], exchange=row["exchange"] or None,
                    name=row["instrument_name"] or None, currency=row["currency"] or None,
                )
            except ValueError:
                continue
            self._upsert_instrument(connection, instrument)
            connection.execute(
                """UPDATE holding_transactions
                   SET instrument_id=?, instrument_name=?, exchange=?, asset_type=?,
                       provider=?, provider_symbol=?
                   WHERE id=?""",
                (instrument.instrument_id, instrument.name, instrument.exchange,
                 instrument.asset_type, instrument.provider, instrument.provider_symbol, row["id"]),
            )

        # Legacy rows that still have no canonical identity are retained and
        # explicitly marked. They are never deleted, rewritten or guessed into a
        # different instrument.
        connection.execute(
            "UPDATE watchlist SET resolution_status='unresolved' "
            "WHERE (instrument_id='' OR instrument_id IS NULL)"
        )
        connection.execute(
            "UPDATE holding_transactions SET resolution_status='unresolved' "
            "WHERE (instrument_id='' OR instrument_id IS NULL)"
        )

    # ------------------------------------------------------------------
    # Instruments
    # ------------------------------------------------------------------
    def _upsert_instrument(self, connection: sqlite3.Connection, instrument: Instrument) -> None:
        now = _utc_now_iso()
        intervals = json.dumps(instrument.supported_intervals or [])
        display_name = instrument.display_name or instrument.name
        base_currency = instrument.base_currency or instrument.currency
        quote_currency = instrument.quote_currency or instrument.currency
        settlement_currency = instrument.settlement_currency or instrument.currency
        catalogue_updated = (
            instrument.catalogue_updated_at.isoformat()
            if isinstance(instrument.catalogue_updated_at, datetime)
            else instrument.catalogue_updated_at
        )
        connection.execute(
            """INSERT INTO instruments
               (instrument_id, symbol, name, market, exchange, currency, asset_type,
                provider, provider_symbol, display_name, base_currency, quote_currency,
                settlement_currency, trading_pair, provider_instrument_id,
                supported_intervals, status, catalogue_source, catalogue_updated_at,
                is_catalogue, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(instrument_id) DO UPDATE SET
                 name=CASE
                   WHEN excluded.name <> excluded.symbol THEN excluded.name
                   ELSE instruments.name
                 END,
                 display_name=CASE
                   WHEN excluded.display_name <> '' THEN excluded.display_name
                   ELSE instruments.display_name
                 END,
                 exchange=excluded.exchange,
                 currency=excluded.currency,
                 asset_type=excluded.asset_type,
                 provider=excluded.provider,
                 provider_symbol=excluded.provider_symbol,
                 base_currency=CASE
                   WHEN excluded.base_currency <> '' THEN excluded.base_currency
                   ELSE instruments.base_currency
                 END,
                 quote_currency=CASE
                   WHEN excluded.quote_currency <> '' THEN excluded.quote_currency
                   ELSE instruments.quote_currency
                 END,
                 settlement_currency=CASE
                   WHEN excluded.settlement_currency <> '' THEN excluded.settlement_currency
                   ELSE instruments.settlement_currency
                 END,
                 trading_pair=CASE
                   WHEN excluded.trading_pair <> '' THEN excluded.trading_pair
                   ELSE instruments.trading_pair
                 END,
                 provider_instrument_id=CASE
                   WHEN excluded.provider_instrument_id <> '' THEN excluded.provider_instrument_id
                   ELSE instruments.provider_instrument_id
                 END,
                 supported_intervals=CASE
                   WHEN excluded.supported_intervals NOT IN ('', '[]')
                     THEN excluded.supported_intervals
                   ELSE instruments.supported_intervals
                 END,
                 status=CASE
                   WHEN excluded.status <> '' THEN excluded.status
                   ELSE instruments.status
                 END,
                 catalogue_source=CASE
                   WHEN excluded.catalogue_source <> '' THEN excluded.catalogue_source
                   ELSE instruments.catalogue_source
                 END,
                 catalogue_updated_at=COALESCE(
                   excluded.catalogue_updated_at, instruments.catalogue_updated_at
                 ),
                 is_catalogue=MAX(instruments.is_catalogue, excluded.is_catalogue),
                 updated_at=excluded.updated_at""",
            (instrument.instrument_id, instrument.symbol, instrument.name, instrument.market,
             instrument.exchange, instrument.currency, instrument.asset_type,
             provider_for(instrument.market, instrument.exchange),
             provider_symbol_for(instrument.symbol, instrument.market, instrument.exchange),
             display_name, base_currency, quote_currency,
             settlement_currency, instrument.trading_pair or "",
             instrument.provider_instrument_id or "", intervals, instrument.status or "active",
             instrument.catalogue_source or "", catalogue_updated, 1 if instrument.is_catalogue else 0,
             now, now),
        )

    def upsert_instrument(self, instrument: Instrument) -> dict[str, Any]:
        with self.connect() as connection:
            self._upsert_instrument(connection, instrument)
            row = connection.execute(
                "SELECT * FROM instruments WHERE instrument_id=?", (instrument.instrument_id,)
            ).fetchone()
        return dict(row)

    # ------------------------------------------------------------------
    # Instrument catalogue
    # ------------------------------------------------------------------
    def seed_catalogue(
        self,
        entries: list[dict[str, Any]],
        *,
        version: str,
        source: str,
    ) -> int:
        """Upsert verified catalogue entries and their aliases.

        Additive and idempotent: existing user-created instruments are kept and
        only the supplied catalogue identities are refreshed.
        """
        now = _utc_now_iso()
        written = 0
        with self.connect() as connection:
            for entry in entries:
                payload = dict(entry)
                aliases = [str(alias) for alias in payload.pop("aliases", []) if str(alias).strip()]
                allowed = set(Instrument.model_fields)
                instrument = Instrument(
                    **{key: value for key, value in payload.items() if key in allowed}
                )
                self._upsert_instrument(connection, instrument)
                for alias in aliases:
                    connection.execute(
                        """INSERT OR IGNORE INTO instrument_aliases
                           (alias, instrument_id, kind, created_at)
                           VALUES(?,?,?,?)""",
                        (alias, instrument.instrument_id, "alias", now),
                    )
                written += 1
            for key, value in (
                ("version", version),
                ("source", source),
                ("updated_at", now),
            ):
                connection.execute(
                    """INSERT INTO catalogue_meta(key, value, updated_at) VALUES(?,?,?)
                       ON CONFLICT(key) DO UPDATE SET
                         value=excluded.value, updated_at=excluded.updated_at""",
                    (key, value, now),
                )
        return written

    def catalogue_meta(self, key: str) -> str | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT value FROM catalogue_meta WHERE key=?", (key,)
            ).fetchone()
        return str(row["value"]) if row else None

    def catalogue_version(self) -> str | None:
        try:
            return self.catalogue_meta("version")
        except sqlite3.Error:
            return None

    def catalogue_count(self) -> int:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS count FROM instruments WHERE is_catalogue=1"
            ).fetchone()
        return int(row["count"] if row else 0)

    def list_aliases(self) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT alias, instrument_id, kind, created_at FROM instrument_aliases"
            ).fetchall()
        return [dict(row) for row in rows]

    def add_alias(self, instrument_id: str, alias: str, kind: str = "alias") -> None:
        with self.connect() as connection:
            connection.execute(
                """INSERT OR IGNORE INTO instrument_aliases
                   (alias, instrument_id, kind, created_at) VALUES(?,?,?,?)""",
                (alias, instrument_id, kind, _utc_now_iso()),
            )

    def upsert_catalogue_entries(self, entries: list[dict[str, Any]]) -> int:
        """Add provider-refreshed listings without changing catalogue version."""
        now = _utc_now_iso()
        written = 0
        with self.connect() as connection:
            for entry in entries:
                payload = dict(entry)
                aliases = [str(alias) for alias in payload.pop("aliases", []) if str(alias).strip()]
                allowed = set(Instrument.model_fields)
                instrument = Instrument(
                    **{key: value for key, value in payload.items() if key in allowed}
                )
                self._upsert_instrument(connection, instrument)
                for alias in aliases:
                    connection.execute(
                        """INSERT OR IGNORE INTO instrument_aliases
                           (alias, instrument_id, kind, created_at) VALUES(?,?,?,?)""",
                        (alias, instrument.instrument_id, "alias", now),
                    )
                written += 1
        return written

    def mark_instrument_status(self, instrument_id: str, status: str) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                "UPDATE instruments SET status=?, updated_at=? WHERE instrument_id=?",
                (status, _utc_now_iso(), instrument_id),
            )
        return cursor.rowcount > 0

    def resolve_instrument(
        self,
        symbol: str,
        market: str,
        *,
        exchange: str | None = None,
        name: str | None = None,
        currency: str | None = None,
        asset_type: str | None = None,
        provider: str | None = None,
        provider_symbol: str | None = None,
        create: bool = True,
    ) -> Instrument:
        instrument = canonical_instrument(
            symbol, market, exchange=exchange, name=name, currency=currency,
            asset_type=asset_type, provider=provider, provider_symbol=provider_symbol,
        )
        if create:
            self.upsert_instrument(instrument)
        return instrument

    def get_instrument(self, instrument_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM instruments WHERE instrument_id=?", (instrument_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_instruments(self, market: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM instruments"
        parameters: list[Any] = []
        if market:
            query += " WHERE market=?"
            parameters.append(market)
        query += " ORDER BY market, symbol"
        with self.connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [dict(row) for row in rows]

    def search_instruments(self, query: str, market: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        value = query.strip().upper()
        if not value:
            return []
        sql = (
            "SELECT * FROM instruments WHERE (UPPER(symbol) LIKE ? OR UPPER(name) LIKE ?)"
        )
        parameters: list[Any] = [f"%{value}%", f"%{value}%"]
        if market:
            sql += " AND market=?"
            parameters.append(market)
        sql += " ORDER BY CASE WHEN UPPER(symbol)=? THEN 0 ELSE 1 END, symbol LIMIT ?"
        parameters.extend([value, limit])
        with self.connect() as connection:
            rows = connection.execute(sql, parameters).fetchall()
        return [dict(row) for row in rows]

    def instrument_for_id(self, instrument_id: str) -> dict[str, Any] | None:
        existing = self.get_instrument(instrument_id)
        if existing:
            return existing
        parsed = parse_instrument_id(instrument_id)
        if not parsed:
            return None
        market, exchange, symbol = parsed
        return self.resolve_instrument(symbol, market, exchange=exchange).model_dump()

    # ------------------------------------------------------------------
    # Watchlist
    # ------------------------------------------------------------------
    def get_watchlist(self) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """SELECT w.*,
                          i.name AS instrument_name,
                          COALESCE(i.currency, w.currency, '') AS instrument_currency,
                          COALESCE(i.asset_type, w.asset_type, '') AS instrument_asset_type,
                          COALESCE(i.provider, w.provider, '') AS instrument_provider,
                          COALESCE(i.provider_symbol, w.provider_symbol, '') AS instrument_provider_symbol,
                          i.supported_intervals AS instrument_supported_intervals,
                          i.status AS instrument_status,
                          COALESCE(h.held_quantity, 0) AS held_quantity
                   FROM watchlist w
                   LEFT JOIN instruments i ON i.instrument_id = w.instrument_id
                   LEFT JOIN (
                       SELECT instrument_id,
                              SUM(CASE COALESCE(NULLIF(intent,''), side)
                                  WHEN 'BUY' THEN quantity
                                  WHEN 'SELL' THEN -quantity
                                  WHEN 'SELL_SHORT' THEN -quantity
                                  WHEN 'BUY_TO_COVER' THEN quantity
                                  ELSE 0 END) AS held_quantity
                       FROM holding_transactions
                       GROUP BY instrument_id
                   ) h ON h.instrument_id = w.instrument_id
                   ORDER BY w.market, w.symbol"""
            ).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["status"] = item.get("instrument_status") or "active"
            item["currency"] = item.get("instrument_currency") or item.get("currency") or ""
            item["asset_type"] = item.get("instrument_asset_type") or item.get("asset_type") or ""
            item["provider"] = item.get("instrument_provider") or item.get("provider") or ""
            item["provider_symbol"] = (
                item.get("instrument_provider_symbol") or item.get("provider_symbol") or item["symbol"]
            )
            item["supported_intervals"] = (
                item.get("instrument_supported_intervals")
                or item.get("supported_intervals")
                or ""
            )
            item["name"] = item.get("instrument_name") or item.get("display_name") or item["symbol"]
            held_quantity = float(item.get("held_quantity") or 0)
            item["is_held"] = abs(held_quantity) > HOLDING_QUANTITY_TOLERANCE
            item["held_quantity"] = held_quantity
            item["held_side"] = (
                "LONG" if held_quantity > HOLDING_QUANTITY_TOLERANCE
                else "SHORT" if held_quantity < -HOLDING_QUANTITY_TOLERANCE
                else None
            )
            items.append(item)
        return items

    def _watchlist_instrument(self, item: WatchlistItem) -> Instrument:
        if item.instrument_id:
            row = self.get_instrument(item.instrument_id)
            if row is not None:
                instrument = _instrument_from_row(row)
                if item.symbol and item.market:
                    expected = canonical_instrument(
                        item.symbol, item.market, exchange=item.exchange
                    ).instrument_id
                    if expected != instrument.instrument_id:
                        raise ValueError(
                            "instrument_id does not match symbol, market and exchange"
                        )
                return instrument
            parsed = parse_instrument_id(item.instrument_id)
            if parsed is None:
                raise ValueError(f"Unknown instrument {item.instrument_id}")
            market, exchange, symbol = parsed
            return canonical_instrument(symbol, market, exchange=exchange)
        if not item.symbol or not item.market:
            raise ValueError("Provide instrument_id or symbol and market")
        return canonical_instrument(
            item.symbol, item.market, exchange=item.exchange,
            name=item.display_name or None,
        )

    def add_watchlist(self, item: WatchlistItem) -> dict[str, Any]:
        instrument = self._watchlist_instrument(item)
        now = _utc_now_iso()
        with self.connect() as connection:
            self._upsert_instrument(connection, instrument)
            connection.execute(
                """INSERT OR IGNORE INTO watchlist
                   (symbol, market, exchange, display_name, created_at, instrument_id, currency,
                    asset_type, provider, provider_symbol, resolution_status)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (instrument.symbol, instrument.market, instrument.exchange,
                 item.display_name or instrument.name, now, instrument.instrument_id,
                 instrument.currency, instrument.asset_type, instrument.provider,
                 instrument.provider_symbol, "resolved"),
            )
            connection.execute(
                """UPDATE watchlist
                   SET instrument_id=?, currency=?, asset_type=?, provider=?, provider_symbol=?,
                       resolution_status='resolved',
                       display_name=CASE
                         WHEN display_name='' THEN ?
                         ELSE display_name
                       END
                   WHERE symbol=? AND market=? AND exchange=?""",
                (instrument.instrument_id, instrument.currency, instrument.asset_type,
                 instrument.provider, instrument.provider_symbol, instrument.name,
                 instrument.symbol, instrument.market, instrument.exchange),
            )
            row = connection.execute(
                """SELECT w.*, COALESCE(i.name, w.display_name, w.symbol) AS instrument_name
                   FROM watchlist w LEFT JOIN instruments i ON i.instrument_id=w.instrument_id
                   WHERE w.instrument_id=? OR
                         (w.symbol=? AND w.market=? AND w.exchange=?)""",
                (instrument.instrument_id, instrument.symbol, instrument.market,
                 instrument.exchange),
            ).fetchone()
        result = dict(row)
        result["name"] = result.get("instrument_name") or result.get("display_name") or result["symbol"]
        return result

    def remove_watchlist(self, symbol: str, market: str, exchange: str | None) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM watchlist WHERE symbol=? AND market=? AND exchange=?",
                (symbol.upper(), market, (exchange or "").upper()),
            )
        return cursor.rowcount > 0

    def remove_watchlist_instrument(self, instrument_id: str) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM watchlist WHERE instrument_id=?", (instrument_id,)
            )
        return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Transactions and FIFO validation
    # ------------------------------------------------------------------
    def available_balances(
        self, instrument_id: str, currency: str, trade_time: datetime | str,
    ) -> tuple[Decimal, Decimal]:
        value = trade_time.isoformat() if isinstance(trade_time, datetime) else trade_time
        long = short = Decimal(0)
        with closing(self.connect()) as connection:
            for row in connection.execute(
                """SELECT direction, action, quantity_decimal, quantity
                   FROM holding_transactions WHERE instrument_id=? AND currency=? AND trade_time<=?""",
                (instrument_id, currency, value),
            ):
                quantity = Decimal(row["quantity_decimal"] or str(row["quantity"]))
                change = quantity if row["action"] == "OPEN" else -quantity
                if row["direction"] == "LONG":
                    long += change
                elif row["direction"] == "SHORT":
                    short += change
        return long, short

    def available_quantity(self, instrument_id: str, currency: str, trade_time: datetime | str) -> float:
        return float(self.available_balances(instrument_id, currency, trade_time)[0])

    def available_short_quantity(self, instrument_id: str, currency: str, trade_time: datetime | str) -> float:
        return float(self.available_balances(instrument_id, currency, trade_time)[1])

    def _validate_instrument_ledger(
        self, connection: sqlite3.Connection, instrument_id: str, *,
        currency: str | None = None, excluding_id: int | None = None,
    ) -> None:
        sql = (
            "SELECT direction, action, quantity_decimal, quantity, currency FROM holding_transactions "
            "WHERE instrument_id=?"
        )
        parameters: list[Any] = [instrument_id]
        if currency is not None:
            sql += " AND currency=?"
            parameters.append(currency)
        if excluding_id is not None:
            sql += " AND id<>?"
            parameters.append(excluding_id)
        sql += " ORDER BY trade_time, id"
        balances: dict[tuple[str, str], Decimal] = {}
        for row in connection.execute(sql, parameters).fetchall():
            direction, action = row["direction"], row["action"]
            quantity = Decimal(row["quantity_decimal"] or str(row["quantity"]))
            if direction not in {"LONG", "SHORT"} or action not in {"OPEN", "CLOSE"}:
                raise ValueError("Unsupported position operation")
            key = row["currency"], direction
            balance = balances.get(key, Decimal(0))
            if action == "OPEN":
                balances[key] = balance + quantity
                continue
            if balance <= HOLDING_QUANTITY_TOLERANCE or quantity > balance + HOLDING_QUANTITY_TOLERANCE:
                raise ValueError(f"Close quantity {quantity} exceeds the open {direction.title()} position size {balance}")
            remaining = balance - quantity
            balances[key] = remaining if remaining > HOLDING_QUANTITY_TOLERANCE else Decimal(0)

    def get_transaction_by_idempotency_key(self, key: str) -> dict[str, Any] | None:
        if not key:
            return None
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM holding_transactions WHERE idempotency_key=?", (key,)
            ).fetchone()
        return dict(row) if row else None

    def add_transaction(self, transaction: HoldingTransaction) -> dict[str, Any]:
        row, _ = self.add_transaction_once(transaction)
        return row

    def transaction_outcome(self, key: str, *, cancel: bool = False) -> tuple[str, int | None]:
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE" if cancel else "BEGIN")
            row = connection.execute(
                "SELECT id FROM holding_transactions WHERE idempotency_key=?", (key,),
            ).fetchone()
            if row is not None:
                return "confirmed", int(row["id"])
            if cancel:
                connection.execute(
                    "INSERT OR IGNORE INTO cancelled_transaction_requests VALUES (?)", (key,),
                )
                return "cancelled", None
            cancelled = connection.execute(
                "SELECT 1 FROM cancelled_transaction_requests WHERE idempotency_key=?", (key,),
            ).fetchone()
            return ("cancelled" if cancelled else "uncertain"), None

    def ledger_snapshot(self) -> tuple[int, Ledger, list[dict[str, Any]]]:
        """Read revision and rows from one WAL snapshot, sharing one FIFO replay."""
        with self._ledger_lock:
            with closing(self.connect()) as connection:
                connection.execute("BEGIN")
                revision = connection.execute("SELECT revision FROM portfolio_revision").fetchone()[0]
                if self._ledger_cache is not None and self._ledger_cache[0] == revision:
                    return self._ledger_cache
                rows = [dict(row) for row in connection.execute(
                    "SELECT * FROM holding_transactions ORDER BY trade_time, id"
                )]
            self._ledger_cache = revision, build_ledger(rows), rows
            return self._ledger_cache

    def portfolio_revision(self) -> int:
        with closing(self.connect()) as connection:
            return connection.execute("SELECT revision FROM portfolio_revision").fetchone()[0]

    def add_transaction_once(
        self, transaction: HoldingTransaction, *, request_fingerprint: str = "",
        expected_revision: int | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Insert one ledger row, returning ``(row, was_duplicate)``.

        The idempotency key is enforced by a unique index. A retried request
        returns the original row instead of recording a second transaction.
        """
        instrument = canonical_instrument(
            transaction.symbol, transaction.market, exchange=transaction.exchange,
            name=transaction.name, currency=transaction.currency,
            asset_type=transaction.asset_type, provider=transaction.provider,
            provider_symbol=transaction.provider_symbol,
        )
        if transaction.instrument_id and transaction.instrument_id != instrument.instrument_id:
            raise ValueError("instrument_id does not match symbol, market and exchange")
        currency = transaction.currency.strip().upper()
        with self.connect() as connection:
            self._upsert_instrument(connection, instrument)
            if transaction.idempotency_key:
                existing = connection.execute(
                    "SELECT * FROM holding_transactions WHERE idempotency_key=?",
                    (transaction.idempotency_key,),
                ).fetchone()
                if existing:
                    return dict(existing), True
                if connection.execute(
                    "SELECT 1 FROM cancelled_transaction_requests WHERE idempotency_key=?",
                    (transaction.idempotency_key,),
                ).fetchone():
                    raise TransactionCancelled("This transaction submission was cancelled.")
            if expected_revision is not None and expected_revision != connection.execute(
                "SELECT revision FROM portfolio_revision"
            ).fetchone()[0]:
                raise LedgerRevisionChanged("Portfolio changed. Review the updated preview.")
            if currency != instrument.currency:
                raise ValueError(
                    f"Currency {currency} does not match instrument currency {instrument.currency}"
                )

            quantity_exact = _canonical_decimal(transaction.quantity)
            price_exact = _canonical_decimal(transaction.price)
            fees_exact = _canonical_decimal(transaction.fees)
            product = Decimal(quantity_exact) * Decimal(price_exact)
            amount_exact = (
                _canonical_decimal(transaction.amount)
                if transaction.amount is not None and transaction.amount > 0
                else _canonical_decimal(product)
            )
            actual_amount_exact = (
                _canonical_decimal(transaction.actual_amount)
                if transaction.actual_amount is not None and transaction.actual_amount > 0
                else _canonical_decimal(product)
            )
            amount = float(Decimal(amount_exact))
            actual_amount = float(Decimal(actual_amount_exact))
            side = transaction.side
            direction, action = POSITION_OPERATIONS[side]
            legacy_side = "BUY" if side in {"BUY", "BUY_TO_COVER"} else "SELL"
            exact_values = {
                "quantity": quantity_exact,
                "price": price_exact,
                "fees": fees_exact,
                "amount": amount_exact,
                "actual_amount": actual_amount_exact,
            }
            columns = (
                "symbol, market, side, intent, direction, action, quantity, price, trade_time, currency, fees, notes, "
                "instrument_id, instrument_name, exchange, asset_type, provider, provider_symbol, "
                "amount, actual_amount, quantity_decimal, price_decimal, fees_decimal, "
                "amount_decimal, actual_amount_decimal, quote_provider, quote_time, quote_type, "
                "quote_status, quote_currency, idempotency_key, request_fingerprint, fees_usd, "
                "fee_fx_rate, fee_fx_pair, fee_fx_provider, fee_fx_quote_time, fee_fx_status, "
                "realised_pnl_usd, realised_fx_rate, realised_fx_pair, realised_fx_provider, "
                "realised_fx_quote_time, realised_fx_status"
            )
            values = (
                instrument.symbol, instrument.market, legacy_side, side, direction, action,
                float(transaction.quantity), float(transaction.price), transaction.trade_time.isoformat(),
                instrument.currency, float(transaction.fees), transaction.notes,
                instrument.instrument_id, instrument.name, instrument.exchange,
                instrument.asset_type, instrument.provider, instrument.provider_symbol,
                amount, actual_amount,
                exact_values["quantity"], exact_values["price"], exact_values["fees"],
                exact_values["amount"], exact_values["actual_amount"],
                transaction.quote_provider or "",
                transaction.quote_time.isoformat() if transaction.quote_time else None,
                transaction.quote_type or "", transaction.quote_status or "",
                transaction.quote_currency or "", transaction.idempotency_key or "", request_fingerprint,
                transaction.fees_usd, transaction.fee_fx_rate, transaction.fee_fx_pair,
                transaction.fee_fx_provider,
                transaction.fee_fx_quote_time.isoformat() if transaction.fee_fx_quote_time else None,
                transaction.fee_fx_status, transaction.realised_pnl_usd, transaction.realised_fx_rate,
                transaction.realised_fx_pair, transaction.realised_fx_provider,
                transaction.realised_fx_quote_time.isoformat() if transaction.realised_fx_quote_time else None,
                transaction.realised_fx_status,
            )
            cursor = connection.execute(
                f"INSERT INTO holding_transactions ({columns}) VALUES ({','.join('?' for _ in values)})",
                values,
            )
            row = connection.execute(
                "SELECT * FROM holding_transactions WHERE id=?", (cursor.lastrowid,)
            ).fetchone()
            self._validate_instrument_ledger(connection, instrument.instrument_id)
        return dict(row), False

    def list_transactions(self, instrument_id: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM holding_transactions"
        parameters: list[Any] = []
        if instrument_id:
            sql += " WHERE instrument_id=?"
            parameters.append(instrument_id)
        sql += " ORDER BY trade_time, id"
        with self.connect() as connection:
            rows = connection.execute(sql, parameters).fetchall()
        return [dict(row) for row in rows]

    def get_transaction(self, transaction_id: int) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM holding_transactions WHERE id=?", (transaction_id,)
            ).fetchone()
        return dict(row) if row else None

    def delete_transaction(self, transaction_id: int) -> dict[str, Any]:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM holding_transactions WHERE id=?", (transaction_id,)
            ).fetchone()
            if not row:
                raise KeyError(f"Transaction {transaction_id} was not found")
            instrument_id = row["instrument_id"] or instrument_id_for(
                row["symbol"], row["market"], row["exchange"] or "NSE"
            )
            connection.execute("DELETE FROM holding_transactions WHERE id=?", (transaction_id,))
            # Replay all remaining rows for this instrument. A deletion that would
            # create a historical oversell raises; the connection context manager
            # then rolls the deletion back.
            self._validate_instrument_ledger(connection, instrument_id)
        return dict(row)

    # ------------------------------------------------------------------
    # Quote snapshots
    # ------------------------------------------------------------------
    @staticmethod
    def _timestamp_value(value: str | None) -> datetime | None:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            return parsed.astimezone(UTC)
        except (ValueError, OverflowError):
            return None

    def save_quote_snapshot(self, instrument_id: str, quote: dict[str, Any]) -> None:
        quote_time = quote.get("quote_time")
        retrieved_at = quote.get("retrieved_at") or _utc_now_iso()
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT quote_time FROM quote_snapshots WHERE instrument_id=?", (instrument_id,)
            ).fetchone()
            if existing:
                old = self._timestamp_value(existing["quote_time"])
                new = self._timestamp_value(quote_time)
                if old and (new is None or new < old):
                    return
            connection.execute(
                """INSERT INTO quote_snapshots(instrument_id, quote_json, quote_time, retrieved_at)
                   VALUES(?,?,?,?)
                   ON CONFLICT(instrument_id) DO UPDATE SET
                     quote_json=excluded.quote_json,
                     quote_time=excluded.quote_time,
                     retrieved_at=excluded.retrieved_at""",
                (instrument_id, json.dumps(quote, default=str), quote_time, retrieved_at),
            )

    def get_quote_snapshot(self, instrument_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM quote_snapshots WHERE instrument_id=?", (instrument_id,)
            ).fetchone()
        if not row:
            return None
        try:
            quote = json.loads(row["quote_json"])
        except (TypeError, ValueError):
            return None
        quote.setdefault("quote_time", row["quote_time"])
        quote.setdefault("retrieved_at", row["retrieved_at"])
        return quote

