from dataclasses import replace

import pytest
from app.core.models import BacktestRequest
from app.research.registry import STRATEGIES, TREND
from app.research.request_identity import request_fingerprint

BTC = {"instrument_id": "crypto:BINANCE:BTCUSDT", "market": "crypto", "exchange": "BINANCE"}
RULES = {
    "instrument_id": BTC["instrument_id"], "quantity_step": 1, "min_quantity": 1,
    "max_quantity": 10, "min_notional": 10, "fractional": False, "price_tick": 0.01,
    "short_allowed": False, "source": "Fixture rules",
}


def fingerprint(request=None, instrument=BTC, version="1.0.0"):
    return request_fingerprint(BacktestRequest.model_validate(request or {}), instrument, version)


@pytest.mark.parametrize("edit", [
    {"interval": "4h"}, {"variant": "B"}, {"strategy_config": {"sma_fast_period": 35}},
    {"initial_capital": 1500}, {"risk_fraction": 0.01}, {"max_position_fraction": 0.75},
    {"direction_mode": "short_only"}, {"history_mode": "available"},
    {"evaluation_start": "2024-01-01"}, {"evaluation_end": "2025-01-01"}, {"days": 300},
    {"data_quality_policy": "exploratory_unverified"}, {"commission_bps_per_side": 2},
    {"slippage_bps_per_side": 2}, {"cost_bps_per_side": 2},
    {"execution_mode": "venue", "venue_rules": RULES},
])
def test_every_edit_changes_request_identity(edit):
    assert fingerprint(edit) != fingerprint()


@pytest.mark.parametrize(("field", "value"), [
    ("quantity_step", 2), ("min_quantity", 2), ("max_quantity", 12), ("min_notional", 11),
    ("fractional", True), ("price_tick", 0.05), ("short_allowed", True), ("source", "Revised notice"),
])
def test_venue_fields_are_independent_inputs(field, value):
    assert fingerprint({"execution_mode": "venue", "venue_rules": RULES}) != fingerprint(
        {"execution_mode": "venue", "venue_rules": {**RULES, field: value}})


def test_canonical_identity_normalizes_aliases_costs_and_parameter_order():
    left = {"symbol": "BTCUSDT", "interval": "1D", "cost_bps_per_side": 2,
            "strategy_config": {"sma_fast_period": 35, "sma_slow_period": 200}}
    right = {"instrument_id": BTC["instrument_id"], "provider": "binance", "commission_bps_per_side": 2,
             "slippage_bps_per_side": -0.0, "strategy_config": {"sma_slow_period": 200, "sma_fast_period": 35}}
    assert fingerprint(left) == fingerprint(right)
    assert fingerprint({"commission_bps_per_side": 1, "slippage_bps_per_side": 1}) != fingerprint(right)
    assert fingerprint({"evaluation_end": "2025-01-01"}) != fingerprint({"evaluation_end": "2025-01-02"})
    assert fingerprint() != fingerprint(version="1.0.1")
    for field, alternate in (
        ("instrument_id", "crypto:BINANCE:ETHUSDT"), ("market", "global"), ("exchange", "NASDAQ"),
    ):
        assert fingerprint() != fingerprint(instrument={**BTC, field: alternate})


def test_venue_window_boundaries_normalize_to_utc():
    def request(start, end):
        return {"execution_mode": "venue", "rule_windows": [
            {"effective_from": start, "effective_until": end, "rules": RULES},
        ]}

    original = fingerprint(request("2025-01-01T00:00:00Z", "2025-02-01T00:00:00Z"))
    assert original == fingerprint(request("2025-01-01T05:30:00+05:30", "2025-01-31T19:00:00-05:00"))
    assert original != fingerprint(request("2025-01-01T00:00:00Z", "2025-02-02T00:00:00Z"))


def test_distinct_strategies_with_the_same_parameters_get_distinct_request_ids(monkeypatch):
    monkeypatch.setitem(STRATEGIES, "alternate", replace(TREND, id="alternate"))
    assert fingerprint({"strategy_id": "alternate"}) != fingerprint()
