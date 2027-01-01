"""Keyless Google News RSS and optional authorized Programmable Search."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError

import httpx
from defusedxml.ElementTree import fromstring

from app.providers.news_metrics import received, record
from app.providers.yahoo_news import (
    MAX_ARTICLES,
    MAX_RESPONSE_BYTES,
    _plain_text,
    _timestamp_rss,
    bounded_body,
    canonical_article_url,
    safe_http_url,
)

RSS = "https://news.google.com/rss/search"
SEARCH = "https://customsearch.googleapis.com/customsearch/v1"


def parse_rss(data: bytes) -> list[dict]:
    if len(data) > MAX_RESPONSE_BYTES:
        raise ValueError("Oversized RSS feed")
    try:
        root = fromstring(data, forbid_dtd=True)
    except ParseError as exc:
        raise ValueError("Invalid RSS") from exc
    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("Unexpected feed format")
    rows = []
    items = root.findall("./channel/item")[:MAX_ARTICLES]
    received(len(items))
    for item in items:
        title = _plain_text(item.findtext("title"), 500)
        link = safe_http_url(item.findtext("link"))
        if not title or not link:
            continue
        publisher = _plain_text(item.findtext("source"), 160)
        if publisher:
            title = title.removesuffix(" - " + publisher).strip()
        description = _plain_text(item.findtext("description"), 600)
        # Google's HTML snippets often repeat the headline or list other stories.
        if description and (
            description.startswith(title) or (item.findtext("description") or "").count("<a ") > 1
        ):
            description = None
        thumbnail = item.find("{http://search.yahoo.com/mrss/}thumbnail")
        rows.append(
            {
                "title": title,
                "publisher": publisher,
                "summary": description,
                "article_url": link,
                "canonical_url": canonical_article_url(link),
                "thumbnail_url": safe_http_url(thumbnail.get("url"))
                if thumbnail is not None
                else None,
                "published_at": _timestamp_rss(item.findtext("pubDate")),
                "source": "Google News",
            }
        )
    return rows


def parse_search(data: bytes) -> list[dict]:
    payload = json.loads(data)
    if (
        not isinstance(payload, dict)
        or not isinstance(payload.get("items", []), list)
        or "error" in payload
    ):
        raise ValueError("Invalid search results")
    rows = []
    received(len(payload.get("items", [])[:10]))
    for item in payload.get("items", [])[:10]:
        if not isinstance(item, dict):
            continue
        url = safe_http_url(item.get("link"))
        title = _plain_text(item.get("title"), 500)
        if not url or not title:
            continue
        page = item.get("pagemap")
        tags = page.get("metatags") if isinstance(page, dict) else None
        meta = tags[0] if isinstance(tags, list) and tags and isinstance(tags[0], dict) else {}
        published = None
        try:
            dt = datetime.fromisoformat(str(meta.get("article:published_time")))
            if dt.tzinfo:
                published = dt.astimezone(UTC).isoformat()
        except (ValueError, OverflowError):
            pass
        canonical = safe_http_url(meta.get("og:url"))
        if canonical and urlsplit(canonical).hostname != urlsplit(url).hostname:
            canonical = None
        rows.append(
            {
                "title": title,
                "article_url": url,
                "canonical_url": canonical_article_url(canonical or url),
                "publisher": _plain_text(meta.get("og:site_name"), 160),
                "published_at": published,
                "thumbnail_url": safe_http_url(meta.get("og:image")),
                "summary": _plain_text(meta.get("og:description") or item.get("snippet"), 600),
                "source": "Google Search",
            }
        )
    return rows


class GoogleNewsProvider:
    def __init__(self, settings: Any, client: httpx.Client | None = None):
        self.client = client or httpx.Client(
            timeout=settings.news_timeout_seconds, follow_redirects=False
        )
        self.owns_client = client is None
        self.days = getattr(settings, "news_discovery_days", 7)
        self.engine = settings.news_google_search_engine
        self.key = settings.news_google_search_key
        self.search_enabled = bool(self.engine and self.key.get_secret_value())

    def close(self) -> None:
        if self.owns_client:
            self.client.close()

    def fetch(
        self, queries: list[str], *, search: bool = False, recent: bool = False
    ) -> list[dict]:
        headers = {"User-Agent": "Tradely/1.0 (financial research)", "Accept-Encoding": "identity"}
        if search:
            if not self.search_enabled:
                raise ValueError("Search adapter is disabled")
            headers["X-Goog-Api-Key"] = self.key.get_secret_value()
            params = {"q": queries[0], "cx": self.engine, "dateRestrict": "m1"}
        else:
            query = " OR ".join(f"({term})" for term in queries)
            q = f"{queries[0]} when:{self.days}d" if recent else f"({query}) when:30d"
            params = {"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"}
        with self.client.stream(
            "GET", SEARCH if search else RSS, params=params, headers=headers, follow_redirects=False
        ) as response:
            record(http_status=response.status_code)
            response.raise_for_status()
            data = bounded_body(response)
        return parse_search(data) if search else parse_rss(data)
