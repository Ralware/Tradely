from __future__ import annotations

import json
import sqlite3
from abc import ABC, abstractmethod
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from app.core.instruments import (
    canonical_instrument,
    parse_instrument_id,
    provider_for,
    provider_symbol_for,
)
from app.core.models import (
    HOLDING_QUANTITY_TOLERANCE,
    Instrument,
    Market,
    WatchlistItem,
)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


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


class InstrumentRepository(ABC):
    """Catalogue and watchlist operations sharing the database connection factory."""

    @abstractmethod
    def connect(self) -> sqlite3.Connection: ...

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
        with closing(self.connect()) as connection, connection:
            self._upsert_instrument(connection, instrument)
            row = connection.execute(
                "SELECT * FROM instruments WHERE instrument_id=?", (instrument.instrument_id,)
            ).fetchone()
        return dict(row)

    # Instrument catalogue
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
        with closing(self.connect()) as connection, connection:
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
        with closing(self.connect()) as connection, connection:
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
        with closing(self.connect()) as connection, connection:
            row = connection.execute(
                "SELECT COUNT(*) AS count FROM instruments WHERE is_catalogue=1"
            ).fetchone()
        return int(row["count"] if row else 0)

    def list_aliases(self) -> list[dict[str, Any]]:
        with closing(self.connect()) as connection, connection:
            rows = connection.execute(
                "SELECT alias, instrument_id, kind, created_at FROM instrument_aliases"
            ).fetchall()
        return [dict(row) for row in rows]

    def add_alias(self, instrument_id: str, alias: str, kind: str = "alias") -> None:
        with closing(self.connect()) as connection, connection:
            connection.execute(
                """INSERT OR IGNORE INTO instrument_aliases
                   (alias, instrument_id, kind, created_at) VALUES(?,?,?,?)""",
                (alias, instrument_id, kind, _utc_now_iso()),
            )

    def upsert_catalogue_entries(self, entries: list[dict[str, Any]]) -> int:
        """Add provider-refreshed listings without changing catalogue version."""
        now = _utc_now_iso()
        written = 0
        with closing(self.connect()) as connection, connection:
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
        with closing(self.connect()) as connection, connection:
            cursor = connection.execute(
                "UPDATE instruments SET status=?, updated_at=? WHERE instrument_id=?",
                (status, _utc_now_iso(), instrument_id),
            )
        return cursor.rowcount > 0

    def resolve_instrument(
        self,
        symbol: str,
        market: Market,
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
        with closing(self.connect()) as connection, connection:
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
        with closing(self.connect()) as connection, connection:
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
        with closing(self.connect()) as connection, connection:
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

    # Watchlist
    def get_watchlist(self) -> list[dict[str, Any]]:
        with closing(self.connect()) as connection, connection:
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
        with closing(self.connect()) as connection, connection:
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
        with closing(self.connect()) as connection, connection:
            cursor = connection.execute(
                "DELETE FROM watchlist WHERE symbol=? AND market=? AND exchange=?",
                (symbol.upper(), market, (exchange or "").upper()),
            )
        return cursor.rowcount > 0

    def remove_watchlist_instrument(self, instrument_id: str) -> bool:
        with closing(self.connect()) as connection, connection:
            cursor = connection.execute(
                "DELETE FROM watchlist WHERE instrument_id=?", (instrument_id,)
            )
        return cursor.rowcount > 0
