from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import astuple
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.core.candle_repository import IDENTITY
from app.core.config import get_settings
from app.core.database import LedgerRevisionChanged, TransactionCancelled
from app.core.instruments import canonical_instrument, parse_instrument_id
from app.core.models import (
    HOLDING_QUANTITY_TOLERANCE,
    AmountTransactionFields,
    AmountTransactionPreviewRequest,
    AmountTransactionRequest,
    BacktestRequest,
    HoldingTransaction,
    PositionDirection,
    WatchlistItem,
    position_key,
)
from app.core.sessions import regular_session_windows
from app.core.timeframes import HISTORY_DAYS, canonical_interval
from app.core.trading_rules import calculate_amount_transaction
from app.instruments.resolver import (
    AmbiguousInstrumentError,
    InstrumentNotFoundError,
    InstrumentResolutionError,
    InstrumentUnavailableError,
)
from app.providers.base import ProviderError, get_adjustment_status
from app.services.analytics_pages import Section, snapshot_page
from app.services.backtest import run_trend_breakout_backtest, warmup_calendar_days
from app.services.freshness import is_candle_stale
from app.services.indicators import compute_indicators
from app.services.portfolio import detail_view, performance_summary, position_view
from app.services.quotes import (
    EQUITY_STALE_HOURS,
    LIVE_VALUATION_SECONDS,
    live_quote_price,
    observation_time,
    valuation_quote_price,
)
from app.services.technical_rating_cache import SnapshotCalculationCache, technical_rating_cache
from app.services.technicals import build_technical_summary as build_conventional_summary
from app.services.transaction_confirmation import (
    PREVIEW_LIFETIME_SECONDS,
    matches_saved_request,
    preview_identity,
    preview_problem,
    request_fingerprint,
)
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
BACKTEST_STRATEGY_VERSION = "Trend Donchian V1.4.0"
backtest_cache = SnapshotCalculationCache(max_entries=12)
provisional_rating_cache = SnapshotCalculationCache(max_entries=16)


def _clean_symbol(symbol: str) -> str:
    value = symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9._&-]{0,29}", value):
        raise HTTPException(status_code=422, detail="Invalid symbol format")
    return value


def _to_json_records(
    frame: pd.DataFrame, limit: int | None = None
) -> list[dict[str, Any]]:
    selected = (frame.tail(limit) if limit is not None else frame).copy()
    closed_epochs = selected.attrs.get("closed_epochs")
    close_times = selected.attrs.get("close_times")
    if closed_epochs:
        selected["expected_close_at"] = [
            pd.Timestamp(closed_epochs[opened.value], unit="ms", tz="UTC").isoformat()
            if opened.value in closed_epochs else None for opened in selected.index
        ]
    elif close_times:
        selected["expected_close_at"] = [close_times.get(ts.isoformat()) for ts in selected.index]
    selected.index = selected.index.strftime("%Y-%m-%dT%H:%M:%SZ")
    selected = selected.replace({float("nan"): None})
    return selected.reset_index(names="timestamp").to_dict(orient="records")


def _is_stale(frame: pd.DataFrame, market: str, interval: str = "1d") -> bool:
    return is_candle_stale(frame, market, interval)


def _is_adjusted(frame: pd.DataFrame) -> bool | None:
    status = get_adjustment_status(frame)
    return True if status == "adjusted" else False if status == "unadjusted" else None


def _attach_price_metadata(
    request: Request, instrument: dict[str, Any]
) -> dict[str, Any]:
    """Add provider display precision without altering candle prices."""
    metadata: dict[str, Any] = {}
    try:
        metadata = request.app.state.market_service.price_metadata(
            str(instrument.get("symbol") or ""), instrument.get("exchange")
        )
    except Exception:  # metadata must never block market data
        metadata = {}
    if metadata:
        instrument.update(metadata)
    return metadata


def _scan_identity(item: dict[str, Any]) -> dict[str, Any]:
    """Canonical identity for a watchlist row, resolved once by the catalogue."""
    instrument_id = item.get("instrument_id") or ""
    if not instrument_id:
        try:
            instrument_id = canonical_instrument(
                item["symbol"], item["market"], exchange=item.get("exchange") or None
            ).instrument_id
        except Exception:
            instrument_id = ""
    return {
        "instrument_id": instrument_id,
        "name": item.get("name") or item.get("display_name") or "",
        "exchange": item.get("exchange") or "",
        "currency": item.get("currency") or "",
    }


def _market_target(
    request: Request,
    *,
    symbol: str | None,
    instrument_id: str | None,
    market: str | None,
    exchange: str | None,
) -> dict[str, Any]:
    """Resolve one canonical instrument for a market-data operation."""
    resolver = request.app.state.instrument_resolver
    try:
        return resolver.market_target(
            symbol=symbol,
            instrument_id=instrument_id,
            market=market,
            exchange=exchange,
        )
    except AmbiguousInstrumentError as exc:
        options = ", ".join(
            f"{item.get('symbol')} ({item.get('exchange')})" for item in exc.candidates[:8]
        )
        raise HTTPException(
            status_code=409,
            detail=f"{exc}. Choose One: {options}",
        ) from exc
    except InstrumentUnavailableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except InstrumentNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InstrumentResolutionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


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
            "backtest_cache": backtest_cache.info(), "technical_rating_cache": technical_rating_cache.info(),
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
    if market == "india" and adjustment_status != "adjusted":
        if adjustment_status == "unknown":
            warnings.append("Historical corporate-action adjustment status could not be verified.")
        else:
            warnings.append("Indian-equity history is known to be unadjusted.")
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
    if market == "india" and adjustment_status != "adjusted":
        if adjustment_status == "unknown":
            warnings.append("Historical corporate-action adjustment status could not be verified.")
        else:
            warnings.append("Indian-equity history is known to be unadjusted.")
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


@router.post("/backtests/trend-breakout")
def backtest_trend_breakout(request: Request, payload: BacktestRequest) -> dict[str, Any]:
    instrument = _market_target(
        request,
        symbol=payload.symbol or None,
        instrument_id=payload.instrument_id,
        market=payload.market,
        exchange=payload.exchange,
    )
    symbol = instrument["symbol"]
    market = instrument["market"]
    exchange = instrument["exchange"]
    try:
        history_days = payload.days
        evaluation_start = None
        evaluation_end = (pd.Timestamp(payload.evaluation_end, tz="UTC") + pd.Timedelta(days=1)
                          if payload.evaluation_end else None)
        anchor = pd.Timestamp(payload.evaluation_end or datetime.now(UTC).date(), tz="UTC")
        if payload.days is not None:
            evaluation_start = anchor - pd.Timedelta(days=payload.days)
        elif payload.evaluation_start is not None:
            evaluation_start = pd.Timestamp(payload.evaluation_start, tz="UTC")
        if evaluation_start is not None:
            history_days = min(3650, (anchor - evaluation_start).days + 1
                               + warmup_calendar_days(payload.strategy_config, market, payload.interval))
        frame, source = request.app.state.market_service.candles(
            symbol, market=market, exchange=exchange, interval=payload.interval,
            provider=payload.provider, full_history=history_days is None,
            **({"days": history_days} if history_days is not None else {}),
            **({"end_at": evaluation_end} if evaluation_end is not None else {}),
        )
        if evaluation_end is None and _is_stale(frame, market, payload.interval):
            raise HTTPException(
                status_code=409,
                detail="Backtest refused: the latest candle is stale for this market. Refresh data before evaluating results.",
            )
        # Persisted production series contain confirmed bars only. Legacy
        # inputs must explicitly confirm the last observation.
        confirmed = frame.attrs.get("last_bar_confirmed") is True
        if "is_final" in frame.columns:
            confirmed = bool(frame["is_final"].eq(True).fillna(False).iloc[-1])
        excluded_latest = bool(frame.attrs.get("forming_bar_excluded")) or not confirmed
        if not confirmed:
            frame = frame.iloc[:-1].copy()
        if frame.empty:
            raise HTTPException(status_code=422, detail="No completed candles are available for this timeframe.")
        adjustment_status = get_adjustment_status(frame)
        if (market == "india" and adjustment_status != "adjusted"
                and payload.data_quality_policy == "strict_verified"):
            detail = ("Backtest refused: historical corporate-action adjustment status could not be verified."
                      if adjustment_status == "unknown" else
                      "Backtest refused: Indian-equity history is known to be unadjusted.")
            raise HTTPException(status_code=409, detail=detail)
        if evaluation_start is not None and frame.attrs.get("history_truncated") and frame.index[0] > evaluation_start:
            raise HTTPException(status_code=409, detail="Provider history does not cover the requested evaluation start.")
        if evaluation_end is not None:
            # Only data wholly known by the fixed evaluation boundary is eligible.
            latest_close = frame.attrs.get("latest_close_at")
            if latest_close and pd.Timestamp(latest_close) > evaluation_end:
                frame = frame.iloc[:-1].copy()
            if frame.empty:
                raise HTTPException(status_code=422, detail="There are no completed candles before the evaluation end.")
        fingerprint = ohlcv_fingerprint(frame)
        # Include finality because two frames can share OHLCV while disagreeing
        # about whether their last candle is tradable.
        finality = frame["is_final"].eq(True).fillna(False).to_numpy(dtype=bool).tobytes() if "is_final" in frame else b""
        key = (instrument["instrument_id"], payload.model_dump_json(), BACKTEST_STRATEGY_VERSION,
               source, fingerprint, get_adjustment_status(frame), frame.attrs.get("adjustment_mode"),
               frame.attrs.get("session_policy"), frame.attrs.get("aggregation_version"),
               frame.attrs.get("action_basis_revision"), tuple(frame.attrs.get("partial_times", ())),
               str(frame.index.dtype), finality, evaluation_start, evaluation_end)
        result, cache_hit = backtest_cache.get_or_compute(
            key=key, scope=instrument["instrument_id"], ttl_seconds=600,
            compute=lambda: run_trend_breakout_backtest(
                frame, initial_capital=payload.initial_capital, risk_fraction=payload.risk_fraction,
                cost_bps_per_side=(payload.commission_bps_per_side if payload.commission_bps_per_side is not None else payload.cost_bps_per_side) + payload.slippage_bps_per_side,
                slippage_bps_per_side=payload.slippage_bps_per_side,
                max_position_fraction=payload.max_position_fraction,
                market=market,
                exchange=exchange,
                interval=payload.interval,
                direction_mode=payload.direction_mode,
                strategy_config=payload.strategy_config,
                evaluation_start=evaluation_start,
            ),
        )
    except HTTPException:
        raise
    except (ProviderError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result.update({"cache_hit": cache_hit, "fingerprint": fingerprint,
                   "requested_days": payload.days, "requested_evaluation_start": payload.evaluation_start,
                   "requested_evaluation_end": payload.evaluation_end, "coverage_quality": frame.attrs.get("coverage_quality"),
                   "symbol": symbol, "market": market, "instrument": instrument,
                   "interval": payload.interval, "excluded_latest_candle": excluded_latest, "history_bars": len(frame),
                   "source": source,
                   "strategy": "Trend + Donchian 20 Breakout", "strategy_version": BACKTEST_STRATEGY_VERSION,
                   "data_adjusted": _is_adjusted(frame), "adjustment_status": get_adjustment_status(frame),
                   "data_quality_policy": payload.data_quality_policy,
                   "data_quality_warning": (
                       "Exploratory result: corporate-action adjustment status is unverified. "
                       "Long-range Indian-equity metrics may be distorted by splits or dividends."
                       if market == "india" and adjustment_status != "adjusted"
                       else None
                   ),
                   "date_range": {"start": frame.index[0].isoformat(), "end": frame.index[-1].isoformat()},
                   "executed_at": datetime.now(UTC).isoformat(),
                   "execution_assumptions": {"initial_capital": payload.initial_capital,
                       "risk_fraction": payload.risk_fraction, "max_position_fraction": payload.max_position_fraction,
                       "cost_bps_per_side": result["cost_bps_per_side"],
                       "commission_bps_per_side": payload.commission_bps_per_side if payload.commission_bps_per_side is not None else payload.cost_bps_per_side,
                       "slippage_bps_per_side": payload.slippage_bps_per_side}})
    return result

# ----------------------------------------------------------------------
# Instrument identity â€” one centralized resolver for the whole application
# ----------------------------------------------------------------------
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



# ----------------------------------------------------------------------
# Watchlist
# ----------------------------------------------------------------------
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


# ----------------------------------------------------------------------
# Centralised market quotes
# ----------------------------------------------------------------------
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
    instruments: list[dict[str, Any]] = []
    if watchlist:
        instruments.extend(request.app.state.db.get_watchlist())
    for value in instrument_id:
        if not value:
            continue
        instrument = request.app.state.db.instrument_for_id(value)
        if instrument is None:
            continue
        instruments.append(instrument)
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
                except Exception:
                    pass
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


# ----------------------------------------------------------------------
# Portfolio ledger
# ----------------------------------------------------------------------
def _portfolio_views(request: Request, *, force_quotes: bool = False, include_quotes: bool = True) -> tuple[Any, list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    db = request.app.state.db
    revision, ledger, transactions = db.ledger_snapshot()
    open_accounts = [account for account in ledger.accounts.values() if account.is_open]
    instruments = {account.instrument_id: account.__dict__ for account in open_accounts}
    quotes = (request.app.state.quote_service.quotes_for(
        list(instruments.values()), force=force_quotes, active=True
    ) if include_quotes else [])
    now = datetime.now(UTC)
    max_age = request.app.state.settings.portfolio_execution_max_quote_age_seconds
    quote_map = {
        key: _quote_payload(instruments[key], quote, max_age, now=now)
        for quote in quotes if (key := quote.get("instrument_id")) in instruments
    }
    positions = [position_view(account, quote_map.get(account.instrument_id), now=now) for account in open_accounts]
    summary = performance_summary(ledger, positions)
    summary["ledger_revision"] = revision
    return ledger, positions, summary, transactions


@router.get("/portfolio/transactions")
def portfolio_transactions(request: Request) -> dict[str, Any]:
    _, ledger, rows = request.app.state.db.ledger_snapshot()
    accounting = {row["id"]: {key: row[key] for key in ("direction", "action", "activity", "position_id", "lifecycle_id", "realised_pnl")}
                  for row in ledger.transactions}
    return {
        "transactions": [
            {**row, **accounting.get(row["id"], {})}
            for row in rows
        ],
        "mode": "manual-research-exposure-ledger",
        "purpose": "research/manual exposure tracking only",
        "accounting_method": "FIFO with fees allocated per unit",
        "order_execution": False,
        "spot_borrow_claims": False,
    }


def _check_saved_request(transaction: AmountTransactionRequest, saved: dict[str, Any]) -> None:
    if not matches_saved_request(transaction, saved):
        raise HTTPException(status_code=409, detail={
            "code": "idempotency_conflict",
            "message": "This request key was already used for a different transaction.",
        })


def _preview_conflict(code: str) -> HTTPException:
    return HTTPException(status_code=409, detail={
        "code": code, "message": "Review the latest transaction preview and confirm again.",
    })


@router.post("/portfolio/transactions/status")
def portfolio_transaction_status(
    request: Request,
    idempotency_key: str = Body(embed=True, min_length=1, max_length=120),
) -> dict[str, Any]:
    status, transaction_id = request.app.state.db.transaction_outcome(idempotency_key)
    return {"status": status, "transaction_id": transaction_id}


@router.post("/portfolio/transactions/cancel")
def cancel_portfolio_transaction_submission(
    request: Request,
    idempotency_key: str = Body(embed=True, min_length=1, max_length=120),
) -> dict[str, Any]:
    status, transaction_id = request.app.state.db.transaction_outcome(idempotency_key, cancel=True)
    return {"status": status, "transaction_id": transaction_id}


@router.post("/portfolio/transactions")
def add_portfolio_transaction(request: Request, transaction: AmountTransactionRequest) -> dict[str, Any]:
    db = request.app.state.db
    existing = db.get_transaction_by_idempotency_key(transaction.idempotency_key or "")
    if existing is not None:
        _check_saved_request(transaction, existing)
        return _transaction_saved_response(request, existing, duplicate=True)
    if db.transaction_outcome(transaction.idempotency_key)[0] == "cancelled":
        raise HTTPException(status_code=409, detail={
            "code": "transaction_cancelled", "message": "This transaction submission was cancelled.",
        })

    if transaction.preview_id is None:
        raise HTTPException(status_code=422, detail={
            "code": "preview_required",
            "message": "Request a current signed transaction preview before committing.",
        })

    revision = db.portfolio_revision()
    try:
        instrument, quote, rules, calculation = _prepare_amount_transaction(request, transaction)
    except HTTPException:
        existing = db.get_transaction_by_idempotency_key(transaction.idempotency_key or "")
        if existing:
            _check_saved_request(transaction, existing)
            return _transaction_saved_response(request, existing, duplicate=True)
        if transaction.preview_id and revision != db.portfolio_revision():
            raise _preview_conflict("preview_changed")
        raise
    problem = preview_problem(transaction, instrument["currency"], revision, quote, calculation)
    if problem:
        existing = db.get_transaction_by_idempotency_key(transaction.idempotency_key or "")
        if existing:
            _check_saved_request(transaction, existing)
            return _transaction_saved_response(request, existing, duplicate=True)
        raise _preview_conflict(problem)

    # Recalculate against a final verified observation immediately before the
    # atomic write. A changed price updates quantity/notional for this commit.
    try:
        instrument, quote, rules, calculation = _prepare_amount_transaction(
            request, transaction, fresh_quote=True
        )
    except HTTPException:
        existing = db.get_transaction_by_idempotency_key(transaction.idempotency_key)
        if existing:
            _check_saved_request(transaction, existing)
            return _transaction_saved_response(request, existing, duplicate=True)
        raise
    current_revision = db.portfolio_revision()
    problem = preview_problem(
        transaction, instrument["currency"], current_revision, quote, calculation
    )
    if problem:
        existing = db.get_transaction_by_idempotency_key(transaction.idempotency_key)
        if existing:
            _check_saved_request(transaction, existing)
            return _transaction_saved_response(request, existing, duplicate=True)
        raise _preview_conflict(problem)
    if current_revision != revision:
        raise _preview_conflict("preview_changed")

    quote_time = observation_time(quote)
    executed_at = datetime.now(UTC)
    intent = transaction.intent
    try:
        saved, duplicate = db.add_transaction_once(HoldingTransaction(
            symbol=instrument["symbol"],
            market=instrument["market"],
            exchange=instrument["exchange"],
            instrument_id=instrument["instrument_id"],
            name=instrument.get("name"),
            asset_type=instrument.get("asset_type"),
            provider=instrument.get("provider"),
            provider_symbol=instrument.get("provider_symbol"),
            side=intent,
            amount=calculation["requested_amount"],
            actual_amount=calculation["actual_amount"],
            quantity=calculation["quantity"],
            price=Decimal(str(quote.get("price_decimal") or quote["price"])),
            trade_time=executed_at,
            currency=instrument["currency"],
            fees=transaction.fees,
            notes=transaction.notes,
            quote_provider=quote.get("provider"),
            quote_time=quote_time,
            quote_type=quote.get("quote_type"),
            quote_status=quote.get("freshness"),
            quote_currency=quote.get("currency"),
            idempotency_key=transaction.idempotency_key,
        ), request_fingerprint=request_fingerprint(transaction, instrument["currency"]),
            expected_revision=revision)
        if duplicate:
            _check_saved_request(transaction, saved)
            return _transaction_saved_response(request, saved, duplicate=True)
    except LedgerRevisionChanged as exc:
        raise _preview_conflict("preview_changed") from exc
    except TransactionCancelled as exc:
        raise HTTPException(status_code=409, detail={"code": "transaction_cancelled", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not duplicate and intent in {"BUY", "SELL_SHORT"}:
        try:
            db.add_watchlist(WatchlistItem(
                symbol=saved["symbol"], market=saved["market"],
                exchange=saved["exchange"] or None,
                display_name=instrument.get("name") or saved.get("instrument_name"),
                instrument_id=saved["instrument_id"],
            ))
        except ValueError:
            pass

    return _transaction_saved_response(
        request, saved, quote=quote, instrument=instrument,
        rules=rules, calculation=calculation, duplicate=duplicate,
    )

def _usable_transaction_quote(
    quote: dict[str, Any],
    instrument: dict[str, Any],
    *,
    max_age_seconds: int = 30,
    now: datetime | None = None,
) -> Decimal:
    price, reason = live_quote_price(
        quote, instrument, now=now or datetime.now(UTC), max_age_seconds=max_age_seconds,
    )
    if price is None:
        raise HTTPException(status_code=422, detail=reason)
    return price


def _prepare_amount_transaction(
    request: Request, payload: AmountTransactionFields, *, fresh_quote: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], Any, dict[str, Any]]:
    db = request.app.state.db
    instrument = db.instrument_for_id(payload.instrument_id)
    if instrument is None:
        raise HTTPException(status_code=404, detail=f"Unknown instrument {payload.instrument_id}")
    try:
        verified = canonical_instrument(
            instrument["symbol"], instrument["market"], exchange=instrument.get("exchange") or None
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Instrument metadata cannot be verified: {exc}") from exc
    native_currency = verified.currency.upper()
    stored_currency = str(instrument.get("currency") or "").upper()
    if native_currency not in {"INR", "USD", "USDT"} or stored_currency != native_currency:
        raise HTTPException(status_code=422, detail="Instrument currency does not match verified exchange/provider metadata.")
    if payload.currency and payload.currency != native_currency:
        raise HTTPException(status_code=422, detail=f"Currency is fixed by instrument metadata ({native_currency}).")
    if payload.recorded_price is not None:
        from app.core.trading_rules import default_trading_rules

        rules = default_trading_rules(instrument)
        reference_price = payload.recorded_price
        quote = {
            **instrument, "provider": "Manual entry", "price": float(reference_price),
            "price_decimal": str(reference_price), "quote_time": None, "quote_type": "manual",
            "freshness": "manual", "error": None,
        }
    else:
        rules = request.app.state.quote_service.trading_rules_for(instrument)
        try:
            quote = request.app.state.quote_service.quote_for(instrument, force=fresh_quote, active=True)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Unable to obtain a current provider quote: {exc}") from exc
        max_age = int(getattr(request.app.state.settings, "portfolio_execution_max_quote_age_seconds", 30))
        reference_price = _usable_transaction_quote(quote, instrument, max_age_seconds=max(1, max_age))
    intent = payload.intent
    evaluated_at = datetime.now(UTC)
    long_available, short_available = db.available_balances(
        instrument["instrument_id"], native_currency, evaluated_at
    )
    direction, action = payload.direction, payload.action
    available = (long_available if direction == "LONG" else short_available) if action == "CLOSE" else None
    if payload.lifecycle_id is not None:
        _, ledger, _ = db.ledger_snapshot()
        account = ledger.accounts.get(position_key(instrument["instrument_id"], direction, native_currency))
        if action != "CLOSE" or account is None or not account.is_open or account.lifecycle_id != payload.lifecycle_id:
            raise HTTPException(status_code=409, detail="This position has changed. Select the open position again.")
    if payload.close_all and payload.close_quantity is not None:
        raise HTTPException(status_code=422, detail="Choose either full close or a specific close quantity, not both.")
    if payload.close_all or payload.close_quantity is not None:
        if action != "CLOSE" or available is None or available <= HOLDING_QUANTITY_TOLERANCE:
            raise HTTPException(status_code=422, detail="An open position is required for a close.")
        available_decimal = Decimal(str(available))
        exact_quantity = available_decimal if payload.close_all else Decimal(str(payload.close_quantity))
        tolerance = Decimal(str(HOLDING_QUANTITY_TOLERANCE))
        if exact_quantity <= 0 or exact_quantity > available_decimal + tolerance:
            raise HTTPException(status_code=422, detail="Close quantity exceeds the available position.")
        if abs(exact_quantity - available_decimal) <= tolerance:
            exact_quantity = available_decimal
        exact_notional = exact_quantity * reference_price
        remaining_quantity = max(Decimal(0), available_decimal - exact_quantity)
        calculation = {
            "quantity": exact_quantity, "actual_amount": exact_notional,
            "remaining_amount": Decimal(0), "requested_amount": exact_notional,
            "fees": payload.fees, "total_cash_cost": None, "net_proceeds": None,
            "available_quantity": float(available_decimal),
            "max_sell_amount": float(available_decimal * Decimal(str(quote["price"]))),
            "max_sell_quantity": float(available_decimal),
            "remaining_holding_quantity": float(remaining_quantity),
            "close_quantity": float(exact_quantity), "close_all": bool(payload.close_all),
            "rules": rules.model_dump(mode="json"),
        }
    else:
        try:
            calculation = calculate_amount_transaction(
                side="SELL" if action == "CLOSE" else "BUY",
                requested_amount=payload.amount,
                price=reference_price,
                rules=rules,
                exact=True,
                available_quantity=available,
                fees=payload.fees,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if action == "CLOSE":
        _, ledger, _ = db.ledger_snapshot()
        account = ledger.accounts.get(position_key(instrument["instrument_id"], direction, native_currency))
        if account:
            calculation["estimated_realized_pnl"] = account.estimate_close(
                Decimal(calculation["quantity"]), reference_price, payload.fees
            )
    for field in ("quantity", "actual_amount", "requested_amount", "fees"):
        calculation[f"{field}_decimal"] = format(calculation[field], "f")
    calculation["intent"] = intent
    calculation["direction"] = direction
    calculation["action"] = action
    calculation["reference_notional"] = calculation["actual_amount"]
    if intent in {"SELL_SHORT", "BUY_TO_COVER"}:
        calculation["total_cash_cost"] = None
        calculation["net_proceeds"] = None
        calculation["accounting_note"] = "Reference notional for manual exposure accounting; this is not an execution or settlement amount."
    if intent == "BUY_TO_COVER":
        calculation["max_close_amount"] = calculation.get("max_sell_amount")
    return instrument, quote, rules, calculation

def _display_calculation(calculation: dict[str, Any]) -> dict[str, Any]:
    # Exact quantities/notionals travel alongside compatibility numeric values.
    return {key: float(value) if isinstance(value, Decimal) else value
            for key, value in calculation.items()}


def _transaction_saved_response(
    request: Request,
    saved: dict[str, Any],
    *,
    quote: dict[str, Any] | None = None,
    instrument: dict[str, Any] | None = None,
    rules: Any = None,
    calculation: dict[str, Any] | None = None,
    duplicate: bool = False,
) -> dict[str, Any]:
    db = request.app.state.db
    instrument = instrument or db.get_instrument(saved.get("instrument_id") or "") or {}
    ledger, positions, summary, transactions = _portfolio_views(
        request, include_quotes=saved.get("quote_type") != "manual",
    )
    accounting_row = next(
        (row for row in ledger.transactions if int(row.get("id") or 0) == int(saved.get("id") or 0)),
        {},
    )
    key = accounting_row.get("position_id")
    account = ledger.accounts.get(key)
    position = next((row for row in positions if row["position_id"] == key), None)
    if position is None and account:
        position = position_view(account, quote)
    return {
        "transaction": {
            **saved,
            "intent": saved.get("intent") or saved.get("side"),
            "amount": saved.get("amount") or None,
            "actual_amount": saved.get("actual_amount") or None,
            "realised_pnl": accounting_row.get("realised_pnl", 0.0),
            **{field: accounting_row.get(field) for field in ("position_id", "lifecycle_id", "activity")},
        },
        "instrument": instrument or None,
        "quote": _quote_payload(instrument, quote, request.app.state.settings.portfolio_execution_max_quote_age_seconds) if quote else None,
        "quote_error": None if quote and quote.get("price") is not None else "Quote unavailable",
        "quote_available": bool(quote and quote.get("price") is not None),
        "calculation": _display_calculation(calculation) if calculation is not None else None,
        "trading_rules": rules.model_dump(mode="json") if hasattr(rules, "model_dump") else rules,
        "duplicate": duplicate,
        "position": position,
        "positions": positions,
        "summary": summary,
        "transactions": [
            {**row, "intent": row.get("intent") or row.get("side")}
            for row in transactions
        ],
        "accounting_method": "FIFO with fees allocated per unit",
        "mode": "manual-research-exposure-ledger",
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
        "price_note": (
            "Recorded using a reference quote for manual exposure accounting only. "
            "No order was executed and no spot borrow is implied."
        ),
    }


@router.post("/portfolio/transactions/preview")
def preview_amount_transaction(
    request: Request, transaction: AmountTransactionPreviewRequest,
) -> dict[str, Any]:
    """Server-authoritative amount-to-quantity preview.

    The form renders this response rather than implementing precision rules in
    React. Invalid input is returned as ``valid: false`` so the preview does not
    create console noise while the owner types.
    """
    revision = request.app.state.db.portfolio_revision()
    try:
        instrument, quote, rules, calculation = _prepare_amount_transaction(
            request, transaction, fresh_quote=False
        )
    except HTTPException as exc:
        return {
            "valid": False,
            "error": exc.detail,
            "instrument_id": transaction.instrument_id,
            "side": (
                "BUY" if transaction.intent in {"BUY", "BUY_TO_COVER"} else "SELL"
            ),
            "intent": transaction.intent,
            "requested_amount": float(transaction.amount) if transaction.amount is not None else None,
            "purpose": "research/manual exposure tracking only",
            "order_execution": False,
            "spot_borrow_claims": False,
        }
    warnings: list[str] = []
    if calculation["remaining_amount"] > 0:
        warnings.append(
            f"{instrument['currency']} {calculation['remaining_amount']:.8g} remains "
            "unallocated after quantity rounding."
        )
    issued = int(datetime.now(UTC).timestamp())
    created = datetime.fromtimestamp(issued, UTC)
    return {
        "preview_id": preview_identity(transaction, instrument["currency"], revision, issued, quote, calculation),
        "ledger_revision": revision, "created_at": created.isoformat(),
        "expires_at": (created + timedelta(seconds=PREVIEW_LIFETIME_SECONDS)).isoformat(),
        "instrument_id": instrument["instrument_id"], "currency": instrument["currency"],
        "valid": True,
        "error": None,
        "side": (
            "BUY" if transaction.intent in {"BUY", "BUY_TO_COVER"} else "SELL"
        ),
        "intent": transaction.intent,
        "instrument": instrument,
        "quote": _quote_payload(instrument, quote, request.app.state.settings.portfolio_execution_max_quote_age_seconds),
        "trading_rules": rules.model_dump(mode="json"),
        **_display_calculation(calculation),
        "warnings": warnings,
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
        "price_note": (
            "This is a reference quote for manual exposure accounting only. No order was "
            "executed and no spot borrow is implied."
        ),
    }


@router.delete("/portfolio/transactions/{transaction_id}")
def delete_portfolio_transaction(request: Request, transaction_id: int) -> dict[str, Any]:
    db = request.app.state.db
    try:
        removed = db.delete_transaction(transaction_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    request.app.state.quote_service.invalidate(removed.get("instrument_id") or "")
    _, positions, summary, transactions = _portfolio_views(request)
    return {
        "removed": removed,
        "positions": positions,
        "summary": summary,
        "transactions": [
            {**row, "intent": row.get("intent") or row.get("side")}
            for row in transactions
        ],
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
    }


@router.get("/portfolio/summary")
def portfolio_summary(request: Request, force: bool = False) -> dict[str, Any]:
    _, _, summary, _ = _portfolio_views(request, force_quotes=force)
    return summary


@router.get("/portfolio/snapshot")
@router.get("/portfolio/positions")
def portfolio_positions(request: Request, force: bool = False) -> dict[str, Any]:
    _, positions, summary, _ = _portfolio_views(request, force_quotes=force)
    return {
        "ledger_revision": summary["ledger_revision"],
        "valued_at": datetime.now(UTC).isoformat(),
        "positions": positions,
        "summary": summary,
        "accounting_method": "FIFO with fees allocated per unit",
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
        "note": (
            "Invested value and P&L come from the backend FIFO ledger. Current price "
            "and market value use the centralised quote service; when a quote is "
            "unavailable the position stays visible with a valuation error."
        ),
    }


@router.get("/portfolio/positions/{instrument_id}")
def portfolio_position_detail(
    request: Request,
    instrument_id: str,
    force: bool = False,
    days: int = Query(365, ge=30, le=3650),
    direction: PositionDirection | None = None,
) -> dict[str, Any]:
    db = request.app.state.db
    revision, ledger, _ = db.ledger_snapshot()
    parsed = parse_instrument_id(instrument_id)
    key = canonical_instrument(parsed[2], parsed[0], exchange=parsed[1]).instrument_id if parsed else instrument_id
    matches = [account for account in ledger.accounts.values()
               if account.instrument_id == key and (direction is None or account.direction == direction)]
    open_matches = [account for account in matches if account.is_open]
    candidates = matches if direction is not None else open_matches or matches
    if len(candidates) > 1:
        raise HTTPException(status_code=409, detail="Select a position direction.")
    account = candidates[0] if candidates else None
    if account is None:
        raise HTTPException(status_code=404, detail=f"No ledger history for {instrument_id}")

    quote = request.app.state.quote_service.quote_for(account.__dict__, force=force, active=True)
    now = datetime.now(UTC)
    max_age = request.app.state.settings.portfolio_execution_max_quote_age_seconds
    detail = detail_view(account, _quote_payload(vars(account), quote, max_age, now=now), now=now)
    candles: list[dict[str, Any]] = []
    candle_source: str | None = None
    candle_error: str | None = None
    try:
        frame, candle_source = request.app.state.market_service.candles(
            account.symbol, market=account.market, exchange=account.exchange or None,
            interval="1d", days=days, provider="auto", full_history=False, bypass_cache=force,
        )
        candles = _to_json_records(frame.tail(500))
    except (ProviderError, ValueError) as exc:
        candle_error = str(exc)
    detail.update({
        "candles": candles,
        "candle_source": candle_source,
        "ledger_revision": revision,
        "candle_error": candle_error,
        "accounting_method": "FIFO with fees allocated per unit",
        "mode": "manual-research-exposure-ledger",
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
    })
    return detail
