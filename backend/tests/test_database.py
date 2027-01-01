import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from app.core.database import Database
from app.core.models import HoldingTransaction, WatchlistItem


def test_schema_v17_migration_adds_event_instrument_retirement(tmp_path):
    path = tmp_path / "schema-v17.sqlite3"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(
            """CREATE TABLE event_instruments(
                   event_id TEXT, instrument_id TEXT, published REAL, due REAL,
                   attempted REAL, failures INTEGER DEFAULT 0,
                   status TEXT DEFAULT 'pending', benchmark TEXT, config TEXT,
                   PRIMARY KEY(event_id,instrument_id))"""
        )
        connection.execute("PRAGMA user_version = 17")
        connection.commit()

    Database(path).initialize()

    with closing(sqlite3.connect(path)) as connection:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(event_instruments)")
        }
        assert "retired" in columns
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 18


def test_watchlist_round_trip(tmp_path):
    db = Database(tmp_path / "test.sqlite3")
    item = db.add_watchlist(WatchlistItem(symbol="RELIANCE", market="india", exchange="NSE"))
    assert item["symbol"] == "RELIANCE"
    assert len(db.get_watchlist()) == 1
    assert db.remove_watchlist("RELIANCE", "india", "NSE") is True
    assert db.get_watchlist() == []


def test_actual_holdings_ledger_prevents_overselling(tmp_path):
    db = Database(tmp_path / "test.sqlite3")
    db.add_transaction(HoldingTransaction(
        symbol="ABC", market="global", side="BUY", quantity=10, price=100,
        trade_time=datetime(2026, 1, 1, tzinfo=UTC), currency="USD", fees=1,
    ))
    with pytest.raises(ValueError, match="exceeds the open Long position"):
        db.add_transaction(HoldingTransaction(
            symbol="ABC", market="global", side="SELL", quantity=11, price=110,
            trade_time=datetime(2026, 1, 2, tzinfo=UTC), currency="USD", fees=1,
        ))


def test_sell_cannot_use_future_or_different_currency_buys(tmp_path):
    db = Database(tmp_path / "test.sqlite3")
    db.add_transaction(HoldingTransaction(
        symbol="ABC", market="global", side="BUY", quantity=10, price=100,
        trade_time=datetime(2026, 2, 1, tzinfo=UTC), currency="USD",
    ))
    with pytest.raises(ValueError, match="exceeds the open Long position"):
        db.add_transaction(HoldingTransaction(
            symbol="ABC", market="global", side="SELL", quantity=1, price=100,
            trade_time=datetime(2026, 1, 1, tzinfo=UTC), currency="USD",
        ))
    with pytest.raises(ValueError, match="exceeds the open Long position"):
        db.add_transaction(HoldingTransaction(
            symbol="ABC", market="global", side="SELL", quantity=1, price=100,
            trade_time=datetime(2026, 2, 2, tzinfo=UTC), currency="INR",
        ))


def test_short_ledger_rejects_overclose_and_allows_an_independent_long(tmp_path):
    db = Database(tmp_path / "short-ledger.sqlite3")
    db.add_transaction(HoldingTransaction(
        symbol="ABC", market="global", side="SELL_SHORT", quantity=5, price=100,
        trade_time=datetime(2026, 1, 1, tzinfo=UTC), currency="USD",
    ))
    assert db.available_short_quantity(
        "global:NASDAQ:ABC", "USD", datetime(2026, 1, 2, tzinfo=UTC),
    ) == 5
    with pytest.raises(ValueError, match="exceeds the open Short position"):
        db.add_transaction(HoldingTransaction(
            symbol="ABC", market="global", side="BUY_TO_COVER", quantity=6, price=90,
            trade_time=datetime(2026, 1, 2, tzinfo=UTC), currency="USD",
        ))
    db.add_transaction(HoldingTransaction(
        symbol="ABC", market="global", side="BUY_TO_COVER", quantity=2, price=90,
        trade_time=datetime(2026, 1, 2, tzinfo=UTC), currency="USD",
    ))
    db.add_transaction(HoldingTransaction(
        symbol="ABC", market="global", side="BUY", quantity=1, price=90,
        trade_time=datetime(2026, 1, 3, tzinfo=UTC), currency="USD",
    ))
    assert db.available_balances("global:NASDAQ:ABC", "USD", datetime(2026, 1, 4, tzinfo=UTC)) == (1, 3)


def test_existing_sqlite_ledger_migrates_additive_intent_without_losing_rows(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE holding_transactions (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               symbol TEXT NOT NULL,
               market TEXT NOT NULL,
               side TEXT NOT NULL CHECK(side IN ('BUY','SELL')),
               quantity REAL NOT NULL,
               price REAL NOT NULL,
               trade_time TEXT NOT NULL,
               currency TEXT NOT NULL,
               fees REAL NOT NULL DEFAULT 0,
               notes TEXT
           )"""
    )
    connection.execute(
        """INSERT INTO holding_transactions
           (symbol,market,side,quantity,price,trade_time,currency,fees)
           VALUES('ABC','global','BUY',2,100,'2026-01-01T00:00:00+00:00','USD',1)"""
    )
    connection.commit()
    connection.close()

    db = Database(path)
    rows = db.list_transactions()
    assert len(rows) == 1
    assert rows[0]["side"] == "BUY"
    assert rows[0]["intent"] == "BUY"
    assert rows[0]["quantity"] == 2
    db.add_transaction(HoldingTransaction(
        symbol="ABC", market="global", side="SELL", quantity=2, price=110,
        trade_time=datetime(2026, 1, 2, tzinfo=UTC), currency="USD",
    ))
    inserted = db.add_transaction(HoldingTransaction(
        symbol="ABC", market="global", side="SELL_SHORT", quantity=1, price=90,
        trade_time=datetime(2026, 1, 3, tzinfo=UTC), currency="USD",
    ))
    assert inserted["side"] == "SELL"
    assert inserted["intent"] == "SELL_SHORT"


def test_v9_fx_migration_preserves_legacy_native_ledger_and_marks_usd_unresolved(tmp_path):
    from app.core.database import SCHEMA_VERSION
    from app.services.portfolio import build_ledger

    path = tmp_path / "schema-v8.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE holding_transactions (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               symbol TEXT NOT NULL,
               market TEXT NOT NULL,
               side TEXT NOT NULL CHECK(side IN ('BUY','SELL')),
               quantity REAL NOT NULL,
               price REAL NOT NULL,
               trade_time TEXT NOT NULL,
               currency TEXT NOT NULL,
               fees REAL NOT NULL DEFAULT 0,
               notes TEXT
           )"""
    )
    connection.executemany(
        """INSERT INTO holding_transactions
           (symbol,market,side,quantity,price,trade_time,currency,fees)
           VALUES('ABC','global',?,?,?,?,?,?)""",
        [
            ("BUY", 2, 100, "2026-01-01T00:00:00+00:00", "USD", 1),
            ("SELL", 1, 110, "2026-01-02T00:00:00+00:00", "USD", 0),
        ],
    )
    connection.execute("PRAGMA user_version = 8")
    connection.commit()
    connection.close()

    db = Database(path)
    rows = db.list_transactions()
    ledger = build_ledger(rows)
    assert len(rows) == 2
    assert ledger.accounts["global:NASDAQ:ABC@LONG@USD"].realised_pnl == 9.5
    assert ledger.transactions[1]["realised_pnl"] == 9.5
    assert all(row["realised_pnl_usd"] is None for row in rows)
    assert all(row["fees_usd"] is None for row in rows)
    assert "realised_fx_quote_time" in rows[0]
    with closing(db.connect()) as migrated, migrated:
        assert migrated.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert SCHEMA_VERSION >= 10
        assert migrated.execute("SELECT COUNT(*) FROM holding_transactions").fetchone()[0] == 2
    backup = db.latest_backup()
    assert backup is not None and backup.exists()


@pytest.mark.parametrize(("opening", "closing"), [("BUY", "SELL"), ("SELL_SHORT", "BUY_TO_COVER")])
def test_subnanounit_oversell_rolls_back_before_fifo_reporting(tmp_path, opening, closing):
    from app.services.portfolio import build_ledger

    db = Database(tmp_path / "fraction.sqlite3")
    fields = dict(symbol="ABC", market="global", price=100, currency="USD",
                  trade_time=datetime(2026, 1, 1, tzinfo=UTC))
    db.add_transaction(HoldingTransaction(**fields, side=opening, quantity=1))
    with pytest.raises(ValueError, match="exceeds the open"):
        db.add_transaction(HoldingTransaction(**fields, side=closing, quantity=1.0000000005))
    db.add_transaction(HoldingTransaction(**fields, side=closing, quantity=1))
    rows = db.list_transactions()
    assert len(rows) == 2
    assert all(not a.is_open for a in build_ledger(rows).accounts.values())


def test_schema_v10_backfills_exact_decimals_without_touching_real_values(tmp_path):
    from app.services.portfolio import build_ledger

    path = tmp_path / "schema-v9.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE holding_transactions (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               symbol TEXT NOT NULL,
               market TEXT NOT NULL,
               side TEXT NOT NULL CHECK(side IN ('BUY','SELL')),
               quantity REAL NOT NULL,
               price REAL NOT NULL,
               trade_time TEXT NOT NULL,
               currency TEXT NOT NULL,
               fees REAL NOT NULL DEFAULT 0,
               notes TEXT
           )"""
    )
    connection.execute(
        """INSERT INTO holding_transactions
           (symbol,market,side,quantity,price,trade_time,currency,fees)
           VALUES('ABC','global','BUY',0.1,0.2,'2026-01-01T00:00:00+00:00','USD',0.3)"""
    )
    connection.execute("PRAGMA user_version = 9")
    connection.commit()
    connection.close()

    db = Database(path)
    row = db.list_transactions()[0]
    assert row["quantity"] == 0.1
    assert row["price"] == 0.2
    assert row["fees"] == 0.3
    assert row["quantity_decimal"] == "0.1"
    assert row["price_decimal"] == "0.2"
    assert row["fees_decimal"] == "0.3"
    assert row["amount_decimal"] == "0.02"
    assert row["actual_amount_decimal"] == "0.02"

    inserted = db.add_transaction(HoldingTransaction(
        symbol="XYZ", market="global", side="BUY", quantity=0.1, price=0.2,
        trade_time=datetime(2026, 1, 2, tzinfo=UTC), currency="USD", fees=0,
    ))
    assert inserted["quantity_decimal"] == "0.1"
    assert inserted["price_decimal"] == "0.2"
    assert inserted["fees_decimal"] == "0"
    assert inserted["amount_decimal"] == "0.02"
    assert inserted["actual_amount_decimal"] == "0.02"
    account = build_ledger(db.list_transactions()).accounts["global:NASDAQ:XYZ@LONG@USD"]
    assert account.cost_basis == Decimal("0.02")
