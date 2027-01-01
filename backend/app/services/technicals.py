"""Conventional technical-summary classification.

This module does not compute new indicators and does not reproduce the Tradely
trend-breakout strategy. It only labels the indicator values that
``app.services.indicators.compute_indicators`` already produced, using widely
published threshold conventions, and aggregates the labels into the three
counts required by the UI.

The classification is deliberately explicit so every number in the interface
can be traced back to a documented rule.
"""

from __future__ import annotations

from typing import Any, Literal

import pandas as pd

Action = Literal["Buy", "Sell", "Neutral"]

# Thresholds are conventional oscillator levels, not Tradely strategy rules.
_OSCILLATOR_BOUNDS = {
    "rsi_14": (30.0, 70.0),
    "stoch_rsi_14": (20.0, 80.0),
    "cci_20": (-100.0, 100.0),
    "mfi_14": (20.0, 80.0),
}


def _number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(number):
        return None
    return number


def _oscillator_action(field: str, value: float | None) -> Action:
    if value is None:
        return "Neutral"
    if field == "cmf_20":
        return _comparison_action(value, 0.0)
    lower, upper = _OSCILLATOR_BOUNDS[field]
    if value > upper:
        return "Sell"
    if value < lower:
        return "Buy"
    return "Neutral"


def _comparison_action(value: float | None, reference: float | None) -> Action:
    if value is None or reference is None:
        return "Neutral"
    if value > reference:
        return "Buy"
    if value < reference:
        return "Sell"
    return "Neutral"


def _band_action(
    close: float | None,
    upper: float | None,
    lower: float | None,
) -> Action:
    """Bollinger mean-reversion reading: outside the bands is stretched."""
    if close is None or upper is None or lower is None:
        return "Neutral"
    if close > upper:
        return "Sell"
    if close < lower:
        return "Buy"
    return "Neutral"


def _row(name: str, field: str, value: float | None, action: Action) -> dict[str, Any]:
    return {"name": name, "field": field, "value": value, "action": action}


def _counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    result = {"sell": 0, "neutral": 0, "buy": 0}
    for row in rows:
        action = str(row["action"]).lower()
        if action in result:
            result[action] += 1
    return result


def _assessment(rows: list[dict[str, Any]]) -> dict[str, Any]:
    counts = _counts(rows)
    total = counts["sell"] + counts["neutral"] + counts["buy"]
    if total == 0:
        return {"action": "Neutral", "score": 0.0, **counts}
    score = (counts["buy"] - counts["sell"]) / total
    if counts["buy"] > counts["sell"] and counts["buy"] > counts["neutral"]:
        action = "Strong Buy" if counts["buy"] >= 2 * max(counts["sell"], 1) else "Buy"
    elif counts["sell"] > counts["buy"] and counts["sell"] > counts["neutral"]:
        action = "Strong Sell" if counts["sell"] >= 2 * max(counts["buy"], 1) else "Sell"
    else:
        action = "Neutral"
    return {"action": action, "score": round(score, 6), **counts}


def build_technical_summary(latest: pd.Series, close: float) -> dict[str, Any]:
    """Classify the latest indicator row into oscillator and MA tables.

    ``latest`` is the final row of ``compute_indicators`` output. Missing
    values are returned as ``null`` and classified as Neutral; no value is
    estimated or back-filled.
    """

    def value(field: str) -> float | None:
        return _number(latest.get(field))

    rsi = value("rsi_14")
    stoch_rsi = value("stoch_rsi_14")
    cci = value("cci_20")
    adx = value("adx")
    macd_value = value("macd")
    macd_signal = value("macd_signal")
    mfi = value("mfi_14")
    cmf = value("cmf_20")
    bb_upper = value("bb_upper")
    bb_lower = value("bb_lower")
    vwap = value("vwap_session")

    oscillators = [
        _row("Relative Strength Index (14)", "rsi_14", rsi, _oscillator_action("rsi_14", rsi)),
        _row(
            "Stochastic RSI (14)",
            "stoch_rsi_14",
            stoch_rsi,
            _oscillator_action("stoch_rsi_14", stoch_rsi),
        ),
        _row("Commodity Channel Index (20)", "cci_20", cci, _oscillator_action("cci_20", cci)),
        _row("Average Directional Index (14)", "adx", adx, "Neutral"),
        _row("MACD Level (12, 26)", "macd", macd_value, _comparison_action(macd_value, macd_signal)),
        _row("Money Flow Index (14)", "mfi_14", mfi, _oscillator_action("mfi_14", mfi)),
        _row("Chaikin Money Flow (20)", "cmf_20", cmf, _oscillator_action("cmf_20", cmf)),
        _row(
            "Bollinger Bands (20, 2)",
            "bollinger",
            close,
            _band_action(close, bb_upper, bb_lower),
        ),
    ]
    if vwap is not None:
        oscillators.append(_row("VWAP (Session)", "vwap_session", vwap, _comparison_action(close, vwap)))

    moving_averages = []
    for field, name in (
        ("ema_9", "Exponential Moving Average (9)"),
        ("sma_20", "Simple Moving Average (20)"),
        ("ema_20", "Exponential Moving Average (20)"),
        ("sma_50", "Simple Moving Average (50)"),
        ("ema_50", "Exponential Moving Average (50)"),
        ("sma_200", "Simple Moving Average (200)"),
        ("ema_200", "Exponential Moving Average (200)"),
    ):
        average = value(field)
        moving_averages.append(_row(name, field, average, _comparison_action(close, average)))

    return {
        "close": close,
        "oscillators": oscillators,
        "moving_averages": moving_averages,
        "summary": {
            "oscillators": _assessment(oscillators),
            "moving_averages": _assessment(moving_averages),
            "overall": _assessment(oscillators + moving_averages),
        },
        "method": (
            "Conventional threshold classification of backend indicator values. "
            "Not the Tradely trend-breakout strategy and not investment advice."
        ),
    }
