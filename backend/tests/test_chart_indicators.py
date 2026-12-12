from contextlib import closing
from types import SimpleNamespace

import numpy as np
import pytest
from app.backup.portable import build_envelope, export_essential
from app.backup.restore import restore_backup
from app.core.database import SCHEMA_VERSION, Database
from app.services.chart_indicators import (
    PreferenceChange,
    get_preferences,
    regression_weights,
    save_preferences,
)
from fastapi import HTTPException


def request_for(db):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(db=db)))


def test_persistent_settings_merge_validate_and_restore(tmp_path):
    path = tmp_path / "portfolio.sqlite3"
    db = Database(path)
    request = request_for(db)
    defaults = get_preferences(request)["values"]
    assert defaults["mlma"]["enabled"] and defaults["smc"]["enabled"]
    assert set(defaults["legacy"].values()) == {False}
    assert defaults["mlma"]["sigma"] == .01
    assert defaults["smc"]["swingLength"] == 50
    save_preferences(request, "mlma", PreferenceChange(changes={"window": 150, "sigma": .05, "bull": "#123456ff"}))
    save_preferences(request, "smc", PreferenceChange(changes={"swingLength": 30, "internalCount": 10, "gaps": True}))
    save_preferences(request, "mlma", PreferenceChange(changes={"enabled": False}))
    reopened = request_for(Database(path))
    loaded = get_preferences(reopened)["values"]
    assert loaded["mlma"]["window"] == 150 and not loaded["mlma"]["enabled"]
    assert loaded["smc"]["swingLength"] == 30 and loaded["smc"]["internalCount"] == 10
    with pytest.raises(HTTPException, match="Window plus Forecast"):
        save_preferences(reopened, "mlma", PreferenceChange(changes={"window": 1, "forecast": -2}))
    assert get_preferences(reopened)["values"] == loaded
    with closing(db.connect()) as connection:
        envelope = build_envelope(export_essential(connection), schema_version=SCHEMA_VERSION)
    target = Database(tmp_path / "restored.sqlite3")
    restore_backup(target, envelope)
    assert get_preferences(request_for(target))["values"] == loaded


def test_kernel_matches_pine_matrix_product_and_forecast_row():
    window, forecast, sigma = 8, -4, .01
    train = np.arange(window)
    testing = np.arange(window + forecast)
    gram = np.exp(-((train[:, None] - train[None, :]) ** 2) / (2 * window**2))
    cross = np.exp(-((train[:, None] - testing[None, :]) ** 2) / (2 * window**2))
    expected = (cross.T @ np.linalg.pinv(gram + sigma**2 * np.eye(window)))[-1]
    assert regression_weights(window, forecast, sigma) == pytest.approx(expected, abs=1e-9)
    assert regression_weights(window, 0, sigma) != regression_weights(window, forecast, sigma)
    assert np.isfinite(regression_weights(1, 0, 0)).all()

def test_superview_preferences_are_isolated_and_validated(tmp_path):
    request = request_for(Database(tmp_path / "superview.sqlite3"))
    initial = get_preferences(request)["values"]
    assert initial["superview_smc_v1"]["gaps"]
    assert initial["superview_squeeze_v1"]["compatibility"] == "Corrected"
    saved = save_preferences(request, "superview_smc_v1", PreferenceChange(
        changes={"stPeriod": 21, "stWait": False, "swingLength": 60},
    ))
    assert saved["stPeriod"] == 21 and not saved["stWait"]
    with pytest.raises(HTTPException, match="Invalid setting: stFrame"):
        save_preferences(request, "superview_smc_v1", PreferenceChange(changes={"stFrame": "7m"}))
    with pytest.raises(HTTPException, match="Invalid setting: bbMultiplier"):
        save_preferences(request, "superview_squeeze_v1", PreferenceChange(changes={"bbMultiplier": float("inf")}))
    current = get_preferences(request)["values"]
    assert current["smc"] == initial["smc"]
    assert current["superview_smc_v1"] == saved
    assert current["superview_squeeze_v1"] == initial["superview_squeeze_v1"]


def test_checked_in_superview_contract_matches_backend():
    import json
    from pathlib import Path

    from app.services.chart_indicators import GROUPS, RESEARCH_SCHEMA_VERSION

    schema = Path(__file__).resolve().parents[2] / "frontend/src/indicators/indicatorSchema.generated.json"
    payload = json.loads(schema.read_text(encoding="utf-8"))
    assert payload == {"version": RESEARCH_SCHEMA_VERSION, "fields": {
        kind: GROUPS[kind] for kind in ("smc", "superview_smc_v1", "superview_squeeze_v1")
    }}
