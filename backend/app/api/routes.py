from __future__ import annotations

import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import astuple
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, Body, HTTPException, Query, Request

from app.api import backtesting, instruments, portfolio, streaming, watchlist
from app.api.shared import (
    _attach_price_metadata,
    _clean_symbol,
    _is_adjusted,
    _is_stale,
    _market_target,
    _to_json_records,
)
from app.core.candle_repository import IDENTITY
from app.core.config import get_settings
from app.core.instruments import parse_instrument_id
from app.core.sessions import regular_session_windows
from app.core.timeframes import HISTORY_DAYS, canonical_interval
from app.providers.base import ProviderError, get_adjustment_status
from app.services.analytics_pages import Section, snapshot_page
from app.services.indicators import compute_indicators
from app.services.technical_rating_cache import SnapshotCalculationCache, technical_rating_cache
from app.services.technicals import build_technical_summary as build_conventional_summary
from app.services.tv_technical_rating import (
    DEPENDENCY as TV_RATING_DEPENDENCY,
)
from app.services.tv_technical_rating import (
    SOURCE_VERSION as TV_RATING_SOURCE_VERSION,
)
from app.services.tv_technical_rating import (
    build_technical_summary as build_tv_technical_summary,
)
from app.services.tv_technical_rating import (
    ohlcv_fingerprint,
)

router = APIRouter(prefix="/api")
provisional_rating_cache = SnapshotCalculationCache(max_entries=16)


def _cached_tv_rating_snapshot(
    *,
    instrument: dict[str, Any],
    frame: pd.DataFrame,
    fingerprint: str,
    source: str,
    interval: str,
    days: int,
    provider: str,
    refresh: bool = False,
) -> dict[str, Any]:
    """Return the authoritative v3 snapshot, caching only completed results."""
    scope = str(instrument.get("instrument_id") or "").strip()
    if not scope:
        scope = f"{instrument.get('market')}:{instrument.get('exchange')}:{instrument.get('symbol')}"
    if refresh:
        technical_rating_cache.invalidate(scope)
    adjustment_status = get_adjustment_status(frame)
    key = (
        scope, interval, days, provider, source, adjustment_status, fingerprint,
        TV_RATING_SOURCE_VERSION, TV_RATING_DEPENDENCY,
    )

    def calculate() -> dict[str, Any]:
        payload = build_tv_technical_summary(frame)
        payload["calculation_timestamp"] = datetime.now(UTC).isoformat()
        return payload

    request_ttl = max(1, get_settings().market_cache_seconds)
    payload, cache_hit = technical_rating_cache.get_or_compute(
        key=key,
        scope=scope,
        ttl_seconds=request_ttl,
        compute=calculate,
    )
    return {**payload, "cache_hit": cache_hit, "cache_ttl_seconds": request_ttl}


@router.get("/health")
def health() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[3].as_posix()
    checkout = hashlib.sha256((path.lower() if os.name == "nt" else path).encode()).hexdigest()
    return {"status": "ok", "application": "Tradely", "mode": "private-single-user", "ai": False,
            "paper_trading": False, "order_execution": False, "access_policy": "loopback", "market_data_version": 2,
            "checkout_id": checkout, "launch_protocol": 4,
            "timestamp": datetime.now(UTC).isoformat()}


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
        configured = instrument.get("supported_intervals") or []
        if isinstance(configured, str):
            try:
                configured = json.loads(configured)
            except ValueError:
                configured = []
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
    instruments = [item for item in request.app.state.db.get_watchlist() if item.get("instrument_id") == instrument_id]
    instrument = request.app.state.db.instrument_for_id(instrument_id)
    if instrument is None:
        raise HTTPException(status_code=404, detail="Unknown instrument")
    configured = instrument.get("supported_intervals") or []
    if isinstance(configured, str):
        try:
            configured = json.loads(configured)
        except ValueError:
            configured = []
    intervals = [interval] if interval else list(configured)
    if not intervals or any(value not in configured for value in intervals):
        raise HTTPException(status_code=422, detail="Unsupported timeframe")
    jobs = [engine.enqueue(instrument_id, value, priority=100, job_type="FULL_REFRESH") for value in intervals]
    return {"status": "QUEUED", "job_ids": jobs, "watchlisted": bool(instruments)}


@router.get("/analytics/precompute/status")
def precompute_status(request: Request) -> dict[str, Any]:
    return request.app.state.analytics_precompute.status()


@router.get("/providers/status")
def provider_status(request: Request) -> dict[str, Any]:
    market = request.app.state.market_service
    return {"providers": [{"id": key, "name": provider.name, "configured": True,
                           **provider.metrics()} for key, provider in market.providers.items()],
            "checked_at": datetime.now(UTC).isoformat()}


@router.get("/market/synchronization")
def market_synchronization(request: Request, summary: bool = False) -> dict[str, Any]:
    market = request.app.state.market_service
    watched = {row["instrument_id"]: row for row in request.app.state.db.get_watchlist() if row.get("instrument_id")}
    series = market.repository.diagnostics(instruments=tuple(watched), summary=summary)
    engine = request.app.state.analytics_precompute
    cached = {tuple(row[field] for field in IDENTITY.split(",")): row for row in series}
    targets = []
    lookups = []
    for item in engine.manifest(readiness=True, watchlist=list(watched.values()))["items"]:
        instrument = watched[item["instrument_id"]]
        key = market.key(instrument["symbol"], instrument["market"], instrument["exchange"], item["interval"])
        row = cached.get(astuple(key), {})
        snapshot_id = item["snapshot_id"]
        dataset = None
        exact = False
        if row and snapshot_id and row["price_basis_status"] != "pending":
            dataset = market._dataset_identity(key, row, (row["action_basis_revision"], row["price_basis_status"], None))
            exact = snapshot_id == engine.snapshot_identity(key.instrument_id, key.timeframe, item["fingerprint"],
                                                            item["provider_identity"], item["adjustment_status"], dataset)
            if not exact:
                lookups.append(snapshot_id)
        targets.append((item, row, dataset, exact))
    previous = engine.watchlist_snapshot_provenance(lookups)
    required = []
    for item, row, dataset, exact in targets:
        provenance = previous.get(item["snapshot_id"], {})
        same_basis = bool(dataset and all(provenance.get(field) == value for field, value in dataset.items()
                                          if field != "dataset_revision"))
        revision = provenance.get("dataset_revision")
        history = bool(row.get("candle_count") and row.get("last_success") and
                       (exact or same_basis and isinstance(revision, int) and 0 <= revision <= dataset["dataset_revision"]))
        failure = row.get("last_error") or item.get("last_error")
        status = ("RATE LIMITED" if failure and re.search(r"rate limit|cooldown|429|418", failure, re.I)
                  else "FAILED" if failure and item["job_status"] != "RUNNING"
                  else "READY" if history
                  else "RUNNING" if item["job_status"] == "RUNNING" else "PENDING")
        required.append({**row, "instrument_id": item["instrument_id"], "timeframe": item["interval"],
                         "status": status, "last_error": failure, "history_available": history,
                         "freshness": "stale" if history and (failure or not exact) else "current" if history else "missing"})
    counts = {state.lower().replace(" ", "_"): sum(row["status"] == state for row in required)
              for state in ("READY", "PENDING", "RUNNING", "FAILED", "RATE LIMITED")}
    progress = {"total": len(required), **counts, "enabled": engine.scheduler_running}
    if summary:
        return {"watchlist_count": len(watched), "progress": progress}
    return {"watchlist_count": len(watched), "series": series, "required": required, "progress": progress,
            "metrics": market.metrics(),
            "stream": request.app.state.market_stream.status(),
            "price_range_cache_hits": request.app.state.price_ranges.cache_hits,
            "backtest_cache": backtesting.backtest_cache.info(), "technical_rating_cache": technical_rating_cache.info(),
            "queue": engine.status(),
            "database_bytes": request.app.state.db.file_path.stat().st_size}


@router.post("/market/synchronization")
def synchronize_market(request: Request, instrument_id: str | None = None, interval: str | None = None,
                       rebuild: bool = False, verify: bool = False, retry_failed: bool = False,
                       days: int | None = Query(None, ge=1, le=3650)) -> dict[str, Any]:
    engine = request.app.state.analytics_precompute
    if days is not None and (instrument_id is None or interval is None):
        raise HTTPException(status_code=422, detail="Select a series to extend its history.")
    if retry_failed and instrument_id is None:
        failed = [item for item in market_synchronization(request)["required"] if item["status"] in {"FAILED", "RATE LIMITED"}]
        for item in failed:
            engine.enqueue(item["instrument_id"], item["timeframe"], priority=25, job_type="WATCHLIST_REFRESH")
        return {"queued": len(failed)}
    if instrument_id is None:
        return {"queued": engine.enqueue_watchlist(force=not verify, periodic=verify)}
    instrument = _market_target(request, instrument_id=instrument_id, symbol=None, market=None, exchange=None)
    if interval is None:
        return engine.register_watchlist_instrument(instrument_id, force=True)
    try:
        key = request.app.state.market_service.key(instrument["symbol"], instrument["market"],
                                                   instrument["exchange"], interval)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if days is not None:
        repository = request.app.state.market_service.repository
        series = repository.series(key)
        repository.request_history(series["id"], days)
    return {"job_id": engine.enqueue(instrument_id, key.timeframe, priority=50,
                                    job_type="FULL_REFRESH" if rebuild else "SERIES_REFRESH"),
            "requested_history_days": days}


@router.get("/market/price-ranges/{instrument_id}")
def market_price_ranges(request: Request, instrument_id: str) -> dict[str, Any]:
    instrument = _market_target(request, instrument_id=instrument_id, symbol=None, market=None, exchange=None)
    try:
        return request.app.state.price_ranges.get(instrument)
    except (ProviderError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/market/open-comparison/{instrument_id}")
def market_open_comparison(request: Request, instrument_id: str) -> dict[str, Any]:
    instrument = _market_target(request, instrument_id=instrument_id, symbol=None, market=None, exchange=None)
    return request.app.state.price_ranges.open_comparison(instrument)


@router.get("/market/dataset")
def market_dataset(request: Request, instrument_id: str, interval: str = "1d",
                   adjustment_mode: str | None = None) -> dict[str, Any]:
    instrument = _market_target(request, instrument_id=instrument_id, symbol=None, market=None, exchange=None)
    market = request.app.state.market_service
    try:
        key = market.key(instrument["symbol"], instrument["market"], instrument["exchange"], interval,
                         adjustment_mode=adjustment_mode)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"instrument_id": instrument_id, "interval": key.timeframe, **market.dataset_identity(key)}


@router.get("/market/session-windows")
def market_session_windows(instrument_id: str, start: int = Query(ge=0, le=4_102_444_800),
                           end: int = Query(ge=0, le=4_102_444_800)) -> dict[str, Any]:
    instrument = parse_instrument_id(instrument_id)
    if not instrument or end < start or end - start > 3660 * 86400:
        raise HTTPException(status_code=422, detail="Invalid instrument or session coverage")
    return {"instrument_id": instrument_id, **regular_session_windows(instrument[0], instrument[1], start, end)}


@router.get("/market/live-candle")
def market_live_candle(request: Request, instrument_id: str, interval: str = "1d",
                       viewer: str | None = Query(None, pattern=r"^[a-zA-Z0-9-]{8,64}$"),
                       include_comparison: bool = False) -> dict[str, Any]:
    instrument = _market_target(request, instrument_id=instrument_id, symbol=None, market=None, exchange=None)
    market = request.app.state.market_service
    try:
        state = market.live_candle(instrument, interval)
        if viewer:
            request.app.state.market_stream.retain_view(viewer, instrument, interval)
        if include_comparison:
            state["comparison"] = request.app.state.price_ranges.open_comparison(instrument)
        return state
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/market/live-subscription", status_code=204)
def release_live_subscription(request: Request, viewer: str = Query(pattern=r"^[a-zA-Z0-9-]{8,64}$")) -> None:
    request.app.state.market_stream.release_view(viewer)


@router.get("/market/provisional-rating")
def market_provisional_rating(request: Request, instrument_id: str, interval: str = "1d") -> dict[str, Any]:
    instrument = _market_target(request, instrument_id=instrument_id, symbol=None, market=None, exchange=None)
    market = request.app.state.market_service
    try:
        key = market.key(instrument["symbol"], instrument["market"], instrument["exchange"], interval)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    forming = market.forming(key)
    now = pd.Timestamp.now(tz="UTC")
    if not forming or pd.Timestamp(forming["expected_close_at"]) <= now:
        return {"status": "unavailable", "provisional": True, "instrument_id": instrument_id}
    row = market.repository.series(key)
    tail = market.repository.recent(row["id"], 600)
    opened = pd.Timestamp(forming["timestamp"])
    if tail.empty or tail.index[-1] >= opened:
        return {"status": "unavailable", "provisional": True, "instrument_id": instrument_id}
    columns = ["open", "high", "low", "close", "volume"]
    current = pd.DataFrame([{column: forming[column] for column in columns}], index=[opened])
    frame = pd.concat([tail, current])
    result, _ = provisional_rating_cache.get_or_compute(
        key=(key.instrument_id, key.timeframe, row["revision"], ohlcv_fingerprint(frame)),
        scope=key.instrument_id, ttl_seconds=30, compute=lambda: build_tv_technical_summary(frame),
    )
    return {"status": "ready", "provisional": True, "instrument_id": instrument_id,
            "interval": key.timeframe, "candle_open_at": forming["timestamp"],
            "confirmed_candle_count": len(tail), "provider": key.provider_id,
            "provider_observation_at": forming.get("provider_observation_at"), "summary": result.get("summary")}


@router.get("/market/candles")
def candles(
    request: Request,
    symbol: str | None = None,
    instrument_id: str | None = None,
    market: str | None = Query(None, pattern="^(india|global|crypto)$"),
    exchange: str | None = None,
    interval: str = "1d",
    days: int | None = Query(None, ge=1, le=3650),
    provider: str = "auto",
    refresh_latest: bool = False,
    adjustment_mode: str | None = None,
    end_at: datetime | None = None,
) -> dict[str, Any]:
    instrument = _market_target(
        request, symbol=symbol, instrument_id=instrument_id, market=market, exchange=exchange
    )
    symbol = instrument["symbol"]
    market = instrument["market"]
    exchange = instrument["exchange"]
    interval = canonical_interval(interval)
    days = days if days is not None else HISTORY_DAYS.get(interval, 365)
    if end_at is not None and end_at.tzinfo is None:
        raise HTTPException(status_code=422, detail="Historical end time must include a timezone.")
    price_metadata = _attach_price_metadata(request, instrument)
    try:
        frame, source = request.app.state.market_service.candles(
            symbol, market=market, exchange=exchange, interval=interval, days=days,
            provider=provider, full_history=False, refresh_latest=refresh_latest,
            adjustment_mode=adjustment_mode, end_at=pd.Timestamp(end_at) if end_at is not None else None,
        )
    except (ProviderError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    latest = frame.index[-1].to_pydatetime()
    stale = _is_stale(frame, market, interval)
    history_truncated = bool(frame.attrs.get("history_truncated", False))
    warnings: list[str] = []
    if history_truncated:
        warnings.append("The requested history extends beyond the available provider window.")
    if frame.attrs.get("sync_error"):
        warnings.append(frame.attrs["sync_error"])
        stale = True
    quality = frame.attrs.get("coverage_quality", {})
    if frame.attrs.get("price_basis_warning"):
        warnings.append(frame.attrs["price_basis_warning"])
    if quality.get("missing_observations") or quality.get("unavailable_observations"):
        warnings.append("The requested range contains gaps or incomplete aggregation buckets.")
    return {
        "symbol": symbol, "market": market, "exchange": exchange, "interval": interval,
        "instrument": instrument, "price_metadata": price_metadata,
        "source": source, "is_adjusted": _is_adjusted(frame), "adjustment_status": get_adjustment_status(frame),
        "freshness": "stale" if stale else frame.attrs.get("freshness", "provider-dependent"),
        "is_stale": stale, "history_truncated": history_truncated,
        "history_pages": frame.attrs.get("history_pages"),
        "last_candle_confirmed": frame.attrs.get("last_bar_confirmed"),
        "forming_bar_excluded": end_at is None and bool(frame.attrs.get("forming_bar_excluded", False)),
        "forming_candle": frame.attrs.get("forming_candle") if end_at is None else None,
        "provider_id": frame.attrs.get("provider_id"), "provider_symbol": frame.attrs.get("provider_symbol"),
        "data_revision": frame.attrs.get("data_revision"), "adjustment_mode": frame.attrs.get("adjustment_mode"),
        "session_policy": frame.attrs.get("session_policy"), "aggregation_version": frame.attrs.get("aggregation_version"),
        "dataset_identity": {**{field: frame.attrs.get(field) for field in (
            "provider_id", "provider_symbol", "adjustment_mode", "session_policy", "aggregation_version",
            "action_basis_revision", "price_basis_status",
        )}, "dataset_revision": frame.attrs.get("data_revision")},
        "server_time": datetime.now(UTC).isoformat(), "coverage": frame.attrs.get("coverage"),
        "coverage_quality": quality, "gap_repair_status": frame.attrs.get("gap_repair_status"),
        "requested_coverage": frame.attrs.get("requested_coverage"),
        "scanned_coverage": frame.attrs.get("coverage"),
        "provider_available_since": frame.attrs.get("provider_available_since"),
        "verified_available": {"first": frame.index[0].isoformat(), "last": latest.isoformat(), "count": len(frame)},
        "action_basis_revision": frame.attrs.get("action_basis_revision"),
        "price_basis_status": frame.attrs.get("price_basis_status"), "price_basis_warning": frame.attrs.get("price_basis_warning"),
        "last_candle_at": latest.isoformat(), "count": len(frame),
        "candles": _to_json_records(frame),
        "warnings": warnings,
    }


@router.post("/sparklines")
def watchlist_sparklines(
    request: Request, payload: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    """Return bounded, batched 24-hour sparkline closes for many instruments.

    One browser request replaces an unbounded per-symbol fan-out. The market
    layer still reuses its candle cache and coalesces identical provider calls,
    so revisiting the watchlist does not refetch the same hourly history.
    """
    raw_ids = payload.get("instrument_ids")
    if not isinstance(raw_ids, list):
        raise HTTPException(status_code=422, detail="instrument_ids must be a list")
    instrument_ids = [str(value) for value in raw_ids if str(value).strip()][:100]
    interval = str(payload.get("interval") or "1h")
    try:
        days = max(1, min(7, int(payload.get("days") or 1)))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="days must be an integer") from exc
    if not instrument_ids:
        return {"items": {}, "errors": {}, "interval": interval, "days": days}

    settings = request.app.state.settings
    max_workers = max(
        1,
        min(
            int(getattr(settings, "sparkline_max_concurrency", 4)),
            len(instrument_ids),
        ),
    )

    def load(instrument_id: str) -> tuple[str, dict[str, Any]]:
        instrument = request.app.state.db.instrument_for_id(instrument_id)
        if instrument is None:
            raise ValueError(f"Unknown instrument {instrument_id}")
        frame, source = request.app.state.market_service.candles(
            instrument["symbol"],
            market=instrument["market"],
            exchange=instrument.get("exchange") or None,
            interval=interval,
            # Look back across weekends and exchange holidays. A one-calendar-day
            # UTC window is empty for equities when requested on a non-trading day.
            days=max(days, 7),
            provider="auto",
            full_history=False,
        )
        # Preserve the 24-hour sparkline meaning while anchoring it to the
        # latest available bar, not wall-clock time (which may be a weekend).
        latest_at = frame.index[-1]
        recent = frame.loc[frame.index >= latest_at - pd.Timedelta(24, unit="h")]
        return instrument_id, {
            "closes": [float(value) for value in recent["close"].tolist()],
            "source": source,
            "last_candle_at": latest_at.isoformat(),
        }

    items: dict[str, Any] = {}
    errors: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(load, instrument_id): instrument_id for instrument_id in instrument_ids}
        for future in as_completed(futures):
            instrument_id = futures[future]
            try:
                key, value = future.result()
                items[key] = value
            except Exception as exc:
                errors[instrument_id] = str(exc)
    return {"items": items, "errors": errors, "interval": interval, "days": days}


@router.get("/instruments/{symbol}/analysis")
def analyze(
    request: Request,
    symbol: str | None = None,
    instrument_id: str | None = None,
    market: str | None = Query(None, pattern="^(india|global|crypto)$"),
    exchange: str | None = None,
    interval: str = "1d",
    days: int = Query(3650, ge=1, le=3650),
    provider: str = "auto",
) -> dict[str, Any]:
    instrument = _market_target(
        request, symbol=symbol, instrument_id=instrument_id, market=market, exchange=exchange
    )
    symbol = instrument["symbol"]
    market = instrument["market"]
    exchange = instrument["exchange"]
    price_metadata = _attach_price_metadata(request, instrument)
    try:
        frame, source = request.app.state.market_service.candles(
            symbol, market=market, exchange=exchange, interval=interval, days=days, provider=provider
        )
    except (ProviderError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    indicators = compute_indicators(frame)
    latest = indicators.iloc[-1]
    values = {}
    for column, value in latest.items():
        if column not in {"open", "high", "low", "close", "volume"}:
            values[column] = None if pd.isna(value) else float(value)
    adjusted = _is_adjusted(frame)
    adjustment_status = get_adjustment_status(frame)
    stale = _is_stale(frame, market, interval)
    history_truncated = bool(frame.attrs.get("history_truncated", False))
    warnings = []
    if history_truncated:
        warnings.append("The provider returned the maximum requested bar count; older history may exist.")
    if stale:
        warnings.append("Latest candle is stale for this market; refresh to retrieve current technical data.")
    if market != "crypto" and adjustment_status != "adjusted":
        if adjustment_status == "unknown":
            warnings.append("Historical corporate-action adjustment status could not be verified.")
        else:
            warnings.append("Equity history is known to be unadjusted.")
    return {
        "symbol": symbol, "market": market, "exchange": exchange, "interval": interval,
        "instrument": instrument, "price_metadata": price_metadata,
        "source": source, "is_adjusted": adjusted, "adjustment_status": get_adjustment_status(frame), "is_stale": stale,
        "history_truncated": history_truncated,
        "history_pages": frame.attrs.get("history_pages"),
        "last_candle_confirmed": frame.attrs.get("last_bar_confirmed"),
        "forming_bar_excluded": bool(frame.attrs.get("forming_bar_excluded", False)),
        "as_of": frame.index[-1].isoformat(),
        "fingerprint": ohlcv_fingerprint(frame),
        "latest": {key: float(latest[key]) for key in ("open", "high", "low", "close", "volume")},
        "indicators": values,
        "warnings": warnings,
        "candles": _to_json_records(frame),
    }


@router.get("/instruments/{symbol}/indicators")
def indicator_series(
    request: Request,
    symbol: str | None = None,
    instrument_id: str | None = None,
    market: str | None = Query(None, pattern="^(india|global|crypto)$"),
    exchange: str | None = None,
    interval: str = "1d",
    days: int = Query(3650, ge=1, le=3650),
    provider: str = "auto",
    limit: int | None = Query(None, ge=1),
) -> dict[str, Any]:
    """Per-bar indicator values for chart rendering.

    Read-only and additive: this reuses the exact same ``compute_indicators``
    implementation as ``/analysis``. It does not change any existing endpoint,
    formula or signal threshold; the frontend still renders backend values only.
    """
    instrument = _market_target(
        request, symbol=symbol, instrument_id=instrument_id, market=market, exchange=exchange
    )
    symbol = instrument["symbol"]
    market = instrument["market"]
    exchange = instrument["exchange"]
    try:
        frame, source = request.app.state.market_service.candles(
            symbol, market=market, exchange=exchange, interval=interval, days=days, provider=provider
        )
    except (ProviderError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    indicators = compute_indicators(frame)
    records = _to_json_records(indicators, limit=limit)
    return {
        "symbol": symbol, "market": market, "exchange": exchange, "interval": interval,
        "instrument": instrument,
        "source": source, "is_adjusted": _is_adjusted(frame), "adjustment_status": get_adjustment_status(frame),
        "is_stale": _is_stale(frame, market, interval),
        "as_of": frame.index[-1].isoformat(),
        "fingerprint": ohlcv_fingerprint(frame),
        "count": len(records),
        "series": records,
    }


@router.get("/instruments/{symbol}/technicals")
def technical_summary(
    request: Request,
    symbol: str | None = None,
    instrument_id: str | None = None,
    market: str | None = Query(None, pattern="^(india|global|crypto)$"),
    exchange: str | None = None,
    interval: str = "1d",
    days: int = Query(3650, ge=1, le=3650),
    provider: str = "auto",
    method: str = Query("conventional", pattern="^(conventional|v3|tradingview)$"),
    version: str | None = None,
    bypass_cache: bool = False,
    refresh: bool = False,
) -> dict[str, Any]:
    """Per-indicator Buy/Sell/Neutral labels and gauge counts.

    Supports both conventional thresholds (default for backward compatibility)
    and authoritative TradingView TechnicalRating v3 parity (when method='v3'
    or method='tradingview' or version='v3').
    """
    instrument = _market_target(
        request, symbol=symbol, instrument_id=instrument_id, market=market, exchange=exchange
    )
    symbol = instrument["symbol"]
    market = instrument["market"]
    exchange = instrument["exchange"]
    try:
        frame, source = request.app.state.market_service.candles(
            symbol,
            market=market,
            exchange=exchange,
            interval=interval,
            days=days,
            provider=provider,
            bypass_cache=bypass_cache or refresh,
        )
    except (ProviderError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    fingerprint = ohlcv_fingerprint(frame)
    if version in ("v3", "3") or method in ("v3", "tradingview"):
        payload = _cached_tv_rating_snapshot(
            instrument=instrument, frame=frame, fingerprint=fingerprint,
            source=source, interval=interval, days=days, provider=provider,
            refresh=bypass_cache or refresh,
        )
    else:
        indicators = compute_indicators(frame)
        latest = indicators.iloc[-1]
        payload = build_conventional_summary(latest, close=float(latest["close"]))

    return {
        "symbol": symbol,
        "market": market,
        "exchange": exchange,
        "instrument": instrument,
        "interval": interval,
        "source": source,
        "is_adjusted": _is_adjusted(frame), "adjustment_status": get_adjustment_status(frame),
        "is_stale": _is_stale(frame, market, interval),
        "as_of": frame.index[-1].isoformat(),
        "fingerprint": fingerprint,
        **payload,
    }


@router.get("/instruments/{symbol}/technical-ratings")
def technical_ratings(
    request: Request,
    symbol: str | None = None,
    instrument_id: str | None = None,
    market: str | None = Query(None, pattern="^(india|global|crypto)$"),
    exchange: str | None = None,
    interval: str = "1d",
    days: int = Query(3650, ge=1, le=3650),
    provider: str = "auto",
    bypass_cache: bool = False,
    refresh: bool = False,
) -> dict[str, Any]:
    """TradingView TechnicalRating v3 authoritative 26-indicator evaluation."""
    instrument = _market_target(
        request, symbol=symbol, instrument_id=instrument_id, market=market, exchange=exchange
    )
    symbol = instrument["symbol"]
    market = instrument["market"]
    exchange = instrument["exchange"]
    try:
        frame, source = request.app.state.market_service.candles(
            symbol,
            market=market,
            exchange=exchange,
            interval=interval,
            days=days,
            provider=provider,
            bypass_cache=bypass_cache or refresh,
        )
    except (ProviderError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    fingerprint = ohlcv_fingerprint(frame)
    payload = _cached_tv_rating_snapshot(
        instrument=instrument, frame=frame, fingerprint=fingerprint,
        source=source, interval=interval, days=days, provider=provider,
        refresh=bypass_cache or refresh,
    )
    return {
        "symbol": symbol,
        "market": market,
        "exchange": exchange,
        "instrument": instrument,
        "interval": interval,
        "source": source,
        "is_adjusted": _is_adjusted(frame), "adjustment_status": get_adjustment_status(frame),
        "is_stale": _is_stale(frame, market, interval),
        "as_of": frame.index[-1].isoformat(),
        "fingerprint": fingerprint,
        **payload,
    }


@router.get("/instruments/{symbol}/analytics-snapshot")
def analytics_snapshot(
    request: Request,
    symbol: str | None = None,
    instrument_id: str | None = None,
    market: str | None = Query(None, pattern="^(india|global|crypto)$"),
    exchange: str | None = None,
    interval: str = "1d",
    days: int = Query(3650, ge=1, le=3650),
    provider: str = "auto",
    refresh: bool = False,
    prefetch: bool = False,
) -> dict[str, Any]:
    """One atomic Analytics snapshot for a single instrument/timeframe.

    Candle retrieval is shared by all Analytics outputs. The chart series,
    latest indicators, and TradingView v3 ratings carry one identical OHLCV fingerprint.
    """
    instrument = _market_target(
        request, symbol=symbol, instrument_id=instrument_id, market=market, exchange=exchange
    )
    symbol = instrument["symbol"]
    market = instrument["market"]
    exchange = instrument["exchange"]
    price_metadata = _attach_price_metadata(request, instrument)
    try:
        frame, source = request.app.state.market_service.candles(
            symbol, market=market, exchange=exchange, interval=interval,
            days=days, provider=provider, bypass_cache=refresh,
        )
    except (ProviderError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if frame.empty:
        raise HTTPException(status_code=422, detail="No completed candles are available for this timeframe")

    fingerprint = ohlcv_fingerprint(frame)
    indicators = compute_indicators(frame)
    latest = indicators.iloc[-1]
    values = {
        column: None if pd.isna(value) else float(value)
        for column, value in latest.items()
        if column not in {"open", "high", "low", "close", "volume"}
    }
    adjusted = _is_adjusted(frame)
    adjustment_status = get_adjustment_status(frame)
    stale = _is_stale(frame, market, interval)
    history_truncated = bool(frame.attrs.get("history_truncated", False))
    warnings: list[str] = []
    if history_truncated:
        warnings.append("The provider returned the maximum requested bar count; older history may exist.")
    if stale:
        warnings.append("Latest candle is stale for this market; refresh to retrieve current technical data.")
    if market != "crypto" and adjustment_status != "adjusted":
        if adjustment_status == "unknown":
            warnings.append("Historical corporate-action adjustment status could not be verified.")
        else:
            warnings.append("Equity history is known to be unadjusted.")
    technical_payload = _cached_tv_rating_snapshot(
        instrument=instrument, frame=frame, fingerprint=fingerprint,
        source=source, interval=interval, days=days, provider=provider,
        refresh=refresh,
    )
    technical_payload = {
        **technical_payload,
        "symbol": symbol, "market": market, "exchange": exchange,
        "instrument": instrument, "price_metadata": price_metadata,
        "interval": interval, "source": source,
        "is_adjusted": adjusted, "adjustment_status": get_adjustment_status(frame), "is_stale": stale,
        "as_of": frame.index[-1].isoformat(), "fingerprint": fingerprint,
    }
    analysis_payload = {
        "symbol": symbol, "market": market, "exchange": exchange,
        "interval": interval, "instrument": instrument,
        "price_metadata": price_metadata, "source": source,
        "is_adjusted": adjusted, "adjustment_status": get_adjustment_status(frame), "is_stale": stale,
        "history_truncated": history_truncated,
        "history_pages": frame.attrs.get("history_pages"),
        "last_candle_confirmed": frame.attrs.get("last_bar_confirmed"),
        "forming_bar_excluded": bool(frame.attrs.get("forming_bar_excluded", False)),
        "as_of": frame.index[-1].isoformat(), "fingerprint": fingerprint,
        "latest": {key: float(latest[key]) for key in ("open", "high", "low", "close", "volume")},
        "indicators": values,
        "warnings": warnings, "candles": _to_json_records(frame),
    }
    indicator_payload = {
        "symbol": symbol, "market": market, "exchange": exchange,
        "interval": interval, "instrument": instrument,
        "price_metadata": price_metadata, "source": source,
        "is_adjusted": adjusted, "adjustment_status": get_adjustment_status(frame), "is_stale": stale,
        "as_of": frame.index[-1].isoformat(), "fingerprint": fingerprint,
        "count": len(indicators), "series": _to_json_records(indicators),
    }
    generated_at = datetime.now(UTC).isoformat()
    snapshot_identity = "|".join((
        str(instrument.get("instrument_id") or ""), interval, fingerprint,
        source, TV_RATING_SOURCE_VERSION,
    ))
    import hashlib
    snapshot_id = hashlib.sha256(snapshot_identity.encode("utf-8")).hexdigest()[:24]
    provenance = {
        "instrument_id": instrument.get("instrument_id"),
        "symbol": symbol, "market": market, "exchange": exchange,
        "interval": interval, "source": source, "is_adjusted": adjusted, "adjustment_status": get_adjustment_status(frame),
        "candle_count": len(frame),
        "requested_coverage": frame.attrs.get("requested_coverage"),
        "coverage": frame.attrs.get("coverage"),
        "latest_candle_timestamp": frame.index[-1].isoformat(),
        "last_candle_confirmed": frame.attrs.get("last_bar_confirmed"),
        "candle_status": (
            "confirmed" if frame.attrs.get("last_bar_confirmed") is True
            else "unconfirmed" if frame.attrs.get("last_bar_confirmed") is False
            else "unknown"
        ),
        "ohlcv_fingerprint": fingerprint,
        "calculation_timestamp": technical_payload.get("calculation_timestamp"),
        "snapshot_generated_at": generated_at,
        "technical_rating_source": technical_payload.get("source_name"),
        "technical_rating_version": technical_payload.get("source_version"),
        "technical_rating_dependency": technical_payload.get("dependency"),
        "data_freshness": "stale" if stale else "fresh",
        "history_truncated": history_truncated,
        "history_pages": frame.attrs.get("history_pages"),
        "forming_bar_excluded": bool(frame.attrs.get("forming_bar_excluded", False)),
        "price_metadata": price_metadata,
        "indicator_available": technical_payload["summary"]["overall"]["available"],
        "indicator_total": technical_payload["summary"]["overall"]["total"],
        "indicator_unavailable": technical_payload["summary"]["overall"]["unavailable"],
        "technical_rating_cache_hit": technical_payload.get("cache_hit", False),
    }
    return {
        "snapshot_id": snapshot_id,
        "generated_at": generated_at,
        "symbol": symbol, "market": market, "exchange": exchange,
        "interval": interval, "source": source, "is_adjusted": adjusted, "adjustment_status": get_adjustment_status(frame),
        "fingerprint": fingerprint, "price_metadata": price_metadata,
        "history_truncated": history_truncated,
        "history_pages": frame.attrs.get("history_pages"),
        "analysis": analysis_payload,
        "indicator_series": indicator_payload,
        "technical_ratings": technical_payload,
        "provenance": provenance,
    }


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


router.include_router(backtesting.router)
router.include_router(instruments.router)
router.include_router(watchlist.router)
router.include_router(streaming.router)
router.include_router(portfolio.router)
