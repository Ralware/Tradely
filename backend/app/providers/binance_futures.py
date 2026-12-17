"""Read-only public market data for verified Binance USDⓈ-M perpetual listings."""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from datetime import UTC, datetime
from typing import Any

import httpx

from app.providers.base import ProviderError, ProviderRateLimited
from app.providers.binance import BinanceProvider

REST_ORIGIN = "https://fapi.binance.com"


def optional_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def observed_at(epoch_ms: Any) -> str | None:
    stamp = optional_number(epoch_ms)
    try:
        return datetime.fromtimestamp(stamp / 1000, tz=UTC).isoformat() if stamp and stamp > 0 else None
    except (ValueError, OverflowError, OSError):
        return None


class BinanceFuturesPublic:
    """Separate request budget from Spot and avoid all account and trading APIs."""

    def __init__(self, client: httpx.Client | None = None) -> None:
        self.client = client or httpx.Client(base_url=REST_ORIGIN, timeout=4, follow_redirects=False)
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(3)
        self._recent: deque[float] = deque()
        self._blocked_until = 0.0
        self._catalogue: tuple[float, dict[str, dict[str, Any]]] = (0.0, {})
        self._catalogue_lock = threading.Lock()

    def close(self) -> None:
        self.client.close()

    def _get(self, endpoint: str, **params: Any) -> Any:
        with self._slots:
            with self._lock:
                now = time.monotonic()
                while self._recent and self._recent[0] <= now - 300:
                    self._recent.popleft()
                if now < self._blocked_until or len(self._recent) >= 120:
                    raise ProviderRateLimited("Binance futures request budget is cooling down")
                self._recent.append(now)
            try:
                response = self.client.get(endpoint, params=params)
                if response.status_code in {418, 429, 403, 451}:
                    with self._lock:
                        self._blocked_until = time.monotonic() + BinanceProvider._retry_after(response)
                    raise ProviderError("Binance futures market data is unavailable")
                response.raise_for_status()
                return response.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise ProviderError("Binance futures market data is unavailable") from exc

    def _perpetual(self, base: str, quote: str) -> dict[str, Any] | None:
        # Only exact base, quote and margin assets qualify for the association.
        # An identical-looking futures symbol can trade a different underlying.
        with self._catalogue_lock:
            expires_at, allowed = self._catalogue
            if time.monotonic() >= expires_at:
                response = self._get("/fapi/v1/exchangeInfo")
                rows = response.get("symbols") if isinstance(response, dict) else None
                if not isinstance(rows, list):
                    raise ProviderError("Binance futures returned an invalid listing catalogue")
                allowed = {
                    row["symbol"]: row for row in rows
                    if isinstance(row, dict) and isinstance(row.get("symbol"), str)
                    and row.get("contractType") == "PERPETUAL" and row.get("status") == "TRADING"
                }
                self._catalogue = (time.monotonic() + 900, allowed)
        row = allowed.get(base + quote)
        return row if row and row.get("baseAsset") == base and row.get("quoteAsset") == quote \
            and row.get("marginAsset") == quote else None

    def snapshot(self, base: str, quote: str) -> dict[str, Any]:
        contract = self._perpetual(base, quote)
        if contract is None:
            return {"status": "unmapped"}
        symbol = contract["symbol"]
        unavailable: list[str] = []

        def get(name: str, path: str, **params: Any) -> Any:
            try:
                return self._get(path, symbol=symbol, **params)
            except ProviderError:
                unavailable.append(name)
                return None

        def latest(name: str, path: str, fields: dict[str, str]) -> dict[str, Any] | None:
            data = get(name, path)
            if not isinstance(data, dict) or data.get("symbol") != symbol:
                return None
            stamp = observed_at(data.get("time", data.get("closeTime")))
            if stamp is None:
                return None
            return {"observed_at": stamp, **{label: optional_number(data.get(key)) for label, key in fields.items()}}

        def history(name: str, path: str, fields: dict[str, str], timestamp: str = "timestamp",
                    **params: Any) -> list[dict[str, Any]]:
            payload = get(name, path, **params)
            rows = {}
            for row in payload if isinstance(payload, list) else []:
                if not isinstance(row, dict) or ("symbol" in row and row["symbol"] != symbol):
                    continue
                stamp = observed_at(row.get(timestamp))
                values = {label: optional_number(row.get(key)) for label, key in fields.items()}
                if stamp and any(value is not None for value in values.values()):
                    rows[stamp] = {"observed_at": stamp, **values}
            return [rows[stamp] for stamp in sorted(rows)]

        return {
            "status": "available", "provider": "Binance USDⓈ-M Futures",
            "contract": {"symbol": symbol, "base": base, "quote": quote, "type": "perpetual"},
            "mark": latest("mark price", "/fapi/v1/premiumIndex",
                           {"price": "markPrice", "funding_rate": "lastFundingRate"}),
            "interest": latest("open interest", "/fapi/v1/openInterest", {"quantity": "openInterest"}),
            "volume": latest("24-hour futures volume", "/fapi/v1/ticker/24hr",
                             {"base_volume": "volume", "quote_volume": "quoteVolume"}),
            "open_interest_history": history("open interest history", "/futures/data/openInterestHist",
                                             {"quantity": "sumOpenInterest", "notional": "sumOpenInterestValue"}, period="1d", limit=30),
            "funding_history": history("funding history", "/fapi/v1/fundingRate",
                                       {"rate": "fundingRate"}, "fundingTime", limit=30),
            "account_ratios": history("account ratios", "/futures/data/globalLongShortAccountRatio",
                                      {"ratio": "longShortRatio"}, period="1d", limit=30),
            "top_position_ratios": history("top-trader position ratios", "/futures/data/topLongShortPositionRatio",
                                           {"ratio": "longShortRatio"}, period="1d", limit=30),
            "taker_volume": history("taker buy/sell volume", "/futures/data/takerlongshortRatio",
                                    {"buy": "buyVol", "sell": "sellVol"}, period="1d", limit=30),
            "unavailable": unavailable,
        }
