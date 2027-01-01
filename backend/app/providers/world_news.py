"""Fixed public endpoints. Read headlines and links only, never follow publisher URLs."""

import json
import threading
import time
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
from defusedxml.ElementTree import fromstring

from app.providers.news_metrics import received, record
from app.providers.yahoo_news import (
    MAX_ARTICLES,
    MAX_RESPONSE_BYTES,
    _plain_text,
    _timestamp_epoch,
    _timestamp_rss,
    bounded_body,
    retry_seconds,
    safe_http_url,
)

DOC = "https://api.gdeltproject.org/api/v2/doc/doc"
FEEDS = {
    "Federal Reserve Board": (
        "https://www.federalreserve.gov/feeds/press_all.xml",
        "federalreserve.gov",
        "Economics",
    ),
    "European Central Bank": (
        "https://www.ecb.europa.eu/rss/press.html",
        "ecb.europa.eu",
        "Economics",
    ),
    "U.S. Energy Information Administration": (
        "https://www.eia.gov/rss/todayinenergy.xml",
        "eia.gov",
        "Energy",
    ),
    "UK Foreign, Commonwealth & Development Office": (
        "https://www.gov.uk/government/organisations/foreign-commonwealth-development-office.atom",
        "www.gov.uk",
        "Geopolitics",
    ),
    "U.S. Geological Survey": (
        "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/significant_week.geojson",
        "earthquake.usgs.gov",
        "Disasters",
    ),
    "NASA": ("https://www.nasa.gov/news-release/feed/", "nasa.gov", "Science"),
}


def parse_doc(data: bytes) -> list[dict]:
    if len(data) > MAX_RESPONSE_BYTES:
        raise ValueError("Oversized response")
    result = json.loads(data)
    if not isinstance(result, dict) or not isinstance(result.get("articles"), list):
        raise ValueError("Invalid DOC response")
    rows = []
    received(len(result["articles"][:MAX_ARTICLES]))
    for item in result["articles"][:MAX_ARTICLES]:
        if not isinstance(item, dict):
            continue
        title = _plain_text(item.get("title"), 500)
        url = safe_http_url(item.get("url"))
        if not title or not url:
            continue
        try:
            seen = (
                datetime.strptime(str(item.get("seendate")), "%Y%m%dT%H%M%SZ")
                .replace(tzinfo=UTC)
                .isoformat()
            )
        except ValueError:
            seen = None
        # The DOC observation and publisher country describe the source.
        # Neither establishes when or where the reported event happened.
        rows.append(
            dict(
                title=title,
                article_url=url,
                source="GDELT",
                publisher=urlsplit(url).hostname,
                provider_seen_at=seen,
                language=_plain_text(item.get("language"), 64),
                publisher_country=_plain_text(item.get("sourcecountry"), 80),
                published_at=None,
            )
        )
    return rows


def _iso_time(value: str | None) -> str | None:
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(value)
        return stamp.astimezone(UTC).isoformat() if stamp.tzinfo else None
    except (ValueError, OverflowError):
        return None


def _quakes(data: bytes, name: str) -> list[dict]:
    source = json.loads(data)
    if (
        not isinstance(source, dict)
        or source.get("type") != "FeatureCollection"
        or not isinstance(source.get("features"), list)
    ):
        raise ValueError("Unexpected earthquake feed")
    rows = []
    received(len(source["features"][:MAX_ARTICLES]))
    for feature in source["features"][:MAX_ARTICLES]:
        props = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(props, dict) or props.get("type") != "earthquake":
            continue
        link = safe_http_url(props.get("url"))
        title = _plain_text(props.get("title"), 460)
        stamp = props.get("time")
        if (
            not title
            or not link
            or not link.startswith("https://earthquake.usgs.gov/earthquakes/eventpage/")
        ):
            continue
        occurred = (
            _timestamp_epoch(stamp / 1000)
            if isinstance(stamp, int) and 0 < stamp < 10**14
            else None
        )
        if occurred:
            rows.append(
                dict(
                    title="Earthquake · " + title,
                    article_url=link,
                    source=name,
                    publisher=name,
                    official=True,
                    provider_topic="Disasters",
                    occurred_at=occurred,
                    published_at=None,
                )
            )
    return rows


def parse_official(name: str, data: bytes) -> list[dict]:
    if len(data) > MAX_RESPONSE_BYTES:
        raise ValueError("Oversized response")
    _, domain, topic = FEEDS[name]
    if domain == "earthquake.usgs.gov":
        return _quakes(data, name)
    root = fromstring(data, forbid_dtd=True)
    atom = "{http://www.w3.org/2005/Atom}"
    foreign_office = domain == "www.gov.uk"
    if foreign_office and root.tag == atom + "feed":
        items = root.findall(atom + "entry")
    elif not foreign_office and root.tag == "rss" and root.find("channel") is not None:
        items = root.findall("./channel/item")
    else:
        raise ValueError("Unexpected official feed")
    rows = []
    received(len(items[:MAX_ARTICLES]))
    for item in items[:MAX_ARTICLES]:
        title = _plain_text(item.findtext((atom if foreign_office else "") + "title"), 500)
        if foreign_office:
            href = next(
                (
                    node.get("href")
                    for node in item.findall(atom + "link")
                    if node.get("rel", "alternate") == "alternate"
                ),
                None,
            )
            link = safe_http_url(href)
            if not link or not link.startswith(
                ("https://www.gov.uk/government/news/", "https://www.gov.uk/government/speeches/")
            ):
                continue
            # Atom updated describes revisions, even on entries without published.
            published = _iso_time(item.findtext(atom + "published"))
        else:
            link = safe_http_url(item.findtext("link"))
            published = _timestamp_rss(item.findtext("pubDate"))
        if not link or not title:
            continue
        host = urlsplit(link).hostname or ""
        if host != domain and not host.endswith("." + domain):
            continue
        if name == "NASA" and "/news-release/" not in urlsplit(link).path:
            continue
        rows.append(
            dict(
                title=title,
                article_url=link,
                publisher=name,
                source=name,
                published_at=published,
                provider_updated_at=_iso_time(item.findtext(atom + "updated"))
                if foreign_office
                else None,
                official=True,
                provider_topic=topic,
            )
        )
    return rows


class CoolingDown(Exception):
    def __init__(self, seconds: int):
        self.retry_after = seconds
        super().__init__("Discovery cooldown")


class WorldProvider:
    """Serialize per origin, coalesce shared feeds, respect upstream backoff."""

    def __init__(self, timeout: float, client: httpx.Client | None = None, *, days: int = 7):
        self.days = days
        self.client = client or httpx.Client(timeout=timeout, follow_redirects=False)
        self.owned = client is None
        self.locks = {k: threading.Lock() for k in ["GDELT", *FEEDS]}
        self.next: dict[str, float] = {}
        self.cache: dict[str, tuple[str, float, list[dict]]] = {}

    def close(self):
        if self.owned:
            self.client.close()

    def fetch(self, name: str, query: str = "") -> list[dict]:
        with self.locks[name]:
            now = time.monotonic()
            cached = self.cache.get(name)
            if cached and cached[0] == query and cached[1] > now:
                record(cache="hit")
                return [row.copy() for row in cached[2]]
            if self.next.get(name, 0) > now:
                raise CoolingDown(int(self.next[name] - now) + 1)
            self.next[name] = now + (10 if name == "GDELT" else 60)
            params = None
            if name == "GDELT":
                url = DOC
                params = {
                    "query": query,
                    "format": "json",
                    "mode": "artlist",
                    "maxrecords": str(MAX_ARTICLES),
                    "timespan": f"{self.days}d",
                    "sort": "datedesc",
                }
            else:
                url = FEEDS[name][0]
            with self.client.stream(
                "GET",
                url,
                params=params,
                follow_redirects=False,
                headers={
                    "Accept-Encoding": "identity",
                    "User-Agent": "Tradely/1.0 (private RSS reader)",
                },
            ) as response:
                record(http_status=response.status_code)
                if response.status_code in (429, 503):
                    # Apply before releasing the origin lock, even to queued scope requests.
                    self.next[name] = max(
                        self.next[name],
                        time.monotonic() + retry_seconds(response.headers.get("Retry-After", "")),
                    )
                response.raise_for_status()
                data = bounded_body(response)
            rows = parse_doc(data) if name == "GDELT" else parse_official(name, data)
            self.cache[name] = (query, now + (120 if name == "GDELT" else 900), rows)
            return [row.copy() for row in rows]
