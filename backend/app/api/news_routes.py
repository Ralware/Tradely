from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.instruments.resolver import (
    AmbiguousInstrumentError,
    InstrumentNotFoundError,
    InstrumentUnavailableError,
)
from app.providers.yahoo_news import YahooNewsError

router = APIRouter(prefix="/api/news", tags=["news"])


def _service(request: Request) -> Any:
    return request.app.state.news_service


def _resolve(service: Any, *, symbol: str | None = None, instrument_id: str | None = None) -> dict[str, Any]:
    try:
        return service.resolve_instrument(symbol, instrument_id=instrument_id)
    except YahooNewsError as exc:
        raise HTTPException(status_code=502, detail="Listing search is temporarily unavailable") from exc
    except AmbiguousInstrumentError as exc:
        raise HTTPException(status_code=409, detail={"message": str(exc), "candidates": exc.candidates}) from exc
    except InstrumentNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InstrumentUnavailableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _date_bound(value: str | None, *, end_of_day: bool = False) -> str | None:
    if not value:
        return None
    try:
        if len(value) == 10:
            parsed_date = date.fromisoformat(value)
            parsed = datetime.combine(parsed_date, time.max if end_of_day else time.min, tzinfo=UTC)
        else:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            parsed = parsed.astimezone(UTC)
        return parsed.isoformat()
    except (ValueError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail="Date filters must be ISO dates or timestamps") from exc


def _filters(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    date_from: str | None = Query(None, max_length=40),
    date_to: str | None = Query(None, max_length=40),
    q: str | None = Query(None, max_length=120),
    publisher: str | None = Query(None, max_length=160),
    category: str | None = Query(None, max_length=80),
    sentiment: str | None = Query(None, pattern="^(bullish|bearish|mixed|neutral|unclassified)$"),
    geography: str | None = Query(None, max_length=80),
    sort: str = Query("relevance", pattern="^(newest|relevance|importance)$"),
) -> dict:
    start, end = _date_bound(date_from), _date_bound(date_to, end_of_day=True)
    if start and end and start > end:
        raise HTTPException(status_code=422, detail="Start date must precede end date")
    return dict(page=page, page_size=page_size, query=q.strip() if q else None, date_from=start, date_to=end,
                category=category, publisher=publisher, sentiment=sentiment, sort=sort, geography=geography)


@router.get("")
def general_news(
    request: Request,
    symbol: str | None = Query(None, max_length=120),
    instrument_id: str | None = Query(None, max_length=120),
    scope: str = Query("watchlist", pattern="^(all|general|technology|watchlist|world|politics|geopolitics|conflict|economics|finance|market|crypto|equity|forex|commodity|index|etf)$"),
    filters: dict = Depends(_filters),
) -> dict:
    service = _service(request)
    if symbol or instrument_id:
        return service.symbol_feed(_resolve(service, symbol=symbol, instrument_id=instrument_id), **filters)
    return service.general_feed(scope=scope, **filters)


@router.get("/search")
def search_news_instruments(
    request: Request,
    q: str = Query(..., min_length=1, max_length=120),
) -> dict[str, Any]:
    try:
        return _service(request).search_instruments(q)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except YahooNewsError as exc:
        raise HTTPException(status_code=502, detail="Yahoo Finance instrument search is temporarily unavailable") from exc


@router.get("/status")
def news_status(
    request: Request,
    instrument_id: str | None = Query(None, max_length=120),
) -> dict[str, Any]:
    instrument = _resolve(_service(request), instrument_id=instrument_id) if instrument_id else None
    return _service(request).refresh_status(instrument)


@router.post("/{symbol}/refresh")
def refresh_news(
    request: Request,
    symbol: str,
    instrument_id: str | None = Query(None, max_length=120),
) -> dict[str, Any]:
    service = _service(request)
    instrument = _resolve(service, symbol=symbol, instrument_id=instrument_id)
    queued = service.request_refresh(instrument)
    return {
        "status": "queued" if queued else "already_fresh_or_rate_limited",
        "symbol": instrument.get("symbol"),
        "instrument_id": instrument.get("instrument_id"),
        "message": "News refresh queued in the background." if queued else "A refresh is already running, recently attempted, or the cache is fresh.",
    }


@router.get("/{symbol}")
def symbol_news(
    request: Request,
    symbol: str,
    instrument_id: str | None = Query(None, max_length=120),
    filters: dict = Depends(_filters),
) -> dict:
    service = _service(request)
    if "page_size" not in request.query_params:
        filters["page_size"] = 10
    return service.symbol_feed(_resolve(service, symbol=symbol, instrument_id=instrument_id), **filters)
