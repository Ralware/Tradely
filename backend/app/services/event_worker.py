"""Local single-process scheduler. SQLite is the queue and restart checkpoint."""

import json
import logging
import threading
import time
import zlib
from contextlib import closing
from typing import Any

import pandas as pd

from app.core.candle_finality import publication_delay
from app.core.config import Settings
from app.core.instruments import canonical_instrument, parse_instrument_id
from app.providers.base import ProviderError
from app.repositories.news_events import encode, index_batch, read_events
from app.services.event_market_alignment import (
    Timeline,
    compatible,
    final_bars,
    timeline,
    verified_key,
)
from app.services.event_market_reaction import blank, calculate
from app.services.event_studies import study

logger = logging.getLogger(__name__)


class EventWorker:
    def __init__(self, db: Any, market: Any, settings: Settings):
        self.db, self.market, self.settings = db, market, settings
        self.horizons = sorted(set(settings.event_horizons))
        if (
            not self.horizons
            or len(self.horizons) > 20
            or min(self.horizons) < 1
            or max(self.horizons) > 10080
        ):
            raise ValueError("Configure 1–20 event horizons in minutes between 1 and 10080")
        self.stop = threading.Event()
        self.threads: list[threading.Thread] = []
        self.blocked: dict[str, float] = {}
        self.config = encode(
            [
                1,
                self.horizons,
                settings.event_neutral_pct,
                settings.event_benchmarks,
                settings.event_download_days,
            ]
        )
        self.next_cleanup = 0.0

    def start(self):
        if not self.settings.event_worker_enabled or self.threads:
            return
        self.stop.clear()
        with closing(self.db.connect()) as c, c:
            c.execute("DELETE FROM event_benchmarks")
            c.executemany(
                "INSERT INTO event_benchmarks VALUES(?,?)", self.settings.event_benchmarks.items()
            )
            c.execute(
                "UPDATE event_instruments SET due=0 WHERE retired IS NULL AND config IS NOT ?",
                (self.config,),
            )
        for name, fn in (("index", self.index), ("reaction", self.run_one)):
            thread = threading.Thread(
                target=self._serve, args=(fn,), name="news-" + name, daemon=True
            )
            self.threads.append(thread)
            thread.start()

    def close(self):
        self.stop.set()
        for thread in self.threads:
            thread.join()
        self.threads.clear()

    def _serve(self, job):
        while not self.stop.is_set():
            try:
                busy = job()
            except Exception:
                logger.exception("Event worker failed")
                busy = False
            self.stop.wait(
                self.settings.event_poll_seconds if not busy or job == self.run_one else 0.1
            )

    def index(self) -> bool:
        count = index_batch(self.db)
        now = time.time()
        with closing(self.db.connect()) as c, c:
            if now >= self.next_cleanup:
                c.execute(
                    """DELETE FROM news_events WHERE created<? OR id IN
                  (SELECT id FROM news_events ORDER BY created DESC LIMIT -1 OFFSET ?)""",
                    (
                        now - self.settings.event_retention_days * 86400,
                        self.settings.event_max_records,
                    ),
                )
                if c.execute("SELECT changes()").fetchone()[0]:
                    c.execute("DELETE FROM event_studies WHERE result IS NOT NULL")
                c.commit()
                self.next_cleanup = now + 3600
            query = c.execute(
                "SELECT query FROM event_studies WHERE result IS NULL ORDER BY requested LIMIT 1"
            ).fetchone()
            if query:
                params = json.loads(query[0])
                revision = c.execute("PRAGMA data_version").fetchone()[0]
                events, _ = read_events(self.db, params, studies=True)
                result = study(events, params["horizon"], params["min_quality"])
                c.execute("BEGIN IMMEDIATE")
                if revision != c.execute("PRAGMA data_version").fetchone()[0]:
                    return True
                c.execute(
                    "UPDATE event_studies SET result=? WHERE query=?", (encode(result), query[0])
                )
        return bool(query or count)

    def benchmark(self, asset: dict) -> dict | None:
        default = {
            "crypto": "crypto:BINANCE:BTCUSDT",
            "global": "global:NYSEARCA:SPY",
            "india": "india:NSE:NIFTYBEES",
        }[asset["market"]]
        config = self.settings.event_benchmarks
        iid = config.get(asset["instrument_id"], config.get(asset["asset_type"], default))
        parsed = parse_instrument_id(iid)
        if not parsed or iid == asset["instrument_id"]:
            return None
        market, exchange, symbol = parsed
        row = self.db.get_instrument(iid)
        if not row and iid == default:
            row = canonical_instrument(symbol, market, exchange=exchange).model_dump()
        if row and compatible(asset, row):
            return row
        return None

    def load(
        self, asset: dict, grid: Timeline, resolution: str, now: float, deps: list
    ) -> tuple[dict, dict, bool]:
        key = verified_key(self.market, asset, resolution)
        if key is None:
            return {}, {}, False
        left, right = grid.start, grid.request_end(now)
        series, basis = self.market.series_state(key)
        failed = False
        # A seven-day trading-clock equity horizon extends beyond 30 calendar days.
        # Keep already-started analyses eligible through their final session.
        cutoff = grid.published + self.settings.event_download_days * 86400
        if self.settings.event_download_days and not grid.continuous:
            cutoff = max(cutoff, grid.stop + 3600)
        online = now <= cutoff
        if online and not self.stop.is_set() and self.blocked.get(key.provider_id, 0) <= now:
            try:
                frame, _ = self.market.candles(
                    asset["symbol"],
                    market=asset["market"],
                    exchange=asset["exchange"],
                    interval=resolution,
                    full_history=False,
                    start_at=pd.Timestamp(left, unit="s", tz="UTC"),
                    end_at=pd.Timestamp(right, unit="s", tz="UTC"),
                )
                failed = bool(frame.attrs.get("sync_error"))
                if failed:
                    self.blocked[key.provider_id] = now + max(30, self.settings.news_retry_seconds)
                series, basis = self.market.series_state(key)
            except ProviderError:
                failed = True
                self.blocked[key.provider_id] = now + max(30, self.settings.news_retry_seconds)
                frame = self.market.repository.read(series["id"], left * 1000, right * 1000)
        else:
            failed = online
            frame = self.market.repository.read(series["id"], left * 1000, right * 1000)
        revision = frame.attrs.get("data_revision", series["revision"])
        deps.append((series["id"], left * 1000, right * 1000, revision))
        frame.attrs["price_basis_status"] = basis[1]
        info = dict(
            source=key.provider_id,
            adjustment=key.adjustment_mode,
            revision=revision,
            action_basis=basis[0],
            basis_status=basis[1],
            provider_symbol=key.provider_symbol,
            cache_only=not online,
            provider_unavailable=failed,
        )
        return final_bars(frame, grid, now), info, failed

    def analyze(self, job: dict, now: float, deps: list) -> dict:
        asset = self.db.get_instrument(job["instrument_id"])
        pub = job["published"]
        if not pub or not asset or not verified_key(self.market, asset, "1m"):
            return self.empty("unsupported" if pub else "insufficient_data")
        benchmark = self.benchmark(asset)
        best = None
        score = -1
        for resolution in ("1m", "5m", "15m", "1h"):
            grid = timeline(asset, pub, resolution, self.horizons)
            if not grid:
                continue
            bars, info, failed = self.load(asset, grid, resolution, now, deps)
            lag = publication_delay(info["source"]).total_seconds()
            matched = (
                sum(i in bars for i in grid.targets.values()) if grid.anchor - 1 in bars else -1
            )
            if best is None or matched > score:
                best = (grid, bars, info, failed, resolution)
                score = matched
            if matched >= 0 and (matched or now < grid.closes[min(grid.targets.values())] + lag):
                break
        if best is None:
            return self.empty("unsupported")
        grid, bars, info, failed, resolution = best
        compare: dict = {}
        provenance: dict = {}
        bench_failed = False
        if benchmark and bars and verified_key(self.market, benchmark, resolution):
            compare, provenance, bench_failed = self.load(benchmark, grid, resolution, now, deps)
        result = calculate(
            grid,
            bars,
            source=info["source"],
            resolution=resolution,
            now=now,
            threshold=self.settings.event_neutral_pct,
            unit="base" if asset["market"] == "crypto" else "shares",
            benchmark=compare,
            failed=failed,
        )
        result.update(
            dataset=info,
            benchmark=benchmark["instrument_id"] if benchmark else None,
            benchmark_dataset=provenance,
            benchmark_unavailable=not any(
                r["benchmark_pct"] is not None for r in result["horizons"]
            )
            or bench_failed,
        )
        return result

    def empty(self, status: str) -> dict:
        return dict(
            status=status, horizons=[blank(m, status) for m in self.horizons], metrics={}, chart=[]
        )

    def run_one(self) -> bool:
        now = time.time()
        with closing(self.db.connect()) as c:
            row = c.execute(
                """SELECT * FROM event_instruments WHERE retired IS NULL AND due<=?
                ORDER BY due,published DESC LIMIT 1""",
                (now,),
            ).fetchone()
        if not row:
            return False
        job = dict(row)
        deps: list[tuple] = []
        try:
            result = self.analyze(job, now, deps)
            encode(result)
        except Exception:
            logger.exception("Event analysis failed for %s", job["event_id"])
            result = self.empty("provider_unavailable")
        if self.stop.is_set():
            return False
        finished = time.time()
        lag = publication_delay(result.get("source")).total_seconds()
        upcoming = [
            r["target_at"] + lag + 1
            for r in result["horizons"]
            if r["target_at"] and r["target_at"] + lag + 1 > now
        ]
        window = result["metrics"].get("window_end")
        if window and window + lag + 1 > now:
            upcoming.append(window + lag + 1)
        retry = (
            result["status"] == "provider_unavailable"
            or result.get("dataset", {}).get("provider_unavailable")
            or result.get("benchmark_dataset", {}).get("provider_unavailable")
            or (
                result.get("benchmark")
                and any(
                    r["status"] == "complete" and r["benchmark_pct"] is None
                    for r in result["horizons"]
                )
            )
            or any(
                r["status"] in {"partial", "insufficient_data"}
                and r["target_at"]
                and r["target_at"] + lag <= now
                for r in result["horizons"]
            )
        )
        if result.get("dataset", {}).get("cache_only"):
            retry = False
        failures = job["failures"] + 1 if retry else 0
        if retry and failures <= 6:
            upcoming.append(finished + min(3600, 60 * 2 ** (failures - 1)))
        due = min(upcoming, default=None)
        summary = {
            k: v for k, v in result.items() if k not in ("chart", "dataset", "benchmark_dataset")
        }
        key = job["event_id"], job["instrument_id"]
        with closing(self.db.connect()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute(
                "SELECT 1 FROM event_instruments WHERE event_id=? AND instrument_id=? AND retired IS NULL AND published IS ?",
                (*key, job["published"]),
            ).fetchone():
                return True
            for sid, _, _, revision in deps:
                if (
                    c.execute("SELECT revision FROM market_series WHERE id=?", (sid,)).fetchone()[0]
                    != revision
                ):
                    return True
            c.execute(
                """UPDATE event_instruments SET due=?,attempted=?,failures=?,status=?,benchmark=?,config=?
                WHERE event_id=? AND instrument_id=?""",
                (
                    due,
                    finished,
                    failures,
                    result["status"],
                    result.get("benchmark"),
                    self.config,
                    *key,
                ),
            )
            c.execute("DELETE FROM event_dependencies WHERE event_id=? AND instrument_id=?", key)
            c.executemany(
                "INSERT INTO event_dependencies VALUES(?,?,?,?,?)", [(*key, *d[:3]) for d in deps]
            )
            payload = zlib.compress(encode(result).encode())
            old = c.execute(
                "SELECT payload FROM event_reactions WHERE event_id=? AND instrument_id=? ORDER BY available DESC LIMIT 1",
                key,
            ).fetchone()
            if not old or old[0] != payload:
                c.execute(
                    "INSERT INTO event_reactions VALUES(?,?,?,?,?,?)",
                    (*key, finished, job["published"], encode(summary), payload),
                )
                c.execute("DELETE FROM event_studies WHERE result IS NOT NULL")
        return True
