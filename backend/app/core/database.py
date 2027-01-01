from __future__ import annotations

import json
import sqlite3
import tempfile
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
    provider_for,
    provider_symbol_for,
)
from app.core.models import (
    HOLDING_QUANTITY_TOLERANCE,
    POSITION_OPERATIONS,
    HoldingTransaction,
)
from app.repositories.instruments import InstrumentRepository
from app.repositories.news import NewsRepository, _timestamp_microseconds
from app.repositories.news_events import EVENT_SCHEMA
from app.repositories.quotes import QuoteRepository
from app.services.portfolio import Ledger, build_ledger

SCHEMA_VERSION = 18
# Persisted accounting values are duplicated as canonical decimal strings. The
# original REAL columns remain in place for backwards compatibility, but every
# new read/write of quantity, price, fees and notional uses the exact text form.
_DECIMAL_COLUMNS = ("quantity", "price", "fees", "amount", "actual_amount")


def _required_decimal(value: Decimal) -> str:
    text = _canonical_decimal(value)
    if text is None:
        raise ValueError("Expected a finite transaction decimal")
    return text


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


class Database(InstrumentRepository, NewsRepository, QuoteRepository):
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
            _execute_schema_sql(connection, EVENT_SCHEMA)
            self._add_column(connection, "event_instruments", "retired", "REAL")
            self._add_column(connection, "news_article_symbols", "event_indexed", "INTEGER NOT NULL DEFAULT 0")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_news_unindexed ON news_article_symbols(event_indexed) WHERE event_indexed=0")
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
        backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        prefix = f"{self.file_path.stem}-v{previous_version}-{stamp}-"
        with tempfile.NamedTemporaryFile(dir=backup_dir, prefix=prefix, suffix=".tmp", delete=False) as temp:
            path = Path(temp.name)
        target = path.with_suffix(".sqlite3")
        try:
            with closing(self.connect()) as source, closing(sqlite3.connect(path)) as destination:
                source.backup(destination)
                if destination.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise sqlite3.DatabaseError("Pre-migration backup failed integrity check")
            path.replace(target)
            return target
        finally:
            path.unlink(missing_ok=True)

    def latest_backup(self) -> Path | None:
        backup_dir = self.file_path.parent / "backups"
        if not backup_dir.is_dir():
            return None
        backups = sorted(backup_dir.glob(f"{self.file_path.stem}-*.sqlite3"), key=lambda path: path.stat().st_mtime_ns)
        return backups[-1] if backups else None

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
            values = [text for column in _DECIMAL_COLUMNS
                      if (text := _canonical_decimal(row.get(column))) is not None]
            if len(values) != len(_DECIMAL_COLUMNS):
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
                    values[index] = _required_decimal(expected)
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
        self._add_column(connection, "news_article_symbols", "analysis_json", "TEXT")
        self._add_column(connection, "news_symbol_cache", "providers_json", "TEXT")
        self._add_column(connection, "news_symbol_cache", "identity_json", "TEXT")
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
        with closing(self.connect()) as connection, connection:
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
                rows = self._transaction_rows(connection)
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
        with closing(self.connect()) as connection, connection:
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

            quantity_exact = _required_decimal(transaction.quantity)
            price_exact = _required_decimal(transaction.price)
            fees_exact = _required_decimal(transaction.fees)
            product = Decimal(quantity_exact) * Decimal(price_exact)
            amount_exact = (
                _required_decimal(transaction.amount)
                if transaction.amount is not None and transaction.amount > 0
                else _required_decimal(product)
            )
            actual_amount_exact = (
                _required_decimal(transaction.actual_amount)
                if transaction.actual_amount is not None and transaction.actual_amount > 0
                else _required_decimal(product)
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
        with closing(self.connect()) as connection, connection:
            return self._transaction_rows(connection, instrument_id)

    @staticmethod
    def _transaction_rows(
        connection: sqlite3.Connection, instrument_id: str | None = None
    ) -> list[dict[str, Any]]:
        """Keep FIFO ordering on the caller's connection, including WAL snapshot reads."""
        sql = "SELECT * FROM holding_transactions"
        parameters: list[Any] = []
        if instrument_id:
            sql += " WHERE instrument_id=?"
            parameters.append(instrument_id)
        sql += " ORDER BY trade_time, id"
        return [dict(row) for row in connection.execute(sql, parameters)]

    def get_transaction(self, transaction_id: int) -> dict[str, Any] | None:
        with closing(self.connect()) as connection, connection:
            row = connection.execute(
                "SELECT * FROM holding_transactions WHERE id=?", (transaction_id,)
            ).fetchone()
        return dict(row) if row else None

    def delete_transaction(self, transaction_id: int) -> dict[str, Any]:
        with closing(self.connect()) as connection, connection:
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
