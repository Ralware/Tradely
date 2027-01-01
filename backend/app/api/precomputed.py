from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.providers.base import ProviderError
from app.services.analytics_pages import Section, snapshot_page

router = APIRouter()


def _configured_intervals(instrument: dict[str, Any]) -> list[str]:
    """Both stored JSON and hydrated rows must describe a list of interval IDs."""
    values = instrument.get("supported_intervals")
    if isinstance(values, str):
        try:
            values = json.loads(values)
        except ValueError:
            return []
    if not isinstance(values, list):
        return []
    return [value for value in values if isinstance(value, str) and value.strip()]


@router.get("/analytics/precomputed/index")
def precomputed_index(
    request: Request,
    limit: int | None = Query(None, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    """Compact manifest only; never fetches provider data or calculates analytics."""
    return request.app.state.analytics_precompute.manifest(limit=limit, offset=offset)


@router.get("/analytics/on-demand/{instrument_id}/{interval}")
def on_demand_analytics(
    request: Request, instrument_id: str, interval: str,
    refresh_latest: bool = Query(False),
) -> dict[str, Any]:
    """Return valid local analytics or compute and persist one selected timeframe on a miss."""
    instrument = request.app.state.instrument_resolver.get(instrument_id)
    if instrument is None:
        raise HTTPException(status_code=404, detail=f"Unknown instrument {instrument_id}")
    try:
        return request.app.state.analytics_precompute.get_or_compute_snapshot(
            str(instrument["instrument_id"]), interval, refresh_latest=refresh_latest
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/analytics/precomputed/{instrument_id}/{interval}")
def precomputed_snapshot(request: Request, instrument_id: str, interval: str) -> dict[str, Any]:
    if interval == "bundle":
        instrument = request.app.state.db.instrument_for_id(instrument_id)
        if instrument is None:
            raise HTTPException(status_code=404, detail="Unknown instrument")
        configured = _configured_intervals(instrument)
        snapshots = {}
        for timeframe in configured:
            payload = request.app.state.analytics_precompute.get_snapshot(instrument_id, timeframe)
            if payload is not None:
                snapshots[timeframe] = payload
        return {"instrument_id": instrument_id, "snapshots": snapshots}
    payload = request.app.state.analytics_precompute.get_snapshot(instrument_id, interval)
    if payload is None:
        raise HTTPException(status_code=404, detail={"status": "MISSING", "instrument_id": instrument_id, "interval": interval})
    return payload


@router.get("/analytics/precomputed/{instrument_id}/{interval}/page")
def precomputed_snapshot_page(
    request: Request,
    instrument_id: str,
    interval: str,
    section: Section = "candles",
    snapshot_id: str | None = Query(None, pattern=r"^[a-f0-9]{32}$"),
    offset: int = Query(0, ge=0, le=1_000_000),
    limit: int = Query(500, ge=1, le=1_000),
    indicator: list[str] = Query(default=[], max_length=32),
) -> dict[str, Any]:
    """Page backwards through one revision, returning each page chronologically."""
    if offset and snapshot_id is None:
        raise HTTPException(status_code=422, detail="snapshot_id is required for subsequent pages")
    if indicator and section != "indicators":
        raise HTTPException(status_code=422, detail="Indicator selection requires section=indicators")
    if any(not re.fullmatch(r"[A-Za-z0-9_]{1,64}", name) for name in indicator):
        raise HTTPException(status_code=422, detail="Invalid indicator field")
    payload = request.app.state.analytics_precompute.get_snapshot(instrument_id, interval)
    if payload is None:
        raise HTTPException(status_code=404, detail="Prepared analytics snapshot is unavailable")
    if snapshot_id is not None and payload["snapshot_id"] != snapshot_id:
        raise HTTPException(status_code=409, detail="Snapshot revision changed. Restart pagination.")
    try:
        return snapshot_page(payload, section=section, offset=offset, limit=limit, indicators=indicator)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/analytics/precompute/refresh")
def precompute_refresh(request: Request, instrument_id: str, interval: str | None = None) -> dict[str, Any]:
    engine = request.app.state.analytics_precompute
    watchlisted = any(
        item.get("instrument_id") == instrument_id
        for item in request.app.state.db.get_watchlist()
    )
    instrument = request.app.state.db.instrument_for_id(instrument_id)
    if instrument is None:
        raise HTTPException(status_code=404, detail="Unknown instrument")
    configured = _configured_intervals(instrument)
    intervals = [interval] if interval else configured
    if not intervals or any(value not in configured for value in intervals):
        raise HTTPException(status_code=422, detail="Unsupported timeframe")
    jobs = [engine.enqueue(instrument_id, value, priority=100, job_type="FULL_REFRESH") for value in intervals]
    return {"status": "QUEUED", "job_ids": jobs, "watchlisted": watchlisted}


@router.get("/analytics/precompute/status")
def precompute_status(request: Request) -> dict[str, Any]:
    return request.app.state.analytics_precompute.status()
