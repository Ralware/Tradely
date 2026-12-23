"""Cost-inclusive initial risk and capital limits for linear exposures."""
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from math import isfinite

from app.core.models import VenueAssumptions
from app.core.trading_rules import _floor_to_step


class ExecutionIncomplete(ValueError):
    def __init__(self, reason: str, *, timestamp: str, event: str, position: dict | None,
                 realized_equity: float, marked_equity: float) -> None:
        super().__init__(reason)
        self.report = {
            "code": "incomplete_execution", "message": reason, "timestamp": timestamp,
            "event": event, "position": position, "realized_equity": realized_equity,
            "marked_equity": marked_equity,
        }


def stop_price(value: float, direction: str, rules: VenueAssumptions | None) -> float:
    if not rules or not isfinite(value):
        return value
    tick = Decimal(str(rules.price_tick))
    rounding = ROUND_FLOOR if direction == "LONG" else ROUND_CEILING
    return float((Decimal(str(value)) / tick).to_integral_value(rounding=rounding) * tick)


def validate_fill(price, quantity, direction, rules):
    p, q = Decimal(str(price)), Decimal(str(quantity))
    if (p <= 0 or p % Decimal(str(rules.price_tick)) or q % Decimal(str(rules.quantity_step))
            or q < Decimal(str(rules.min_quantity))
            or (rules.max_quantity is not None and q > Decimal(str(rules.max_quantity)))
            or (not rules.fractional and q % 1) or (direction == "SHORT" and not rules.short_allowed)
            or q * p < Decimal(str(rules.min_notional))):
        raise ValueError("Unexecutable fill under venue tick, quantity, direction or notional constraints")


def size_order(equity: float, risk: float, allocation: float, entry: float, stop: float,
               rate: float, direction: str, rules: VenueAssumptions | None) -> dict:
    if not isfinite(equity) or equity <= 0:
        raise ValueError("Nonpositive or invalid equity")
    if not isfinite(stop) or stop <= 0 or (stop >= entry if direction == "LONG" else stop <= entry):
        raise ValueError("Invalid protective stop")
    capital, fraction, limit, price, protective, cost = (
        Decimal(str(v)) for v in (equity, risk, allocation, entry, stop, rate)
    )
    budget = capital * fraction
    loss = abs(price - protective) + (price + protective) * cost
    quantity = min(budget / loss, capital * limit / (price * (1 + cost)))
    if rules:
        if direction == "SHORT" and not rules.short_allowed:
            raise ValueError("Short selling unavailable")
        if price % Decimal(str(rules.price_tick)):
            raise ValueError("Entry off price tick")
        if rules.max_quantity is not None:
            quantity = min(quantity, Decimal(str(rules.max_quantity)))
        quantity = _floor_to_step(quantity, Decimal(str(rules.quantity_step)))
    if quantity <= 0 or (rules and quantity < Decimal(str(rules.min_quantity))):
        raise ValueError("Below quantity minimum or step")
    if rules and quantity * min(price, protective) < Decimal(str(rules.min_notional)):
        raise ValueError("Below minimum notional at entry or stop")
    if rules:
        validate_fill(price, quantity, direction, rules)
        validate_fill(protective, quantity, direction, rules)
    return {"quantity": float(quantity), "initial_stop": stop, "intended_risk": float(budget),
            "initial_risk": float(quantity * loss), "risk_utilization": float(quantity * loss / budget)}
