from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.api.shared import (
    _clean_symbol,
    _market_target,
)

router = APIRouter()


@router.get("/instruments/{symbol}/news")
def instrument_news(
    request: Request,
    symbol: str | None = None,
    instrument_id: str | None = None,
    market: str | None = Query(None, pattern="^(india|global|crypto)$"),
    company_name: str | None = None,
    limit: int = Query(20, ge=1, le=50),
) -> dict[str, Any]:
    resolver = request.app.state.instrument_resolver
    instrument: dict[str, Any] | None = None
    if instrument_id or market is None:
        instrument = _market_target(
            request, symbol=symbol, instrument_id=instrument_id, market=market, exchange=None
        )
    elif symbol:
        legacy = resolver.resolve(symbol, market=market)
        if legacy.get("status") == "resolved":
            instrument = legacy.get("instrument")
    if instrument is not None:
        symbol = str(instrument["symbol"])
        market = str(instrument["market"])
        if not company_name and instrument.get("asset_type") == "equity":
            company_name = str(instrument.get("name") or "") or None
    elif symbol:
        symbol = _clean_symbol(symbol)
    else:
        raise HTTPException(status_code=404, detail="No Supported Instrument Found")
    if instrument is None:
        try:
            instrument = request.app.state.news_service.resolve_instrument(symbol)
        except Exception as exc:
            raise HTTPException(status_code=404, detail="No Supported Instrument Found") from exc
    feed = request.app.state.news_service.symbol_feed(instrument, page=1, page_size=limit)
    return {
        "symbol": instrument["symbol"], "market": instrument["market"], "instrument": instrument,
        "items": feed["items"], "count": len(feed["items"]),
        "providers": {"Yahoo Finance": feed["provider_status"]},
        "requested_limit": limit,
        "stale": feed["stale"],
        "last_updated": feed["last_successful_refresh"],
        "note": "News is sourced only from Yahoo Finance. An empty feed may reflect Yahoo Finance coverage or an unavailable refresh.",
    }
