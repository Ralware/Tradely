from __future__ import annotations

import re
from typing import cast

from app.core.models import Instrument, Market
from app.core.timeframes import BINANCE_TIMEFRAMES, YAHOO_TIMEFRAMES

TRADINGVIEW_PROVIDER = "TradingView (unofficial)"  # archived provenance
BINANCE_PROVIDER = "Binance Spot"
YAHOO_PROVIDER = "Yahoo Finance"

# Exchange codes returned by Yahoo, with the canonical venue and ticker suffix.
YAHOO_VENUES: dict[str, tuple[Market, str, str, set[str]]] = {
    "NSE": ("india", ".NS", "INR", {"NSI"}),
    "BSE": ("india", ".BO", "INR", {"BSE", "BOM"}),
    "NASDAQ": ("global", "", "USD", {"NMS", "NGM", "NCM", "NAS"}),
    "NYSE": ("global", "", "USD", {"NYQ"}),
    "AMEX": ("global", "", "USD", {"ASE"}),
    "NYSEARCA": ("global", "", "USD", {"PCX", "ARC"}),
    "LSE": ("global", ".L", "GBP", {"LSE"}),
    "TSX": ("global", ".TO", "CAD", {"TOR"}),
    "XETRA": ("global", ".DE", "EUR", {"GER"}),
    "TSE": ("global", ".T", "JPY", {"JPX", "TYO"}),
    "HKEX": ("global", ".HK", "HKD", {"HKG"}),
    "ASX": ("global", ".AX", "AUD", {"ASX"}),
}




# Exchange and provider routing is deliberately explicit. A symbol is never
# looked up on a different exchange merely because it exists there.
MARKET_DEFAULTS: dict[str, dict[str, str]] = {
    "india": {
        "exchange": "NSE",
        "currency": "INR",
        "asset_type": "equity",
        "provider": YAHOO_PROVIDER,
    },
    "global": {
        "exchange": "NASDAQ",
        "currency": "USD",
        "asset_type": "equity",
        "provider": YAHOO_PROVIDER,
    },
    "crypto": {
        "exchange": "BINANCE",
        "currency": "USDT",
        "asset_type": "crypto",
        "provider": BINANCE_PROVIDER,
    },
}

ALLOWED_EXCHANGES: dict[str, set[str]] = {
    "india": {"NSE", "BSE"},
    "global": {venue for venue, fields in YAHOO_VENUES.items() if fields[0] == "global"},
    "crypto": {"BINANCE"},
}

CRYPTO_QUOTE_ASSETS = ("USDT", "USDC", "FDUSD", "BTC", "ETH", "BNB", "EUR", "TRY", "BRL", "GBP", "AUD", "USD")

_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9._&-]{0,29}$")


def split_crypto_pair(symbol: str) -> tuple[str, str] | None:
    """Split ``BTCUSDT`` into ``("BTC", "USDT")`` using verified quote assets.

    The longest matching quote suffix wins so ``ETHBTC`` is ETH/BTC and never
    ETHB/BTC. The quote asset is never assumed: an unknown suffix returns None.
    """
    value = symbol.strip().upper()
    for quote in sorted(CRYPTO_QUOTE_ASSETS, key=len, reverse=True):
        if len(value) > len(quote) and value.endswith(quote):
            return value[: -len(quote)], quote
    return None



def normalize_symbol(symbol: str, market: Market | str) -> str:
    value = symbol.strip().upper()
    if market == "crypto":
        # Accept BTC/USDT and BTC-USDT input but never append a quote asset the
        # owner did not select. The resulting pair must be explicit.
        value = value.replace("/", "").replace("-", "").replace("_", "")
    if not _SYMBOL_RE.fullmatch(value):
        raise ValueError("Invalid symbol format")
    if market == "crypto" and not any(
        len(value) > len(asset) and value.endswith(asset) for asset in CRYPTO_QUOTE_ASSETS
    ):
        raise ValueError(
            "Crypto instruments must use an exact supported pair, for example BTCUSDT"
        )
    return value


def resolve_exchange(market: Market, exchange: str | None) -> str:
    allowed = ALLOWED_EXCHANGES[market]
    value = (exchange or MARKET_DEFAULTS[market]["exchange"]).strip().upper()
    if value not in allowed:
        options = ", ".join(sorted(allowed))
        raise ValueError(f"{exchange or value!r} is not a supported {market} exchange; use {options}")
    return value


def provider_for(market: str, exchange: str) -> str:
    return MARKET_DEFAULTS[market]["provider"]


def provider_symbol_for(symbol: str, market: str, exchange: str) -> str:
    value = symbol.upper()
    if market == "crypto":
        return value
    suffix = YAHOO_VENUES[exchange][1]
    if suffix and value.endswith(suffix):
        return value
    return (value.replace(".", "-") if not suffix else value) + suffix


def instrument_id_for(symbol: str, market: Market, exchange: str) -> str:
    return f"{market}:{exchange.upper()}:{symbol.upper()}"


def canonical_instrument(
    symbol: str,
    market: Market,
    *,
    exchange: str | None = None,
    name: str | None = None,
    currency: str | None = None,
    asset_type: str | None = None,
    provider: str | None = None,
    provider_symbol: str | None = None,
) -> Instrument:
    exchange_code = resolve_exchange(market, exchange)
    clean_symbol = normalize_symbol(symbol, market)
    default_currency = YAHOO_VENUES[exchange_code][2] if market != "crypto" else MARKET_DEFAULTS[market]["currency"]
    resolved_currency = (currency or default_currency).strip().upper()
    resolved_asset_type = asset_type or MARKET_DEFAULTS[market]["asset_type"]
    if resolved_asset_type not in {"equity", "crypto"}:
        raise ValueError("asset_type must be equity or crypto")
    if market == "crypto" and resolved_asset_type != "crypto":
        raise ValueError("crypto market instruments must use asset_type crypto")
    if market != "crypto" and resolved_asset_type != "equity":
        raise ValueError("equity market instruments must use asset_type equity")
    base_currency: str | None = None
    quote_currency: str | None = None
    settlement_currency: str | None = None
    trading_pair: str | None = None
    if market == "crypto":
        pair = split_crypto_pair(clean_symbol)
        if pair is None:
            raise ValueError("Crypto instruments must use an exact supported pair")
        base_currency, quote_currency = pair
        settlement_currency = quote_currency
        trading_pair = f"{base_currency}/{quote_currency}"
        if resolved_currency == MARKET_DEFAULTS[market]["currency"]:
            resolved_currency = quote_currency
    else:
        base_currency = resolved_currency
        quote_currency = resolved_currency
        settlement_currency = resolved_currency
    return Instrument(
        instrument_id=instrument_id_for(clean_symbol, market, exchange_code),
        symbol=clean_symbol,
        name=(name or "").strip() or clean_symbol,
        market=market,
        exchange=exchange_code,
        currency=resolved_currency,
        asset_type=resolved_asset_type,  # type: ignore[arg-type]
        provider=(provider or "").strip() or provider_for(market, exchange_code),
        provider_symbol=(provider_symbol or "").strip()
        or provider_symbol_for(clean_symbol, market, exchange_code),
        display_name=(name or "").strip() or clean_symbol,
        base_currency=base_currency,
        quote_currency=quote_currency,
        settlement_currency=settlement_currency,
        trading_pair=trading_pair,
        supported_intervals=list(BINANCE_TIMEFRAMES if market == "crypto" else YAHOO_TIMEFRAMES),
    )


def parse_instrument_id(instrument_id: str) -> tuple[Market, str, str] | None:
    parts = instrument_id.split(":", 2)
    if len(parts) != 3:
        return None
    market, exchange, symbol = parts
    if market not in ALLOWED_EXCHANGES:
        return None
    try:
        verified = cast(Market, market)
        return verified, resolve_exchange(verified, exchange), normalize_symbol(symbol, verified)
    except ValueError:
        return None
