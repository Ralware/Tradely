"""Derived, bounded research journal. Records outlive the article cache, never copy bodies."""

import hashlib
import json
import sqlite3
import time
import zlib
from contextlib import closing
from typing import Any

from app.repositories.news import _parse_utc_datetime
from app.services.news_events import classify, same_event

EVENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS news_events(
 id TEXT PRIMARY KEY, subtype TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS event_articles(
 article_id TEXT, instrument_id TEXT, event_id TEXT REFERENCES news_events ON DELETE CASCADE,
 published REAL, metadata TEXT NOT NULL, PRIMARY KEY(article_id,instrument_id));
CREATE INDEX IF NOT EXISTS event_members ON event_articles(event_id,instrument_id,published);
CREATE INDEX IF NOT EXISTS event_candidates ON event_articles(instrument_id,published);
CREATE TABLE IF NOT EXISTS event_instruments(
 event_id TEXT REFERENCES news_events ON DELETE CASCADE, instrument_id TEXT,
 published REAL, retired REAL, due REAL, attempted REAL, failures INTEGER DEFAULT 0, status TEXT DEFAULT 'pending',
 benchmark TEXT, config TEXT, PRIMARY KEY(event_id,instrument_id));
CREATE INDEX IF NOT EXISTS event_due ON event_instruments(due);
CREATE TABLE IF NOT EXISTS event_versions(
 event_id TEXT, instrument_id TEXT, available REAL, metadata TEXT NOT NULL,
 PRIMARY KEY(event_id,instrument_id,available),
 FOREIGN KEY(event_id,instrument_id) REFERENCES event_instruments ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS event_reactions(
 event_id TEXT, instrument_id TEXT, available REAL, published REAL, summary TEXT, payload BLOB,
 PRIMARY KEY(event_id,instrument_id,available),
 FOREIGN KEY(event_id,instrument_id) REFERENCES event_instruments ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS event_dependencies(
 event_id TEXT, instrument_id TEXT, series_id INTEGER, start INTEGER, stop INTEGER,
 PRIMARY KEY(event_id,instrument_id,series_id),
 FOREIGN KEY(event_id,instrument_id) REFERENCES event_instruments ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS events_by_series ON event_dependencies(series_id,stop);
CREATE TRIGGER IF NOT EXISTS event_corrections AFTER UPDATE OF revision ON market_series
 WHEN NEW.revision>OLD.revision AND EXISTS (
 SELECT 1 FROM market_price_basis WHERE series_id=NEW.id AND status='pending')
 BEGIN
   UPDATE event_instruments SET due=0 WHERE retired IS NULL AND (event_id,instrument_id) IN (
      SELECT d.event_id,d.instrument_id FROM event_dependencies d
      WHERE d.series_id=NEW.id);
 END;
CREATE TRIGGER IF NOT EXISTS event_split AFTER INSERT ON market_action_revisions
 WHEN NEW.kind='stock_splits'
 BEGIN
   UPDATE event_instruments SET due=0 WHERE retired IS NULL AND
      (instrument_id=NEW.instrument_id OR benchmark=NEW.instrument_id);
 END;
CREATE TABLE IF NOT EXISTS event_benchmarks(scope TEXT PRIMARY KEY, benchmark TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS event_studies(
 query TEXT PRIMARY KEY, requested REAL, result TEXT);
"""


def encode(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)


def _project(c: sqlite3.Connection, eid: str, now: float) -> None:
    members = c.execute(
        "SELECT * FROM event_articles WHERE event_id=? ORDER BY published IS NULL,published,article_id,instrument_id",
        (eid,),
    ).fetchall()
    if not members:
        return
    articles: dict[str, dict] = {}
    associations: dict[str, list[dict]] = {}
    for row in members:
        item = json.loads(row["metadata"])
        articles.setdefault(row["article_id"], item)
        associations.setdefault(row["instrument_id"], []).append(item)
    first = next(iter(articles.values()))
    published = first["published_at"]
    publishers = sorted({a["publisher"] for a in articles.values() if a["publisher"]})
    stamps = [a["published_at"] for a in articles.values() if a["published_at"] is not None]
    quality = (
        "missing"
        if published is None
        else "revised"
        if any(a["revised"] for a in articles.values())
        else "publisher"
    )
    evidence = min(articles.values(), key=lambda a: -a["confidence"])
    for iid, items in associations.items():
        labels = {a["sentiment"] for a in items} - {"unclassified"}
        direction = "mixed" if len(labels) > 1 else next(iter(labels), "unclassified")
        meta = dict(
            event_id=eid,
            instrument_id=iid,
            instrument_ids=sorted(associations),
            symbol=items[0]["symbol"],
            asset_class=items[0]["asset_class"],
            category=evidence["category"],
            scopes=sorted({s for a in items for s in a.get("scopes", [])}),
            hypotheses=sorted({a["hypothesis"] for a in items if a.get("hypothesis")}),
            subtype=evidence["subtype"],
            title=first["title"],
            confidence=evidence["confidence"],
            confirmation=evidence["confirmation"],
            published_at=published,
            latest_publication=max(stamps, default=None),
            occurred_at=None,
            first_seen_at=min(a["first_seen_at"] for a in articles.values()),
            timestamp_quality=quality,
            source_count=len({p.casefold() for p in publishers}),
            publishers=publishers,
            direction=direction,
            relevance=max(a["relevance_score"] for a in items),
            articles=[
                {
                    k: a[k]
                    for k in (
                        "article_id",
                        "title",
                        "publisher",
                        "published_at",
                        "article_url",
                        "first_seen_at",
                    )
                }
                for a in articles.values()
            ],
        )
        old = c.execute(
            "SELECT metadata FROM event_versions WHERE event_id=? AND instrument_id=? ORDER BY available DESC LIMIT 1",
            (eid, iid),
        ).fetchone()
        blob = encode(meta)
        if (
            old
            and old[0] == blob
            and c.execute(
                "SELECT 1 FROM event_instruments WHERE event_id=? AND instrument_id=? AND retired IS NULL",
                (eid, iid),
            ).fetchone()
        ):
            continue
        # Reactivation clears the current retirement flag. Preserve the gap
        # in the same version timeline used by all point-in-time queries.
        if old:
            c.execute(
                """INSERT INTO event_versions
                   SELECT event_id,instrument_id,retired,'{"retired":true}'
                   FROM event_instruments
                   WHERE event_id=? AND instrument_id=? AND retired IS NOT NULL""",
                (eid, iid),
            )
        c.execute(
            """INSERT INTO event_instruments(event_id,instrument_id,published,due)
          VALUES(?,?,?,0) ON CONFLICT(event_id,instrument_id) DO UPDATE SET
          due=CASE WHEN retired IS NOT NULL OR published IS NOT excluded.published THEN 0 ELSE due END, retired=NULL,
          published=excluded.published""",
            (eid, iid, published),
        )
        c.execute("INSERT INTO event_versions VALUES(?,?,?,?)", (eid, iid, now, blob))
        if old and json.loads(old[0])["published_at"] != published:
            # A time correction invalidates all current results, including a return to a prior time.
            c.execute(
                "INSERT INTO event_reactions VALUES(?,?,?,?,?,NULL)",
                (eid, iid, now, published, '{"status":"pending"}'),
            )


def _index_inputs(c: sqlite3.Connection, rows: list[sqlite3.Row]):
    """Project dated research links through the same index, without adding
    world headlines to symbol caches or changing their refresh schedules."""
    for raw in rows:
        aid, iid = raw["article_id"], raw["instrument_id"]
        c.execute(
            "UPDATE news_article_symbols SET event_indexed=1 WHERE article_id=? AND instrument_id=?",
            (aid, iid),
        )
        if not iid.startswith("topic:"):
            yield dict(raw)
            continue
        if not raw["analysis_json"]:
            continue
        try:
            data = json.loads(raw["analysis_json"])
        except ValueError:
            continue
        if not isinstance(data, dict) or "research_hypotheses" not in data:
            continue
        links = {t["instrument_id"]: t for t in data.get("research_targets", [])}
        for prev in c.execute(
            "SELECT instrument_id,metadata FROM event_articles WHERE article_id=?", (aid,)
        ).fetchall():
            old = json.loads(prev["metadata"])
            if old.get("hypothesis") and prev["instrument_id"] not in links:
                links[prev["instrument_id"]] = dict(
                    instrument_id=prev["instrument_id"],
                    symbol=old["symbol"],
                    asset_class=old["asset_class"],
                    hypothesis=None,
                )
        for key, target in links.items():
            # A scored listing association takes precedence over a hypothesis.
            if c.execute(
                "SELECT 1 FROM news_article_symbols WHERE article_id=? AND instrument_id=?",
                (aid, key),
            ).fetchone():
                continue
            info = {**data, **target, "sentiment": "unclassified", "scope": iid[6:]}
            yield {
                **dict(raw),
                "instrument_id": key,
                "symbol": target["symbol"],
                "analysis_json": encode(info),
            }


def index_batch(db: Any, limit: int = 50) -> int:
    """Recover older scored associations and newly refreshed ones in small transactions."""
    with closing(db.connect()) as c, c:
        if not c.execute(
            "SELECT 1 FROM news_article_symbols WHERE event_indexed=0 LIMIT 1"
        ).fetchone():
            return 0
        c.execute("BEGIN IMMEDIATE")
        rows = c.execute(
            """SELECT s.instrument_id,s.symbol,s.analysis_json,a.* FROM news_article_symbols s
          JOIN news_articles a USING(article_id) WHERE s.event_indexed=0 ORDER BY s.rowid LIMIT ?""",
            (limit,),
        ).fetchall()
        changed = set()
        for row in _index_inputs(c, rows):
            aid, iid = row["article_id"], row["instrument_id"]
            if not row["analysis_json"]:
                continue
            try:
                analysis = json.loads(row["analysis_json"])
                if (
                    not isinstance(analysis, dict)
                    or not {"asset_class", "related_entities", "sentiment", "relevance_score"}
                    <= analysis.keys()
                ):
                    continue
            except ValueError:
                continue
            result = classify(row["title"], analysis, row["publisher"])
            if analysis.get("scope"):
                if not analysis.get("hypothesis"):
                    result = None
                elif result:
                    result["confirmation"] = analysis["evidence"][0]
                    result["confidence"] = min(
                        result["confidence"], analysis["classification_confidence"]
                    )
            old = c.execute(
                "SELECT * FROM event_articles WHERE article_id=? AND instrument_id=?", (aid, iid)
            ).fetchone()
            if old and (not result or result["subtype"] != json.loads(old["metadata"])["subtype"]):
                changed.add(old["event_id"])
                c.execute(
                    "DELETE FROM event_articles WHERE article_id=? AND instrument_id=?", (aid, iid)
                )
                old = None
            if not result:
                continue
            seen = _parse_utc_datetime(row["first_seen_at"])
            pub = row["published_at_us"] / 1e6 if row["published_at_us"] else None
            if pub and (pub > time.time() or pub < 0):
                pub = None
            prior = json.loads(old["metadata"]) if old else {}
            item = encode(
                dict(
                    **result,
                    hypothesis=analysis.get("hypothesis"),
                    scopes=sorted(
                        set(prior.get("scopes", []))
                        | ({analysis["scope"]} if analysis.get("scope") else set())
                    ),
                    article_id=aid,
                    title=row["title"],
                    symbol=row["symbol"],
                    publisher=row["publisher"],
                    article_url=row["article_url"],
                    published_at=pub,
                    first_seen_at=prior.get(
                        "first_seen_at", seen.timestamp() if seen else time.time()
                    ),
                    revised=bool(old and (prior["revised"] or pub != prior["published_at"])),
                    asset_class=analysis["asset_class"],
                    sentiment=analysis["sentiment"],
                    relevance_score=prior.get("relevance_score", analysis["relevance_score"]),
                )
            )
            if old and old["metadata"] == item:
                continue
            subtype = result["subtype"]
            shared = c.execute(
                """SELECT e.id FROM news_events e JOIN event_articles a ON a.event_id=e.id
                WHERE a.article_id=? AND e.subtype=? LIMIT 1""",
                (aid, subtype),
            ).fetchone()
            eid = shared[0] if shared else None
            if not eid and pub:
                candidates = c.execute(
                    """SELECT a.* FROM event_articles a JOIN news_events e ON a.event_id=e.id
                    WHERE a.instrument_id=? AND e.subtype=? AND a.published BETWEEN ? AND ?
                    ORDER BY abs(a.published-?),a.article_id LIMIT 80""",
                    (iid, subtype, pub - 86400, pub + 86400, pub),
                )
                eid = next(
                    (
                        r["event_id"]
                        for r in candidates
                        if (json.loads(r["metadata"])["confirmation"] in ("reported", "confirmed"))
                        == (result["confirmation"] in ("reported", "confirmed"))
                        and same_event(row["title"], json.loads(r["metadata"])["title"], subtype)
                    ),
                    None,
                )
            eid = eid or hashlib.sha256(f"{aid}:{subtype}".encode()).hexdigest()[:32]
            c.execute(
                "INSERT OR IGNORE INTO news_events VALUES(?,?,?)", (eid, subtype, time.time())
            )
            c.execute(
                "INSERT OR REPLACE INTO event_articles VALUES(?,?,?,?,?)",
                (aid, iid, eid, pub, item),
            )
            changed.add(eid)
        for eid in sorted(changed):
            # Remove a listing if all supporting articles have been reclassified.
            c.execute(
                """UPDATE event_instruments SET retired=?,due=NULL WHERE event_id=? AND retired IS NULL AND instrument_id NOT IN
              (SELECT instrument_id FROM event_articles WHERE event_id=?)""",
                (time.time(), eid, eid),
            )
            _project(c, eid, time.time())
        if changed:
            c.execute("DELETE FROM event_studies WHERE result IS NOT NULL")
        return len(rows)


def read_events(
    db: Any, filters: dict, *, detail: bool = False, studies: bool = False
) -> tuple[list[dict], int]:
    """Replay joins only versions observable at the supplied cutoff, before any filters."""
    cutoff = min(time.time(), filters["as_of"] if filters.get("as_of") is not None else time.time())
    sql = """ FROM event_instruments i JOIN event_versions v USING(event_id,instrument_id)
       LEFT JOIN event_reactions r ON r.event_id=i.event_id AND r.instrument_id=i.instrument_id
       AND r.available=(SELECT max(available) FROM event_reactions WHERE event_id=i.event_id AND instrument_id=i.instrument_id AND available<=?)
       WHERE v.available=(SELECT max(available) FROM event_versions WHERE event_id=i.event_id AND instrument_id=i.instrument_id AND available<=?)"""
    sql += " AND (i.retired IS NULL OR i.retired>?) AND (v.metadata->>'retired') IS NULL"
    values: list[Any] = [cutoff, cutoff, cutoff]
    for key in ("event_id", "instrument_id"):
        if filters.get(key):
            sql += f" AND i.{key}=?"
            values.append(filters[key])
    if "membership" in filters:
        sql += " AND i.instrument_id IN (SELECT value FROM json_each(?))"
        values.append(encode(filters["membership"]))
    elif filters.get("watchlist"):
        sql += " AND i.instrument_id IN (SELECT instrument_id FROM watchlist)"
    for field, expr, op in [
        ("exclude", "i.event_id", "!="),
        ("date_from", "v.metadata->>'published_at'", ">="),
        ("date_to", "v.metadata->>'published_at'", "<="),
        ("min_relevance", "v.metadata->>'relevance'", ">="),
        ("benchmark", "r.summary->>'benchmark'", "="),
        *[
            (k, f"v.metadata->>'{k}'", "=")
            for k in ("asset_class", "category", "subtype", "direction", "confirmation")
        ],
    ]:
        if filters.get(field) is not None:
            sql += f" AND {expr} {op} ?"
            values.append(filters[field])
    if filters.get("divergent"):
        sql += """ AND EXISTS (SELECT 1 FROM json_each(r.summary,'$.horizons') h
          WHERE h.value->>'status'='complete' AND (
           (v.metadata->>'direction'='bullish' AND h.value->>'direction'='negative')
           OR (v.metadata->>'direction'='bearish' AND h.value->>'direction'='positive')))"""
    if filters.get("news_scope"):
        sql += " AND EXISTS (SELECT 1 FROM json_each(v.metadata,'$.scopes') WHERE value=?)"
        values.append(filters["news_scope"])
    if filters.get("publisher"):
        sql += " AND EXISTS(SELECT 1 FROM json_each(v.metadata,'$.publishers') WHERE value=?)"
        values.append(filters["publisher"])
    if filters.get("q"):
        sql += " AND instr(lower(v.metadata->>'title'),lower(?))>0"
        values.append(filters["q"])
    size = filters.get("page_size", 20)
    order = "v.metadata->>'relevance' DESC," if filters.get("sort") == "relevance" else ""
    sql += f" ORDER BY {order}v.metadata->>'published_at' DESC,i.event_id,i.instrument_id"
    if not studies:
        sql += " LIMIT ? OFFSET ?"
        values.extend([size, (filters.get("page", 1) - 1) * size])
    fields = "v.metadata,r.summary,r.available,count(*) OVER() AS n" + (
        ",r.payload" if detail else ""
    )
    with closing(db.connect()) as c:
        rows = c.execute("SELECT " + fields + sql, values).fetchall()
        count = rows[0]["n"] if rows else 0
        if not rows and not studies and filters.get("page", 1) > 1:
            count = c.execute(
                "SELECT count(*)" + sql.split(" ORDER BY ")[0], values[:-2]
            ).fetchone()[0]
    items = []
    for row in rows:
        item = json.loads(row["metadata"])
        if not detail:
            item.pop("articles")
        reaction = json.loads(row["summary"] or '{"status":"pending"}')
        if detail and row["payload"]:
            reaction = json.loads(zlib.decompress(row["payload"]))
        item["divergent_minutes"] = [
            h["minutes"]
            for h in reaction.get("horizons", [])
            if h["status"] == "complete"
            and (item["direction"], h["direction"])
            in {("bullish", "negative"), ("bearish", "positive")}
        ]
        item.update(reaction=reaction, calculated_at=row["available"])
        items.append(item)
    return items, count
