from decimal import Decimal

import pandas as pd
import pytest
from app.core.candle_finality import (
    drop_incomplete_final_bar,
    final_bar_is_forming,
    session_close_times,
)
from app.core.fills import FeeSchedule
from app.core.sessions import daily_close_times, has_regular_session, session_status
from app.core.trading_rules import (
    _floor_to_step,
    binance_rules_from_symbol_info,
    calculate_amount_transaction,
    default_trading_rules,
    tradingview_rules_from_symbol_info,
)
from app.services.observations import observations


def test_unavailable_calendar_does_not_confirm_bars():
    index = pd.date_range("2025", periods=1, tz="UTC")
    assert daily_close_times(index, "global", "unknown").isna().all()
    assert has_regular_session("global", "unknown", index[0], index[0])
    ancient = pd.Timestamp("1901", tz="UTC")
    assert has_regular_session("global", "NYSE", ancient, ancient)
    assert session_status("global", ancient, "NYSE") == "unknown"
    assert session_close_times(index, "global", "unknown", "1h") == ({}, [])
    assert session_close_times(index[:0], "global", "NYSE", "1h") == ({}, [])
    empty = pd.DataFrame()
    assert drop_incomplete_final_bar(empty, "1d", "global") is empty
    assert not final_bar_is_forming(empty, "1d", "crypto")
    frame = pd.DataFrame({"close": [1]}, index=index)
    assert final_bar_is_forming(frame, "1d", "global", exchange="unknown")
    assert observations(frame, "1mo", "crypto")[2][0] == pd.Timestamp("2025-02-01", tz="UTC")
    frame["expected_close_at"] = index + pd.Timedelta(61, unit="min")
    with pytest.raises(ValueError, match="exceeds"):
        observations(frame, "1h", "global")


def test_fee_and_increment_bounds():
    for bad in (-1, 1, float("nan")):
        with pytest.raises(ValueError):
            FeeSchedule(maker=bad)
    for args in [(0, 1, "maker"), (1, float("inf"), "taker"), (1, 1, "unknown")]:
        with pytest.raises(ValueError):
            FeeSchedule().charge(*args)
    assert FeeSchedule().charge(2, 500, "maker") == .5
    with pytest.raises(ValueError):
        _floor_to_step(Decimal(1), Decimal(0))
    for scale in ("bad", -1):
        with pytest.raises(ValueError):
            tradingview_rules_from_symbol_info({"pricescale": scale})
    with pytest.raises(ValueError):
        binance_rules_from_symbol_info({"filters": [
            dict(filterType="LOT_SIZE", stepSize="0", minQty="1", maxQty="3")]})
    assert default_trading_rules({"market": "global"}).fractional


def test_amount_conversion_order_boundaries():
    rules = default_trading_rules({"market": "india"})
    assert not rules.fractional
    params = dict(side="BUY", requested_amount=10, rules=rules, price=3, fees=.25)
    result = calculate_amount_transaction(**params, exact=True)
    assert (result["quantity"], result["remaining_amount"], result["total_cash_cost"]) == (3, 1, Decimal("9.25"))
    for changes in [dict(price=0), dict(requested_amount=-1), dict(fees=-1), dict(side="SELL"),
                    dict(side="SELL", available_quantity=0), dict(requested_amount=1),
                    dict(rules=rules.model_copy(update={"min_quantity": 4})),
                    dict(rules=rules.model_copy(update={"max_quantity": 2})),
                    dict(rules=rules.model_copy(update={"min_notional": 10}))]:
        with pytest.raises(ValueError):
            calculate_amount_transaction(**(params | changes))
