"""News identities do not confer charting or order capabilities."""

from __future__ import annotations

import re
from typing import Any

from app.core.instruments import YAHOO_VENUES, provider_symbol_for, split_crypto_pair
from app.instruments.catalogue_data import _ASSET_NAMES
from app.services.world_news import TOPICS as WORLD_TOPICS

CURRENCIES = {
    "EUR": ("Euro", "European Central Bank"),
    "USD": ("US Dollar", "Federal Reserve"),
    "GBP": ("British Pound", "Bank of England"),
    "JPY": ("Japanese Yen", "Bank of Japan"),
    "INR": ("Indian Rupee", "Reserve Bank of India"),
    "CHF": ("Swiss Franc", "Swiss National Bank"),
    "AUD": ("Australian Dollar", "Reserve Bank of Australia"),
    "CAD": ("Canadian Dollar", "Bank of Canada"),
    "NZD": ("New Zealand Dollar", "Reserve Bank of New Zealand"),
    "CNY": ("Chinese Yuan", "People's Bank of China"),
    "HKD": ("Hong Kong Dollar", "Hong Kong Monetary Authority"),
    "SGD": ("Singapore Dollar", "Monetary Authority of Singapore"),
    "MXN": ("Mexican Peso", "Bank of Mexico"),
    "ZAR": ("South African Rand", "South African Reserve Bank"),
}
METALS = {"XAU": "Gold", "XAG": "Silver", "XPT": "Platinum", "XPD": "Palladium"}
INDICES = {
    ("NSE", "NIFTY"): ("NIFTY 50", "^NSEI"),
    ("NSE", "BANKNIFTY"): ("NIFTY Bank", "^NSEBANK"),
    ("BSE", "SENSEX"): ("BSE SENSEX", "^BSESN"),
    ("SP", "SPX"): ("S&P 500", "^GSPC"),
    ("NASDAQ", "NDX"): ("Nasdaq 100", "^NDX"),
    ("TVC", "DJI"): ("Dow Jones Industrial Average", "^DJI"),
}
TOPICS = {
    **WORLD_TOPICS,
    "market": "global financial markets",
    "crypto": "cryptocurrency markets",
    "equity": "stock market earnings",
    "forex": "foreign exchange currencies",
    "commodity": "commodities futures prices",
    "index": "stock market indices",
    "etf": "ETF fund flows",
}
TEMPLATES = {
    "crypto": [
        '"{name}" (crypto OR blockchain OR token OR adoption OR regulation OR ETF)',
        '"{ticker}" (cryptocurrency OR token OR price OR ETF OR staking)',
        '"{name}" (mainnet OR upgrade OR governance OR partnership OR hack)',
    ],
    "equity": [
        '"{name}" (stock OR shares OR earnings OR analyst OR announcements)',
        '"{ticker}" {exchange} stock',
    ],
    "forex": [
        '"{base}/{quote}" forex outlook',
        '"{base_bank}" monetary policy',
        '"{quote_bank}" interest rates',
    ],
    "commodity": ['"{name}" price'],
    "index": ['"{name}" (market OR stocks OR outlook)', '"{name}" {exchange} trading'],
    "etf": ['"{name}" (ETF OR fund OR inflows)', '"{ticker}" ETF'],
}
CRYPTO_VENUES = {"BINANCE", "BYBIT", "OKX", "COINBASE", "KRAKEN", "BITSTAMP", "BITGET"}
FX_VENUES = {"FX", "FX_IDC", "OANDA", "FOREXCOM", "FXCM"}


def yahoo_symbol_for(instrument: dict[str, Any]) -> str:
    symbol = str(instrument.get("symbol") or "").strip().upper().removesuffix(".P")
    exchange = str(instrument.get("exchange") or "").upper()
    market = instrument.get("market")
    if not symbol:
        raise ValueError("Instrument has no symbol")
    if instrument.get("yahoo_symbol"):
        return str(instrument["yahoo_symbol"])
    if (exchange, symbol) in INDICES:
        return INDICES[exchange, symbol][1]
    if symbol.startswith("^") or symbol.endswith((".NS", ".BO")):
        return symbol
    if market in {"crypto", "futures"} or exchange in CRYPTO_VENUES:
        pair = split_crypto_pair(symbol.replace("-", ""))
        if pair and pair[1] in {"USD", "USDT", "USDC", "FDUSD"}:
            return pair[0] + "-USD"
        raise ValueError("No direct Yahoo listing for this quote currency")
    if market == "forex":
        return symbol + "=X"
    if market in {"commodity", "index"}:
        raise ValueError("No verified Yahoo listing")
    if market == "india" and exchange not in {"NSE", "BSE", "NSI", "BOM"}:
        raise ValueError("Unknown Indian venue")
    exchange = {"NSI": "NSE", "BOM": "BSE"}.get(exchange, exchange)
    if exchange in YAHOO_VENUES:
        return provider_symbol_for(symbol, YAHOO_VENUES[exchange][0], exchange)
    return symbol.replace(".", "-")


def identity(row: dict[str, Any]) -> dict[str, Any]:
    if row.get("topic"):
        return row
    symbol = row["symbol"].upper()
    exchange = str(row.get("exchange") or "").upper()
    tv = row.get("tradingview_symbol") or (f"{exchange}:{symbol}" if exchange else symbol)
    ticker = symbol.removesuffix(".P")
    name = str(row.get("description") or row.get("name") or ticker)
    kind = row.get("asset_type") or row.get("market")
    quote = row.get("quote_currency") or row.get("currency")
    base = ticker
    aliases = list(row.get("aliases") or [])
    if (exchange, ticker) in INDICES:
        name, kind = INDICES[exchange, ticker][0], "index"
    elif exchange in CRYPTO_VENUES or kind in {"crypto", "futures", "perpetual"}:
        kind = "crypto"
        pair = split_crypto_pair(ticker.replace("-", ""))
        if pair:
            base, quote = pair
        base = row.get("base_currency") or base
        name = name.split(" / ")[0].strip()
        if name.upper() in {symbol, ticker, base}:
            name = _ASSET_NAMES.get(base, "Harmony" if base == "ONE" else base)
        ticker = base
    elif exchange in FX_VENUES or kind == "forex":
        base, quote = ticker[:3], ticker[3:]
        if (
            len(ticker) != 6
            or quote not in CURRENCIES
            or base not in METALS | CURRENCIES
            or base == quote
        ):
            raise ValueError("Unsupported currency pair")
        if base in METALS:
            name, kind = METALS[base], "commodity"
        else:
            name, kind = f"{CURRENCIES[base][0]} / {CURRENCIES[quote][0]}", "forex"
            aliases.extend([f"{base}/{quote}", f"{base} {quote}"])
            if quote == "USD":
                aliases.extend(
                    [f"{CURRENCIES[base][0]} dollar", f"{CURRENCIES[base][0]} against the dollar"]
                )
    elif kind not in {"index", "commodity", "etf"}:
        kind = "equity"
    if kind == "equity":
        aliases.append(
            re.sub(
                r"(?i)\s+(?:incorporated|inc|corporation|corp|limited|ltd|plc|company)\.?$",
                "",
                name,
            )
        )
    try:
        yahoo = yahoo_symbol_for(
            {
                **row,
                "market": kind if kind in {"forex", "commodity", "index"} else row.get("market"),
            }
        )
    except ValueError:
        yahoo = None
    return {
        **row,
        "tradingview_symbol": tv,
        "entity": name,
        "ticker": ticker,
        "asset_class": kind,
        "base_asset": base,
        "quote_currency": quote,
        "contract": "perpetual" if symbol.endswith(".P") else None,
        "yahoo_symbol": yahoo,
        "aliases": sorted(
            {a for a in aliases if a and a.upper() not in {symbol, ticker} and a != name}
        ),
    }


def structured_listing(value: str, resolver: Any) -> dict | None:
    venue, _, symbol = value.upper().partition(":")
    if not symbol:
        symbol = venue.replace("/", "")
        venue = "FX" if symbol[:3] in CURRENCIES | METALS and symbol[3:] in CURRENCIES else ""
        if symbol in {"NIFTY", "BANKNIFTY"}:
            venue = "NSE"
    if not venue or not re.fullmatch(r"[A-Z0-9^][A-Z0-9.&_-]{0,39}", symbol):
        return None
    key = f"news:{venue}:{symbol}"
    if (venue, symbol) in INDICES or venue in FX_VENUES:
        market = (
            "index"
            if (venue, symbol) in INDICES
            else "commodity"
            if symbol[:3] in METALS
            else "forex"
        )
        row = identity(dict(exchange=venue, symbol=symbol, market=market, instrument_id=key))
        return {**row, "name": row["entity"]}
    if venue in CRYPTO_VENUES:
        spot = symbol.removesuffix(".P")
        pair = split_crypto_pair(spot)
        if not pair:
            return None
        listing = resolver.get(f"crypto:{venue}:{spot}")
        if listing and symbol == spot:
            return listing
        if listing or pair[0] in _ASSET_NAMES or pair[0] == "ONE":
            row = identity(
                {
                    **(listing or {}),
                    "instrument_id": key,
                    "symbol": symbol,
                    "market": "crypto",
                    "exchange": venue,
                }
            )
            return {**row, "name": row["entity"]}
    if venue in YAHOO_VENUES:
        return resolver.get(f"{YAHOO_VENUES[venue][0]}:{venue}:{symbol}")
    return None


def queries(target: dict, templates: dict | None = None) -> list[str]:
    if target.get("topic"):
        return [target["entity"]]
    kind = target["asset_class"]
    values = {
        "name": target["entity"],
        "ticker": target["ticker"],
        "exchange": target.get("exchange", ""),
        "base": target["base_asset"],
        "quote": target.get("quote_currency") or "",
    }
    for field in ("base", "quote"):
        values[field + "_bank"] = CURRENCIES.get(values[field], ("", ""))[1]
    formats = (templates or {}).get(kind) or TEMPLATES[kind]
    try:
        terms = [fmt.format_map(values)[:220] for fmt in formats[:4] if fmt.strip()]
    except (KeyError, ValueError, IndexError, AttributeError):
        terms = []
    return list(dict.fromkeys(terms)) or [fmt.format_map(values) for fmt in TEMPLATES[kind]]
