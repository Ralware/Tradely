"""Local catalogue and versioned screener preferences. Only the TS worker executes queries."""
from __future__ import annotations

import json
from contextlib import closing
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.instruments.capabilities import capabilities_for

router = APIRouter(prefix="/screener")
PREFIX = "smart-screener.v1."
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9-]{1,64}$")]


@router.get("/catalogue")
def catalogue(request: Request, offset: int = Query(0, ge=0), limit: int = Query(500, ge=1, le=1000)) -> dict[str, Any]:
    request.app.state.instrument_resolver.ensure_catalogue()
    with closing(request.app.state.db.connect()) as db:
        rows = db.execute(
            """SELECT instrument_id, symbol, name, exchange, market, currency, asset_type,
                      provider, provider_symbol, status FROM instruments
               WHERE lower(status) IN ('active','listed') ORDER BY instrument_id LIMIT ? OFFSET ?""",
            (limit + 1, offset),
        ).fetchall()
    items = []
    for row in rows[:limit]:
        listing = dict(row)
        cap = capabilities_for(listing)
        if cap.historical_ohlcv:
            items.append(dict(listing, supported_intervals=cap.supported_intervals))
    return {"items": items, "next": offset + limit if len(rows) > limit else None}


class Preset(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    version: Literal[1]
    id: Identifier
    name: str = Field(min_length=1, max_length=80)
    favorite: bool
    alert: bool
    cooldown: int = Field(ge=0, le=10080)
    query: dict[str, Any]


@router.get("/presets")
def presets(request: Request) -> list[dict[str, Any]]:
    with closing(request.app.state.db.connect()) as db:
        rows = db.execute("SELECT value FROM indicator_preferences WHERE key GLOB ? ORDER BY rowid DESC",
                          (PREFIX + "*",)).fetchall()
    return [json.loads(row["value"]) for row in rows]


@router.post("/presets")
def save(request: Request, preset: Preset) -> Preset:
    tree = preset.query
    if tree.get("version") != 1 or not isinstance(tree.get("root"), dict) or not preset.name.strip():
        raise HTTPException(422, "Invalid screener preset")
    pending = [(tree["root"], 0)]
    seen: set[str] = set()
    while pending:
        entry, depth = pending.pop()
        if (not isinstance(entry, dict) or not isinstance(entry.get("id"), str)
                or entry["id"] in seen or len(seen) >= 512 or depth > 16):
            raise HTTPException(422, "Invalid screener tree")
        seen.add(entry["id"])
        if "children" in entry:
            if entry.get("logic") not in ("AND", "OR", "NOT") or not isinstance(entry["children"], list):
                raise HTTPException(422, "Invalid group")
            pending.extend((child, depth + 1) for child in entry["children"])
        elif not isinstance(entry.get("feature"), str) or not isinstance(entry.get("frame"), str):
            raise HTTPException(422, "Invalid condition")
    with closing(request.app.state.db.connect()) as db, db:
        db.execute("INSERT INTO indicator_preferences VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                   (PREFIX + preset.id, preset.model_dump_json()))
    return preset


@router.delete("/presets/{preset_id}")
def remove(request: Request, preset_id: str = Path(pattern=r"^[a-zA-Z0-9-]{1,64}$")) -> dict[str, bool]:
    with closing(request.app.state.db.connect()) as db, db:
        db.execute("DELETE FROM indicator_preferences WHERE key=?", (PREFIX + preset_id,))
    return {"removed": True}
