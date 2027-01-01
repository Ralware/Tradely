"""Local event journal. Reads never initiate provider requests."""

import json
import time
from contextlib import closing
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.news_routes import _date_bound
from app.repositories.news_events import encode, read_events
from app.services.news_events import RULES

router = APIRouter(prefix="/api/news", tags=["news intelligence"])
Listing = Annotated[str | None, Query(max_length=160)]
Cutoff = Annotated[float | None, Query(gt=0, le=253402300799, allow_inf_nan=False)]


class Horizon(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)
    minutes: int
    status: str
    return_pct: float | None
    benchmark_pct: float | None
    adjusted_pct: float | None
    direction: str
    adjusted_direction: str
    completeness: float
    reference_price: float | None
    reference_at: float | None
    observed_at: float | None
    price: float | None
    elapsed_seconds: float | None
    source: str | None
    resolution: str | None


class Reaction(BaseModel):
    model_config = ConfigDict(extra="allow")
    status: str
    horizons: list[Horizon] = Field(default_factory=list)
    metrics: dict = Field(default_factory=dict)


class Event(BaseModel):
    model_config = ConfigDict(extra="allow")
    event_id: str
    instrument_id: str
    symbol: str
    published_at: float | None
    title: str
    direction: str
    subtype: str
    confirmation: str
    category: str
    relevance: int
    publishers: list[str]
    reaction: Reaction


class StudyResult(BaseModel):
    model_config = ConfigDict(extra="allow")
    status: Literal["pending", "ready"]
    minutes: int
    matched: int | None = None
    effective_n: int | None = None
    independent_events: int | None = None
    overlaps: int | None = None
    statistics: dict | None = None
    timeline: list[dict] = Field(default_factory=list)


class IntelligenceStatus(BaseModel):
    running: bool
    events: int
    queued: int
    statuses: dict[str, int]
    categories: dict[str, list[str]]
    horizons: list[int]
    threshold_pct: float


class RefreshResult(BaseModel):
    status: Literal["queued", "already_queued_or_rate_limited"]


class Page(BaseModel):
    items: list[Event]
    count: int
    page: int
    page_size: int


def filters(
    instrument_id: Listing = None,
    as_of: Cutoff = None,
    asset_class: str | None = Query(None, max_length=30),
    news_scope: Literal["general", "technology", "world", "politics", "geopolitics", "conflict", "economics", "finance"]
    | None = None,
    category: Literal["Equity", "Crypto", "Macro"] | None = None,
    subtype: str | None = Query(None, max_length=64),
    direction: Literal["bullish", "bearish", "neutral", "mixed", "unclassified"] | None = None,
    confirmation: Literal[
        "reported",
        "confirmed",
        "rumour",
        "forecast",
        "opinion",
        "commentary",
        "official statement",
        "correction",
        "allegation",
        "unverified",
        "disputed",
    ]
    | None = None,
    benchmark: Listing = None,
    watchlist: bool = False,
    divergent: bool = False,
    min_relevance: int = Query(0, ge=0, le=100),
    date_from: str | None = Query(None, max_length=40),
    date_to: str | None = Query(None, max_length=40),
    publisher: str | None = Query(None, max_length=160),
    q: str | None = Query(None, max_length=120),
) -> dict:
    params = locals().copy()
    for name in ("date_from", "date_to"):
        value = _date_bound(params[name], end_of_day=name == "date_to")
        params[name] = datetime.fromisoformat(value).timestamp() if value else None
    if date_from and date_to and params["date_from"] > params["date_to"]:
        raise HTTPException(422, "Start date must precede end date")
    return params


def pagination(
    page: int = Query(1, ge=1, le=100000),
    page_size: int = Query(20, ge=1, le=100),
    sort: Literal["newest", "relevance"] = "newest",
) -> dict:
    return dict(page=page, page_size=page_size, sort=sort)


def page_result(request: Request, params: dict, paging: dict) -> dict:
    items, count = read_events(request.app.state.db, {**params, **paging})
    return dict(items=items, count=count, **paging)


@router.get("/events", response_model=Page)
def events(
    request: Request, params: dict = Depends(filters), paging: dict = Depends(pagination)
) -> dict:
    return page_result(request, params, paging)


def selected(
    request: Request, event_id: str, instrument_id: Listing = None, as_of: Cutoff = None
) -> dict:
    if len(event_id) > 64:
        raise HTTPException(422, "Invalid event identifier")
    items, _ = read_events(
        request.app.state.db,
        dict(event_id=event_id, instrument_id=instrument_id, as_of=as_of, page_size=2),
        detail=True,
    )
    if not items:
        raise HTTPException(
            404,
            detail={
                "code": "event_unavailable",
                "message": "No event available for this listing and time.",
            },
        )
    if len(items) > 1:
        raise HTTPException(
            409, detail={"code": "listing_required", "instrument_ids": items[0]["instrument_ids"]}
        )
    return items[0]


@router.get("/events/{event_id}", response_model=Event)
def detail(event: dict = Depends(selected)) -> dict:
    return event


@router.get("/events/{event_id}/reaction", response_model=Reaction)
def reaction(event: dict = Depends(selected)) -> dict:
    return event["reaction"]


@router.get("/events/{event_id}/similar", response_model=Page)
def similar(
    request: Request,
    event: dict = Depends(selected),
    paging: dict = Depends(pagination),
    as_of: Cutoff = None,
) -> dict:
    return page_result(
        request,
        dict(
            instrument_id=event["instrument_id"],
            subtype=event["subtype"],
            exclude=event["event_id"],
            date_to=event["published_at"],
            as_of=as_of,
        ),
        paging,
    )


@router.get("/event-studies", response_model=StudyResult)
def event_studies(
    request: Request,
    params: dict = Depends(filters),
    horizon: int = Query(60, ge=1, le=10080),
    min_quality: float = Query(1, ge=0, le=1, allow_inf_nan=False),
) -> dict:
    if horizon not in request.app.state.settings.event_horizons:
        raise HTTPException(422, "Horizon is not configured")
    if params.get("watchlist"):
        # Include membership in the study cache identity.
        params["membership"] = sorted(
            r["instrument_id"]
            for r in request.app.state.db.get_watchlist()
            if r.get("instrument_id")
        )
    query = encode({**params, "horizon": horizon, "min_quality": min_quality})
    with closing(request.app.state.db.connect()) as c, c:
        row = c.execute("SELECT result FROM event_studies WHERE query=?", (query,)).fetchone()
        if row and row[0]:
            return json.loads(row[0])
        if not request.app.state.settings.event_worker_enabled:
            raise HTTPException(503, "Event analysis is disabled")
        if not row:
            c.execute("BEGIN IMMEDIATE")
            if (
                c.execute("SELECT count(*) FROM event_studies WHERE result IS NULL").fetchone()[0]
                >= 32
            ):
                raise HTTPException(429, "Event study queue is full")
            c.execute("INSERT OR IGNORE INTO event_studies VALUES(?,?,NULL)", (query, time.time()))
            c.execute("""DELETE FROM event_studies WHERE query IN
              (SELECT query FROM event_studies WHERE result IS NOT NULL ORDER BY requested DESC LIMIT -1 OFFSET 64)""")
    return {"status": "pending", "minutes": horizon}


@router.get("/intelligence/status", response_model=IntelligenceStatus)
def status(request: Request) -> dict:
    worker = getattr(request.app.state, "event_worker", None)
    settings = request.app.state.settings
    with closing(request.app.state.db.connect()) as c:
        return dict(
            running=bool(worker and worker.threads and all(t.is_alive() for t in worker.threads)),
            events=c.execute(
                "SELECT count(DISTINCT event_id) FROM event_instruments WHERE retired IS NULL"
            ).fetchone()[0],
            queued=c.execute(
                "SELECT count(*) FROM event_instruments WHERE due<=?", (time.time(),)
            ).fetchone()[0],
            statuses=dict(
                c.execute(
                    "SELECT status,count(*) FROM event_instruments WHERE retired IS NULL GROUP BY status"
                )
            ),
            horizons=sorted(set(settings.event_horizons)),
            threshold_pct=settings.event_neutral_pct,
            categories={name: list(rules) for name, rules in RULES.items()},
        )


@router.post("/events/{event_id}/refresh", response_model=RefreshResult)
def refresh(request: Request, event: dict = Depends(selected)) -> dict:
    if not request.app.state.settings.event_worker_enabled:
        raise HTTPException(503, "Event analysis is disabled")
    with closing(request.app.state.db.connect()) as c, c:
        now = time.time()
        queued = c.execute(
            """UPDATE event_instruments SET due=0 WHERE event_id=? AND instrument_id=?
            AND retired IS NULL AND (due IS NULL OR due>?) AND (attempted IS NULL OR attempted<?)""",
            (event["event_id"], event["instrument_id"], now, now - 300),
        ).rowcount
    return {"status": "queued" if queued else "already_queued_or_rate_limited"}
