from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, Request

from app.api.shared import (
    _attach_price_metadata,
    _is_adjusted,
    _is_stale,
    _market_target,
    _to_json_records,
)
from app.core.config import get_settings
from app.providers.base import ProviderError, get_adjustment_status
from app.services.indicators import compute_indicators
from app.services.technical_rating_cache import technical_rating_cache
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

router = APIRouter()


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
