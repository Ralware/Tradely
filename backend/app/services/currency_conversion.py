"""Shared, freshness-aware translation of native portfolio values into USD.

Rates are market observations from the app-wide quote service. The bridge's HTTP
fetch time is never substituted for the provider observation timestamp. This is
reporting only; it does not participate in native-currency execution pricing.
"""
from __future__ import annotations

from datetime import UTC, datetime
import math
from typing import Any
from app.services.quotes import verified_no_delay


LIVE_MAX_AGE_SECONDS = 60
DISPLAY_MAX_AGE_SECONDS = 7 * 24 * 60 * 60


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _rate_instruments(currency: str) -> list[dict[str, Any]]:
    """Return explicit source-to-USD pairs; inverse USD/INR is only a fallback."""
    pairs: dict[str, list[tuple[str, str, str, bool]]] = {
        "INR": [
            ("global:FX_IDC:INRUSD", "INRUSD", "FX_IDC", False),
            ("global:FX_IDC:USDINR", "USDINR", "FX_IDC", True),
        ],
        "USDT": [
            ("crypto:BINANCE:USDTUSD", "USDTUSD", "BINANCE", False),
            ("crypto:KRAKEN:USDTUSD", "USDTUSD", "KRAKEN", False),
            ("crypto:COINBASE:USDTUSD", "USDTUSD", "COINBASE", False),
            ("crypto:OKX:USDTUSD", "USDTUSD", "OKX", False),
            ("crypto:BYBIT:USDTUSD", "USDTUSD", "BYBIT", False),
        ],
    }
    result = []
    for instrument_id, symbol, exchange, inverse in pairs.get(currency, []):
        result.append({
            "instrument_id": instrument_id,
            "symbol": symbol,
            "name": f"{currency}/USD conversion reference",
            "market": "crypto" if currency == "USDT" else "global",
            "exchange": exchange,
            "currency": "INR" if inverse else "USD",
            "asset_type": "crypto" if currency == "USDT" else "equity",
            "provider": "TradingView (unofficial)",
            "provider_symbol": f"{exchange}:{symbol}",
            "conversion_inverse": inverse,
        })
    return result


def _candidate_rate(
    source_currency: str,
    instrument: dict[str, Any],
    quote: dict[str, Any] | None,
    *,
    now: datetime,
    live_max_age_seconds: int,
    display_max_age_seconds: int,
) -> dict[str, Any]:
    base = {
        "base_currency": source_currency,
        "target_currency": "USD",
        "rate_direction": f"{source_currency}->USD",
        "pair": instrument["provider_symbol"],
        "provider": (quote or {}).get("provider") or instrument["provider"],
        "rate": None,
        "observed_at": (quote or {}).get("quote_time"),
        "retrieved_at": (quote or {}).get("retrieved_at"),
        "age_seconds": None,
        "status": "unavailable",
        "market_status": (quote or {}).get("market_status"),
        "error": (quote or {}).get("error") or "Conversion rate unavailable",
        "execution_usable": False,
    }
    if not quote or quote.get("instrument_id") != instrument["instrument_id"]:
        base["error"] = "Conversion quote identity mismatch"
        return base
    if str(quote.get("currency") or "").upper() != str(instrument["currency"]).upper():
        base["error"] = "Conversion quote currency mismatch"
        return base
    try:
        price = float(quote.get("price"))
    except (TypeError, ValueError):
        return base
    if not math.isfinite(price) or price <= 0:
        base["error"] = "Conversion rate must be finite and positive"
        return base
    observed = _parse_time(quote.get("quote_time"))
    if observed is None:
        base["error"] = "Conversion observation timestamp unavailable"
        return base
    age = (now - observed).total_seconds()
    base["age_seconds"] = round(age, 3)
    if age < -5:
        base["error"] = "Conversion observation timestamp is in the future"
        return base
    if age > display_max_age_seconds:
        base["status"] = "stale"
        base["error"] = "Last conversion observation is too old to display"
        return base

    session = str(quote.get("provider_session") or quote.get("current_session") or "").strip().lower()
    market_status = str(quote.get("market_status") or "").strip().lower()
    closed = session in {"out_of_session", "closed", "close"} or market_status in {"closed", "market closed"}
    delay = quote.get("delay_seconds")
    delay_status = str(quote.get("delay_status") or "").lower()
    update_mode = str(quote.get("update_mode") or "").strip().lower()
    delayed = not verified_no_delay(quote) or "delay" in update_mode
    live_session = session in {"market", "open", "regular"} or market_status in {"open", "24/7", "24/7 market"}
    is_live = (
        not closed
        and not delayed
        and live_session
        and age <= live_max_age_seconds
        and quote.get("freshness") == "live"
        and quote.get("quote_type") == "real_time"
        and quote.get("is_tradable") is not False
    )
    rate = 1.0 / price if instrument.get("conversion_inverse") else price
    if not math.isfinite(rate) or rate <= 0:
        base["error"] = "Invalid normalized conversion rate"
        return base
    base.update({"rate": rate, "error": None})
    if is_live:
        base["status"] = "live"
        base["execution_usable"] = True
    elif closed:
        base["status"] = "market_closed"
    elif delayed or quote.get("freshness") == "delayed" or quote.get("quote_type") == "delayed":
        base["status"] = "delayed"
    else:
        base["status"] = "stale"
    return base


class CurrencyConversionService:
    """Coalesced FX reporting through the app-wide quote cache and bridge."""

    def __init__(self, quote_service: Any, settings: Any = None):
        self.quote_service = quote_service
        self.settings = settings

    def _age_limits(self) -> tuple[int, int]:
        live = int(getattr(self.settings, "currency_conversion_live_max_age_seconds", LIVE_MAX_AGE_SECONDS))
        display = int(getattr(self.settings, "currency_conversion_display_max_age_seconds", DISPLAY_MAX_AGE_SECONDS))
        return max(1, live), max(max(1, live), display)

    def rates_for(
        self,
        currencies: set[str] | list[str] | tuple[str, ...],
        *,
        force: bool = False,
    ) -> dict[str, dict[str, Any]]:
        normalized = {str(currency or "").upper() for currency in currencies}
        now = datetime.now(UTC)
        output: dict[str, dict[str, Any]] = {}
        if "USD" in normalized:
            output["USD"] = {
                "base_currency": "USD", "target_currency": "USD", "rate_direction": "USD->USD",
                "pair": "USD/USD", "provider": "identity", "rate": 1.0,
                "observed_at": None, "retrieved_at": now.isoformat(), "age_seconds": 0.0,
                "status": "live", "market_status": "open", "error": None,
                "execution_usable": True,
            }
        requested = sorted(normalized.intersection({"INR", "USDT"}))
        instruments = [instrument for currency in requested for instrument in _rate_instruments(currency)]
        if not instruments:
            return output
        try:
            quotes = self.quote_service.quotes_for(instruments, force=force, active=True)
        except Exception as exc:
            failure = str(exc) or "Conversion provider unavailable"
            for currency in requested:
                output[currency] = {
                    "base_currency": currency, "target_currency": "USD",
                    "rate_direction": f"{currency}->USD", "pair": None,
                    "provider": "TradingView (unofficial)", "rate": None,
                    "observed_at": None, "retrieved_at": now.isoformat(),
                    "age_seconds": None, "status": "unavailable", "market_status": None,
                    "error": failure, "execution_usable": False,
                }
            return output
        quote_by_id = {str(quote.get("instrument_id")): quote for quote in quotes if isinstance(quote, dict)}
        live_max_age, display_max_age = self._age_limits()
        for currency in requested:
            candidates = [
                _candidate_rate(
                    currency, instrument, quote_by_id.get(instrument["instrument_id"]), now=now,
                    live_max_age_seconds=live_max_age, display_max_age_seconds=display_max_age,
                )
                for instrument in _rate_instruments(currency)
            ]
            usable = [candidate for candidate in candidates if candidate.get("rate") is not None]
            if usable:
                usable.sort(key=lambda item: (
                    item["status"] == "live",
                    _parse_time(item.get("observed_at")) or datetime.min.replace(tzinfo=UTC),
                ), reverse=True)
                output[currency] = usable[0]
            elif candidates:
                output[currency] = candidates[0]
            else:
                output[currency] = {
                    "base_currency": currency, "target_currency": "USD",
                    "rate_direction": f"{currency}->USD", "pair": None,
                    "provider": "TradingView (unofficial)", "rate": None,
                    "observed_at": None, "retrieved_at": now.isoformat(),
                    "age_seconds": None, "status": "unavailable", "market_status": None,
                    "error": "No verified conversion pair configured", "execution_usable": False,
                }
        return output

    def rate_for(self, currency: str, *, force: bool = False) -> dict[str, Any]:
        normalized = currency.strip().upper()
        return self.rates_for({normalized}, force=force).get(normalized, {
            "base_currency": normalized, "target_currency": "USD",
            "rate_direction": f"{normalized}->USD", "rate": None,
            "status": "unavailable", "execution_usable": False,
            "error": f"No verified conversion configured for {normalized}",
        })
