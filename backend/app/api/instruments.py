from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

router = APIRouter()

@router.get("/instruments/search")
def search_instruments(
    request: Request,
    q: str = Query(..., min_length=1),
    market: str | None = Query(None, pattern="^(india|global|crypto)$"),
    limit: int = Query(20, ge=1, le=50),
) -> dict[str, Any]:
    payload = request.app.state.instrument_resolver.search(q, limit=limit, market=market)
    payload["items"] = payload.get("candidates", [])
    return payload


@router.get("/instruments/resolve")
def resolve_instrument(
    request: Request,
    query: str | None = None,
    symbol: str | None = None,
    instrument_id: str | None = None,
    market: str | None = Query(None, pattern="^(india|global|crypto)$"),
    exchange: str | None = None,
) -> dict[str, Any]:
    """Resolve any ticker, company name or pair to one canonical instrument.

    New clients send ``query`` (or ``instrument_id``) only. Legacy callers may
    still send ``symbol`` plus an explicit market and exchange; that path is
    validated but never broadens the search to another exchange.
    """
    value = (query or symbol or instrument_id or "").strip()
    if not value:
        raise HTTPException(status_code=422, detail="Provide query, symbol or instrument_id")
    # Legacy contract: symbol + explicit market keeps exact validation semantics
    # (for example a bare crypto pair without a quote asset is rejected).
    if symbol and market and not query and not instrument_id:
        try:
            instrument = request.app.state.db.resolve_instrument(
                symbol, market, exchange=exchange
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        stored = request.app.state.instrument_resolver.get(instrument.instrument_id)
        payload = {
            "query": symbol,
            "normalized": symbol.strip().upper(),
            "status": "resolved",
            "message": None,
            "instrument": stored or instrument.model_dump(mode="json"),
            "candidates": [],
            "count": 1,
            "recognized": None,
            "resolved": True,
            "items": [],
        }
        return payload
    payload = request.app.state.instrument_resolver.resolve(
        value,
        instrument_id=instrument_id,
        market=market,
        exchange=exchange,
        allow_legacy=market is not None,
    )
    payload["resolved"] = payload.get("status") == "resolved"
    payload["items"] = payload.get("candidates", [])
    return payload


@router.get("/instruments/{instrument_id}")
def get_instrument(request: Request, instrument_id: str) -> dict[str, Any]:
    instrument = request.app.state.instrument_resolver.get(instrument_id)
    if instrument is None:
        raise HTTPException(status_code=404, detail=f"Unknown instrument {instrument_id}")
    return instrument
