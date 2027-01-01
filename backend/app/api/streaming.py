from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.api.quote_payload import _quote_payload

router = APIRouter()

def _instrument_for_quote(
    request: Request,
    *,
    instrument_id: str | None,
    symbol: str | None,
    market: str,
    exchange: str | None,
) -> dict[str, Any]:
    if instrument_id:
        instrument = request.app.state.db.instrument_for_id(instrument_id)
        if instrument is None:
            raise HTTPException(status_code=404, detail=f"Unknown instrument {instrument_id}")
        return instrument
    if not symbol:
        raise HTTPException(status_code=422, detail="Provide instrument_id or symbol")
    try:
        return request.app.state.db.resolve_instrument(
            symbol, market, exchange=exchange
        ).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/market/quotes")
def market_quotes(
    request: Request,
    instrument_id: list[str] = Query(default=[]),
    watchlist: bool = False,
    force: bool = False,
    symbol: str | None = None,
    market: str = Query("india", pattern="^(india|global|crypto)$"),
    exchange: str | None = None,
) -> dict[str, Any]:
    """Latest quotes, deduplicated and routed through one shared service."""
    instruments = _stream_instruments(request, instrument_id, watchlist)
    if symbol:
        instruments.append(_instrument_for_quote(
            request, instrument_id=None, symbol=symbol, market=market, exchange=exchange
        ))

    if not instruments:
        return {"quotes": [], "as_of": datetime.now(UTC).isoformat()}

    quotes = request.app.state.quote_service.quotes_for(instruments, force=force)
    return {
        "quotes": [_quote_payload(instrument, quote, request.app.state.settings.portfolio_execution_max_quote_age_seconds)
                   for instrument, quote in zip(instruments, quotes)],
        "as_of": datetime.now(UTC).isoformat(),
    }


def _stream_instruments(request: Request, instrument_ids: list[str], watchlist: bool) -> list[dict[str, Any]]:
    instruments: list[dict[str, Any]] = []
    if watchlist:
        instruments.extend(request.app.state.db.get_watchlist())
    seen = {str(item.get("instrument_id")) for item in instruments}
    for value in instrument_ids:
        if not value or value in seen:
            continue
        instrument = request.app.state.db.instrument_for_id(value)
        if instrument is not None:
            instruments.append(instrument)
            seen.add(value)
    return instruments


@router.get("/market/quotes/stream")
async def quote_stream(
    request: Request,
    instrument_id: list[str] = Query(default=[]),
    watchlist: bool = False,
    live: list[str] = Query(default=[]),
) -> StreamingResponse:
    """Stream persistent provider observations for active portfolio instruments."""
    instruments = _stream_instruments(request, instrument_id[:256], watchlist)[:256]
    quote_service = request.app.state.quote_service
    settings = request.app.state.settings
    interval = max(1.0, float(settings.quote_stream_interval_seconds))
    async def events() -> AsyncIterator[str]:
        updates: asyncio.Queue[tuple[dict[str, Any], dict[str, Any]] | None] = asyncio.Queue(maxsize=300)

        async def snapshots() -> None:
            sequence = quote_service.update_sequence()
            while True:
                try:
                    quotes = await asyncio.to_thread(quote_service.quotes_for, instruments, active=True)
                    for instrument, quote in zip(instruments, quotes):
                        await updates.put((instrument, quote))
                except Exception as exc:
                    logging.getLogger(__name__).warning("Quote snapshot failed (%s)", type(exc).__name__)
                await updates.put(None)
                sequence = await asyncio.to_thread(quote_service.wait_for_update, sequence, interval)
                # Collapse bursts of trades while keeping a fast quote update for the browser.
                await asyncio.sleep(min(0.25, interval))

        tasks = [asyncio.create_task(snapshots())]
        last_payload: dict[str, dict[str, Any]] = {}
        try:
            yield "retry: 5000\n\n"
            while not await request.is_disconnected():
                item = await updates.get()
                if item is None:
                    yield ": keep-alive\n\n"
                    continue
                instrument, quote = item
                payload = _quote_payload(instrument, quote, settings.portfolio_execution_max_quote_age_seconds)
                fingerprint = {key: value for key, value in payload.items() if key != "age_seconds"}
                key = payload["instrument_id"]
                if last_payload.get(key) != fingerprint:
                    last_payload[key] = fingerprint
                    yield f"event: quote\ndata: {json.dumps(payload, default=str)}\n\n"
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    headers = {
        "Cache-Control": "no-cache, no-transform",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(events(), media_type="text/event-stream", headers=headers)
