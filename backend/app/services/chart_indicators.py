"""Preferences and regression weights for the LuxAlgo chart adaptations.

© LuxAlgo. Adapted from the supplied Pine v5 scripts under CC BY-NC-SA 4.0.
https://creativecommons.org/licenses/by-nc-sa/4.0/
"""
import json
import re
from contextlib import closing
from functools import lru_cache
from typing import Any, Literal

import numpy as np
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(prefix="/api/indicator-preferences")

GROUPS: dict[str, list[dict[str, Any]]] = {"mlma": [], "smc": [], "legacy": []}


def group(indicator, name, fields):
    for key, label, default, *constraint in fields:
        field = dict(key=key, label=label, default=default, group=name)
        if isinstance(default, bool):
            field["type"] = "boolean"
        elif isinstance(default, (int, float)):
            minimum, maximum, step = constraint
            field.update(type="number", min=minimum, max=maximum, step=step)
        elif default.startswith("#"):
            field["type"] = "color"
        else:
            field.update(type="select", options=constraint[0])
        GROUPS[indicator].append(field)


group("mlma", "Inputs", [
    ("window", "Window", 100, 1, 300, 1), ("forecast", "Forecast", 0, -299, 300, 1),
    ("sigma", "Sigma", .01, 0, 100, .1), ("factor", "Multiplicative Factor", 2, 0, 100, .01),
    ("source", "Source", "Close", ["Open", "High", "Low", "Close", "HL2", "HLC3", "OHLC4", "HLCC4"]),
])
group("mlma", "Style", [
    ("upper", "Upper Extremity", "#5b9cf680"), ("lower", "Lower Extremity", "#e91e6380"),
    ("bull", "Bullish Moving Average", "#3179f5ff"), ("bear", "Bearish Moving Average", "#e91e63ff"),
    ("line", "Moving Average", True), ("upperLine", "Upper Boundary Line", False),
    ("lowerLine", "Lower Boundary Line", False), ("shade", "Band Shading", True),
    ("circles", "Trend-change Circles", True), ("width", "Line Thickness", 1, 1, 5, 1),
    ("radius", "Circle Size", 3, 1, 12, 1),
])
filters = ["All", "BOS", "CHoCH"]
sizes = ["Tiny", "Small", "Normal"]
group("smc", "Smart Money Concepts", [
    ("mode", "Mode", "Historical", ["Historical", "Present"]),
    ("style", "Style", "Colored", ["Colored", "Monochrome"]),
    ("candles", "Color Candles", False),
])
for scope, label, size in (("internal", "Internal", "Tiny"), ("swing", "Swing", "Small")):
    fields: list[tuple[object, ...]] = [
        (scope, "Show " + label + " Structure", True),
        (scope + "Bull", "Bullish Structure", "All", filters),
        (scope + "BullColor", "Bullish Structure Color", "#089981ff"),
        (scope + "Bear", "Bearish Structure", "All", filters),
        (scope + "BearColor", "Bearish Structure Color", "#f23645ff"),
        (scope + "Size", label + " Label Size", size, sizes),
    ]
    fields += [("confluence", "Confluence Filter", False)] if scope == "internal" else [
        ("points", "Show Swing Points", False), ("swingLength", "Swing Length", 50, 10, 500, 1),
        ("extremes", "Show Strong/Weak High/Low", True),
    ]
    group("smc", "Real Time " + label + " Structure", fields)
group("smc", "Order Blocks", [
    ("internalOB", "Internal Order Blocks", True), ("internalCount", "Number of Internal Order Blocks", 5, 1, 20, 1),
    ("swingOB", "Swing Order Blocks", False), ("swingCount", "Number of Swing Order Blocks", 5, 1, 20, 1),
    ("obFilter", "Order Block Filter", "ATR", ["ATR", "Cumulative Mean Range"]),
    ("mitigation", "Order Block Mitigation", "High/Low", ["High/Low", "Close"]),
    ("internalBullOB", "Internal Bullish OB", "#3179f533"), ("internalBearOB", "Internal Bearish OB", "#f77c8033"),
    ("swingBullOB", "Swing Bullish OB", "#1848cc33"), ("swingBearOB", "Swing Bearish OB", "#b2283333"),
])
group("smc", "EQH/EQL", [
    ("equal", "Equal High/Low", True), ("equalBars", "Bars Confirmation", 3, 1, 500, 1),
    ("threshold", "Threshold", .1, 0, .5, .1), ("equalSize", "Label Size", "Tiny", sizes),
])
group("smc", "Fair Value Gaps", [
    ("gaps", "Fair Value Gaps", False), ("auto", "Auto Threshold", True),
    ("timeframe", "Timeframe", "Chart timeframe", ["Chart timeframe", "1m", "3m", "5m", "15m", "30m", "45m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1wk", "1mo"]),
    ("bullGap", "Bullish FVG", "#00ff684d"), ("bearGap", "Bearish FVG", "#ff00084d"),
    ("extend", "Extend FVG", 1, 0, 100, 1),
])
for level in ("daily", "weekly", "monthly"):
    group("smc", "Highs & Lows MTF", [
        (level, level.title(), False),
        (level + "Style", level.title() + " Line Style", "Solid", ["Solid", "Dashed", "Dotted"]),
        (level + "Color", level.title() + " Color", "#2157f3ff"),
    ])
group("smc", "Premium & Discount Zones", [
    ("zones", "Premium/Discount Zones", False), ("premium", "Premium Zone", "#f23645ff"),
    ("equilibrium", "Equilibrium Zone", "#878b94ff"), ("discount", "Discount Zone", "#089981ff"),
])
group("legacy", "Visibility", [(name, name, False) for name in ("sma", "ema", "bollinger", "rsi", "macd")])


RESEARCH_SCHEMA_VERSION = 1

research_smc = "superview_smc_v1"
research_squeeze = "superview_squeeze_v1"
research_preset = {
    "swingOB": True, "gaps": True, "zones": True,
    "premium": "#f2364533", "equilibrium": "#878b9433", "discount": "#08998133",
}
GROUPS[research_smc] = [
    {**field, "default": research_preset.get(field["key"], field["default"])}
    for field in GROUPS["smc"]
]
GROUPS[research_squeeze] = []
frames = next(field["options"] for field in GROUPS["smc"] if field["key"] == "timeframe")
sources = ["Open", "High", "Low", "Close", "HL2", "HLC3", "OHLC4", "HLCC4"]
group(research_smc, "SuperTrend Inputs", [
    ("stEnabled", "Show SuperTrend", False),
    ("stPeriod", "ATR Period", 10, 1, 500, 1),
    ("stSource", "Source", "HL2", sources),
    ("stMultiplier", "ATR Multiplier", 3.0, 0, 100, .1),
    ("stWilder", "Use Wilder ATR", True),
    ("stFrame", "Timeframe", "Chart timeframe", frames),
    ("stWait", "Wait for Timeframe Closes", True),
])
group(research_smc, "SuperTrend Style", [
    ("stSignals", "Buy/Sell Labels", True), ("stMarkers", "Trend Change Circles", True),
    ("stHighlight", "Highlight Trend", True), ("stOpacity", "Highlight Opacity (%)", 10, 0, 100, 1),
    ("stWidth", "Line Thickness", 2, 1, 5, 1),
    ("stBull", "Bullish Color", "#28af78ff"), ("stBear", "Bearish Color", "#f15461ff"),
])
group(research_squeeze, "Inputs", [
    ("bbLength", "BB Length", 20, 1, 500, 1), ("bbMultiplier", "BB Multiplier", 2.0, 0, 100, .1),
    ("kcLength", "KC Length", 20, 1, 500, 1), ("kcMultiplier", "KC Multiplier", 1.5, 0, 100, .1),
    ("trueRange", "Use True Range (KC)", True),
])
group(research_squeeze, "Style", [
    ("positiveRising", "Positive and Rising", "#268bffff"), ("positiveFalling", "Positive and Flat/Falling", "#28568bff"),
    ("negativeFalling", "Non-positive and Falling", "#e4e4e7ff"),
    ("negativeRising", "Non-positive and Flat/Rising", "#66666eff"),
    ("squeezeOn", "Squeeze On", "#a1a1aa00"), ("squeezeOff", "Squeeze Off", "#e1e1e600"),
    ("noSqueeze", "No Squeeze", "#268bffff"), ("markers", "Squeeze Markers", True),
    ("markerWidth", "Marker Thickness", 2, 1, 5, 1),
])
group(research_squeeze, "Compatibility", [
    ("compatibility", "BB Multiplier Formula", "Corrected", ["Corrected", "Original script"]),
])


def defaults():
    result = {kind: {field["key"]: field["default"] for field in fields} for kind, fields in GROUPS.items()}
    for kind in ("smc", "mlma", research_smc, research_squeeze):
        result[kind]["enabled"] = True
    return result


def merge_settings(kind, changes, old, *, strict):
    fields = {field["key"]: field for field in GROUPS[kind]}
    if kind != "legacy":
        fields["enabled"] = {"type": "boolean"}
    result = dict(old)
    for key, value in changes.items():
        field = fields.get(key)
        value_type = field["type"] if field else ""
        valid = field is not None and (
            (value_type == "boolean" and type(value) is bool)
            or (value_type == "select" and value in field["options"])
            or (value_type == "color" and isinstance(value, str) and re.fullmatch(r"#[a-fA-F0-9]{8}", value))
            or (value_type == "number" and type(value) in (int, float)
                and field["min"] <= value <= field["max"]
                and (field["step"] != 1 or value == int(value)))
        )
        if valid:
            result[key] = value
        elif strict:
            raise ValueError(f"Invalid setting: {key}")
    if kind == "mlma" and result["window"] + result["forecast"] < 1:
        if strict:
            raise ValueError("Window plus Forecast must be at least 1")
        result["forecast"] = 0
    return result


def read_settings(connection):
    result = defaults()
    stored = set()
    for row in connection.execute("SELECT key, value FROM indicator_preferences"):
        if row["key"] not in result:
            continue
        try:
            saved = json.loads(row["value"])
        except ValueError:
            continue
        if isinstance(saved, dict):
            stored.add(row["key"])
            result[row["key"]] = merge_settings(row["key"], saved, result[row["key"]], strict=False)
    return result, sorted(stored)


@router.get("")
def get_preferences(request: Request):
    with closing(request.app.state.db.connect()) as connection, connection:
        values, stored = read_settings(connection)
    return {"values": values, "stored": stored, "fields": GROUPS, "research_schema_version": RESEARCH_SCHEMA_VERSION}


class PreferenceChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: dict[str, bool | int | float | str] = Field(max_length=100)
    initialize: bool = False


@router.post("/{kind}")
def save_preferences(request: Request, kind: Literal["mlma", "smc", "legacy", "superview_smc_v1", "superview_squeeze_v1"], payload: PreferenceChange):
    with closing(request.app.state.db.connect()) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        values, stored = read_settings(connection)
        if payload.initialize and kind in stored:
            return values[kind]
        try:
            value = merge_settings(kind, payload.changes, values[kind], strict=True)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        connection.execute(
            "INSERT INTO indicator_preferences VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (kind, json.dumps(value)),
        )
    return value


@lru_cache(maxsize=32)
def regression_weights(window: int, forecast: int, sigma: float) -> tuple[float, ...]:
    training = np.arange(window, dtype=float)
    kernel = np.exp(-np.square(training[:, None] - training[None, :]) / (2 * window ** 2))
    kernel.flat[::window + 1] += sigma ** 2
    endpoint = np.exp(-np.square(training - (window + forecast - 1)) / (2 * window ** 2))
    return tuple(float(value) for value in endpoint @ np.linalg.pinv(kernel, hermitian=True))


@router.get("/mlma/weights")
def mlma_weights(window: int = 100, forecast: int = 0, sigma: float = .01):
    if not (1 <= window <= 300 and -299 <= forecast <= 300 and window + forecast >= 1 and 0 <= sigma <= 100):
        raise HTTPException(422, "Invalid MLMA kernel parameters")
    return {"weights": regression_weights(window, forecast, sigma)}
