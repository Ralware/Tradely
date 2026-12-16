from __future__ import annotations

import json
import sqlite3
from abc import ABC, abstractmethod
from contextlib import closing
from datetime import UTC, datetime
from typing import Any


class QuoteRepository(ABC):
    @abstractmethod
    def connect(self) -> sqlite3.Connection: ...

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
        retrieved_at = quote.get("retrieved_at") or datetime.now(UTC).isoformat()
        with closing(self.connect()) as connection, connection:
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
        with closing(self.connect()) as connection, connection:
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
