from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query, Request

from app.api.quote_payload import _quote_payload
from app.api.shared import (
    _to_json_records,
)
from app.core.database import LedgerRevisionChanged, TransactionCancelled
from app.core.instruments import canonical_instrument, parse_instrument_id
from app.core.models import (
    HOLDING_QUANTITY_TOLERANCE,
    AmountTransactionFields,
    AmountTransactionPreviewRequest,
    AmountTransactionRequest,
    HoldingTransaction,
    PositionDirection,
    WatchlistItem,
    position_key,
)
from app.core.trading_rules import calculate_amount_transaction
from app.providers.base import ProviderError
from app.services.portfolio import detail_view, performance_summary, position_view
from app.services.quotes import (
    live_quote_price,
    observation_time,
)
from app.services.transaction_confirmation import (
    PREVIEW_LIFETIME_SECONDS,
    matches_saved_request,
    preview_identity,
    preview_problem,
    request_fingerprint,
)

router = APIRouter()

def _portfolio_views(request: Request, *, force_quotes: bool = False, include_quotes: bool = True) -> tuple[Any, list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    db = request.app.state.db
    revision, ledger, transactions = db.ledger_snapshot()
    open_accounts = [account for account in ledger.accounts.values() if account.is_open]
    instruments = {account.instrument_id: account.__dict__ for account in open_accounts}
    quotes = (request.app.state.quote_service.quotes_for(
        list(instruments.values()), force=force_quotes, active=True
    ) if include_quotes else [])
    now = datetime.now(UTC)
    max_age = request.app.state.settings.portfolio_execution_max_quote_age_seconds
    quote_map = {
        key: _quote_payload(instruments[key], quote, max_age, now=now)
        for quote in quotes if (key := quote.get("instrument_id")) in instruments
    }
    positions = [position_view(account, quote_map.get(account.instrument_id), now=now) for account in open_accounts]
    summary = performance_summary(ledger, positions)
    summary["ledger_revision"] = revision
    return ledger, positions, summary, transactions


@router.get("/portfolio/transactions")
def portfolio_transactions(request: Request) -> dict[str, Any]:
    _, ledger, rows = request.app.state.db.ledger_snapshot()
    accounting = {row["id"]: {key: row[key] for key in ("direction", "action", "activity", "position_id", "lifecycle_id", "realised_pnl")}
                  for row in ledger.transactions}
    return {
        "transactions": [
            {**row, **accounting.get(row["id"], {})}
            for row in rows
        ],
        "mode": "manual-research-exposure-ledger",
        "purpose": "research/manual exposure tracking only",
        "accounting_method": "FIFO with fees allocated per unit",
        "order_execution": False,
        "spot_borrow_claims": False,
    }


def _check_saved_request(transaction: AmountTransactionRequest, saved: dict[str, Any]) -> None:
    if not matches_saved_request(transaction, saved):
        raise HTTPException(status_code=409, detail={
            "code": "idempotency_conflict",
            "message": "This request key was already used for a different transaction.",
        })


def _preview_conflict(code: str) -> HTTPException:
    return HTTPException(status_code=409, detail={
        "code": code, "message": "Review the latest transaction preview and confirm again.",
    })


@router.post("/portfolio/transactions/status")
def portfolio_transaction_status(
    request: Request,
    idempotency_key: str = Body(embed=True, min_length=1, max_length=120),
) -> dict[str, Any]:
    status, transaction_id = request.app.state.db.transaction_outcome(idempotency_key)
    return {"status": status, "transaction_id": transaction_id}


@router.post("/portfolio/transactions/cancel")
def cancel_portfolio_transaction_submission(
    request: Request,
    idempotency_key: str = Body(embed=True, min_length=1, max_length=120),
) -> dict[str, Any]:
    status, transaction_id = request.app.state.db.transaction_outcome(idempotency_key, cancel=True)
    return {"status": status, "transaction_id": transaction_id}


@router.post("/portfolio/transactions")
def add_portfolio_transaction(request: Request, transaction: AmountTransactionRequest) -> dict[str, Any]:
    db = request.app.state.db
    existing = db.get_transaction_by_idempotency_key(transaction.idempotency_key or "")
    if existing is not None:
        _check_saved_request(transaction, existing)
        return _transaction_saved_response(request, existing, duplicate=True)
    if db.transaction_outcome(transaction.idempotency_key)[0] == "cancelled":
        raise HTTPException(status_code=409, detail={
            "code": "transaction_cancelled", "message": "This transaction submission was cancelled.",
        })

    if transaction.preview_id is None:
        raise HTTPException(status_code=422, detail={
            "code": "preview_required",
            "message": "Request a current signed transaction preview before committing.",
        })

    revision = db.portfolio_revision()
    try:
        instrument, quote, rules, calculation = _prepare_amount_transaction(request, transaction)
    except HTTPException:
        existing = db.get_transaction_by_idempotency_key(transaction.idempotency_key or "")
        if existing:
            _check_saved_request(transaction, existing)
            return _transaction_saved_response(request, existing, duplicate=True)
        if transaction.preview_id and revision != db.portfolio_revision():
            raise _preview_conflict("preview_changed")
        raise
    problem = preview_problem(transaction, instrument["currency"], revision, quote, calculation)
    if problem:
        existing = db.get_transaction_by_idempotency_key(transaction.idempotency_key or "")
        if existing:
            _check_saved_request(transaction, existing)
            return _transaction_saved_response(request, existing, duplicate=True)
        raise _preview_conflict(problem)

    # Recalculate against a final verified observation immediately before the
    # atomic write. A changed price updates quantity/notional for this commit.
    try:
        instrument, quote, rules, calculation = _prepare_amount_transaction(
            request, transaction, fresh_quote=True
        )
    except HTTPException:
        existing = db.get_transaction_by_idempotency_key(transaction.idempotency_key)
        if existing:
            _check_saved_request(transaction, existing)
            return _transaction_saved_response(request, existing, duplicate=True)
        raise
    current_revision = db.portfolio_revision()
    problem = preview_problem(
        transaction, instrument["currency"], current_revision, quote, calculation
    )
    if problem:
        existing = db.get_transaction_by_idempotency_key(transaction.idempotency_key)
        if existing:
            _check_saved_request(transaction, existing)
            return _transaction_saved_response(request, existing, duplicate=True)
        raise _preview_conflict(problem)
    if current_revision != revision:
        raise _preview_conflict("preview_changed")

    quote_time = observation_time(quote)
    executed_at = datetime.now(UTC)
    intent = transaction.intent
    try:
        saved, duplicate = db.add_transaction_once(HoldingTransaction(
            symbol=instrument["symbol"],
            market=instrument["market"],
            exchange=instrument["exchange"],
            instrument_id=instrument["instrument_id"],
            name=instrument.get("name"),
            asset_type=instrument.get("asset_type"),
            provider=instrument.get("provider"),
            provider_symbol=instrument.get("provider_symbol"),
            side=intent,
            amount=calculation["requested_amount"],
            actual_amount=calculation["actual_amount"],
            quantity=calculation["quantity"],
            price=Decimal(str(quote.get("price_decimal") or quote["price"])),
            trade_time=executed_at,
            currency=instrument["currency"],
            fees=transaction.fees,
            notes=transaction.notes,
            quote_provider=quote.get("provider"),
            quote_time=quote_time,
            quote_type=quote.get("quote_type"),
            quote_status=quote.get("freshness"),
            quote_currency=quote.get("currency"),
            idempotency_key=transaction.idempotency_key,
        ), request_fingerprint=request_fingerprint(transaction, instrument["currency"]),
            expected_revision=revision)
        if duplicate:
            _check_saved_request(transaction, saved)
            return _transaction_saved_response(request, saved, duplicate=True)
    except LedgerRevisionChanged as exc:
        raise _preview_conflict("preview_changed") from exc
    except TransactionCancelled as exc:
        raise HTTPException(status_code=409, detail={"code": "transaction_cancelled", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not duplicate and intent in {"BUY", "SELL_SHORT"}:
        try:
            db.add_watchlist(WatchlistItem(
                symbol=saved["symbol"], market=saved["market"],
                exchange=saved["exchange"] or None,
                display_name=instrument.get("name") or saved.get("instrument_name"),
                instrument_id=saved["instrument_id"],
            ))
        except ValueError:
            pass

    return _transaction_saved_response(
        request, saved, quote=quote, instrument=instrument,
        rules=rules, calculation=calculation, duplicate=duplicate,
    )

def _usable_transaction_quote(
    quote: dict[str, Any],
    instrument: dict[str, Any],
    *,
    max_age_seconds: int = 30,
    now: datetime | None = None,
) -> Decimal:
    price, reason = live_quote_price(
        quote, instrument, now=now or datetime.now(UTC), max_age_seconds=max_age_seconds,
    )
    if price is None:
        raise HTTPException(status_code=422, detail=reason)
    return price


def _prepare_amount_transaction(
    request: Request, payload: AmountTransactionFields, *, fresh_quote: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], Any, dict[str, Any]]:
    db = request.app.state.db
    instrument = db.instrument_for_id(payload.instrument_id)
    if instrument is None:
        raise HTTPException(status_code=404, detail=f"Unknown instrument {payload.instrument_id}")
    try:
        verified = canonical_instrument(
            instrument["symbol"], instrument["market"], exchange=instrument.get("exchange") or None
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Instrument metadata cannot be verified: {exc}") from exc
    native_currency = verified.currency.upper()
    stored_currency = str(instrument.get("currency") or "").upper()
    if native_currency not in {"INR", "USD", "USDT"} or stored_currency != native_currency:
        raise HTTPException(status_code=422, detail="Instrument currency does not match verified exchange/provider metadata.")
    if payload.currency and payload.currency != native_currency:
        raise HTTPException(status_code=422, detail=f"Currency is fixed by instrument metadata ({native_currency}).")
    if payload.recorded_price is not None:
        from app.core.trading_rules import default_trading_rules

        rules = default_trading_rules(instrument)
        reference_price = payload.recorded_price
        quote = {
            **instrument, "provider": "Manual entry", "price": float(reference_price),
            "price_decimal": str(reference_price), "quote_time": None, "quote_type": "manual",
            "freshness": "manual", "error": None,
        }
    else:
        rules = request.app.state.quote_service.trading_rules_for(instrument)
        try:
            quote = request.app.state.quote_service.quote_for(instrument, force=fresh_quote, active=True)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Unable to obtain a current provider quote: {exc}") from exc
        max_age = int(getattr(request.app.state.settings, "portfolio_execution_max_quote_age_seconds", 30))
        reference_price = _usable_transaction_quote(quote, instrument, max_age_seconds=max(1, max_age))
    intent = payload.intent
    evaluated_at = datetime.now(UTC)
    long_available, short_available = db.available_balances(
        instrument["instrument_id"], native_currency, evaluated_at
    )
    direction, action = payload.direction, payload.action
    available = (long_available if direction == "LONG" else short_available) if action == "CLOSE" else None
    if payload.lifecycle_id is not None:
        _, ledger, _ = db.ledger_snapshot()
        account = ledger.accounts.get(position_key(instrument["instrument_id"], direction, native_currency))
        if action != "CLOSE" or account is None or not account.is_open or account.lifecycle_id != payload.lifecycle_id:
            raise HTTPException(status_code=409, detail="This position has changed. Select the open position again.")
    if payload.close_all and payload.close_quantity is not None:
        raise HTTPException(status_code=422, detail="Choose either full close or a specific close quantity, not both.")
    if payload.close_all or payload.close_quantity is not None:
        if action != "CLOSE" or available is None or available <= HOLDING_QUANTITY_TOLERANCE:
            raise HTTPException(status_code=422, detail="An open position is required for a close.")
        available_decimal = Decimal(str(available))
        exact_quantity = available_decimal if payload.close_all else Decimal(str(payload.close_quantity))
        tolerance = Decimal(str(HOLDING_QUANTITY_TOLERANCE))
        if exact_quantity <= 0 or exact_quantity > available_decimal + tolerance:
            raise HTTPException(status_code=422, detail="Close quantity exceeds the available position.")
        if abs(exact_quantity - available_decimal) <= tolerance:
            exact_quantity = available_decimal
        exact_notional = exact_quantity * reference_price
        remaining_quantity = max(Decimal(0), available_decimal - exact_quantity)
        calculation: dict[str, Any] = {
            "quantity": exact_quantity, "actual_amount": exact_notional,
            "remaining_amount": Decimal(0), "requested_amount": exact_notional,
            "fees": payload.fees, "total_cash_cost": None, "net_proceeds": None,
            "available_quantity": float(available_decimal),
            "max_sell_amount": float(available_decimal * Decimal(str(quote["price"]))),
            "max_sell_quantity": float(available_decimal),
            "remaining_holding_quantity": float(remaining_quantity),
            "close_quantity": float(exact_quantity), "close_all": bool(payload.close_all),
            "rules": rules.model_dump(mode="json"),
        }
    else:
        assert payload.amount is not None  # Validated by require_amount_for_notional.
        try:
            calculation = calculate_amount_transaction(
                side="SELL" if action == "CLOSE" else "BUY",
                requested_amount=payload.amount,
                price=reference_price,
                rules=rules,
                exact=True,
                available_quantity=available,
                fees=payload.fees,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if action == "CLOSE":
        _, ledger, _ = db.ledger_snapshot()
        account = ledger.accounts.get(position_key(instrument["instrument_id"], direction, native_currency))
        if account:
            calculation["estimated_realized_pnl"] = account.estimate_close(
                Decimal(calculation["quantity"]), reference_price, payload.fees
            )
    for field in ("quantity", "actual_amount", "requested_amount", "fees"):
        calculation[f"{field}_decimal"] = format(calculation[field], "f")
    calculation["intent"] = intent
    calculation["direction"] = direction
    calculation["action"] = action
    calculation["reference_notional"] = calculation["actual_amount"]
    if intent in {"SELL_SHORT", "BUY_TO_COVER"}:
        calculation["total_cash_cost"] = None
        calculation["net_proceeds"] = None
        calculation["accounting_note"] = "Reference notional for manual exposure accounting; this is not an execution or settlement amount."
    if intent == "BUY_TO_COVER":
        calculation["max_close_amount"] = calculation.get("max_sell_amount")
    return instrument, quote, rules, calculation

def _display_calculation(calculation: dict[str, Any]) -> dict[str, Any]:
    # Exact quantities/notionals travel alongside compatibility numeric values.
    return {key: float(value) if isinstance(value, Decimal) else value
            for key, value in calculation.items()}


def _transaction_saved_response(
    request: Request,
    saved: dict[str, Any],
    *,
    quote: dict[str, Any] | None = None,
    instrument: dict[str, Any] | None = None,
    rules: Any = None,
    calculation: dict[str, Any] | None = None,
    duplicate: bool = False,
) -> dict[str, Any]:
    db = request.app.state.db
    instrument = instrument or db.get_instrument(saved.get("instrument_id") or "") or {}
    ledger, positions, summary, transactions = _portfolio_views(
        request, include_quotes=saved.get("quote_type") != "manual",
    )
    accounting_row: dict[str, Any] = next(
        (row for row in ledger.transactions if int(row.get("id") or 0) == int(saved.get("id") or 0)),
        {},
    )
    key = accounting_row.get("position_id")
    account = ledger.accounts.get(key)
    position = next((row for row in positions if row["position_id"] == key), None)
    if position is None and account:
        position = position_view(account, quote)
    return {
        "transaction": {
            **saved,
            "intent": saved.get("intent") or saved.get("side"),
            "amount": saved.get("amount") or None,
            "actual_amount": saved.get("actual_amount") or None,
            "realised_pnl": accounting_row.get("realised_pnl", 0.0),
            **{field: accounting_row.get(field) for field in ("position_id", "lifecycle_id", "activity")},
        },
        "instrument": instrument or None,
        "quote": _quote_payload(instrument, quote, request.app.state.settings.portfolio_execution_max_quote_age_seconds) if quote else None,
        "quote_error": None if quote and quote.get("price") is not None else "Quote unavailable",
        "quote_available": bool(quote and quote.get("price") is not None),
        "calculation": _display_calculation(calculation) if calculation is not None else None,
        "trading_rules": rules.model_dump(mode="json") if hasattr(rules, "model_dump") else rules,
        "duplicate": duplicate,
        "position": position,
        "positions": positions,
        "summary": summary,
        "transactions": [
            {**row, "intent": row.get("intent") or row.get("side")}
            for row in transactions
        ],
        "accounting_method": "FIFO with fees allocated per unit",
        "mode": "manual-research-exposure-ledger",
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
        "price_note": (
            "Recorded using a reference quote for manual exposure accounting only. "
            "No order was executed and no spot borrow is implied."
        ),
    }


@router.post("/portfolio/transactions/preview")
def preview_amount_transaction(
    request: Request, transaction: AmountTransactionPreviewRequest,
) -> dict[str, Any]:
    """Server-authoritative amount-to-quantity preview.

    The form renders this response rather than implementing precision rules in
    React. Invalid input is returned as ``valid: false`` so the preview does not
    create console noise while the owner types.
    """
    revision = request.app.state.db.portfolio_revision()
    try:
        instrument, quote, rules, calculation = _prepare_amount_transaction(
            request, transaction, fresh_quote=False
        )
    except HTTPException as exc:
        return {
            "valid": False,
            "error": exc.detail,
            "instrument_id": transaction.instrument_id,
            "side": (
                "BUY" if transaction.intent in {"BUY", "BUY_TO_COVER"} else "SELL"
            ),
            "intent": transaction.intent,
            "requested_amount": float(transaction.amount) if transaction.amount is not None else None,
            "purpose": "research/manual exposure tracking only",
            "order_execution": False,
            "spot_borrow_claims": False,
        }
    warnings: list[str] = []
    if calculation["remaining_amount"] > 0:
        warnings.append(
            f"{instrument['currency']} {calculation['remaining_amount']:.8g} remains "
            "unallocated after quantity rounding."
        )
    issued = int(datetime.now(UTC).timestamp())
    created = datetime.fromtimestamp(issued, UTC)
    return {
        "preview_id": preview_identity(transaction, instrument["currency"], revision, issued, quote, calculation),
        "ledger_revision": revision, "created_at": created.isoformat(),
        "expires_at": (created + timedelta(seconds=PREVIEW_LIFETIME_SECONDS)).isoformat(),
        "instrument_id": instrument["instrument_id"], "currency": instrument["currency"],
        "valid": True,
        "error": None,
        "side": (
            "BUY" if transaction.intent in {"BUY", "BUY_TO_COVER"} else "SELL"
        ),
        "intent": transaction.intent,
        "instrument": instrument,
        "quote": _quote_payload(instrument, quote, request.app.state.settings.portfolio_execution_max_quote_age_seconds),
        "trading_rules": rules.model_dump(mode="json"),
        **_display_calculation(calculation),
        "warnings": warnings,
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
        "price_note": (
            "This is a reference quote for manual exposure accounting only. No order was "
            "executed and no spot borrow is implied."
        ),
    }


@router.delete("/portfolio/transactions/{transaction_id}")
def delete_portfolio_transaction(request: Request, transaction_id: int) -> dict[str, Any]:
    db = request.app.state.db
    try:
        removed = db.delete_transaction(transaction_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    request.app.state.quote_service.invalidate(removed.get("instrument_id") or "")
    _, positions, summary, transactions = _portfolio_views(request)
    return {
        "removed": removed,
        "positions": positions,
        "summary": summary,
        "transactions": [
            {**row, "intent": row.get("intent") or row.get("side")}
            for row in transactions
        ],
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
    }


@router.get("/portfolio/summary")
def portfolio_summary(request: Request, force: bool = False) -> dict[str, Any]:
    _, _, summary, _ = _portfolio_views(request, force_quotes=force)
    return summary


@router.get("/portfolio/snapshot")
@router.get("/portfolio/positions")
def portfolio_positions(request: Request, force: bool = False) -> dict[str, Any]:
    _, positions, summary, _ = _portfolio_views(request, force_quotes=force)
    return {
        "ledger_revision": summary["ledger_revision"],
        "valued_at": datetime.now(UTC).isoformat(),
        "positions": positions,
        "summary": summary,
        "accounting_method": "FIFO with fees allocated per unit",
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
        "note": (
            "Invested value and P&L come from the backend FIFO ledger. Current price "
            "and market value use the centralised quote service; when a quote is "
            "unavailable the position stays visible with a valuation error."
        ),
    }


@router.get("/portfolio/positions/{instrument_id}")
def portfolio_position_detail(
    request: Request,
    instrument_id: str,
    force: bool = False,
    days: int = Query(365, ge=30, le=3650),
    direction: PositionDirection | None = None,
) -> dict[str, Any]:
    db = request.app.state.db
    revision, ledger, _ = db.ledger_snapshot()
    parsed = parse_instrument_id(instrument_id)
    key = canonical_instrument(parsed[2], parsed[0], exchange=parsed[1]).instrument_id if parsed else instrument_id
    matches = [account for account in ledger.accounts.values()
               if account.instrument_id == key and (direction is None or account.direction == direction)]
    open_matches = [account for account in matches if account.is_open]
    candidates = matches if direction is not None else open_matches or matches
    if len(candidates) > 1:
        raise HTTPException(status_code=409, detail="Select a position direction.")
    account = candidates[0] if candidates else None
    if account is None:
        raise HTTPException(status_code=404, detail=f"No ledger history for {instrument_id}")

    quote = request.app.state.quote_service.quote_for(account.__dict__, force=force, active=True)
    now = datetime.now(UTC)
    max_age = request.app.state.settings.portfolio_execution_max_quote_age_seconds
    detail = detail_view(account, _quote_payload(vars(account), quote, max_age, now=now), now=now)
    candles: list[dict[str, Any]] = []
    candle_source: str | None = None
    candle_error: str | None = None
    try:
        frame, candle_source = request.app.state.market_service.candles(
            account.symbol, market=account.market, exchange=account.exchange or None,
            interval="1d", days=days, provider="auto", full_history=False, bypass_cache=force,
        )
        candles = _to_json_records(frame.tail(500))
    except (ProviderError, ValueError) as exc:
        candle_error = str(exc)
    detail.update({
        "candles": candles,
        "candle_source": candle_source,
        "ledger_revision": revision,
        "candle_error": candle_error,
        "accounting_method": "FIFO with fees allocated per unit",
        "mode": "manual-research-exposure-ledger",
        "purpose": "research/manual exposure tracking only",
        "order_execution": False,
        "spot_borrow_claims": False,
    })
    return detail
