from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import astuple
from datetime import UTC, datetime
from typing import Any

import pandas as pd
from fastapi import APIRouter, Body, HTTPException, Query, Request

from app.api import backtesting
from app.api.shared import (
    _attach_price_metadata,
    _is_adjusted,
    _is_stale,
    _market_target,
    _to_json_records,
)
from app.core.binance_sessions import verified_breaks
from app.core.candle_finality import publication_delay
from app.core.candle_repository import IDENTITY
from app.core.instruments import parse_instrument_id
from app.core.sessions import regular_session_windows
from app.core.timeframes import HISTORY_DAYS, canonical_interval
from app.providers.base import (
    ProviderAccessDenied,
    ProviderError,
    ProviderInvalidInstrument,
    ProviderRateLimited,
    get_adjustment_status,
)
from app.services.technical_rating_cache import SnapshotCalculationCache, technical_rating_cache
from app.services.tv_technical_rating import (
    build_technical_summary as build_tv_technical_summary,
)
from app.services.tv_technical_rating import (
    ohlcv_fingerprint,
)

router = APIRouter()


provisional_rating_cache = SnapshotCalculationCache(max_entries=16)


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
                       (exact or dataset is not None and same_basis and isinstance(revision, int) and 0 <= revision <= dataset["dataset_revision"]))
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
    since_revision: int | None = None,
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
        cause = exc.__cause__ or exc
        if isinstance(cause, ProviderRateLimited):
            wait = request.app.state.market_service.binance.retry_after_seconds() if market == "crypto" else 0
            raise HTTPException(429, str(cause), headers={"Retry-After": str(wait or 60)}) from exc
        if isinstance(cause, (ProviderInvalidInstrument, ProviderAccessDenied)):
            raise HTTPException(422 if isinstance(cause, ProviderInvalidInstrument) else 403, str(cause)) from exc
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
    service = request.app.state.market_service
    spot = market == "crypto" and exchange == "BINANCE"
    breaks = verified_breaks(frame, symbol, interval) if spot else []
    binance = getattr(service, "binance", None)
    status = binance.cached_status(symbol) if spot and hasattr(binance, "cached_status") else None
    delta = None
    payload = frame
    revision = frame.attrs.get("data_revision")
    if (end_at is None and since_revision is not None and revision is not None
            and 0 <= since_revision <= revision and "series_id" in frame.attrs):
        changed = [] if revision == since_revision else service.repository.revised_opens(
            frame.attrs["series_id"], since_revision, revision)
        if changed is not None:
            payload = frame.loc[frame.index.isin(pd.to_datetime(changed, unit="ms", utc=True))]
            delta = since_revision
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
        "publication_delay_seconds": publication_delay(frame.attrs.get("provider_id")).total_seconds(),
        "last_candle_at": latest.isoformat(), "count": len(frame),
        "candles": _to_json_records(payload), "delta_from": delta,
        "spot_status": status, "verified_breaks": breaks,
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
