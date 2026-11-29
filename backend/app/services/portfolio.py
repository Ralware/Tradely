"""FIFO portfolio accounting.

The ledger owns FIFO lot allocation, realized P&L, and fee allocation.
Browser marks use the resulting exact basis and quantity and the selected quote.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation, getcontext
from typing import Any

from app.core.models import HOLDING_QUANTITY_TOLERANCE, POSITION_OPERATIONS, position_key
from app.services.quotes import verified_no_delay

getcontext().prec = 28

_EPSILON = HOLDING_QUANTITY_TOLERANCE
_ZERO = Decimal("0")


def _decimal(value: Any) -> Decimal:
    if value is None:
        return _ZERO
    return Decimal(str(value))


def _row_decimal(row: dict[str, Any], key: str) -> Decimal:
    """Read an exact persisted value, falling back to the legacy REAL column."""
    exact = row.get(f"{key}_decimal")
    if exact not in (None, ""):
        try:
            value = Decimal(str(exact))
            if value.is_finite():
                return value
        except (InvalidOperation, ValueError, TypeError):
            pass
    return _decimal(row.get(key))


def _float(value: Decimal | None) -> float | None:
    if value is None:
        return None
    return float(value)


def _round(value: Decimal, places: str = "0.000000000001") -> float:
    quantum = Decimal(places)
    return float(value.quantize(quantum))


@dataclass
class Lot:
    transaction_id: int
    acquired_at: str
    original_quantity: Decimal
    quantity: Decimal
    unit_cost: Decimal
    original_fees: Decimal
    price: Decimal


@dataclass
class Account:
    instrument_id: str
    symbol: str
    name: str
    market: str
    exchange: str
    currency: str
    asset_type: str
    provider: str
    provider_symbol: str
    direction: str
    lifecycle_id: int | None = None
    quantity: Decimal = _ZERO
    cost_basis: Decimal = _ZERO
    realised_pnl: Decimal = _ZERO
    total_bought: Decimal = _ZERO
    total_sold: Decimal = _ZERO
    buy_fees: Decimal = _ZERO
    sell_fees: Decimal = _ZERO
    opening_notional: Decimal = _ZERO
    lifecycle_notional: Decimal = _ZERO
    realised_at_open: Decimal = _ZERO
    long_lots: list[Lot] = field(default_factory=list)
    short_lots: list[Lot] = field(default_factory=list)
    transactions: list[dict[str, Any]] = field(default_factory=list)

    @property
    def position_id(self) -> str:
        return position_key(self.instrument_id, self.direction, self.currency)

    @property
    def entry_notional(self) -> Decimal:
        return sum((lot.quantity * lot.price for lot in self.lots), _ZERO)

    def estimate_close(self, quantity: Decimal, price: Decimal, fees: Decimal) -> Decimal:
        remaining = quantity
        basis = _ZERO
        for lot in self.lots:
            consumed = min(remaining, lot.quantity)
            basis += consumed * lot.unit_cost
            remaining -= consumed
            if remaining <= _EPSILON:
                break
        if abs(abs(self.quantity) - quantity) <= _EPSILON:
            basis = self.cost_basis
        gross = quantity * price
        return (basis - gross if self.direction == "SHORT" else gross - basis) - fees

    @property
    def lots(self) -> list[Lot]:
        return self.short_lots if self.position_side == "SHORT" else self.long_lots

    @property
    def fees_total(self) -> Decimal:
        return self.buy_fees + self.sell_fees

    @property
    def position_side(self) -> str | None:
        if self.quantity > _EPSILON:
            return "LONG"
        if self.quantity < -_EPSILON:
            return "SHORT"
        return None

    @property
    def average_cost(self) -> Decimal:
        if abs(self.quantity) <= _EPSILON:
            return _ZERO
        return self.cost_basis / abs(self.quantity)

    @property
    def is_open(self) -> bool:
        return abs(self.quantity) > _EPSILON


@dataclass
class Ledger:
    performance: dict[str, Any]
    accounts: dict[str, Account]
    transactions: list[dict[str, Any]]


def _instrument_fields(row: dict[str, Any]) -> dict[str, str]:
    symbol = (row.get("symbol") or "").upper()
    market = row.get("market") or ""
    exchange = (row.get("exchange") or "").upper()
    instrument_id = row.get("instrument_id") or f"{market}:{exchange}:{symbol}"
    return {
        "instrument_id": instrument_id,
        "symbol": symbol,
        "name": row.get("instrument_name") or row.get("name") or symbol,
        "market": market,
        "exchange": exchange,
        "currency": (row.get("currency") or "").upper(),
        "asset_type": row.get("asset_type") or ("crypto" if market == "crypto" else "equity"),
        "provider": row.get("provider") or "",
        "provider_symbol": row.get("provider_symbol") or symbol,
    }


def build_ledger(transactions: list[dict[str, Any]]) -> Ledger:
    """Replay manual LONG/SHORT exposure using distinct FIFO lot queues.

    A BUY lot's unit cost includes its proportional BUY fee. A SELL's net
    proceeds per unit deduct its proportional SELL fee. A SELL_SHORT lot keeps
    net opening proceeds per unit, while BUY_TO_COVER includes its fee in the
    covering cost. No intent executes an order or represents spot borrowing.
    """
    accounts: dict[str, Account] = {}
    rows: list[dict[str, Any]] = []
    currencies: dict[str, str] = {}

    trades = completed = invalid = 0
    wins = losses = _ZERO
    ordered = sorted(
        transactions,
        key=lambda row: (str(row.get("trade_time") or ""), int(row.get("id") or 0)),
    )
    for row in ordered:
        fields = _instrument_fields(row)
        side = str(row.get("intent") or row.get("side") or "").upper()
        legacy_operation = POSITION_OPERATIONS.get(side)
        direction = row.get("direction") or (legacy_operation[0] if legacy_operation else None)
        action = row.get("action") or (legacy_operation[1] if legacy_operation else None)
        if direction not in {"LONG", "SHORT"} or action not in {"OPEN", "CLOSE"}:
            raise ValueError("Unsupported position operation")
        if currencies.setdefault(fields["instrument_id"], fields["currency"]) != fields["currency"]:
            raise ValueError("Ledger contains conflicting currencies for one instrument")
        key = position_key(fields["instrument_id"], direction, fields["currency"])
        account = accounts.get(key)
        if account is None:
            account = Account(**fields, direction=direction)
            accounts[key] = account

        quantity = _row_decimal(row, "quantity")
        price = _row_decimal(row, "price")
        fees = _row_decimal(row, "fees")
        stored_amount = _row_decimal(row, "amount")
        stored_actual_amount = _row_decimal(row, "actual_amount")
        amount = stored_amount if stored_amount > _ZERO else quantity * price
        actual_amount = stored_actual_amount if stored_actual_amount > _ZERO else quantity * price
        output = {
            "id": int(row.get("id") or 0),
            **fields,
            "side": "BUY" if side in {"BUY", "BUY_TO_COVER"} else "SELL",
            "intent": side,
            "position_id": key,
            "direction": direction,
            "action": action,
            "quantity": _round(quantity),
            "price": _round(price),
            "amount": _round(amount),
            "actual_amount": _round(actual_amount),
            "remaining_amount": _round(max(_ZERO, amount - actual_amount)),
            "trade_time": row.get("trade_time"),
            "currency": (row.get("currency") or account.currency).upper(),
            "fees": _round(fees),
            "notes": row.get("notes"),
            "quote_provider": row.get("quote_provider") or "",
            "quote_time": row.get("quote_time"),
            "quote_type": row.get("quote_type") or "",
            "quote_status": row.get("quote_status") or "",
            "quote_currency": row.get("quote_currency") or "",
            "realised_pnl": 0.0,
        }

        if quantity <= _ZERO:
            continue

        was_open = account.is_open
        if action == "OPEN" and direction == "LONG":
            fee_per_unit = fees / quantity
            unit_cost = price + fee_per_unit
            account.long_lots.append(
                Lot(
                    transaction_id=output["id"],
                    acquired_at=str(row.get("trade_time") or ""),
                    original_quantity=quantity,
                    quantity=quantity,
                    unit_cost=unit_cost,
                    original_fees=fees,
                    price=price,
                )
            )
            account.quantity += quantity
            account.cost_basis += quantity * price + fees
            account.total_bought += quantity
            account.buy_fees += fees
            output["cost_basis_added"] = _round(quantity * unit_cost)
            output["unit_cost"] = _round(unit_cost)
        elif action == "CLOSE" and direction == "LONG":
            if account.position_side != "LONG" or account.quantity + _EPSILON < quantity:
                raise ValueError(
                    f"Ledger contains a sell larger than recorded holdings for {fields['symbol']}"
                )
            remaining = quantity
            consumed_cost = _ZERO
            while remaining > _EPSILON:
                if not account.long_lots:
                    raise ValueError(
                        f"Ledger contains a sell larger than recorded holdings for {fields['symbol']}"
                    )
                lot = account.long_lots[0]
                consumed = min(remaining, lot.quantity)
                consumed_cost += consumed * lot.unit_cost
                lot.quantity -= consumed
                remaining -= consumed
                if lot.quantity <= _EPSILON:
                    account.long_lots.pop(0)
            account.quantity -= quantity
            if abs(account.quantity) <= _EPSILON:
                account.quantity = _ZERO
            if account.quantity == _ZERO:
                consumed_cost = account.cost_basis
            realised = quantity * price - fees - consumed_cost
            account.cost_basis -= consumed_cost
            if account.quantity == _ZERO:
                account.cost_basis = _ZERO
            account.realised_pnl += realised
            account.total_sold += quantity
            account.sell_fees += fees
            output["realised_pnl"] = _round(realised)
            output["cost_basis_consumed"] = _round(consumed_cost)
            output["proceeds"] = _round(quantity * price - fees)
        elif action == "OPEN" and direction == "SHORT":
            net_proceeds_per_unit = price - (fees / quantity)
            account.short_lots.append(
                Lot(
                    transaction_id=output["id"],
                    acquired_at=str(row.get("trade_time") or ""),
                    original_quantity=quantity,
                    quantity=quantity,
                    unit_cost=net_proceeds_per_unit,
                    original_fees=fees,
                    price=price,
                )
            )
            account.quantity -= quantity
            account.cost_basis += quantity * price - fees
            account.total_sold += quantity
            account.sell_fees += fees
            output["cost_basis_added"] = _round(quantity * net_proceeds_per_unit)
            output["unit_proceeds"] = _round(net_proceeds_per_unit)
            output["proceeds"] = _round(quantity * net_proceeds_per_unit)
        else:
            if account.position_side != "SHORT" or abs(account.quantity) + _EPSILON < quantity:
                raise ValueError(
                    f"Ledger contains a cover larger than recorded short holdings for "
                    f"{fields['symbol']}"
                )
            remaining = quantity
            consumed_proceeds = _ZERO
            while remaining > _EPSILON:
                if not account.short_lots:
                    raise ValueError(
                        f"Ledger contains a cover larger than recorded short holdings for "
                        f"{fields['symbol']}"
                    )
                lot = account.short_lots[0]
                consumed = min(remaining, lot.quantity)
                consumed_proceeds += consumed * lot.unit_cost
                lot.quantity -= consumed
                remaining -= consumed
                if lot.quantity <= _EPSILON:
                    account.short_lots.pop(0)
            account.quantity += quantity
            if abs(account.quantity) <= _EPSILON:
                account.quantity = _ZERO
            if account.quantity == _ZERO:
                consumed_proceeds = account.cost_basis
            realised = consumed_proceeds - (quantity * price + fees)
            account.cost_basis -= consumed_proceeds
            if account.quantity == _ZERO:
                account.cost_basis = _ZERO
            account.realised_pnl += realised
            account.total_bought += quantity
            account.buy_fees += fees
            output["realised_pnl"] = _round(realised)
            output["cost_basis_consumed"] = _round(consumed_proceeds)
            output["cover_cost"] = _round(quantity * price + fees)
        if action == "OPEN":
            output["activity"] = "INCREASE" if was_open else "OPEN"
            if not was_open:
                trades += 1
                account.lifecycle_id = output["id"]
                account.lifecycle_notional = _ZERO
                account.realised_at_open = account.realised_pnl
            gross = quantity * price
            account.lifecycle_notional += gross
            account.opening_notional += gross
        elif not account.is_open:
            completed += 1
            if account.lifecycle_notional > 0:
                result = (account.realised_pnl - account.realised_at_open) * 100 / account.lifecycle_notional
                wins += max(_ZERO, result)
                losses += max(_ZERO, -result)
            else:
                invalid += 1

        output.setdefault("activity", "CLOSE")
        output["lifecycle_id"] = account.lifecycle_id
        account.transactions.append(output)
        rows.append(output)

    status = "finite" if losses else "infinite" if wins else "undefined"
    performance = {
        "total_trades_taken": trades,
        "completed_trade_count": completed,
        "combined_profit_factor": float(wins / losses) if losses else None,
        "profit_factor_status": "incomplete" if invalid else status,
        "profit_factor_result": status,
    }
    return Ledger(accounts=accounts, transactions=rows, performance=performance)


def _quote_price(account: Account, quote: dict[str, Any] | None) -> tuple[Decimal | None, str | None]:
    if not quote:
        return None, "No market quote is available"
    if quote.get("instrument_id") != account.instrument_id:
        return None, "Quote identity does not match the recorded instrument"
    if quote.get("price") is None:
        return None, quote.get("error") or "Market price unavailable"
    quote_currency = str(quote.get("currency") or "").upper()
    if quote_currency != account.currency:
        return None, f"Quote currency {quote_currency or 'unknown'} does not match native {account.currency}"
    if quote.get("freshness") != "live" or quote.get("quote_type") != "real_time":
        return None, "A current real-time quote is required for live valuation"
    if quote.get("market_status") not in {"open", "24/7", "24/7 market"}:
        return None, "A current in-session quote is required for live valuation"
    if quote.get("is_tradable") is False:
        return None, "Provider marks this instrument as not tradable"
    session = str(quote.get("provider_session") or "").lower()
    if session in {"out_of_session", "closed", "close", "pre_market", "post_market"}:
        return None, "Provider session is closed or extended"
    delay = quote.get("delay_seconds")
    update_mode = str(quote.get("update_mode") or "").strip().lower()
    if not verified_no_delay(quote):
        return None, "Provider delay status is unavailable"
    try:
        if (delay is not None and float(delay) > 0) or "delay" in update_mode:
            return None, "Provider quote is delayed"
    except (TypeError, ValueError):
        return None, "Provider delay status is unavailable"
    quote_time = quote.get("quote_time")
    try:
        parsed_time = datetime.fromisoformat(str(quote_time).replace("Z", "+00:00"))
        if parsed_time.tzinfo is None:
            parsed_time = parsed_time.replace(tzinfo=UTC)
        age_seconds = (datetime.now(UTC) - parsed_time.astimezone(UTC)).total_seconds()
    except (TypeError, ValueError):
        return None, "Provider observation timestamp is unavailable"
    if age_seconds < -5 or age_seconds > 60:
        return None, "Provider observation is in the future or older than 60 seconds"
    try:
        price = _decimal(quote.get("price_decimal") or quote["price"])
    except Exception:
        return None, "Market price is invalid"
    if not price.is_finite() or price <= 0:
        return None, "Market price must be finite and positive"
    return price, None


def position_view(
    account: Account,
    quote: dict[str, Any] | None,
) -> dict[str, Any]:
    quantity = account.quantity
    price, price_error = _quote_price(account, quote)
    market_value = price * abs(quantity) if price is not None else None
    unrealised = (
        (account.cost_basis - market_value if account.position_side == "SHORT"
         else market_value - account.cost_basis)
        if market_value is not None else None
    )
    return_pct = (
        (unrealised / account.cost_basis) * 100
        if unrealised is not None and account.cost_basis > _EPSILON else None
    )
    payload: dict[str, Any] = {
        "instrument_id": account.instrument_id,
        "symbol": account.symbol,
        "name": account.name,
        "market": account.market,
        "exchange": account.exchange,
        "currency": account.currency,
        "asset_type": account.asset_type,
        "provider": account.provider,
        "provider_symbol": account.provider_symbol,
        "position_id": account.position_id,
        "lifecycle_id": account.lifecycle_id,
        "position_side": account.direction,
        "direction": account.direction,
        "entry_notional": _round(account.entry_notional),
        "average_entry_price": _round(account.entry_notional / abs(quantity)) if account.is_open else None,
        "total_opened": _round(account.total_sold if account.direction == "SHORT" else account.total_bought),
        "total_closed": _round(account.total_bought if account.direction == "SHORT" else account.total_sold),
        "entry_fees": _round(account.sell_fees if account.direction == "SHORT" else account.buy_fees),
        "exit_fees": _round(account.buy_fees if account.direction == "SHORT" else account.sell_fees),
        "cost_basis_type": "net_short_opening_proceeds" if account.position_side == "SHORT" else "long_acquisition_cost",
        "quantity": _round(quantity),
        "absolute_quantity": _round(abs(quantity)),
        "average_cost": _round(account.average_cost),
        "cost_basis": _round(account.cost_basis),
        "cost_basis_decimal": format(account.cost_basis, "f"),
        "quantity_decimal": format(abs(quantity), "f"),
        "realised_pnl": _round(account.realised_pnl),
        "current_price": _round(price) if price is not None else None,
        "market_value": _round(market_value) if market_value is not None else None,
        "unrealized_pnl": _round(unrealised) if unrealised is not None else None,
        "return_pct": _round(return_pct, "0.00000001") if return_pct is not None else None,
        "day_change": quote.get("day_change") if quote else None,
        "day_change_pct": quote.get("day_change_pct") if quote else None,
        "total_bought": _round(account.total_bought),
        "total_sold": _round(account.total_sold),
        "fees_total": _round(account.fees_total),
        "buy_fees": _round(account.buy_fees),
        "sell_fees": _round(account.sell_fees),
        "lot_count": len(account.lots),
        "quote": quote,
        "valuation_error": price_error,
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
    }
    return payload


def performance_summary(ledger: Ledger, positions: list[dict[str, Any]]) -> dict[str, Any]:
    markets = {}
    for currency in ("INR", "USD", "USDT"):
        accounts = [a for a in ledger.accounts.values() if a.currency == currency]
        gross = sum((a.opening_notional for a in accounts), _ZERO)
        realised = sum((a.realised_pnl for a in accounts), _ZERO)
        marks = [p["unrealized_pnl"] for p in positions if p["currency"] == currency]
        net = None if None in marks else realised + sum(map(_decimal, marks))
        markets[currency] = {
            "opening_notional": float(gross), "realised_pnl": float(realised),
            "net_profit": _float(net),
            "net_profit_pct": _float(net * 100 / gross) if net is not None and gross > 0 else None,
        }
    return {**ledger.performance, "markets": markets}


def detail_view(
    account: Account,
    quote: dict[str, Any] | None,
) -> dict[str, Any]:
    position = position_view(account, quote)
    purchase_history = [row for row in account.transactions if row["intent"] == "BUY"]
    sale_history = [row for row in account.transactions if row["intent"] == "SELL"]
    short_history = [
        row for row in account.transactions
        if row["intent"] in {"SELL_SHORT", "BUY_TO_COVER"}
    ]
    lots = [
        {
            "transaction_id": lot.transaction_id,
            "acquired_at": lot.acquired_at,
            "position_side": account.position_side,
            "original_quantity": _round(lot.original_quantity),
            "remaining_quantity": _round(lot.quantity),
            "unit_cost": _round(lot.unit_cost),
            "unit_proceeds": _round(lot.unit_cost) if account.position_side == "SHORT" else None,
            "price": _round(lot.price),
            "fees_allocated": _round(lot.original_fees),
            "remaining_cost_basis": _round(lot.quantity * lot.unit_cost),
        }
        for lot in account.lots
    ]
    return {
        "instrument_id": account.instrument_id,
        "position": position,
        "purchase_history": purchase_history,
        "sale_history": sale_history,
        "short_history": short_history,
        "transactions": account.transactions,
        "remaining_lots": lots,
        "totals": {
            "total_bought": _round(account.total_bought),
            "total_sold": _round(account.total_sold),
            "buy_fees": _round(account.buy_fees),
            "sell_fees": _round(account.sell_fees),
            "fees_total": _round(account.fees_total),
            "realised_pnl": _round(account.realised_pnl),
            "remaining_cost_basis": _round(account.cost_basis),
            "average_cost": _round(account.average_cost),
            "position_side": account.position_side,
            "long_lot_count": len(account.long_lots),
            "short_lot_count": len(account.short_lots),
        },
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
    }
