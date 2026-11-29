"""FIFO portfolio accounting.

The rules here are the single source of truth for invested value, realised
P&L, unrealised P&L and transaction fee allocation. React never recalculates
these values; it only renders this module's output.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, getcontext
from typing import Any

from app.core.models import HOLDING_QUANTITY_TOLERANCE
from app.services.quotes import verified_no_delay

getcontext().prec = 28

_EPSILON = HOLDING_QUANTITY_TOLERANCE
_ZERO = Decimal("0")


def _decimal(value: Any) -> Decimal:
    if value is None:
        return _ZERO
    return Decimal(str(value))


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
    quantity: Decimal = _ZERO
    cost_basis: Decimal = _ZERO
    realised_pnl: Decimal = _ZERO
    realised_pnl_usd: Decimal = _ZERO
    converted_fees_usd: Decimal = _ZERO
    unresolved_realised_conversions: int = 0
    unresolved_fee_conversions: int = 0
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

    trades = completed = invalid = 0
    wins = losses = _ZERO
    ordered = sorted(
        transactions,
        key=lambda row: (str(row.get("trade_time") or ""), int(row.get("id") or 0)),
    )
    for row in ordered:
        fields = _instrument_fields(row)
        key = fields["instrument_id"]
        account = accounts.get(key)
        if account is None:
            account = Account(**fields)
            accounts[key] = account

        if fields["currency"] != account.currency:
            raise ValueError("Ledger contains conflicting currencies for one instrument")
        quantity = _decimal(row.get("quantity"))
        price = _decimal(row.get("price"))
        fees = _decimal(row.get("fees"))
        side = str(row.get("intent") or row.get("side") or "").upper()
        stored_amount = _decimal(row.get("amount"))
        stored_actual_amount = _decimal(row.get("actual_amount"))
        amount = stored_amount if stored_amount > _ZERO else quantity * price
        actual_amount = stored_actual_amount if stored_actual_amount > _ZERO else quantity * price
        output = {
            "id": int(row.get("id") or 0),
            **fields,
            "side": "BUY" if side in {"BUY", "BUY_TO_COVER"} else "SELL",
            "intent": side,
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
            "fees_usd": row.get("fees_usd"),
            "fee_fx_rate": row.get("fee_fx_rate"),
            "fee_fx_pair": row.get("fee_fx_pair"),
            "fee_fx_provider": row.get("fee_fx_provider"),
            "fee_fx_quote_time": row.get("fee_fx_quote_time"),
            "fee_fx_status": row.get("fee_fx_status"),
            "realised_pnl_usd": row.get("realised_pnl_usd"),
            "realised_fx_rate": row.get("realised_fx_rate"),
            "realised_fx_pair": row.get("realised_fx_pair"),
            "realised_fx_provider": row.get("realised_fx_provider"),
            "realised_fx_quote_time": row.get("realised_fx_quote_time"),
            "realised_fx_status": row.get("realised_fx_status"),
        }

        if quantity <= _ZERO:
            continue

        was_open = account.is_open
        if side == "BUY":
            if account.position_side == "SHORT":
                raise ValueError(
                    f"BUY would reverse an open SHORT exposure for {fields['symbol']}"
                )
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
        elif side == "SELL":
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
        elif side == "SELL_SHORT":
            if account.position_side == "LONG":
                raise ValueError(
                    f"SELL_SHORT would reverse an open LONG exposure for {fields['symbol']}"
                )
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
        elif side == "BUY_TO_COVER":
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
        else:
            raise ValueError(f"Unsupported transaction intent: {side}")

        if side in {"BUY", "SELL_SHORT"}:
            if not was_open:
                trades += 1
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

        if row.get("fees_usd") is not None:
            account.converted_fees_usd += _decimal(row.get("fees_usd"))
        elif fees > _ZERO:
            account.unresolved_fee_conversions += 1
        if side in {"SELL", "BUY_TO_COVER"}:
            if row.get("realised_pnl_usd") is not None:
                account.realised_pnl_usd += _decimal(row.get("realised_pnl_usd"))
            else:
                account.unresolved_realised_conversions += 1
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
        price = _decimal(quote["price"])
    except Exception:
        return None, "Market price is invalid"
    if not price.is_finite() or price <= 0:
        return None, "Market price must be finite and positive"
    return price, None


def _live_fx_rate(rate: dict[str, Any] | None) -> Decimal | None:
    if not rate or rate.get("status") != "live" or not rate.get("execution_usable"):
        return None
    try:
        value = _decimal(rate.get("rate"))
    except Exception:
        return None
    return value if value.is_finite() and value > 0 else None


def position_view(
    account: Account,
    quote: dict[str, Any] | None,
    fx_rate: dict[str, Any] | None = None,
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
    rate = _live_fx_rate(fx_rate)
    market_value_usd = market_value * rate if market_value is not None and rate is not None else None
    cost_basis_usd = account.cost_basis * rate if rate is not None else None
    unrealised_usd = unrealised * rate if unrealised is not None and rate is not None else None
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
        "position_side": account.position_side,
        "direction": account.position_side,
        "cost_basis_type": "net_short_opening_proceeds" if account.position_side == "SHORT" else "long_acquisition_cost",
        "quantity": _round(quantity),
        "absolute_quantity": _round(abs(quantity)),
        "average_cost": _round(account.average_cost),
        "cost_basis": _round(account.cost_basis),
        "realised_pnl": _round(account.realised_pnl),
        "realised_pnl_usd": None if account.unresolved_realised_conversions else _round(account.realised_pnl_usd),
        "realised_pnl_usd_partial": _round(account.realised_pnl_usd),
        "unresolved_realised_conversions": account.unresolved_realised_conversions,
        "current_price": _round(price) if price is not None else None,
        "market_value": _round(market_value) if market_value is not None else None,
        "unrealized_pnl": _round(unrealised) if unrealised is not None else None,
        "return_pct": _round(return_pct, "0.00000001") if return_pct is not None else None,
        "market_value_usd": _round(market_value_usd) if market_value_usd is not None else None,
        "cost_basis_usd": _round(cost_basis_usd) if cost_basis_usd is not None else None,
        "unrealized_pnl_usd": _round(unrealised_usd) if unrealised_usd is not None else None,
        "day_change": quote.get("day_change") if quote else None,
        "day_change_pct": quote.get("day_change_pct") if quote else None,
        "total_bought": _round(account.total_bought),
        "total_sold": _round(account.total_sold),
        "fees_total": _round(account.fees_total),
        "fees_total_usd": None if account.unresolved_fee_conversions else _round(account.converted_fees_usd),
        "fees_total_usd_partial": _round(account.converted_fees_usd),
        "unresolved_fee_conversions": account.unresolved_fee_conversions,
        "buy_fees": _round(account.buy_fees),
        "sell_fees": _round(account.sell_fees),
        "lot_count": len(account.lots),
        "quote": quote,
        "valuation_error": price_error,
        "fx_conversion": fx_rate,
        "usd_valuation_status": (
            "live" if (market_value is not None and rate is not None)
            else "missing_live_quote" if market_value is None
            else (fx_rate or {}).get("status", "unavailable")
        ),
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


def summary_view(
    ledger: Ledger,
    quotes: dict[str, dict[str, Any]],
    *,
    base_currency: str = "USD",
    transactions_count: int,
    fx_rates: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build native breakdowns and an explicitly complete-or-partial USD overview."""
    rates = fx_rates or {"USD": {"rate": 1.0, "status": "live", "execution_usable": True}}
    native: dict[str, dict[str, Any]] = {}
    usd_partial = {
        "long_cost_basis": _ZERO, "short_proceeds_basis": _ZERO,
        "long_market_value": _ZERO, "short_market_value": _ZERO,
        "gross_market_value": _ZERO, "unrealized_pnl": _ZERO,
    }
    unpriced_positions = 0
    missing_fx_positions = 0
    latest_quote_at = None
    open_positions = 0
    closed_positions = 0
    unresolved_realized = 0
    unresolved_fees = 0
    realized_usd_known = _ZERO
    fees_usd_known = _ZERO

    for account in ledger.accounts.values():
        currency = account.currency.upper()
        bucket = native.setdefault(currency, {
            "currency": currency, "long_cost_basis": _ZERO, "short_proceeds_basis": _ZERO,
            "long_market_value": _ZERO, "short_market_value": _ZERO,
            "gross_market_value": _ZERO, "unrealized_pnl": _ZERO,
            "realized_pnl": _ZERO, "transaction_fees": _ZERO,
            "open_positions": 0, "closed_positions": 0,
            "priced_positions": 0, "unpriced_positions": 0,
        })
        bucket["realized_pnl"] += account.realised_pnl
        bucket["transaction_fees"] += account.fees_total
        realized_usd_known += account.realised_pnl_usd
        fees_usd_known += account.converted_fees_usd
        unresolved_realized += account.unresolved_realised_conversions
        unresolved_fees += account.unresolved_fee_conversions
        if not account.is_open:
            bucket["closed_positions"] += 1
            closed_positions += 1
            continue
        bucket["open_positions"] += 1
        open_positions += 1
        is_short = account.position_side == "SHORT"
        if is_short:
            bucket["short_proceeds_basis"] += account.cost_basis
        else:
            bucket["long_cost_basis"] += account.cost_basis
        quote = quotes.get(account.instrument_id)
        price, _ = _quote_price(account, quote)
        if price is None:
            unpriced_positions += 1
            bucket["unpriced_positions"] += 1
            continue
        market_value = price * abs(account.quantity)
        unrealized = account.cost_basis - market_value if is_short else market_value - account.cost_basis
        bucket["priced_positions"] += 1
        bucket["gross_market_value"] += market_value
        bucket["unrealized_pnl"] += unrealized
        if is_short:
            bucket["short_market_value"] += market_value
        else:
            bucket["long_market_value"] += market_value
        if quote and quote.get("quote_time") and (
            latest_quote_at is None or str(quote["quote_time"]) > str(latest_quote_at)
        ):
            latest_quote_at = quote["quote_time"]
        fx = rates.get(currency)
        rate = _live_fx_rate(fx)
        if rate is None:
            missing_fx_positions += 1
            continue
        if is_short:
            usd_partial["short_proceeds_basis"] += account.cost_basis * rate
            usd_partial["short_market_value"] += market_value * rate
        else:
            usd_partial["long_cost_basis"] += account.cost_basis * rate
            usd_partial["long_market_value"] += market_value * rate
        usd_partial["gross_market_value"] += market_value * rate
        usd_partial["unrealized_pnl"] += unrealized * rate

    native_rows: list[dict[str, Any]] = []
    for currency, bucket in sorted(native.items()):
        fx = rates.get(currency)
        rate = _live_fx_rate(fx)
        native_rows.append({
            key: (_round(value) if isinstance(value, Decimal) else value)
            for key, value in bucket.items()
        } | {
            "usd_rate": float(rate) if rate is not None else None,
            "usd_conversion_status": (fx or {}).get("status", "unavailable"),
            "usd_conversion_error": (fx or {}).get("error"),
        })

    valuation_complete = unpriced_positions == 0 and missing_fx_positions == 0
    realized_complete = unresolved_realized == 0
    fees_complete = unresolved_fees == 0
    total_complete = valuation_complete and realized_complete
    missing_currencies = sorted({
        account.currency.upper() for account in ledger.accounts.values()
        if account.is_open and _live_fx_rate(rates.get(account.currency.upper())) is None
    })
    reasons = []
    if unpriced_positions:
        reasons.append("One or more open positions lack a verified live quote")
    if missing_fx_positions:
        reasons.append("One or more open-position currencies lack a fresh verified USD conversion rate")
    if unresolved_realized:
        reasons.append("One or more historical realized-P&L conversions are unresolved")
    if unresolved_fees:
        reasons.append("One or more historical fee conversions are unresolved")
    denominator = usd_partial["long_cost_basis"] + usd_partial["short_proceeds_basis"]
    unrealized_pct = (
        _round(usd_partial["unrealized_pnl"] / denominator * 100, "0.00000001")
        if denominator > _EPSILON and valuation_complete else None
    )
    return {
        "base_currency": "USD",
        "summary_status": "complete" if total_complete and fees_complete else "partial",
        "valuation_complete": valuation_complete,
        "realized_conversion_complete": realized_complete,
        "fee_conversion_complete": fees_complete,
        "total_complete": total_complete,
        "partial_reasons": reasons,
        "missing_fx_currencies": missing_currencies,
        "total_invested_usd": _round(usd_partial["long_cost_basis"]) if valuation_complete else None,
        "total_invested_usd_partial": _round(usd_partial["long_cost_basis"]),
        "short_proceeds_basis_usd": _round(usd_partial["short_proceeds_basis"]) if valuation_complete else None,
        "market_value_usd": _round(usd_partial["long_market_value"]) if valuation_complete else None,
        "market_value_usd_partial": _round(usd_partial["long_market_value"]),
        "short_market_value_usd": _round(usd_partial["short_market_value"]) if valuation_complete else None,
        "short_market_value_usd_partial": _round(usd_partial["short_market_value"]),
        "gross_market_value_usd": _round(usd_partial["gross_market_value"]) if valuation_complete else None,
        "gross_market_value_usd_partial": _round(usd_partial["gross_market_value"]),
        "net_exposure_usd": _round(usd_partial["long_market_value"] - usd_partial["short_market_value"]) if valuation_complete else None,
        "unrealized_pnl_usd": _round(usd_partial["unrealized_pnl"]) if valuation_complete else None,
        "unrealized_pnl_usd_partial": _round(usd_partial["unrealized_pnl"]),
        "realized_pnl_usd": _round(realized_usd_known) if realized_complete else None,
        "realized_pnl_usd_partial": _round(realized_usd_known),
        "transaction_fees_usd": _round(fees_usd_known) if fees_complete else None,
        "transaction_fees_usd_partial": _round(fees_usd_known),
        "total_pnl_usd": _round(realized_usd_known + usd_partial["unrealized_pnl"]) if total_complete else None,
        "total_pnl_usd_partial": _round(realized_usd_known + usd_partial["unrealized_pnl"]),
        "unrealized_pnl_pct": unrealized_pct,
        "open_positions": open_positions,
        "closed_positions": closed_positions,
        "priced_positions": sum(row["priced_positions"] for row in native_rows),
        "unpriced_positions": unpriced_positions,
        "unconverted_positions": missing_fx_positions,
        "unresolved_realized_conversions": unresolved_realized,
        "unresolved_fee_conversions": unresolved_fees,
        "latest_quote_at": latest_quote_at,
        "currencies": native_rows,
        "currency_conversion": rates,
        "mode": "manual-research-exposure-ledger",
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
        "long_positions": sum(account.is_open and account.position_side == "LONG" for account in ledger.accounts.values()),
        "short_positions": sum(account.is_open and account.position_side == "SHORT" for account in ledger.accounts.values()),
        "instruments": len(ledger.accounts),
        "transactions": transactions_count,
        "note": "Native records remain available by currency. USD totals use only live quotes and fresh verified FX; incomplete components are shown as partial and are not represented as full totals. Realized P&L and fees use persisted transaction-time USD conversions; unresolved legacy conversions are not backfilled with current rates.",
    }


def detail_view(
    account: Account,
    quote: dict[str, Any] | None,
    fx_rate: dict[str, Any] | None = None,
) -> dict[str, Any]:
    position = position_view(account, quote, fx_rate)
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
            "fees_total_usd": None if account.unresolved_fee_conversions else _round(account.converted_fees_usd),
            "realised_pnl": _round(account.realised_pnl),
            "realised_pnl_usd": None if account.unresolved_realised_conversions else _round(account.realised_pnl_usd),
            "realised_pnl_usd_partial": _round(account.realised_pnl_usd),
            "unresolved_realised_conversions": account.unresolved_realised_conversions,
            "unresolved_fee_conversions": account.unresolved_fee_conversions,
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
