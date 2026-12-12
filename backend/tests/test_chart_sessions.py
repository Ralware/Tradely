from datetime import UTC, datetime

from app.main import app
from conftest import loopback_client

client = loopback_client(app)


def epoch(instant: str) -> int:
    return int(datetime.fromisoformat(instant).replace(tzinfo=UTC).timestamp())


def test_regular_windows_honor_dst_exchange_holidays_and_early_closes():
    endpoint = "/api/market/session-windows"
    target = {"instrument_id": "global:NASDAQ:AAPL"}
    winter = client.get(endpoint, params={**target, "start": epoch("2026-01-12"), "end": epoch("2026-01-13")})
    summer = client.get(endpoint, params={**target, "start": epoch("2026-07-03"), "end": epoch("2026-07-07")})
    short = client.get(endpoint, params={**target, "start": epoch("2026-11-27"), "end": epoch("2026-11-28")})
    assert winter.json()["calendar"] == "XNYS"
    assert winter.json()["windows"] == [{"start": epoch("2026-01-12T14:30"), "end": epoch("2026-01-12T21:00")}]
    assert summer.json()["windows"] == [{"start": epoch("2026-07-06T13:30"), "end": epoch("2026-07-06T20:00")}]
    assert short.json()["windows"] == [{"start": epoch("2026-11-27T14:30"), "end": epoch("2026-11-27T18:00")}]


def test_regular_windows_split_exchange_breaks_and_tell_continuous_listings_apart():
    endpoint = "/api/market/session-windows"
    coverage = {"start": epoch("2026-01-12"), "end": epoch("2026-01-13")}
    hong_kong = client.get(endpoint, params={**coverage, "instrument_id": "global:HKEX:0700"})
    continuous = client.get(endpoint, params={**coverage, "instrument_id": "crypto:BINANCE:BTCUSDT"})
    assert hong_kong.json()["windows"] == [
        {"start": epoch("2026-01-12T01:30"), "end": epoch("2026-01-12T04:00")},
        {"start": epoch("2026-01-12T05:00"), "end": epoch("2026-01-12T08:00")},
    ]
    assert continuous.json()["status"] == "continuous"
    assert continuous.json()["windows"] == []
    assert client.get(endpoint, params={**coverage, "instrument_id": "invalid"}).status_code == 422
