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


def test_verified_session_breaks_require_exact_labels_and_provider_close():
    import pandas as pd
    from app.core.binance_sessions import verified_breaks

    rows = pd.DataFrame({"close": [1, 2]}, index=pd.to_datetime(["2018-02-08", "2018-02-09"], utc=True))
    rows.attrs["closed_epochs"] = {rows.index[0].value: 1518049694789}
    assert verified_breaks(rows, "BTCUSDT", "1d")[0]["slots"] == 0
    rows.attrs["closed_epochs"][rows.index[0].value] += 60000
    assert not verified_breaks(rows, "BTCUSDT", "1d")
    rows.index = pd.to_datetime(["2022-09-29", "2023-03-12"], utc=True)
    rows.attrs["closed_epochs"] = {rows.index[0].value: 1664420400000}
    assert verified_breaks(rows, "BTCUSDC", "1d")[0]["slots"] == 163
    assert not verified_breaks(rows, "BTCUSDT", "1d")
    rows.index = pd.to_datetime(["2022-09-29", "2023-03-13"], utc=True)
    assert not verified_breaks(rows, "ETHUSDC", "1d")
