from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.api.news_routes import _resolve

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
    service = request.app.state.news_service
    if market and not instrument_id:
        result = request.app.state.instrument_resolver.resolve(symbol, market=market)
        if result.get("status") != "resolved":
            raise HTTPException(status_code=404, detail="No supported instrument found")
        instrument_id = result["instrument"]["instrument_id"]
    instrument = _resolve(service, symbol=symbol, instrument_id=instrument_id)
    feed = service.symbol_feed(instrument, page=1, page_size=limit)
    return {**feed, "requested_limit": limit, "count": len(feed["items"])}
