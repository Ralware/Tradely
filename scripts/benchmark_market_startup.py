"""Measure watchlist registration and bounded native/derived warming without external traffic."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.candle_repository import epoch  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.models import WatchlistItem  # noqa: E402
from app.providers.binance import BinanceProvider  # noqa: E402
from app.services.analytics_precompute import AnalyticsPrecompute  # noqa: E402
from app.services.market import MarketService  # noqa: E402


def run(size: int, path: Path) -> dict:
    clock = pd.Timestamp.now(tz="UTC")

    def fixture(request: httpx.Request) -> httpx.Response:
        resource = request.url.path.rsplit("/", 1)[-1]
        parameters = request.url.params
        if resource == "time":
            return httpx.Response(200, json={"serverTime": epoch(clock)})
        if resource == "exchangeInfo":
            return httpx.Response(200, json={"symbols": [{"symbol": parameters["symbol"], "status": "TRADING",
                                                           "isSpotTradingAllowed": True}]})
        width = {"15m": 900_000, "1d": 86_400_000}[parameters["interval"]]
        left = ((int(parameters["startTime"]) + width - 1) // width) * width
        right = min(int(parameters["endTime"]) + 1, left + 1000 * width)
        return httpx.Response(200, json=[[opened, "100", "105", "95", "102", "10", opened + width - 1]
                                         for opened in range(left, right, width)])

    provider = BinanceProvider(httpx.Client(base_url="https://fixture.invalid", transport=httpx.MockTransport(fixture)))
    market = MarketService(Settings(database_path=str(path), _env_file=None), binance=provider)
    db = market.repository.db
    symbols = [f"FIXTURE{index:02d}USDT" for index in range(size)]
    for symbol in symbols:
        instrument = db.resolve_instrument(symbol, "crypto", exchange="BINANCE")
        db.add_watchlist(WatchlistItem(instrument_id=instrument.instrument_id))
    queue = AnalyticsPrecompute(db, market)
    start = perf_counter()
    jobs = queue.enqueue_watchlist()
    registration = perf_counter() - start
    first = queue._claim()
    assert first and first["interval"] == "1d"

    def warm(symbol: str, interval: str) -> None:
        market.candles(symbol, market="crypto", exchange="BINANCE", interval=interval,
                       days={"1d": 90, "15m": 10, "45m": 7}[interval], full_history=False, end_at=clock)

    try:
        start = perf_counter()
        with ThreadPoolExecutor(max_workers=3) as pool:
            for interval in ("1d", "15m", "45m"):
                list(pool.map(lambda symbol: warm(symbol, interval), symbols))
        cold = perf_counter() - start
        calls = provider.metrics()["requests"]
        start = perf_counter()
        for interval in ("1d", "15m", "45m"):
            for symbol in symbols:
                warm(symbol, interval)
        warm_seconds = perf_counter() - start
        with closing(db.connect()) as con:
            pages = con.execute("PRAGMA page_count").fetchone()[0]
            page_size = con.execute("PRAGMA page_size").fetchone()[0]
            bars = con.execute("SELECT count(*) FROM market_candles").fetchone()[0]
        return {"instruments": size, "scheduled_jobs": jobs, "registration_seconds": round(registration, 3),
                "cold_seconds": round(cold, 3), "warm_seconds": round(warm_seconds, 3),
                "cold_fixture_http_calls": calls, "warm_http_calls": provider.metrics()["requests"] - calls,
                "candles": bars, "sqlite_bytes": pages * page_size,
                "frame_cache_estimated_bytes": market.metrics()["candles"]["memory_bytes"]}
    finally:
        market.close()


if __name__ == "__main__":
    with TemporaryDirectory(prefix="tradely-market-benchmark-", ignore_cleanup_errors=True) as directory:
        for count in (10, 25, 50):
            print(json.dumps(run(count, Path(directory) / f"{count}.sqlite3")), flush=True)
