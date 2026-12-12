from __future__ import annotations

import httpx
from app.providers.binance_futures import BinanceFuturesPublic, optional_number


def client_for(handler):
    return httpx.Client(base_url="https://fapi.binance.com", transport=httpx.MockTransport(handler))


def contract(**overrides):
    return {"symbol": "BTCUSDT", "baseAsset": "BTC", "quoteAsset": "USDT",
            "marginAsset": "USDT", "contractType": "PERPETUAL", "status": "TRADING", **overrides}


def test_derivatives_require_exact_active_perpetual_mapping():
    requested = []

    def handler(request):
        requested.append(request.url.path)
        return httpx.Response(200, json={"symbols": [contract(marginAsset="USD"), contract(contractType="CURRENT_QUARTER")]})

    with client_for(handler) as client:
        provider = BinanceFuturesPublic(client)
        assert provider.snapshot("BTC", "USDT") == {"status": "unmapped"}
        assert provider.snapshot("ETH", "USDT") == {"status": "unmapped"}
    assert requested == ["/fapi/v1/exchangeInfo"]


def test_derivatives_only_return_verified_contract_timestamped_observations():
    sample = 1_791_844_800_000

    def handler(request):
        path = request.url.path
        records = {
            "/fapi/v1/exchangeInfo": {"symbols": [contract()]},
            "/fapi/v1/premiumIndex": {"symbol": "BTCUSDT", "time": sample, "markPrice": "61000",
                                     "lastFundingRate": "0.000095"},
            "/fapi/v1/openInterest": {"symbol": "BTCUSDT", "time": sample, "openInterest": "15"},
            "/fapi/v1/ticker/24hr": {"symbol": "BTCUSDT", "closeTime": sample, "volume": "35",
                                     "quoteVolume": "42"},
            "/futures/data/openInterestHist": [
                {"symbol": "BTCUSDT", "timestamp": sample + 86_400_000, "sumOpenInterest": "16"},
                {"symbol": "ETHUSDT", "timestamp": sample, "sumOpenInterest": "12"},
                {"symbol": "BTCUSDT", "timestamp": 0, "sumOpenInterest": "15"},
                {"symbol": "BTCUSDT", "timestamp": sample, "sumOpenInterest": "14", "sumOpenInterestValue": "1600"},
            ],
            "/fapi/v1/fundingRate": [{"symbol": "BTCUSDT", "fundingTime": sample, "fundingRate": "0.0001"}],
            "/futures/data/globalLongShortAccountRatio": [],
            "/futures/data/topLongShortPositionRatio": [],
        }
        if path != "/fapi/v1/exchangeInfo":
            assert request.url.params.get("symbol") == "BTCUSDT"
        if path.endswith("Ratio") or "/futures/data/" in path:
            assert request.url.params.get("period") == "1d"
            assert request.url.params.get("limit") == "30"
        return httpx.Response(200, json=records[path]) if path in records else httpx.Response(503)

    with client_for(handler) as client:
        payload = BinanceFuturesPublic(client).snapshot("BTC", "USDT")
    assert payload["status"] == "available"
    assert payload["mark"]["price"] == 61000
    assert payload["interest"]["quantity"] == 15
    assert payload["funding_history"][0]["rate"] == 0.0001
    assert [point["quantity"] for point in payload["open_interest_history"]] == [14, 16]
    assert payload["open_interest_history"][1]["notional"] is None
    assert payload["unavailable"] == ["taker buy/sell volume"]
    assert optional_number("NaN") is None
