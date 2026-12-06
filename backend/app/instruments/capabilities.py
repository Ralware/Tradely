from __future__ import annotations

from typing import Any

from app.core.config import Settings
from app.core.instruments import split_crypto_pair
from app.core.timeframes import BINANCE_TIMEFRAMES, INTERVAL_SECONDS, YAHOO_TIMEFRAMES
from app.instruments.catalogue_data import (
    CRYPTO_INTERVALS,
    GLOBAL_INTERVALS,
    INDIA_INTERVALS,
)
from app.instruments.models import InstrumentCapabilities, TradingQuantityRules
from app.instruments.provider_mapping import provider_key_for


def _get(instrument: dict[str, Any] | Any, key: str) -> Any:
    if isinstance(instrument, dict):
        return instrument.get(key)
    return getattr(instrument, key, None)


def _intervals(instrument: dict[str, Any]) -> list[str]:
    market = _get(instrument, "market")
    if market == "india":
        return list(INDIA_INTERVALS)
    if market == "crypto":
        return list(CRYPTO_INTERVALS)
    return list(GLOBAL_INTERVALS)


def capabilities_for(
    instrument: dict[str, Any] | Any,
    settings: Settings | None = None,
) -> InstrumentCapabilities:
    payload = dict(instrument) if isinstance(instrument, dict) else instrument.model_dump()
    market = str(payload.get("market") or "")
    status = str(payload.get("status") or "active").lower()
    provider_key = provider_key_for(payload)
    intervals = _intervals(payload)
    active = status in {"active", "listed"}
    crypto = market == "crypto"
    registry = BINANCE_TIMEFRAMES if crypto else YAHOO_TIMEFRAMES
    limitations = (
        ["Binance public Spot market data and timestamped last trades. Regional availability applies."]
        if crypto else [
            "Yahoo Finance equities are provider-dependent and may be delayed.",
            "Historical prices are split-adjusted. Total-return prices are a separate basis.",
            "Intraday availability is limited by the provider; locally collected candles are retained.",
        ]
    )
    quantity = TradingQuantityRules(
        quantity_step=None if crypto else 1 if market == "india" else 0.000001,
        min_quantity=None if crypto else 1 if market == "india" else 0.000001,
        fractional=market != "india",
        min_notional=None if crypto else 1,
        source="Binance Spot LOT_SIZE and notional filters" if crypto else "Local equity ledger rules",
    )
    capabilities = InstrumentCapabilities(
        instrument_id=str(payload.get("instrument_id") or ""), status=status,
        quote_available=active, real_time_streaming=active and crypto,
        historical_ohlcv=active, supported_intervals=intervals if active else [],
        interval_capabilities={
            interval: ({"kind": registry[interval].kind, "source_interval": registry[interval].upstream,
                        "history_days": registry[interval].history_days} if interval in registry and active
                       else {"kind": "UNSUPPORTED"})
            for interval in INTERVAL_SECONDS
        },
        adjusted_history=not crypto, technicals=active, backtesting_eligible=active,
        corporate_events=not crypto, news=not crypto, provider=str(payload.get("provider") or ""),
        provider_key=provider_key, quote_freshness="exchange_timestamp" if crypto else "delayed",
        quantity=quantity, data_limitations=limitations,
    )

    if market == "crypto" and split_crypto_pair(str(payload.get("symbol") or "")) is None:
        capabilities.quote_available = False
        capabilities.historical_ohlcv = False
        capabilities.technicals = False
        capabilities.backtesting_eligible = False
        capabilities.data_limitations.append(
            "The crypto symbol has no verified quote asset; market data is not requested."
        )

    if not active:
        capabilities.quote_available = False
        capabilities.real_time_streaming = False
        capabilities.historical_ohlcv = False
        capabilities.technicals = False
        capabilities.backtesting_eligible = False
        capabilities.news = False
        capabilities.data_limitations.append(
            f"Instrument status is {status}; market data is not requested."
        )
    return capabilities


def capabilities_payload(
    instrument: dict[str, Any] | Any,
    settings: Settings | None = None,
) -> dict[str, Any]:
    return capabilities_for(instrument, settings).model_dump(mode="json")
