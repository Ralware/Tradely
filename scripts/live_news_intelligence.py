"""Opt-in live check in an isolated DB. Print coverage, never publisher content."""

import time
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.config import Settings
from app.core.database import Database
from app.instruments.resolver import InstrumentResolver
from app.repositories.news_events import index_batch, read_events
from app.services.event_market_alignment import timeline
from app.services.event_worker import EventWorker
from app.services.market import MarketService
from app.services.news import NewsService


def main() -> None:
    with TemporaryDirectory() as folder:
        settings = Settings(
            database_path=str(Path(folder) / "live.sqlite3"),
            event_horizons=[5, 15, 60],
            news_google_search_key="",
            news_publisher_hosts=[],
            news_max_retries=0,
        )
        db = Database(settings.database_file)
        market = MarketService(settings, db)
        news = NewsService(db, InstrumentResolver(settings, db, market), settings)
        try:
            asset = news.resolve_instrument("NASDAQ:AAPL")
            news._refresh_one(asset)
            while index_batch(db):
                pass
            items, count = read_events(db, {"page_size": 100})
            print("Live AAPL event count", count)
            worker = EventWorker(db, market, settings)
            for item in items:
                pub = item["published_at"]
                if not pub or time.time() - pub > 28 * 86400:
                    continue
                grid = timeline(asset, pub, "1m", settings.event_horizons)
                if not grid or grid.closes[grid.targets[60]] + 1200 > time.time():
                    continue
                started = time.perf_counter()
                result = worker.analyze(
                    dict(instrument_id=item["instrument_id"], published=pub), time.time(), []
                )
                print(
                    "Seconds",
                    round(time.perf_counter() - started, 2),
                    "resolution",
                    result.get("resolution"),
                    "benchmark",
                    result.get("benchmark"),
                    "chart bars",
                    len(result["chart"]),
                )
                for row in result["horizons"]:
                    print(
                        row["minutes"],
                        row["status"],
                        "raw",
                        row["return_pct"] is not None,
                        "relative",
                        row["adjusted_pct"] is not None,
                    )
                if not any(row["return_pct"] is not None for row in result["horizons"]):
                    raise SystemExit("No live return available")
                return
            raise SystemExit("No eligible live event")
        finally:
            news.close()
            market.close()


if __name__ == "__main__":
    main()
