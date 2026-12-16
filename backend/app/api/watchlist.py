from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app.api.shared import (
    _clean_symbol,
)
from app.core.models import (
    WatchlistItem,
)

router = APIRouter()

@router.get("/watchlist")
def get_watchlist(request: Request) -> dict[str, Any]:
    return {"items": request.app.state.db.get_watchlist()}


@router.post("/watchlist")
def add_watchlist(request: Request, item: WatchlistItem) -> dict[str, Any]:
    try:
        saved = request.app.state.db.add_watchlist(item)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={"watchlist_saved": False, "prefetch_registration": "not_attempted", "error": str(exc)},
        ) from exc
    try:
        registration = request.app.state.analytics_precompute.register_watchlist_instrument(
            str(saved["instrument_id"])
        )
    except Exception as exc:
        # Membership remains durable; retrying this idempotent POST or startup
        # reconciliation will register its missing work.
        raise HTTPException(
            status_code=503,
            detail={"watchlist_saved": True, "prefetch_registration": "failed", "error": str(exc)},
        ) from exc
    return {**saved, "prefetch_registration": registration}


@router.delete("/watchlist/instruments/{instrument_id}")
def delete_watchlist_instrument(request: Request, instrument_id: str) -> dict[str, Any]:
    removed = request.app.state.db.remove_watchlist_instrument(instrument_id)
    if removed:
        request.app.state.analytics_precompute.cancel_watchlist_jobs(instrument_id)
    return {"removed": removed}


@router.delete("/watchlist/{market}/{symbol}")
def delete_watchlist(request: Request, market: str, symbol: str, exchange: str | None = None) -> dict[str, Any]:
    target_symbol = _clean_symbol(symbol)
    target_exchange = (exchange or "").upper()
    identity = next((item.get("instrument_id") for item in request.app.state.db.get_watchlist()
                     if item.get("symbol") == target_symbol and item.get("market") == market
                     and (item.get("exchange") or "").upper() == target_exchange), None)
    removed = request.app.state.db.remove_watchlist(target_symbol, market, exchange)
    if removed and identity:
        request.app.state.analytics_precompute.cancel_watchlist_jobs(str(identity))
    return {"removed": removed}
