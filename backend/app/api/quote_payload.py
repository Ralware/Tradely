from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from app.services.quotes import (
    EQUITY_STALE_HOURS,
    LIVE_VALUATION_SECONDS,
    live_quote_price,
    observation_time,
    valuation_quote_price,
)


def _quote_payload(
    instrument: dict[str, Any], quote: dict[str, Any], max_age: int = 30,
    *, now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    observed = observation_time(quote)
    transaction_age = min(max(1, max_age), LIVE_VALUATION_SECONDS)
    _, reason = live_quote_price(quote, instrument, now=now, max_age_seconds=transaction_age)
    _, valuation_reason = valuation_quote_price(quote, instrument, now=now)
    valuation_age = timedelta(hours=EQUITY_STALE_HOURS) if quote.get("provider") == "Yahoo Finance" else timedelta(seconds=LIVE_VALUATION_SECONDS)
    return {
        **quote,
        "price_type": "last",
        "valuation_eligible": valuation_reason is None,
        "transaction_eligible": reason is None,
        "valuation_expires_at": (observed + valuation_age).isoformat() if observed else None,
        "transaction_expires_at": (observed + timedelta(seconds=transaction_age)).isoformat() if observed else None,
        "valuation_unavailable_reason": valuation_reason,
        "transaction_unavailable_reason": reason,
        "instrument_id": quote.get("instrument_id") or instrument.get("instrument_id"),
        "symbol": quote.get("symbol") or instrument.get("symbol"),
        "name": instrument.get("name") or quote.get("name"),
        "market": quote.get("market") or instrument.get("market"),
        "exchange": quote.get("exchange") or instrument.get("exchange"),
        "currency": quote.get("currency") or instrument.get("currency"),
        "asset_type": quote.get("asset_type") or instrument.get("asset_type"),
        "provider": quote.get("provider") or instrument.get("provider"),
        "provider_symbol": quote.get("provider_symbol") or instrument.get("provider_symbol"),
    }
