"""Read-time ranking after deduplication. No publisher or market fetches."""

import hashlib
import math
import re
from collections import defaultdict
from datetime import datetime
from urllib.parse import urlsplit

from app.services.world_news import TOPICS

FACTORS = ("recency", "relevance", "significance", "novelty", "quality", "corroboration")
PROFILES = {
    "world": (22, 20, 25, 12, 11, 10),
    "politics": (18, 25, 22, 10, 12, 13),
    "geopolitics": (17, 24, 25, 10, 10, 14),
    "conflict": (17, 20, 26, 8, 12, 17),
    "economics": (20, 25, 20, 10, 15, 10),
    "finance": (27, 25, 15, 12, 11, 10),
    "watchlist": (25, 35, 12, 10, 10, 8),
    "instrument": (21, 43, 10, 10, 10, 6),
}


def score(factors: dict, scope: str, overrides: dict) -> float:
    profile = PROFILES[scope]
    weights = [overrides.get(k, d) for k, d in zip(FACTORS, profile, strict=True)]
    if not all(math.isfinite(w) and 0 <= w <= 100 for w in weights) or not sum(weights):
        raise ValueError("Ranking weights must be finite, 0–100 and not all zero")
    return round(
        100
        * sum(w * max(0, min(1, factors[k])) for k, w in zip(FACTORS, weights, strict=True))
        / sum(weights),
        4,
    )


def tokens(text: str) -> set[str]:
    return set(re.findall(r"\w{4,}", text.casefold())) - {
        "with",
        "after",
        "that",
        "from",
        "over",
        "this",
        "into",
        "says",
        "amid",
        "news",
        "about",
        "their",
        "than",
        "will",
        "what",
    }


def cluster(rows: list[dict]) -> list[list[dict]]:
    """Use a representative, not transitive unions that chain unrelated updates."""
    index: dict[str, list[int]] = defaultdict(list)
    groups: list[list[dict]] = []
    fingerprints: list[set[str]] = []
    for row in sorted(rows, key=lambda x: (x.get("published_at_us") or 0, x["id"])):
        words = tokens(row["title"])
        anchors = sorted(words, key=lambda w: (-len(w), w))[:5]
        stamp = row.get("published_at_us")
        entities = set(row.get("related_entities", []))
        for j in sorted({j for w in anchors for j in index[w][-30:]}, reverse=True):
            other = groups[j][0]
            previous = other.get("published_at_us")
            if not stamp or not previous or stamp - previous > 72 * 3600 * 1_000_000:
                continue
            countries = set(row.get("countries", []))
            if countries and other.get("countries") and countries.isdisjoint(other["countries"]):
                continue
            common = words & fingerprints[j]
            shared = entities.intersection(other["related_entities"])
            if (
                len(common) >= (3 if shared else 5)
                and len(common) >= 0.55 * min(len(words), len(fingerprints[j]))
                and not (entities and other["related_entities"] and not shared)
            ):
                groups[j].append(row)
                break
        else:
            for w in anchors:
                index[w].append(len(groups))
            groups.append([row])
            fingerprints.append(words)
    return groups


def reporting_origin(row: dict) -> str:
    """Conservative attribution proxy. A distributor is not a second wire."""
    publisher = (row.get("publisher") or "").strip().casefold().removeprefix("www.")
    credit = " ".join((publisher, row["title"], row.get("summary") or "")).casefold()
    wire = re.search(r"\b(reuters|associated press|afp|bloomberg)\b", credit)
    if wire:
        return wire[0]
    if publisher in {"ap", "ap news", "apnews.com"} or re.search(
        r"(?:\(ap\)|\bby ap\b|[-–—|] ap$)", credit.strip()
    ):
        return "associated press"
    return publisher


def rank(rows: list[dict], scope: str, now: datetime, weights: dict, sort: str) -> list[dict]:
    profile = (
        "world"
        if scope in {"all", "general", "technology"}
        else scope
        if scope in PROFILES
        else "finance"
    )
    for group in cluster(rows):
        cid = hashlib.sha256(group[0]["id"].encode()).hexdigest()[:24]
        origins: set[str] = set()
        seen: list[set[str]] = []
        for row in group:
            # Identical headlines, rewrites and shared wire credits earn no extra vote.
            title = row["title"].casefold()
            publisher = reporting_origin(row)
            fingerprint = tokens(title)
            similar = any(
                len(words & fingerprint) >= 0.8 * max(len(words), len(fingerprint))
                for words in seen
            )
            if (
                publisher
                and not similar
                and not row.get("update_status")
                and not set(row.get("evidence", []))
                & {"unverified", "opinion", "disputed", "allegation"}
            ):
                origins.add(publisher)
                seen.append(fingerprint)
        for i, row in enumerate(group):
            row.update(cluster_id=cid, cluster_size=len(group), distinct_reports=len(origins))
            importance = row.get(
                "significance", min(1, 0.25 + 0.15 * len(row.get("categories", [])))
            )
            stamp = row.get("published_at_us")
            age = max(0, now.timestamp() - stamp / 1e6) if stamp else None
            factors = dict(
                recency=2 ** (-age / (3600 * (18 + 54 * importance))) if age is not None else 0.15,
                relevance=max(0, min(1, row["relevance_score"] / 100)),
                significance=importance,
                novelty=1 if row.get("update_status") else 1 / (1 + i * 0.3),
                quality=(row.get("source_quality_score") or 0) / 100,
                corroboration=min(1, max(0, len(origins) - 1) / 3),
            )
            row["ranking_factors"] = {k: round(v, 5) for k, v in factors.items()}
            row["ranking_score"] = score(row["ranking_factors"], profile, weights.get(profile, {}))
    rows.sort(key=lambda row: (row.get("published_at_us") or 0, row["id"]), reverse=True)
    if sort == "newest":
        # First-seen time is ingestion, not evidence of a recent story.
        # Use a provider observation only when publication is unavailable.
        def chronology(row):
            stamp = row.get("published_at_us")
            if stamp or not row.get("provider_seen_at"):
                return stamp or 0
            try:
                discovery = datetime.fromisoformat(row["provider_seen_at"])
                return int(discovery.timestamp() * 1e6) if discovery.tzinfo else 0
            except (ValueError, TypeError, OverflowError, OSError):
                return 0

        rows.sort(key=chronology, reverse=True)
        return rows
    if sort == "importance":
        rows.sort(
            key=lambda r: (r["ranking_factors"]["significance"], r["ranking_score"]), reverse=True
        )
        return rows
    rows.sort(key=lambda r: (r["direct"], r["ranking_score"]), reverse=True)
    if scope not in TOPICS and scope != "all":
        return rows
    # Defer repeated sources/regions/categories for the first few pages. No exclusions.
    ordered: list[dict] = []
    remaining = rows.copy()
    counts: dict[tuple, int] = defaultdict(int)

    def keys(r):
        publisher = reporting_origin(r) or urlsplit(r["article_url"]).hostname
        return [
            ("source", publisher),
            ("cluster", r["cluster_id"]),
            ("topic", r.get("primary_category") or next(iter(r["categories"]), "Markets")),
            *(("country", c) for c in r.get("countries", [])[:3]),
        ]

    while remaining and len(ordered) < 60:

        def priority(r):
            penalty = sum(
                min(4, counts[key]) * {"source": 6, "cluster": 12, "country": 3, "topic": 2}[key[0]]
                for key in keys(r)
            )
            return r["ranking_score"] - penalty

        best = max(remaining, key=priority)
        ordered.append(best)
        remaining.remove(best)
        for key in keys(best):
            counts[key] += 1
    return ordered + remaining
