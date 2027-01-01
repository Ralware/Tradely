from __future__ import annotations

import hashlib
import json
import sqlite3
from abc import ABC, abstractmethod
from contextlib import closing
from datetime import UTC, datetime
from typing import Any


def _parse_utc_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    try:
        return parsed.astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def _timestamp_microseconds(value: Any) -> int | None:
    parsed = _parse_utc_datetime(value)
    if parsed is None:
        return None
    delta = parsed - datetime(1970, 1, 1, tzinfo=UTC)
    return (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds


def _normalized_news_timestamp(value: Any) -> str | None:
    parsed = _parse_utc_datetime(value)
    if parsed is not None:
        return parsed.isoformat()
    return value if isinstance(value, str) and value else None


def _news_date_filters(date_from: str | None, date_to: str | None) -> tuple[str, list[int]]:
    clauses: list[str] = []
    values: list[int] = []
    if date_from:
        start = _timestamp_microseconds(date_from)
        if start is None:
            raise ValueError("Invalid news date_from timestamp")
        clauses.append("a.published_at_us>=?")
        values.append(start)
    if date_to:
        end = _timestamp_microseconds(date_to)
        if end is None:
            raise ValueError("Invalid news date_to timestamp")
        clauses.append("a.published_at_us<=?")
        values.append(end)
    return (" AND " + " AND ".join(clauses) if clauses else ""), values


class NewsRepository(ABC):
    @abstractmethod
    def connect(self) -> sqlite3.Connection: ...

    def save_news_refresh(
        self,
        *,
        instrument_id: str,
        symbol: str,
        articles: list[dict[str, Any]],
        attempted_at: str,
        expires_at: str,
        providers: dict | None = None,
        cutoff: str | None = None,
        provider_name: str | None = None,
        link_limit: int = 500,
    ) -> None:
        """Upsert normalized articles and associate them with one canonical instrument."""
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            batch: set[str] = set()
            for article in articles:
                yahoo_id = article.get("yahoo_id")
                canonical_url = article.get("canonical_url")
                existing = None
                if yahoo_id:
                    existing = connection.execute(
                        "SELECT article_id FROM news_articles WHERE yahoo_id=? LIMIT 1", (yahoo_id,)
                    ).fetchone()
                if existing is None and canonical_url:
                    existing = connection.execute(
                        "SELECT article_id FROM news_articles WHERE canonical_url=? LIMIT 1", (canonical_url,)
                    ).fetchone()
                article_id = str(existing["article_id"]) if existing else str(article.get("article_id") or "")
                published_raw = article.get("published_at")
                published_at = _normalized_news_timestamp(published_raw)
                published_at_us = _timestamp_microseconds(published_at)
                timestamp_supplied = published_raw is not None
                if not article_id:
                    seed = f"yahoo:{yahoo_id}" if yahoo_id else f"url:{canonical_url}" if canonical_url else f"fingerprint:{article.get('fingerprint', '')}"
                    article_id = hashlib.sha256(seed.encode("utf-8")).hexdigest()
                batch.add(article_id)
                now = article.get("observed_at") or attempted_at
                if existing:
                    connection.execute(
                        """UPDATE news_articles SET
                           yahoo_id=COALESCE(yahoo_id,?), title=?,
                           summary=COALESCE(?,summary), publisher=COALESCE(?,publisher),
                           published_at=COALESCE(?,published_at),
                           published_at_us=CASE WHEN ? THEN ? ELSE published_at_us END,
                           article_url=?,
                           canonical_url=COALESCE(?,canonical_url),
                           thumbnail_url=COALESCE(?,thumbnail_url), related_symbols_json=?,
                           primary_symbol=COALESCE(primary_symbol,?), source=?, last_updated_at=?
                           WHERE article_id=?""",
                        (yahoo_id, article["title"], article.get("summary"), article.get("publisher"),
                         published_at, int(timestamp_supplied), published_at_us, article["article_url"], canonical_url,
                         article.get("thumbnail_url"), json.dumps(article.get("related_symbols") or []),
                         symbol, article.get("source") or "Yahoo Finance", now, article_id),
                    )
                else:
                    connection.execute(
                        """INSERT INTO news_articles
                           (article_id,yahoo_id,title,summary,publisher,published_at,published_at_us,article_url,
                            canonical_url,thumbnail_url,related_symbols_json,primary_symbol,source,
                            first_seen_at,last_updated_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (article_id, yahoo_id, article["title"], article.get("summary"),
                         article.get("publisher"), published_at, published_at_us, article["article_url"],
                         canonical_url, article.get("thumbnail_url"),
                         json.dumps(article.get("related_symbols") or []), symbol,
                         article.get("source") or "Yahoo Finance", now, now),
                    )
                analysis = article.get("analysis")
                if analysis:
                    old = connection.execute(
                        "SELECT analysis_json FROM news_article_symbols WHERE article_id=? AND instrument_id=?",
                        (article_id, instrument_id),
                    ).fetchone()
                    if old and old[0]:
                        previous = json.loads(old[0])
                        providers_seen = sorted(set(previous["providers"]) | set(analysis["providers"]))
                        if "research_hypotheses" in analysis:
                            # Store a bounded revision trail with this association.
                            revisions = list(previous.get("revisions", []))
                            prior = previous.get("observed_headline")
                            if prior and prior["title"] != article["title"]:
                                revisions.append(prior)
                                analysis["update_status"] = analysis.get("update_status") or "updated"
                            elif prior:
                                analysis["observed_headline"] = prior
                                analysis["update_status"] = analysis.get("update_status") or previous.get("update_status")
                            analysis["revisions"] = revisions[-5:]
                            for field in ("language", "publisher_country", "provider_seen_at"):
                                analysis[field] = analysis.get(field) or previous.get(field)
                        elif (previous.get("direct") and not analysis.get("direct")) or (
                            previous.get("direct") == analysis.get("direct")
                            and previous["relevance_score"] > analysis["relevance_score"]
                            and previous.get("providers") != analysis.get("providers")
                        ):
                            analysis = previous
                        analysis["providers"] = providers_seen
                    if "research_hypotheses" in analysis:
                        analysis.setdefault("observed_headline", {"title": article["title"], "observed_at": now,
                                                                  "providers": [article["source"]]})
                connection.execute(
                    """INSERT INTO news_article_symbols
                       (article_id,instrument_id,symbol,associated_at,analysis_json) VALUES(?,?,?,?,?)
                       ON CONFLICT(article_id,instrument_id) DO UPDATE SET
                         symbol=excluded.symbol,associated_at=excluded.associated_at,analysis_json=excluded.analysis_json, event_indexed=0""",
                    (article_id, instrument_id, symbol, now, json.dumps(analysis) if analysis else None),
                )
            connection.execute(
                """INSERT INTO news_symbol_cache
                   (instrument_id,symbol,last_attempt_at,last_success_at,expires_at,status,
                    provider_status,error_code,failure_count)
                   VALUES(?,?,?,? ,?,'ok','available',NULL,0)
                   ON CONFLICT(instrument_id) DO UPDATE SET
                     symbol=excluded.symbol,last_attempt_at=excluded.last_attempt_at,
                     last_success_at=excluded.last_success_at,expires_at=excluded.expires_at,
                     status='ok',provider_status='available',error_code=NULL,failure_count=0""",
                (instrument_id, symbol, attempted_at, max(
                    (v["last_success"] for v in (providers or {}).values() if v.get("last_success")),
                    default=attempted_at,
                ), expires_at),
            )
            if cutoff:
                connection.execute(
                    """DELETE FROM news_articles WHERE published_at_us < ?
                       OR (published_at_us IS NULL AND first_seen_at < ?)""", (_timestamp_microseconds(cutoff), cutoff))
            # Bound recent article links for each canonical instrument.
            connection.execute(
                """DELETE FROM news_article_symbols WHERE instrument_id=? AND article_id IN (
                   SELECT article_id FROM news_article_symbols WHERE instrument_id=?
                   ORDER BY associated_at DESC LIMIT -1 OFFSET ?)""",
                (instrument_id, instrument_id, link_limit),
            )
            connection.execute(
                """DELETE FROM news_articles WHERE article_id NOT IN
                   (SELECT article_id FROM news_article_symbols)"""
            )
            if providers is not None:
                if provider_name and batch:
                    persisted = connection.execute(
                        f"""SELECT COUNT(*) FROM news_article_symbols WHERE instrument_id=?
                            AND article_id IN ({','.join('?' for _ in batch)})""", (instrument_id, *batch)
                    ).fetchone()[0]
                    providers[provider_name]["persisted"] = persisted
                connection.execute("UPDATE news_symbol_cache SET providers_json=? WHERE instrument_id=?",
                                   (json.dumps(providers), instrument_id))

    def begin_news_refresh(
        self, *, instrument_id: str, symbol: str, attempted_at: str, identity_json: str | None = None,
    ) -> None:
        with closing(self.connect()) as connection, connection:
            connection.execute(
                """INSERT INTO news_symbol_cache
                   (instrument_id,symbol,last_attempt_at,last_success_at,expires_at,status,
                    provider_status,error_code,failure_count)
                   VALUES(?,?,?,NULL,NULL,'refreshing','pending',NULL,0)
                   ON CONFLICT(instrument_id) DO UPDATE SET
                     symbol=excluded.symbol,last_attempt_at=excluded.last_attempt_at,
                     status='refreshing',provider_status='pending',error_code=NULL""",
                (instrument_id, symbol, attempted_at),
            )

            if identity_json:
                connection.execute("UPDATE news_symbol_cache SET identity_json=? WHERE instrument_id=?",
                                   (identity_json, instrument_id))

    def mark_news_refresh_failure(
        self, *, instrument_id: str, symbol: str, attempted_at: str,
        provider_status: str, error_code: str, providers: dict | None = None,
    ) -> None:
        with closing(self.connect()) as connection, connection:
            connection.execute(
                """INSERT INTO news_symbol_cache
                   (instrument_id,symbol,last_attempt_at,last_success_at,expires_at,status,
                    provider_status,error_code,failure_count)
                   VALUES(?,?,?,NULL,NULL,'error',?,?,1)
                   ON CONFLICT(instrument_id) DO UPDATE SET
                     symbol=excluded.symbol,last_attempt_at=excluded.last_attempt_at,
                     status='error',provider_status=excluded.provider_status,
                     error_code=excluded.error_code,failure_count=news_symbol_cache.failure_count+1""",
                (instrument_id, symbol, attempted_at, provider_status, error_code[:80]),
            )

            if providers is not None:
                connection.execute("UPDATE news_symbol_cache SET providers_json=? WHERE instrument_id=?",
                                   (json.dumps(providers), instrument_id))

    def news_cache_state(self, instrument_id: str) -> dict[str, Any] | None:
        with closing(self.connect()) as connection, connection:
            row = connection.execute(
                "SELECT * FROM news_symbol_cache WHERE instrument_id=?", (instrument_id,)
            ).fetchone()
        return dict(row) if row else None

    def ranked_candidates(self, instrument_id: str | None, date_from: str | None, date_to: str | None) -> list[dict]:
        # Association metadata is instrument-specific, including sentiment.
        sql = """SELECT a.*, s.analysis_json, s.symbol AS matched_symbol FROM news_articles a
                 JOIN news_article_symbols s USING(article_id)"""
        values: list[Any] = []
        if instrument_id == "topic:all":
            sql += " WHERE s.instrument_id LIKE 'topic:%'"
        elif instrument_id:
            sql += " WHERE s.instrument_id=?"
            values.append(instrument_id)
        else:
            sql += " JOIN watchlist w ON w.instrument_id=s.instrument_id WHERE 1=1"
        clause, dates = _news_date_filters(date_from, date_to)
        with closing(self.connect()) as connection:
            rows = connection.execute(sql + clause + " AND s.analysis_json IS NOT NULL ORDER BY a.article_id,s.instrument_id",
                                      (*values, *dates)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item.update(json.loads(item.pop("analysis_json")))
            matched = item.pop("matched_symbol")
            related = set(json.loads(item.pop("related_symbols_json")))
            item["related_symbols"] = ([matched] if matched else []) + sorted(related - {matched})
            item["primary_symbol"] = matched or None
            item["id"] = item.pop("article_id")
            item.pop("yahoo_id")
            result.append(item)
        return result

    def article_events(self, articles: list[dict], instrument_id: str | None) -> None:
        """Enrich a single page without waiting for classification or market data."""
        if not articles:
            return
        by_id = {a["id"]: a for a in articles}
        sql = f"""SELECT a.article_id,v.metadata,r.summary FROM event_articles a
          JOIN event_versions v USING(event_id,instrument_id)
          LEFT JOIN event_reactions r ON r.rowid=(SELECT rowid FROM event_reactions
             WHERE event_id=a.event_id AND instrument_id=a.instrument_id ORDER BY available DESC LIMIT 1)
          WHERE a.article_id IN ({','.join('?' for _ in by_id)})
            AND v.available=(SELECT max(available) FROM event_versions WHERE event_id=a.event_id AND instrument_id=a.instrument_id)"""
        args = list(by_id)
        if instrument_id and not instrument_id.startswith("topic:"):
            sql += " AND a.instrument_id=?"
            args.append(instrument_id)
        elif not instrument_id:
            sql += " AND a.instrument_id IN (SELECT instrument_id FROM watchlist)"
        with closing(self.connect()) as c:
            for row in c.execute(sql,args):
                item = json.loads(row["metadata"])
                item.pop("articles")
                item["reaction"] = json.loads(row["summary"] or '{"status":"pending"}')
                by_id[row["article_id"]].setdefault("events", []).append(item)

    def list_news(
        self, *, instrument_id: str | None = None, symbol: str | None = None,
        query: str | None = None, date_from: str | None = None, date_to: str | None = None,
        limit: int = 50, offset: int = 0,
    ) -> list[dict[str, Any]]:
        sql = "SELECT DISTINCT a.* FROM news_articles a JOIN news_article_symbols s USING(article_id) WHERE 1=1"
        values: list[Any] = []
        if instrument_id:
            sql += " AND s.instrument_id=?"
            values.append(instrument_id)
        elif symbol:
            sql += " AND UPPER(s.symbol)=UPPER(?)"
            values.append(symbol)
        if query:
            sql += " AND (a.title LIKE ? OR COALESCE(a.summary,'') LIKE ? OR COALESCE(a.publisher,'') LIKE ?)"
            pattern = f"%{query}%"
            values.extend((pattern, pattern, pattern))
        date_clause, date_values = _news_date_filters(date_from, date_to)
        sql += date_clause
        values.extend(date_values)
        sql += " ORDER BY a.published_at_us IS NULL ASC, a.published_at_us DESC, a.first_seen_at DESC LIMIT ? OFFSET ?"
        values.extend((limit, offset))
        with closing(self.connect()) as connection, connection:
            rows = connection.execute(sql, values).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["related_symbols"] = json.loads(item.pop("related_symbols_json") or "[]")
            except (TypeError, ValueError):
                item["related_symbols"] = []
            result.append(item)
        return result

    def count_news(
        self, *, instrument_id: str | None = None, symbol: str | None = None,
        query: str | None = None, date_from: str | None = None, date_to: str | None = None,
    ) -> int:
        sql = "SELECT COUNT(DISTINCT a.article_id) FROM news_articles a JOIN news_article_symbols s USING(article_id) WHERE 1=1"
        values: list[Any] = []
        if instrument_id:
            sql += " AND s.instrument_id=?"
            values.append(instrument_id)
        elif symbol:
            sql += " AND UPPER(s.symbol)=UPPER(?)"
            values.append(symbol)
        if query:
            sql += " AND (a.title LIKE ? OR COALESCE(a.summary,'') LIKE ? OR COALESCE(a.publisher,'') LIKE ?)"
            pattern = f"%{query}%"
            values.extend((pattern, pattern, pattern))
        date_clause, date_values = _news_date_filters(date_from, date_to)
        sql += date_clause
        values.extend(date_values)
        with closing(self.connect()) as connection, connection:
            row = connection.execute(sql, values).fetchone()
        return int(row[0] if row else 0)

    def list_news_cache_states(self) -> list[dict[str, Any]]:
        with closing(self.connect()) as connection, connection:
            rows = connection.execute(
                "SELECT * FROM news_symbol_cache ORDER BY last_attempt_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]
