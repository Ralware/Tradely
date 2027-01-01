"""Deterministic, instrument-relative news classification and story grouping."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import urlsplit

from app.providers.yahoo_news import _plain_text, canonical_article_url, safe_http_url
from app.services.news_identity import CURRENCIES, WORLD_TOPICS
from app.services.world_news import classify_world

WEIGHTS = {"entity": 30, "ticker": 15, "finance": 15, "recency": 20, "quality": 10, "specific": 10}
CATEGORIES = {
    "Market movements": r"rall(?:y|ies)|surge[sd]?|slump[sd]?|fall[si]?|fell|gains?|rise[sn]?|rose|drops?|price[sd]?|sell-off",
    "Earnings": r"earnings|revenue|quarterly results|profit[s]?|eps|guidance",
    "Corporate announcements": r"dividend|buyback|merger|acquisition|shareholders?|appoints?|board meeting",
    "Regulation": r"regulat\w+|lawsuit|legislation|antitrust|sec|sebi|approval",
    "Macroeconomics": r"inflation|gdp|unemployment|tariffs?|economic|payrolls?",
    "Institutional adoption": r"institutional|treasury holdings|pension funds?|adoption",
    "Technology and development": r"upgrade[sd]?|mainnet|blockchain|launch\w*|protocol|software|developer[s]?",
    "Security incidents": r"hack\w*|exploit\w*|breach|stolen|cyberattack",
    "Partnerships": r"partner\w*|collaborat\w*|joint venture",
    "Exchange announcements": r"delist\w*|lists?|listing|trading halt|exchange announcement",
    "ETF developments": r"etfs?|exchange.traded fund[s]?",
    "Monetary policy": r"monetary policy|interest rates?|rate (?:cuts?|hikes?)|central bank[s]?|federal reserve|fed|ecb|fomc",
    "General market analysis": r"forecasts?|outlook|analysis|analysts?|price targets?",
}
CONTEXT = {
    "crypto": r"crypto\w*|blockchain|tokens?|coins?|defi|staking|stablecoins?|altcoins?|mainnet|on.chain|wallets?|web3|validators?|bitcoin|ethereum|binance",
    "equity": r"stocks?|equities|shares?|earnings|dividends?|revenue|profit[s]?|investors?|nasdaq|nyse|nse|bse|quarterly|analysts?|shareholders?|buyback|results|market cap|ipo",
    "commodity": r"bullion|futures|spot|prices?|ounce|demand|commodity|commodities|metals?|crude|barrel|yield[s]?|safe.haven",
    "forex": r"forex|fx|currenc\w+|exchange rate|dollar|euro|yen|pips?|sterling",
    "index": r"indices|index|points?|market[s]?|stocks?|equities|benchmark",
    "etf": r"etfs?|funds?|flows?|exchange.traded|assets under management",
}
# A bare ticker can be the asset's full name (e.g. XRP). Require local
# trading or protocol language, even when no generic "crypto" tag is present.
CRYPTO_MARKET = (
    r"prices?|etfs?|ledger|xrpl|mainnet|airdrops?|unlocks?|burns?|inflows?|outflows?|"
    r"breakouts?|liquidations?|open interest|whales?|market cap|support level|"
    r"resistance|rall(?:y|ies|ied)|surges?|gains?|falls?|drops?|climbs?|plunges?|"
    r"slips?|jumps?|soars?|rebounds?|slides?|hacks?|exploits?|exchange listing"
)
FINANCE = r"markets?|trading|trades?|invest\w*|prices?|valuation|capital|bonds?|securities|futures|inflation|rates?|yields?|bank[s]?|econom\w*"
PROMO = r"sponsored|affiliate|promoted content|promo code|presale|guaranteed returns|buy now|advertorial|price prediction|rumou?rs?|unverified|press release"
TRUSTED = r"reuters|bloomberg|cnbc|financial times|the wall street journal|yahoo finance|coindesk|the block|(?:the )?economic times|moneycontrol|associated press|wsj"
DIRECTION = r"rallies|rallied|rises?|rose|gains?|gained|climbs?|jumps?|surges?|soars?|advances?|up|falls?|fell|drops?|dropped|declines?|slides?|slumps?|plunges?|loses?|down|flat|unchanged"
UP = r"rall|ris|rose|gain|climb|jump|surg|soar|advanc|up"


def contains(text: str, pattern: str) -> bool:
    return bool(re.search(rf"(?<!\w)(?:{pattern})(?!\w)", text, re.I))


def quality(article: dict, target: dict, promo: bool) -> int | None:
    publisher = article.get("publisher")
    if promo:
        return 15
    if not publisher:
        return None
    host = urlsplit(article["article_url"]).hostname or ""
    if host.startswith(("ir.", "investors.")) or publisher.casefold() in {
        target["entity"].casefold(),
        str(target.get("exchange")).casefold(),
        target["entity"].casefold() + " foundation",
    }:
        return 90
    return 95 if re.fullmatch(TRUSTED, publisher.strip(), re.I) else 55


def sentiment(title: str, subject: str) -> tuple[str, float | None]:
    # Only attribute an explicit price move to the grammatical subject.
    directions = set()
    pattern = rf"(?<!\w)(?:{subject})(?!\w)(?:['’]s)?(?: (?:shares?|stocks?|prices?|token|is|was|has|are|edges?)){{0,3}} ({DIRECTION})\b"
    for match in re.finditer(pattern, title, re.I):
        word = match[1].lower()
        if word in {"flat", "unchanged"}:
            directions.add("neutral")
        else:
            directions.add("bullish" if re.match(UP, word) else "bearish")
    if not directions or "?" in title or contains(title, "could|would|might|prediction|forecast"):
        return "unclassified", None
    return (directions.pop(), 0.8) if len(directions) == 1 else ("mixed", 0.65)


def relevance_band(score: int) -> str:
    return (
        "highly_relevant" if score >= 80 else "relevant" if score >= 60 else "potentially_relevant"
    )


def analyze(raw: dict, target: dict, now: datetime, weights: dict | None = None) -> dict | None:
    title = _plain_text(raw.get("title"), 500)
    url = safe_http_url(raw.get("article_url"))
    if not title or not url:
        return None
    # Quote directory pages are not individual reports, even for a direct ticker hit.
    if contains(
        title,
        r"live price,? news,? chart (?:&|and) price history|price today,? .{1,45} live price,? market cap",
    ):
        return None
    summary = _plain_text(raw.get("summary"), 600)
    text = f"{title}. {summary or ''}"
    kind = target["asset_class"]
    topic = target.get("topic")
    world = topic in WORLD_TOPICS
    context_info = classify_world(raw, title, summary, str(topic)) if world else None
    if world and not context_info:
        return None
    entity = target["entity"]
    ticker = target.get("ticker", "")
    names = [entity, *target.get("aliases", [])]
    name_pattern = "|".join(
        re.escape(n) for n in names if len(n) >= 3 and n.casefold() != ticker.casefold()
    )
    named = bool(name_pattern and contains(text, name_pattern))
    context = CONTEXT.get(kind, FINANCE)
    topical = contains(text, context)
    categories = [label for label, pattern in CATEGORIES.items() if contains(text, pattern)]
    financial = topical or contains(text, FINANCE) or "Market movements" in categories
    if (
        kind == "equity"
        and named
        and (
            "Corporate announcements" in categories
            or contains(text, "iphone|ipad|macbook|tim cook|antitrust|acquires|profit warning")
        )
    ):
        financial = True
    tagged = target.get("yahoo_symbol") in (raw.get("related_symbols") or [])
    tick = False
    if ticker and not topic:
        for match in re.finditer(rf"(?<!\w){re.escape(ticker)}(?!\w)", text):
            nearby = text[max(0, match.start() - 65) : match.end() + 65]
            if kind == "equity" and ticker in {
                "A",
                "I",
                "IT",
                "ON",
                "ALL",
                "FOR",
                "NOW",
                "ARE",
                "BE",
                "TO",
                "GO",
                "OR",
                "AI",
            }:
                if not (
                    named
                    or tagged
                    or re.search(rf"\${ticker}\b|\b{ticker} (?:stock|shares|earnings)\b", nearby)
                ):
                    continue
            if contains(nearby, context) or (tagged and financial) or (named and financial):
                tick = True
                break
    if kind == "crypto" and not topic and ticker:
        # Accept explicit market context around the actual base ticker or asset
        # name, without matching article-wide sentiment to unrelated symbols.
        if named and contains(text, CRYPTO_MARKET):
            financial = True
        for mention in re.finditer(rf"(?<!\w){re.escape(ticker)}(?!\w)", text):
            nearby = text[max(0, mention.start() - 50) : mention.end() + 50]
            if contains(nearby, CRYPTO_MARKET) and (len(ticker) >= 3 or named or tagged):
                tick = financial = True
                break
    if kind == "crypto" and ticker in {"ONE", "LINK", "NEAR", "OP", "SOL"} and not named:
        explicit = re.search(rf"\${ticker}\b", text)
        qualified = ticker not in {"ONE", "NEAR"} and re.search(
            rf"\b{ticker} (?:token|coin|crypto|blockchain|staking|price|ETF)\b", text
        )
        tick = tick and bool(tagged or explicit or qualified)
    if not topic and kind == "forex" and contains(text, re.escape(ticker)):
        tick = True
    if not world and contains(
        text,
        "jewell?ery|necklace|earrings|wedding rings?|gold medal|orchard|apple pie|apple juice|apple cider|fruit prices?|recipes?",
    ):
        return None
    if (
        kind == "crypto"
        and entity.lower() in {"harmony", "optimism", "near protocol"}
        and not topical
        and not tagged
    ):
        return None
    if kind == "crypto" and entity.lower() in {"harmony", "optimism"} and not tick and not tagged:
        named = bool(
            re.search(
                rf"\b{re.escape(entity)} (?:network|protocol|blockchain|token|foundation|rollup|mainnet|layer|chain|labs|upgrade|announces? (?:a )?token swap)",
                text,
                re.I,
            )
        )
    # Common words in a political story need explicit company evidence.
    if (
        kind == "equity"
        and not topic
        and ticker
        and (len(ticker) <= 3 or entity.casefold().startswith("apple"))
        and not tagged
        and contains(text, "president|election|parliament|cabinet|government|minister|senate")
        and not (named and contains(text, context))
        and not re.search(
            rf"\${re.escape(ticker)}\b|\b{re.escape(ticker)} (?:stock|shares|earnings)\b", text
        )
        and not contains(text, "iphone|ipad|macbook|tim cook|antitrust|acquires")
    ):
        return None
    direct = bool((named or tick) and financial)
    if kind == "commodity":
        direct = direct and topical
    if entity.lower().startswith("apple") and not (
        topical or tagged or contains(text, "iphone|ipad|macbook|tim cook|antitrust|acquires")
    ):
        direct = False
    macro = False
    if not topic and kind == "forex" and "Monetary policy" in categories:
        banks = {"USD": "Fed", "EUR": "ECB", "GBP": "BoE", "JPY": "BoJ", "INR": "RBI"}
        macro = any(
            contains(text, re.escape(CURRENCIES[code][1]))
            or (code in banks and contains(text, banks[code]))
            for code in (target["base_asset"], target["quote_currency"])
        )
    if topic:
        if not world and not topical:
            return None
    elif not direct and not macro:
        return None
    published = None
    recency = None
    try:
        stamp = datetime.fromisoformat(str(raw.get("published_at")))
        if stamp.tzinfo:
            published = stamp.astimezone(UTC).isoformat()
            recency = max(0.0, min(1.0, 1 - (now - stamp).total_seconds() / (7 * 86400)))
    except (ValueError, OverflowError):
        pass
    promo = contains(text, PROMO)
    score_quality = quality({**raw, "article_url": url}, target, promo)
    specific = bool(categories or tagged or (kind == "crypto" and topical))
    factors = {
        "entity": None if topic else float(named),
        "ticker": None if topic else float(tick),
        "finance": float(financial),
        "recency": recency,
        "quality": score_quality / 100 if score_quality is not None else None,
        "specific": float(specific),
    }
    model = {**WEIGHTS, **(weights or {})}
    total = sum(max(0, model[k]) for k, v in factors.items() if v is not None)
    score = round(
        100 * sum(max(0, model[k]) * v for k, v in factors.items() if v is not None) / max(total, 1)
    )
    score = min(score, 59) if macro and not direct else score
    if promo:
        score -= 25
    if score < 40 and not world:
        return None
    subject = "|".join(filter(None, (name_pattern, re.escape(ticker) if tick else "")))
    label, confidence = (
        sentiment(title, subject) if direct and subject and not topic else ("unclassified", None)
    )
    source = raw.get("source") or "Yahoo Finance"
    provider = "Yahoo Finance" if source.startswith("Yahoo Finance") else source
    analysis = {
        "providers": [provider],
        "categories": categories or ["General news"],
        "relevance_score": score,
        "relevance_band": relevance_band(score),
        "direct": direct,
        "source_quality_score": score_quality,
        "sentiment": label,
        "sentiment_confidence": confidence,
        "related_entities": [] if topic else [entity],
        "asset_class": kind,
    }
    if context_info:
        evidence = context_info["classification_confidence"]
        analysis.update(context_info)
        analysis.update(
            direct=False,
            relevance_score=round(100 * evidence),
            relevance_band=relevance_band(round(100 * evidence)),
            source_quality_score=90 if raw.get("official") else score_quality,
        )
    return {
        **raw,
        "title": title,
        "summary": summary,
        "article_url": url,
        "published_at": published,
        "publisher": _plain_text(raw.get("publisher"), 160),
        "thumbnail_url": safe_http_url(raw.get("thumbnail_url")),
        "canonical_url": canonical_article_url(raw.get("canonical_url"))
        or canonical_article_url(url),
        "source": source,
        "analysis": analysis,
    }


def headline(title: str) -> str:
    # Recognize an explicit wire byline appended to a syndicated headline.
    clean = re.sub(
        r"\s+[-–—|]\s*(?:Reuters|AP|Associated Press|AFP|Bloomberg)\s*$", "", title, flags=re.I
    )
    return " ".join(re.findall(r"\w+", clean.casefold()))


def deduplicate(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group the entire candidate set before filtering or paginating."""
    stories: list[dict] = []
    by_url: dict[str, dict] = {}
    by_title: dict[str, dict] = {}
    by_word: dict[str, list[str]] = {}
    snippets: dict[str, dict] = {}
    for row in sorted(
        rows,
        key=lambda r: (
            r["direct"],
            "news.google.com/" not in r["article_url"],
            r["relevance_score"] // 10,
            r["source_quality_score"] or 0,
            bool(r.get("summary")),
            bool(r.get("published_at")),
        ),
        reverse=True,
    ):
        title = headline(row["title"])
        url = (
            row.get("canonical_url")
            or canonical_article_url(row["article_url"])
            or row["article_url"]
        )
        row["attributions"] = [
            dict(
                publisher=row.get("publisher"),
                title=row["title"],
                summary=row.get("summary"),
                published_at_us=row.get("published_at_us"),
                url=row["article_url"],
                providers=row["providers"],
                published_at=row.get("published_at"),
                provider_seen_at=row.get("provider_seen_at"),
            )
        ]
        match = by_url.get(url) or by_title.get(title)
        snippet = headline(row.get("summary") or "")
        words = set(title.split())
        if not match and len(snippet) >= 120 and snippet in snippets:
            other_row = snippets[snippet]
            if len(words.intersection(headline(other_row["title"]).split())) >= 3:
                match = other_row
        anchors = sorted(words, key=lambda w: (-len(w), w))[:3]
        if not match and len(words) >= 5:
            for other in sorted({key for word in anchors for key in by_word.get(word, [])[-80:]}):
                previous = by_title[other]
                left, right = previous.get("published_at_us"), row.get("published_at_us")
                if left and right and abs(left - right) > 72 * 3600 * 1_000_000:
                    continue
                if re.findall(r"\d+", title) != re.findall(r"\d+", other):
                    continue
                overlap = len(words.intersection(other.split())) / max(
                    len(words), len(set(other.split()))
                )
                same_publisher = row.get("publisher") and previous.get("publisher") == row.get(
                    "publisher"
                )
                if (
                    overlap >= (0.75 if same_publisher else 0.78)
                    and SequenceMatcher(None, title, other).ratio() >= 0.84
                ):
                    match = previous
                    break
        if match and match.get("canonical_url") != url:
            left, right = match.get("published_at_us"), row.get("published_at_us")
            # Corrections, reversals and later recurrences must remain separate.
            actions = r"\b(?:approves?|rejects?|denies|halts?|resumes?|rises?|falls?|not|ends?|lifts?|extends?|cuts?|raises?|correction|updated?)\b"
            countries = set(match.get("countries", []))
            other_countries = set(row.get("countries", []))
            if (
                (countries and other_countries and countries.isdisjoint(other_countries))
                or left
                and right
                and abs(left - right) > 72 * 3600 * 1_000_000
                or re.findall(actions, title) != re.findall(actions, headline(match["title"]))
                or match.get("update_status") != row.get("update_status")
                or set(match.get("evidence", [])) - {"official statement", "reported"}
                != set(row.get("evidence", [])) - {"official statement", "reported"}
                or re.findall(r"\d+", title) != re.findall(r"\d+", headline(match["title"]))
            ):
                match = None
        if match:
            for credit in row["attributions"]:
                if credit not in match["attributions"]:
                    match["attributions"].append(credit)
            if (
                match.get("primary_symbol") != row.get("primary_symbol")
                and match["sentiment"] != row["sentiment"]
            ):
                # No single direction applies to the aggregated watchlist story.
                match["sentiment"], match["sentiment_confidence"] = "unclassified", None
            for key in ("providers", "related_symbols", "related_entities", "categories"):
                match[key] = sorted(set(match[key]) | set(row[key]))
            for key in ("summary", "thumbnail_url"):
                if not match.get(key):
                    match[key] = row.get(key)
            match["relevance_score"] = max(row["relevance_score"], match["relevance_score"])
        else:
            match = row
            stories.append(row)
            for word in anchors:
                by_word.setdefault(word, []).append(title)
        if len(snippet) >= 120:
            snippets[snippet] = match
        by_url[url] = by_title[title] = match
    return stories
