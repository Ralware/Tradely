"""Read consistent, bounded pages from a prepared analytics revision."""
from __future__ import annotations

from typing import Any, Literal

Section = Literal["candles", "indicators"]
_BASE_FIELDS = {"timestamp", "open", "high", "low", "close", "volume"}


def snapshot_page(
    snapshot: dict[str, Any], *, section: Section, offset: int, limit: int, indicators: list[str],
) -> dict[str, Any]:
    rows = snapshot["analysis"]["candles"] if section == "candles" else snapshot["indicator_series"]["series"]
    total = len(rows)
    end = max(0, total - offset)
    start = max(0, end - limit)
    page = rows[start:end]
    if section == "indicators":
        available = set(rows[-1]) - _BASE_FIELDS if rows else set()
        if missing := set(indicators) - available:
            raise ValueError("Unknown indicator fields: " + ", ".join(sorted(missing)))
        columns = ("timestamp", *dict.fromkeys(indicators or sorted(available)))
        page = [{name: row.get(name) for name in columns} for row in page]
    return {
        "snapshot_id": snapshot["snapshot_id"],
        "fingerprint": snapshot["fingerprint"],
        "schema_version": snapshot["schema_version"],
        "interval": snapshot["interval"],
        "section": section,
        "offset": offset,
        "next_offset": offset + len(page) if start else None,
        "total_count": total,
        "rows": page,
    }
