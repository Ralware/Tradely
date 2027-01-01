"""Opt-in smoke test. Reports provider counts without retaining article content."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.config import Settings
from app.core.database import Database
from app.instruments.resolver import InstrumentResolver
from app.services.news import NewsService
from app.services.news_analysis import analyze
from app.services.news_identity import identity


def main() -> None:
    failures = []
    with TemporaryDirectory() as folder:
        settings = Settings(database_path=str(Path(folder) / "test.sqlite3"), news_max_retries=0)
        db = Database(settings.database_file)
        service = NewsService(db, InstrumentResolver(settings, db), settings)
        try:
            with ThreadPoolExecutor(max_workers=3) as pool:
                for value in (
                    "NASDAQ:AAPL",
                    "BINANCE:SOLUSDT.P",
                    "NSE:RELIANCE",
                    "FX:EURUSD",
                    "OANDA:XAUUSD",
                ):
                    target = identity(service.resolve_instrument(value))
                    tasks = {
                        source: pool.submit(fetch)
                        for source, fetch in service._sources(target).items()
                    }
                    for name, future in tasks.items():
                        try:
                            rows = future.result()
                            relevant = [r for r in rows if analyze(r, target, datetime.now(UTC))]
                            print(
                                value,
                                name,
                                len(rows),
                                "received,",
                                len(relevant),
                                "accepted",
                                flush=True,
                            )
                        except Exception as exc:
                            status = getattr(exc, "status_code", None) or getattr(
                                getattr(exc, "response", None), "status_code", None
                            )
                            print(value, name, type(exc).__name__, status, flush=True)
                            failures.append(name)
        finally:
            service.close()
    if failures:
        raise SystemExit("One or more live requests failed")


if __name__ == "__main__":
    main()
