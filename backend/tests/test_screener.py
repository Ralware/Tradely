from types import SimpleNamespace

import pytest
from app.api.screener import Preset, catalogue, presets, remove, save
from app.core.database import Database
from app.instruments.resolver import InstrumentResolver
from app.services.chart_indicators import get_preferences
from fastapi import HTTPException
from pydantic import ValidationError


def test_local_presets_scope_and_validation(tmp_path):
    db = Database(tmp_path / "screen.sqlite3")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(db=db, instrument_resolver=InstrumentResolver(None, db))))
    before = get_preferences(request)
    root = {"id": "a", "logic": "AND", "children": []}
    preset = Preset(id="local", name="test", favorite=False, alert=False, cooldown=10,
                    query={"version": 1, "root": root}, version=1)
    save(request, preset)
    preset.favorite = True
    save(request, preset)
    assert presets(request) == [preset.model_dump()]
    assert before == get_preferences(request)
    with pytest.raises(ValidationError):
        Preset.model_validate({**preset.model_dump(), "id": "../"})
    root["children"] = [{"id": "a", "feature": "bad", "frame": "1h"}]
    with pytest.raises(HTTPException):
        save(request, preset)
    remove(request, "local")
    assert presets(request) == []
    page = catalogue(request, 0, 2)
    assert page["next"] == 2 and len(page["items"]) == 2
    assert page["items"][0]["supported_intervals"]
