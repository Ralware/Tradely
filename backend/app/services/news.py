from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.instruments import YAHOO_VENUES, split_crypto_pair
from app.providers.google_news import GoogleNewsProvider
from app.providers.news_metrics import metrics
from app.providers.publisher_metadata import enrich
from app.providers.world_news import FEEDS, CoolingDown, WorldProvider
from app.providers.yahoo_news import YahooFinanceNewsProvider, YahooNewsError, retry_seconds
from app.services.news_analysis import analyze, deduplicate, relevance_band
from app.services.news_identity import (
    CRYPTO_VENUES,
    TOPICS,
    identity,
    queries,
    structured_listing,
    yahoo_symbol_for,
)
from app.services.news_ranking import rank
from app.services.world_news import TOPICS as WORLD_TOPICS
from app.services.world_news import discovery, targets

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _name_key(value: str) -> str:
    value = value.casefold()
    value = re.sub(
        r"\b(incorporated|inc|corporation|corp|company|co|limited|ltd|plc|class [a-z])\b",
        " ",
        value,
    )
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


class CircuitOpen(Exception):
    """No upstream request was made during a transport outage."""

    def __init__(self, seconds: int):
        self.retry_after = seconds


class NewsService:
    """SQLite-backed stale-while-revalidate multi-provider news service."""

    def __init__(
        self,
        db: Any,
        resolver: Any,
        settings: Any,
        provider: YahooFinanceNewsProvider | None = None,
    ):
        self.db = db
        self.resolver = resolver
        self.settings = settings
        self.provider = provider or YahooFinanceNewsProvider(
            timeout_seconds=float(getattr(settings, "news_timeout_seconds", 8.0)),
            max_retries=int(getattr(settings, "news_max_retries", 2)),
        )
        self.google = (
            GoogleNewsProvider(settings)
            if getattr(settings, "news_google_enabled", False)
            else None
        )
        self.world = WorldProvider(
            float(getattr(settings, "news_timeout_seconds", 8)),
            days=getattr(settings, "news_discovery_days", 7),
        )
        # Separate the discovery queues so a DOC delay never occupies the RSS pool.
        self._discovery = {
            name: ThreadPoolExecutor(max_workers=1, thread_name_prefix=name)
            for name in ("GDELT", "Google News")
        }
        self._next_request: dict[str, float] = {}
        self._outages: dict[str, int] = {}
        self._resume: dict[str, float] = {}
        self._io = ThreadPoolExecutor(
            max_workers=max(2, min(16, int(getattr(settings, "news_max_concurrency", 3)))),
            thread_name_prefix="news-provider",
        )
        self._blocked: dict[str, str] = {}
        self._limits = threading.Lock()
        self._identities: dict[str, tuple[float, dict]] = {}
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, min(4, int(getattr(settings, "news_max_concurrency", 3)))),
            thread_name_prefix="tradely-news",
        )
        # Topic jobs coordinate independent provider futures. A delayed DOC
        # request must not block instrument refreshes or another topic's RSS.
        self._topics = ThreadPoolExecutor(
            max_workers=len(WORLD_TOPICS), thread_name_prefix="news-topic"
        )
        self._guard = threading.Lock()
        self._futures: dict[str, Future[Any]] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_watchlist_refresh = 0.0

    def close(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._executor.shutdown(wait=True, cancel_futures=True)
        self._topics.shutdown(wait=True, cancel_futures=True)
        for queue in self._discovery.values():
            queue.shutdown(wait=True, cancel_futures=True)
        self._io.shutdown(wait=True, cancel_futures=True)
        if self.google:
            self.google.close()
        self.world.close()
        self.provider.close()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._watchlist_loop, name="tradely-news-watchlist", daemon=True
        )
        self._thread.start()

    def _watchlist_loop(self) -> None:
        interval = max(30, int(getattr(self.settings, "news_watchlist_refresh_seconds", 300)))
        while not self._stop.wait(min(interval, 30)):
            if time.monotonic() - self._last_watchlist_refresh >= interval:
                self.refresh_watchlist()

    def refresh_watchlist(self) -> int:
        self._last_watchlist_refresh = time.monotonic()
        scheduled = 0
        try:
            states = {row["instrument_id"]: row for row in self.db.list_news_cache_states()}
            watchlist = self.db.get_watchlist()
            watchlist.sort(
                key=lambda row: (
                    states.get(row.get("instrument_id"), {}).get("last_attempt_at") or ""
                )
            )
            for item in watchlist:
                instrument_id = str(item.get("instrument_id") or "")
                if not instrument_id:
                    continue
                state = states.get(instrument_id)
                if (
                    state
                    and state["status"] == "ok"
                    and (state.get("expires_at") or "") > _iso(_now())
                ):
                    continue
                try:
                    instrument = self.resolve_instrument(instrument_id=instrument_id)
                except ValueError:
                    continue
                if self.request_refresh(instrument):
                    scheduled += 1
        except Exception:
            logger.exception("Unable to schedule cached news refresh for watchlist")
        return scheduled

    def _remember(self, key: str, row: dict) -> dict:
        with self._guard:
            if len(self._identities) >= 1024:
                self._identities.pop(next(iter(self._identities)))
            self._identities[key] = (
                time.monotonic() + getattr(self.settings, "news_identity_seconds", 86400),
                row,
            )
        return row

    def resolve_instrument(
        self, query: str | None = None, instrument_id: str | None = None
    ) -> dict:
        key = instrument_id or (query or "").strip().upper()
        with self._guard:
            cached = self._identities.get(key)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        if instrument_id and instrument_id.startswith("news:"):
            state = self.db.news_cache_state(instrument_id)
            if state and state.get("identity_json"):
                saved = json.loads(state["identity_json"])
                if saved["expires_at"] > _iso(_now()) and saved["row"].get("instrument_id") == key:
                    return saved["row"]
            query = instrument_id.removeprefix("news:")
            instrument_id = None
        row = self._resolve(query, instrument_id)
        if key.startswith("news:") and row.get("instrument_id") != key:
            raise ValueError("Listing identity changed")
        return self._remember(key, row)

    def _resolve(
        self, query: str | None = None, instrument_id: str | None = None
    ) -> dict[str, Any]:
        if instrument_id:
            instrument = self.resolver.get(instrument_id)
            if instrument:
                return instrument
            raise ValueError("No supported instrument matches that identifier")
        value = (query or "").strip()
        if (
            not value
            or len(value) > 120
            or not re.fullmatch(r"[\w.:^&/= -]+", value, flags=re.UNICODE)
        ):
            raise ValueError("Enter a valid ticker or company name")
        structured = structured_listing(value, self.resolver)
        if structured:
            return structured
        if ":" in value:
            for row in self._discovered(value):
                if row["instrument_id"] == "news:" + value.upper():
                    return row
            raise ValueError("Unknown exchange or listing")
        try:
            return self.resolver.resolve_or_raise(value)
        except Exception as original:
            # Yahoo suffixes are only translated through the explicit NSE/BSE mapping.
            match = re.fullmatch(r"([A-Z0-9&-]+)\.(NS|BO)", value.upper())
            if match:
                market, exchange = "india", "NSE" if match.group(2) == "NS" else "BSE"
                result = self.resolver.resolve(match.group(1), market=market, exchange=exchange)
                if result.get("status") == "resolved" and result.get("instrument"):
                    return result["instrument"]
            # Prefer a verified catalogue listing. Keep external results news-only.
            try:
                candidates = self.provider.search_instruments(value)
                for candidate in candidates:
                    mapped = self._map_yahoo_candidate(candidate)
                    if mapped and candidate["yahoo_symbol"].casefold() == value.casefold():
                        return mapped
                for discovered in self._discovered(value, candidates):
                    if discovered["yahoo_symbol"] == value.upper():
                        return discovered
            except YahooNewsError:
                pass
            raise original

    def _map_yahoo_candidate(self, candidate: dict[str, Any]) -> dict[str, Any] | None:
        yahoo_symbol = str(candidate.get("yahoo_symbol") or "").upper()
        try:
            instrument = self.resolver.resolve_or_raise(yahoo_symbol)
            expected_yahoo = yahoo_symbol_for(instrument)
            if expected_yahoo == yahoo_symbol and _name_key(
                str(instrument.get("name") or "")
            ) == _name_key(str(candidate.get("name") or "")):
                return instrument
        except Exception:
            pass
        match = re.fullmatch(r"([A-Z0-9&-]+)\.(NS|BO)", yahoo_symbol)
        if match:
            market, exchange = "india", "NSE" if match.group(2) == "NS" else "BSE"
            try:
                result = self.resolver.resolve(match.group(1), market=market, exchange=exchange)
                instrument = (
                    result.get("instrument") if result.get("status") == "resolved" else None
                )
                if instrument and _name_key(str(instrument.get("name") or "")) == _name_key(
                    str(candidate.get("name") or "")
                ):
                    return instrument
            except Exception:
                pass
        crypto_match = re.fullmatch(r"([A-Z0-9]+)-USD", yahoo_symbol)
        if crypto_match:
            try:
                result = self.resolver.resolve(crypto_match.group(1) + "USDT", market="crypto")
                instrument = (
                    result.get("instrument") if result.get("status") == "resolved" else None
                )
                yahoo_name = _name_key(str(candidate.get("name") or ""))
                if instrument and yahoo_symbol_for(instrument) == yahoo_symbol:
                    internal_name = _name_key(str(instrument.get("name") or ""))
                    if yahoo_name.removesuffix(" usd") == internal_name:
                        return instrument
            except Exception:
                pass
        return None

    def _discovered(self, value: str, candidates: list[dict] | None = None) -> list[dict]:
        venue, _, ticker = value.upper().rpartition(":")
        pair = split_crypto_pair(ticker.removesuffix(".P")) if venue in CRYPTO_VENUES else None
        search = pair[0] + "-USD" if pair else ticker
        if venue in YAHOO_VENUES:
            suffix = YAHOO_VENUES[venue][1]
            search = ticker.removesuffix(suffix) + suffix
        results = []
        for candidate in (
            candidates if candidates is not None else self.provider.search_instruments(search)
        ):
            yahoo = candidate["yahoo_symbol"]
            kind = {
                "ETF": "etf",
                "INDEX": "index",
                "FUTURE": "commodity",
                "CURRENCY": "forex",
                "CRYPTOCURRENCY": "crypto",
                "EQUITY": "equity",
            }.get(str(candidate.get("quote_type")))
            if not kind:
                continue
            if pair and (yahoo != search or kind != "crypto"):
                continue
            if venue and yahoo != search:
                continue
            if venue and venue != "YAHOO" and not pair and venue not in YAHOO_VENUES:
                continue
            if venue in YAHOO_VENUES and candidate.get("exchange_code") not in YAHOO_VENUES[venue][
                3
            ] | {venue}:
                continue
            code = venue or "YAHOO"
            symbol = ticker if venue else yahoo
            name = candidate["name"]
            if kind == "crypto":
                name = name.removesuffix(" USD")
            if kind == "forex":
                symbol = symbol.removesuffix("=X")
            if not re.fullmatch(r"[A-Z0-9^.=&_-]{1,40}", symbol):
                continue
            row = dict(
                instrument_id=f"news:{code}:{ticker if venue else yahoo}",
                exchange=code,
                symbol=symbol,
                market=kind,
                asset_type=kind,
                name=name,
                yahoo_symbol=yahoo,
                currency=YAHOO_VENUES[venue][2]
                if venue in YAHOO_VENUES
                else candidate.get("currency"),
            )
            try:
                identity(row)
            except ValueError:
                continue
            results.append(row)
        return results

    def search_instruments(self, query: str) -> dict[str, Any]:
        value = query.strip()
        if not 1 <= len(value) <= 120 or not re.fullmatch(r"[\w.:^&/= -]+", value):
            raise ValueError("Enter a valid instrument or exchange symbol")
        matches = []
        try:
            special = structured_listing(value, self.resolver)
            if special:
                matches.append(special)
        except ValueError:
            pass
        if not matches and ":" not in value and hasattr(self.resolver, "search"):
            result = self.resolver.search(value, limit=8)
            for item in [result.get("instrument"), *result.get("candidates", [])]:
                if item:
                    listing = self.resolver.get(item["instrument_id"])
                    if listing:
                        matches.append(listing)
        if not matches:
            if hasattr(self.resolver, "search"):
                matches.extend(self._discovered(value))
            else:
                matches = [
                    mapped
                    for item in self.provider.search_instruments(value)
                    if (mapped := self._map_yahoo_candidate(item))
                ]
        results = {}
        for row in matches:
            instrument_id = row["instrument_id"]
            target = identity(row)
            self._remember(instrument_id, row)
            results[instrument_id] = {
                **target,
                "instrument_type": target["asset_class"],
                "instrument": row,
            }
        return {
            "query": value,
            "items": list(results.values()),
            "count": len(results),
            "provider": "Tradely",
        }

    def request_refresh(self, instrument: dict[str, Any], *, respect_cooldown: bool = True) -> bool:
        instrument_id = str(instrument.get("instrument_id") or "")
        if not instrument_id:
            return False
        with self._guard:
            if instrument_id in self._futures and not self._futures[instrument_id].done():
                return False
            if self._stop.is_set() or len(self._futures) >= max(
                1, getattr(self.settings, "news_queue_size", 32)
            ):
                return False
            # Read and reserve the cooldown together. A fast provider may finish
            # before the next caller acquires the lock.
            now = _now()
            if respect_cooldown:
                state = self.db.news_cache_state(instrument_id)
                if (
                    state
                    and state["status"] == "ok"
                    and (state.get("expires_at") or "") > _iso(now)
                ):
                    return False
                if state and state["status"] == "error":
                    statuses = json.loads(state.get("providers_json") or "{}")
                    if statuses and all(
                        info.get("retry_at", "") > _iso(now) for info in statuses.values()
                    ):
                        return False
                cooldown = max(5, int(getattr(self.settings, "news_refresh_cooldown_seconds", 30)))
                if state and state.get("last_attempt_at"):
                    try:
                        attempted = datetime.fromisoformat(
                            str(state["last_attempt_at"])
                        ).astimezone(UTC)
                        if (now - attempted).total_seconds() < cooldown:
                            return False
                    except ValueError:
                        pass
            self.db.begin_news_refresh(
                instrument_id=instrument_id,
                symbol=str(instrument.get("symbol") or "").upper(),
                attempted_at=_iso(now),
                identity_json=json.dumps(
                    {
                        "row": instrument,
                        "expires_at": _iso(
                            now
                            + timedelta(
                                seconds=getattr(self.settings, "news_identity_seconds", 86400)
                            )
                        ),
                    }
                )
                if instrument_id.startswith("news:")
                else None,
            )
            executor = self._topics if instrument.get("topic") in WORLD_TOPICS else self._executor
            future = executor.submit(
                self._refresh_one,
                instrument if respect_cooldown else {**instrument, "_force": True},
            )
            self._futures[instrument_id] = future
        # add_done_callback may execute synchronously for a completed request.
        # Register outside the lock acquired by _forget_future.
        future.add_done_callback(lambda _done: self._forget_future(instrument_id))
        return True

    def _forget_future(self, instrument_id: str) -> None:
        with self._guard:
            current = self._futures.get(instrument_id)
            if current and current.done():
                self._futures.pop(instrument_id, None)

    def _sources(self, target: dict) -> dict:
        def terms() -> list[str]:
            return queries(target, getattr(self.settings, "news_templates", None))

        scope = target.get("topic")
        if scope in WORLD_TOPICS:
            slot = int(time.time() // max(60, getattr(self.settings, "news_general_seconds", 600)))
            rss, doc = discovery(scope, slot)
            jobs: dict[str, Callable[[], list[dict]]] = {}
            if self.google:
                client = self.google
                jobs["Google News"] = lambda: client.fetch(rss, recent=True)
            if getattr(self.settings, "news_gdelt_enabled", False):
                jobs["GDELT"] = lambda: self.world.fetch("GDELT", doc)
            if getattr(self.settings, "news_official_enabled", False):

                def official(name: str):
                    return lambda: self.world.fetch(name)

                for name, (_, _, topic) in FEEDS.items():
                    if (
                        scope == "world"
                        or (scope == "general" and topic in ("Science", "Disasters"))
                        or (topic == "Economics" and scope in ("economics", "finance"))
                        or (
                            topic == "Geopolitics"
                            and scope in ("geopolitics", "politics", "conflict")
                        )
                    ):
                        jobs[name] = official(name)
            return jobs

        yahoo = target.get("yahoo_symbol")
        sources = {
            "Yahoo Finance": (lambda: self.provider.get_symbol_articles(yahoo, target["entity"]))
            if yahoo
            else (lambda: self.provider.discover(target["entity"]))
        }
        if self.google:
            google = self.google
            sources["Google News"] = lambda: google.fetch(terms())
            if google.search_enabled:
                sources["Google Search"] = lambda: google.fetch(terms(), search=True)
        return sources

    def _fetch(self, fetch: Callable[[], list[dict]]) -> list[dict]:
        rows = fetch()
        hosts = getattr(self.settings, "news_publisher_hosts", [])
        if hosts:
            remaining = 2
            for i, row in enumerate(rows):
                if not remaining:
                    break
                if urlsplit(row["article_url"]).hostname in hosts:
                    remaining -= 1
                    rows[i] = enrich(row, hosts)
        return rows

    def _measure_fetch(self, name: str, fetch: Callable[[], list[dict]], stats: dict) -> list[dict]:
        if name in self._discovery:
            # These queues are serial per provider. Stop queued requests too.
            remaining = self._resume.get(name, 0) - time.monotonic()
            if remaining > 0:
                stats["cache"] = "circuit_open"
                raise CircuitOpen(int(remaining) + 1)
            delay = self._next_request.get(name, 0) - time.monotonic()
            if delay > 0 and self._stop.wait(delay):
                raise CoolingDown(1)
            self._next_request[name] = time.monotonic() + (10.1 if name == "GDELT" else 1.0)
        with self._limits:
            blocked = self._blocked.get(name)
        if blocked and blocked > _iso(_now()):
            raise CoolingDown(
                max(1, int((datetime.fromisoformat(blocked) - _now()).total_seconds()) + 1)
            )
        token = metrics.set(stats)
        started = time.monotonic()
        try:
            rows = self._fetch(fetch)
            if name in self._discovery:
                self._outages[name] = 0
            stats["retrieved"] = max(stats["retrieved"], len(rows))
            stats["parsed"] = len(rows)
            return rows
        except Exception as exc:
            response = getattr(exc, "response", None)
            status = getattr(exc, "status_code", None) or getattr(response, "status_code", None)
            if name in self._discovery and (
                isinstance(exc, httpx.TransportError) or status in (500, 502, 503, 504)
            ):
                failures = self._outages.get(name, 0) + 1
                self._outages[name] = failures
                if failures >= 2:
                    self._resume[name] = time.monotonic() + min(
                        900, 120 * 2 ** min(3, failures - 2)
                    )
            if status == 429:
                seconds = max(
                    60,
                    getattr(exc, "retry_after", 0) or 0,
                    retry_seconds(getattr(response, "headers", {}).get("Retry-After", "")),
                )
                with self._limits:
                    self._blocked[name] = _iso(_now() + timedelta(seconds=seconds))
            raise
        finally:
            stats["duration_ms"] = round((time.monotonic() - started) * 1000)
            metrics.reset(token)

    def _refresh_one(self, instrument: dict) -> None:
        key = instrument["instrument_id"]
        symbol = instrument["symbol"]
        now = _now()
        state = self.db.news_cache_state(key) or {}
        previous = json.loads(state.get("providers_json") or "{}")
        ttl = (
            getattr(self.settings, "news_general_seconds", 600)
            if instrument.get("topic")
            else getattr(self.settings, "news_cache_seconds", 300)
        )
        cutoff = now - timedelta(days=max(1, getattr(self.settings, "news_retention_days", 30)))
        statuses: dict[str, dict] = {}
        try:
            target = identity(instrument)
            jobs = {}
            listings = (
                targets(self.db, getattr(self.settings, "news_research_targets", {}))
                if target.get("topic") in WORLD_TOPICS
                else {}
            )
            for name, fetch in self._sources(target).items():
                prior = previous.get(name, {})
                if not instrument.get("_force") and max(
                    prior.get("retry_at", ""), prior.get("refresh_at", "")
                ) > _iso(now):
                    statuses[name] = {**prior, "cache": "retained"}
                    continue
                with self._limits:
                    blocked = self._blocked.get(name, "")
                if blocked > _iso(now):
                    statuses[name] = {
                        **prior,
                        "status": "unavailable",
                        "cache": "cooldown",
                        "rate_limited": True,
                        "error": "http_429",
                        "retry_at": blocked,
                    }
                    continue
                stats = {
                    "cache": "miss",
                    "retrieved": 0,
                    "parsed": 0,
                    "classified": 0,
                    "persisted": 0,
                    "rejected": 0,
                    "rejections": {},
                    "http_status": None,
                    "duration_ms": 0,
                    "category_counts": {},
                    "last_success": prior.get("last_success"),
                    "last_failure": prior.get("last_failure"),
                }
                pool = self._discovery.get(name, self._io)
                jobs[pool.submit(self._measure_fetch, name, fetch, stats)] = (name, stats)
                statuses[name] = {"status": "pending"}
            for future in as_completed(jobs):
                name, stats = jobs[future]
                try:
                    articles = []
                    classified = 0
                    for raw in future.result():
                        article = analyze(
                            raw, target, now, getattr(self.settings, "news_weights", None)
                        )
                        if article:
                            classified += 1
                        if article and _iso(cutoff) <= (
                            article.get("published_at") or _iso(now)
                        ) <= _iso(now):
                            article["observed_at"] = _iso(_now())
                            analysis = article["analysis"]
                            if listings and article.get("published_at"):
                                analysis["research_targets"] = [
                                    {**listing, "hypothesis": label}
                                    for label in analysis.get("research_hypotheses", [])
                                    for listing in listings.get(label, [])
                                ][:4]
                            articles.append(article)
                    statuses[name] = {
                        **stats,
                        "status": "available",
                        "last_success": _iso(_now())
                        if stats["cache"] == "miss"
                        else stats.get("last_success"),
                        "classified": classified,
                        "rejected": stats["retrieved"] - len(articles),
                        "rejections": {
                            "parse_or_provider_filter": stats["retrieved"] - stats["parsed"],
                            "off_topic_or_invalid": stats["parsed"] - classified,
                            "outside_retention": classified - len(articles),
                        },
                        "persisted": 0,
                        "category_counts": {
                            category: sum(category in a["analysis"]["categories"] for a in articles)
                            for category in {
                                c for a in articles for c in a["analysis"]["categories"]
                            }
                        },
                        "rate_limited": False,
                        "count": len(articles),
                        "refresh_at": _iso(now + timedelta(seconds=ttl)),
                    }
                except Exception as exc:
                    code = getattr(exc, "status_code", None) or getattr(
                        getattr(exc, "response", None), "status_code", None
                    )
                    failures = previous.get(name, {}).get("failures", 0) + 1
                    delay = min(
                        3600,
                        max(5, getattr(self.settings, "news_retry_seconds", 60))
                        * 2 ** min(6, failures - 1),
                    )
                    headers = getattr(getattr(exc, "response", None), "headers", {})
                    delay = max(
                        delay,
                        getattr(exc, "retry_after", 0) or 0,
                        retry_seconds(headers.get("Retry-After", "")),
                    )
                    if name in self._discovery:
                        delay = max(delay, int(self._resume.get(name, 0) - time.monotonic()) + 1)
                    retry_at = _iso(_now() + timedelta(seconds=delay))
                    if code == 429:
                        with self._limits:
                            self._blocked[name] = max(self._blocked.get(name, ""), retry_at)
                    statuses[name] = {
                        **stats,
                        "last_failure": stats["last_failure"]
                        if isinstance(exc, (CoolingDown, CircuitOpen))
                        else _iso(_now()),
                        "http_status": code or stats.get("http_status"),
                        "rate_limited": code == 429 or isinstance(exc, CoolingDown),
                        "status": "unavailable",
                        "failures": failures,
                        "error": f"http_{code}" if code else type(exc).__name__,
                        "retry_at": retry_at,
                    }
                    continue
                # Publish successful providers immediately, even if a peer is slow.
                self.db.save_news_refresh(
                    instrument_id=key,
                    symbol=symbol,
                    articles=articles,
                    attempted_at=_iso(now),
                    expires_at=_iso(now + timedelta(seconds=ttl)),
                    providers=statuses,
                    link_limit=getattr(self.settings, "news_links_per_instrument", 500),
                    cutoff=_iso(cutoff),
                    provider_name=name,
                )
            if any(status["status"] == "available" for status in statuses.values()):
                retries = [
                    status.get("retry_at") or status["refresh_at"] for status in statuses.values()
                ]
                self.db.save_news_refresh(
                    instrument_id=key,
                    symbol=symbol,
                    articles=[],
                    attempted_at=_iso(now),
                    expires_at=min([_iso(now + timedelta(seconds=ttl)), *retries]),
                    providers=statuses,
                    link_limit=getattr(self.settings, "news_links_per_instrument", 500),
                )
                return
            error = next(
                (status["error"] for status in statuses.values() if "error" in status),
                "provider_unavailable",
            )
        except Exception:
            logger.exception("Could not process news refresh")
            error = "internal_error"
        self.db.mark_news_refresh_failure(
            instrument_id=key,
            symbol=symbol,
            attempted_at=_iso(now),
            provider_status="unavailable",
            error_code=error,
            providers=statuses,
        )

    def _feed(
        self,
        key: str | None,
        states: list[dict],
        *,
        page: int,
        page_size: int,
        query: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        category: str | None = None,
        geography: str | None = None,
        publisher: str | None = None,
        sentiment: str | None = None,
        sort: str = "relevance",
    ) -> dict:
        rows = deduplicate(self.db.ranked_candidates(key, date_from, date_to))
        for row in rows:
            row["relevance_band"] = relevance_band(row["relevance_score"])
        publishers = sorted(
            {a["publisher"] for r in rows for a in r["attributions"] if a["publisher"]}
        )
        categories = sorted({category_name for row in rows for category_name in row["categories"]})
        locations = sorted(
            {place for row in rows for place in row.get("countries", []) + row.get("regions", [])}
        )
        if geography:
            rows = [r for r in rows if geography in r.get("countries", []) + r.get("regions", [])]
        if query:
            rows = [
                r
                for r in rows
                if query.casefold()
                in " ".join(r.get(k) or "" for k in ("title", "summary", "publisher")).casefold()
            ]
        if publisher:
            matches = []
            for row in rows:
                credit = next((a for a in row["attributions"] if a["publisher"] == publisher), None)
                if credit:
                    if row["publisher"] != publisher:
                        row.update(
                            publisher=publisher,
                            article_url=credit["url"],
                            title=credit["title"],
                            summary=credit["summary"],
                            published_at=credit["published_at"],
                            provider_seen_at=credit.get("provider_seen_at"),
                            published_at_us=credit["published_at_us"],
                        )
                    matches.append(row)
            rows = matches
        if category:
            rows = [r for r in rows if category in r["categories"]]
        if sentiment:
            rows = [r for r in rows if r["sentiment"] == sentiment]
        objective = (
            "watchlist" if not key else key[6:] if key.startswith("topic:") else "instrument"
        )
        rows = rank(rows, objective, _now(), getattr(self.settings, "news_rank_weights", {}), sort)
        start = (page - 1) * page_size
        self.db.article_events(rows[start : start + page_size], key)
        now = _iso(_now())
        pending = any(
            s["status"] == "refreshing" or s["instrument_id"] in self._futures for s in states
        )
        failed = bool(states) and all(s["status"] == "error" for s in states)
        providers: dict[str, str] = {}
        for state in states:
            for name, info in json.loads(state.get("providers_json") or "{}").items():
                status = info["status"]
                providers[name] = status if providers.get(name, status) == status else "partial"
        partial = any(
            s["status"] == "error"
            or any(
                info["status"] == "unavailable"
                for info in json.loads(s.get("providers_json") or "{}").values()
            )
            for s in states
        )
        return {
            "items": rows[start : start + page_size],
            "count": len(rows),
            "page": page,
            "page_size": page_size,
            "sort": sort,
            "publishers": publishers,
            "categories": categories,
            "locations": locations,
            "providers": providers,
            "refresh_status": "refreshing" if pending else "error" if failed else "ok",
            "provider_status": "unavailable" if failed else "partial" if partial else "available",
            "stale": failed
            or partial
            or pending
            or any((s.get("expires_at") or "") <= now for s in states),
            "last_updated": max(
                (s["last_success_at"] for s in states if s.get("last_success_at")), default=None
            ),
        }

    def symbol_feed(
        self, instrument: dict, *, page: int = 1, page_size: int = 10, **filters: Any
    ) -> dict:
        self.request_refresh(instrument)
        key = instrument["instrument_id"]
        state = self.db.news_cache_state(key) or {}
        target = identity(instrument)
        feed = self._feed(key, [state] if state else [], page=page, page_size=page_size, **filters)
        return {
            **feed,
            "symbol": instrument["symbol"],
            "yahoo_symbol": target.get("yahoo_symbol"),
            "instrument": target,
            "market": instrument.get("market"),
            "exchange": instrument.get("exchange"),
            "last_successful_refresh": state.get("last_success_at"),
            "last_attempted_refresh": state.get("last_attempt_at"),
            "error_code": state.get("error_code"),
        }

    def general_feed(
        self, *, page: int = 1, page_size: int = 20, scope: str = "watchlist", **filters: Any
    ) -> dict:
        key = None
        if scope == "all":
            # Read a single union before ranking and pagination. Reuse the same
            # scope jobs, cooldowns and SQLite rows as the individual tabs.
            key = "topic:all"
            for topic in (
                "world",
                "politics",
                "geopolitics",
                "conflict",
                "economics",
                "general",
                "finance",
                "technology",
            ):
                self.request_refresh(
                    dict(
                        instrument_id="topic:" + topic,
                        symbol="",
                        topic=topic,
                        entity=TOPICS[topic],
                        asset_class=topic,
                    )
                )
            states = [
                row
                for row in self.db.list_news_cache_states()
                if row["instrument_id"].startswith("topic:")
            ]
            coverage = "All News"
        elif scope == "watchlist":
            self.refresh_watchlist()
            watched = {row.get("instrument_id") for row in self.db.get_watchlist()}
            states = [
                row for row in self.db.list_news_cache_states() if row["instrument_id"] in watched
            ]
            coverage = "Watchlist headlines"
        else:
            key = "topic:" + scope
            self.request_refresh(
                dict(
                    instrument_id=key,
                    symbol="",
                    topic=scope,
                    entity=TOPICS[scope],
                    asset_class=scope,
                )
            )
            current = self.db.news_cache_state(key)
            states = [current] if current else []
            coverage = TOPICS[scope].capitalize()
        return {
            **self._feed(key, states, page=page, page_size=page_size, **filters),
            "coverage": coverage,
        }

    def refresh_status(self, instrument: dict | None = None) -> dict:
        states = self.db.list_news_cache_states()
        if instrument:
            states = [
                state for state in states if state["instrument_id"] == instrument["instrument_id"]
            ]
        for state in states:
            state.pop("identity_json", None)
            state["providers"] = json.loads(state.pop("providers_json") or "{}")
        return {
            "providers": ["Yahoo Finance"]
            + (["Google News"] if self.google else [])
            + (["Google Search"] if self.google and self.google.search_enabled else [])
            + (
                ["GDELT"]
                if not instrument and getattr(self.settings, "news_gdelt_enabled", False)
                else []
            )
            + (
                list(FEEDS)
                if not instrument and getattr(self.settings, "news_official_enabled", False)
                else []
            ),
            "cache_entries": len(states),
            "failures": sum(s["status"] == "error" for s in states),
            "last_successful_retrieval": max(
                (s["last_success_at"] for s in states if s.get("last_success_at")), default=None
            ),
            "last_attempted_retrieval": max(
                (s["last_attempt_at"] for s in states if s.get("last_attempt_at")), default=None
            ),
            "items": states,
        }
