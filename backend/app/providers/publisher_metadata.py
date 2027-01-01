"""Optional publisher head metadata for explicitly permitted public hosts."""

from __future__ import annotations

import ipaddress
import re
import socket
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.providers.yahoo_news import _plain_text, canonical_article_url, safe_http_url

AGENT = "Tradely"
LIMIT = 96 * 1024


class _Head(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: dict[str, str] = {}
        self.done = False

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.done = True
        if self.done:
            return
        fields = dict(attrs)
        if tag == "meta":
            key = (fields.get("property") or fields.get("name") or "").lower()
            self.tags[key] = fields.get("content") or ""
        if tag == "link" and fields.get("rel") == "canonical":
            self.tags["canonical"] = fields.get("href") or ""

    def handle_endtag(self, tag):
        if tag == "head":
            self.done = True


def _read(client: httpx.Client, url: httpx.URL, host: str, *, robots: bool = False) -> str:
    headers = {"Host": host, "User-Agent": AGENT, "Accept-Encoding": "identity"}
    with client.stream(
        "GET", url, headers=headers, follow_redirects=False, extensions={"sni_hostname": host}
    ) as response:
        expected = "text/plain" if robots else "text/html"
        if (
            response.status_code != 200
            or response.headers.get("content-encoding", "identity") != "identity"
            or response.headers.get("content-type", "").split(";")[0].lower() != expected
            or response.headers.get("x-robots-tag")
        ):
            raise ValueError("Publisher metadata unavailable")
        data = bytearray()
        for chunk in response.iter_bytes(8192):
            if len(data) + len(chunk) > LIMIT:
                raise ValueError("Metadata too large")
            data.extend(chunk)
            if not robots and b"</head>" in data.lower():
                break
        return data.decode("utf-8", errors="replace")


def enrich(row: dict, hosts: list[str], *, transport: httpx.BaseTransport | None = None) -> dict:
    """Fail closed. Never connect by hostname after validating the address."""
    link = safe_http_url(row.get("article_url"))
    if not link:
        return row
    host = urlsplit(link).hostname
    if not host or host not in hosts or not link.startswith("https://"):
        return row
    try:
        url = httpx.URL(link)
        if url.port or re.search(r"%2f|%5c|%2e", link, re.I):
            return row
        addresses = [
            ipaddress.ip_address(entry[4][0])
            for entry in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        ]
        if not addresses or any(not addr.is_global or addr.is_multicast for addr in addresses):
            return row
        pinned = url.copy_with(host=str(addresses[0]))
        with httpx.Client(timeout=2, trust_env=False, transport=transport) as client:
            rules = RobotFileParser()
            rules.parse(
                _read(
                    client, pinned.copy_with(raw_path=b"/robots.txt"), host, robots=True
                ).splitlines()
            )
            if (
                not rules.can_fetch(AGENT, link)
                or rules.crawl_delay(AGENT)
                or rules.request_rate(AGENT)
            ):
                return row
            head = _Head()
            head.feed(_read(client, pinned, host))
        tags = head.tags
        if any(tags.get(key) for key in ("robots", "tradely", "googlebot")):
            return row
        result = dict(row)
        canonical = safe_http_url(tags.get("canonical") or tags.get("og:url"))
        if canonical and urlsplit(canonical).hostname == host and canonical.startswith("https://"):
            result["canonical_url"] = canonical_article_url(canonical)
        result["publisher"] = row.get("publisher") or _plain_text(tags.get("og:site_name"), 160)
        result["summary"] = row.get("summary") or _plain_text(
            tags.get("og:description") or tags.get("description"), 600
        )
        result["thumbnail_url"] = row.get("thumbnail_url") or safe_http_url(tags.get("og:image"))
        if not row.get("published_at") and tags.get("article:published_time"):
            date = datetime.fromisoformat(tags["article:published_time"])
            if date.tzinfo:
                result["published_at"] = date.astimezone(UTC).isoformat()
        return result
    except (OSError, httpx.HTTPError, ValueError, OverflowError, UnicodeError):
        return row
