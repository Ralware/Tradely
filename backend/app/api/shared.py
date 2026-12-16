from __future__ import annotations

import re
from typing import Any

import pandas as pd
from fastapi import HTTPException, Request

from app.core.instruments import canonical_instrument
from app.instruments.resolver import (
    AmbiguousInstrumentError,
    InstrumentNotFoundError,
    InstrumentResolutionError,
    InstrumentUnavailableError,
)
from app.providers.base import get_adjustment_status
from app.services.freshness import is_candle_stale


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
