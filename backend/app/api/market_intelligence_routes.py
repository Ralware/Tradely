from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app.api.routes import _market_target
from app.providers.base import ProviderError
from app.providers.binance_futures import observed_at, optional_number
from app.services.technical_rating_cache import SnapshotCalculationCache

router = APIRouter(prefix="/api/market")
spots = SnapshotCalculationCache(max_entries=128)
futures = SnapshotCalculationCache(max_entries=64)


def _spot_target(request: Request, instrument_id: str) -> dict[str, Any]:
    instrument = _market_target(request, symbol=None, market=None, exchange=None, instrument_id=instrument_id)
    if instrument["market"] != "crypto" or instrument["exchange"] != "BINANCE":
        raise HTTPException(status_code=422, detail="A verified Binance Spot listing is required")
    return instrument


@router.get("/spot-statistics")
def spot_statistics(request: Request, instrument_id: str) -> dict[str, Any]:
    instrument = _spot_target(request, instrument_id)
    provider = request.app.state.market_service.binance

    def load() -> dict[str, Any]:
        data = provider.rolling_ticker(instrument["symbol"])
        stamp = observed_at(data.get("closeTime"))
        if stamp is None:
            raise ProviderError("Binance spot statistics lack an observation time")
        values = {"high": "highPrice", "low": "lowPrice", "volume": "volume", "quote_volume": "quoteVolume",
                  "reference_price": "openPrice", "change_pct": "priceChangePercent"}
        return {"provider": provider.name, "observed_at": stamp,
                **{label: optional_number(data.get(key)) for label, key in values.items()}}

    try:
        result, _ = spots.get_or_compute(key=(instrument["instrument_id"],), scope=instrument["instrument_id"],
                                         ttl_seconds=60, compute=load)
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail="Binance spot statistics are unavailable") from exc
    return result


@router.get("/associated-perpetual")
def associated_perpetual(request: Request, instrument_id: str) -> dict[str, Any]:
    instrument = _spot_target(request, instrument_id)
    spot = request.app.state.market_service.binance
    provider = request.app.state.binance_futures

    def load() -> dict[str, Any]:
        listing = spot.symbol_info(instrument["symbol"])
        return provider.snapshot(listing["baseAsset"], listing["quoteAsset"])

    try:
        result, _ = futures.get_or_compute(key=(instrument["instrument_id"],), scope=instrument["instrument_id"],
                                           ttl_seconds=120, compute=load)
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail="Binance futures data are unavailable") from exc
    return {"spot_instrument_id": instrument["instrument_id"], **result}
