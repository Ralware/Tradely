from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from app.core.database import Database
from app.core.models import HoldingTransaction, TradingRules
from app.instruments.resolver import InstrumentResolver
from app.main import create_http_app
from app.services.market import MarketService
from conftest import loopback_client


class FakeQuoteService:
    def __init__(self):
        self.fail = False
        self.mode = "live"
        self.prices: dict[str, float] = {"crypto:BINANCE:BTCUSDT": 120.0}
        self.calls: list[str] = []
        self.force_calls: list[bool] = []
        self.transaction_times: list[datetime] = []
        self.historical_calls: list[datetime] = []

    def quote_for(self, instrument, *, force=False, active=False):
        payload = instrument if isinstance(instrument, dict) else instrument.model_dump()
        instrument_id = payload.get("instrument_id") or ""
        self.calls.append(instrument_id)
        self.force_calls.append(force)
        now = datetime.now(UTC)
        quote_time = now.isoformat()
        market_status = "24/7" if payload.get("market") == "crypto" else "open"
        freshness, quote_type, delay = "live", "real_time", 0
        price = self.prices.get(instrument_id, 100.0)
        currency = str(payload.get("currency") or "USDT").upper()
        if self.mode == "delayed":
            freshness, quote_type, delay = "delayed", "delayed", 60
        elif self.mode == "stale":
            freshness, quote_type = "stale", "stale"
            quote_time = (now - timedelta(seconds=90)).isoformat()
        elif self.mode == "missing_time":
            quote_time = None
        elif self.mode == "historical":
            freshness, quote_type = "historical", "historical"
        elif self.mode == "eod":
            freshness, quote_type = "eod", "end_of_day"
        elif self.mode == "closed":
            market_status = "closed"
        elif self.mode == "wrong_currency":
            currency = "USD"
        elif self.mode == "unavailable" or self.fail:
            price, freshness, quote_type = None, "unavailable", "unavailable"
        return {
            **payload, "instrument_id": instrument_id, "price": price,
            "currency": currency, "quote_type": quote_type, "freshness": freshness,
            "quote_time": quote_time, "retrieved_at": now.isoformat(),
            "market_status": market_status, "provider_session": "market",
            "delay_seconds": delay, "delay_status": "verified",
            "is_tradable": True, "update_mode": "streaming",
            "day_change": 0.0, "day_change_pct": 0.0, "error": "provider offline" if price is None else None,
        }

    def quote_for_transaction(self, instrument, trade_time, *, now=None, force=True):
        self.transaction_times.append(trade_time)
        return self.quote_for(instrument, force=force)

    def historical_quote_for(self, instrument, trade_time, *, now=None):
        self.historical_calls.append(trade_time)
        return {**self.quote_for(instrument), "quote_type": "historical", "freshness": "historical"}

    def trading_rules_for(self, instrument):
        return TradingRules(quantity_step=0.00001, min_quantity=0.00001, min_notional=1,
                            fractional=True, source="Test quantity precision")

    def quotes_for(self, instruments, *, force=False, active=False):
        return [self.quote_for(instrument, force=force, active=active) for instrument in instruments]

    def invalidate(self, instrument_id):
        return None

    def shutdown(self):
        return None


@pytest.fixture()
def api(tmp_path):
    app = create_http_app()
    db = Database(tmp_path / "portfolio-test.sqlite3")
    quotes = FakeQuoteService()
    market = MarketService(app.state.settings, db)
    try:
        app.state.db = db
        app.state.quote_service = quotes
        app.state.market_service = market
        app.state.instrument_resolver = InstrumentResolver(app.state.settings, db, market)
        client = loopback_client(app)
        try:
            yield SimpleNamespace(app=app, client=client, db=db, quotes=quotes)
        finally:
            client.close()
    finally:
        market.close()


def success(response):
    assert response.status_code == 200, response.text
    return response.json()


def resolve_btc(client):
    response = client.get("/api/instruments/resolve", params={
        "symbol": "BTCUSDT", "market": "crypto", "exchange": "BINANCE",
    })
    assert response.status_code == 200, response.text
    return response.json()["instrument"]


def transaction_payload(**overrides):
    payload = {
        "instrument_id": "crypto:BINANCE:BTCUSDT",
        "intent": "BUY", "amount": 1200, "fees": 10,
        "notes": None, "idempotency_key": str(uuid.uuid4()),
    }
    if "direction" in overrides and "intent" not in overrides:
        payload.pop("intent")
    payload.update(overrides)
    return payload


def trade(client, **overrides):
    payload = transaction_payload(**overrides)
    preview = success(client.post("/api/portfolio/transactions/preview", json=payload))
    if preview.get("valid"):
        payload["preview_id"] = preview["preview_id"]
    return client.post("/api/portfolio/transactions", json=payload)


def test_recover_recorded_transaction_without_preview_or_quote(api):
    resolve_btc(api.client)
    payload = transaction_payload()
    identity = {"idempotency_key": payload["idempotency_key"]}
    response = trade(api.client, **payload)
    assert response.status_code == 200, response.text
    api.quotes.fail = True
    api.quotes.calls.clear()
    api.app.state.db = Database(api.db.file_path)
    for action in ("status", "cancel"):
        result = api.client.post(f"/api/portfolio/transactions/{action}", json=identity)
        assert success(result) == {"status": "confirmed", "transaction_id": response.json()["transaction"]["id"]}
    assert not api.quotes.calls


def test_cancel_prevents_a_commit_with_an_already_signed_preview(api):
    resolve_btc(api.client)
    payload = transaction_payload()
    identity = {"idempotency_key": payload["idempotency_key"]}
    preview = success(api.client.post("/api/portfolio/transactions/preview", json=payload))
    assert preview["valid"]
    status = api.client.post("/api/portfolio/transactions/status", json=identity)
    assert success(status) == {"status": "uncertain", "transaction_id": None}
    cancelled = api.client.post("/api/portfolio/transactions/cancel", json=identity)
    assert success(cancelled) == {"status": "cancelled", "transaction_id": None}
    api.app.state.db = Database(api.db.file_path)
    response = api.client.post("/api/portfolio/transactions", json={**payload, "preview_id": preview["preview_id"]})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "transaction_cancelled"
    assert not api.db.list_transactions()


def test_cancel_and_commit_cannot_both_win(api):
    resolve_btc(api.client)
    payload = transaction_payload()
    identity = {"idempotency_key": payload["idempotency_key"]}
    preview = success(api.client.post("/api/portfolio/transactions/preview", json=payload))
    with ThreadPoolExecutor(max_workers=2) as pool:
        commit = pool.submit(api.client.post, "/api/portfolio/transactions", json={**payload, "preview_id": preview["preview_id"]})
        cancel = pool.submit(api.client.post, "/api/portfolio/transactions/cancel", json=identity)
        response, outcome = commit.result(), success(cancel.result())
    if outcome["status"] == "confirmed":
        assert response.status_code == 200
        assert [row["id"] for row in api.db.list_transactions()] == [outcome["transaction_id"]]
    else:
        assert outcome["status"] == "cancelled"
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "transaction_cancelled"
        assert not api.db.list_transactions()


def test_live_quote_records_server_timestamp_and_usdt_accounting(api):
    resolve_btc(api.client)
    timestamped = api.client.post("/api/portfolio/transactions", json=transaction_payload(
        trade_time="2010-01-01T00:00:00Z",
    ))
    manual_price = api.client.post("/api/portfolio/transactions", json=transaction_payload(
        execution_price=999,
    ))
    assert timestamped.status_code == manual_price.status_code == 422
    assert api.db.list_transactions() == []

    start = datetime.now(UTC)
    response = trade(api.client)
    assert response.status_code == 200, response.text
    saved = response.json()["transaction"]
    executed_at = datetime.fromisoformat(saved["trade_time"].replace("Z", "+00:00"))
    assert executed_at >= start
    assert saved["currency"] == "USDT"
    assert saved["price"] == 120
    assert saved["quantity"] == 10
    assert saved["quote_type"] == "real_time"
    assert response.json()["summary"]["total_trades_taken"] == 1
    assert api.quotes.transaction_times == []


def test_new_mutation_requires_idempotency_and_signed_preview(api):
    resolve_btc(api.client)
    payload = transaction_payload()
    missing_key = {**payload}
    missing_key.pop("idempotency_key")
    assert api.client.post("/api/portfolio/transactions", json=missing_key).status_code == 422
    assert api.client.post(
        "/api/portfolio/transactions", json={**payload, "idempotency_key": "  "}
    ).status_code == 422
    assert api.client.post("/api/portfolio/transactions", json=payload).json()["detail"]["code"] == "preview_required"
    assert api.db.list_transactions() == []


@pytest.mark.parametrize("mode", ["delayed", "stale", "missing_time", "historical", "eod", "closed", "wrong_currency", "unavailable"])
def test_non_live_or_mismatched_quotes_block_recording_without_historical_fallback(api, mode):
    resolve_btc(api.client)
    api.quotes.mode = mode
    response = trade(api.client)
    assert response.status_code == 422, response.text
    assert api.db.list_transactions() == []
    assert api.quotes.transaction_times == []
    assert api.quotes.historical_calls == []


def test_preview_is_non_authoritative_and_execution_uses_a_fresh_quote(api):
    resolve_btc(api.client)
    payload = transaction_payload()
    preview = api.client.post("/api/portfolio/transactions/preview", json=payload)
    assert preview.status_code == 200
    assert preview.json()["valid"] is True
    assert api.quotes.force_calls[-1] is False
    calls_before_commit = len(api.quotes.force_calls)
    api.quotes.prices["crypto:BINANCE:BTCUSDT"] = 130
    committed = api.client.post("/api/portfolio/transactions", json={**payload, "preview_id": preview.json()["preview_id"]})
    assert committed.status_code == 200, committed.text
    assert True in api.quotes.force_calls[calls_before_commit:]
    assert committed.json()["transaction"]["price"] == 130
    assert committed.json()["transaction"]["quantity"] < 10


def test_idempotent_replay_rejects_legacy_timestamp_and_manual_price_fields(api):
    resolve_btc(api.client)
    key = "repeat-request-123"
    original = transaction_payload(idempotency_key=key)
    first = trade(api.client, idempotency_key=key)
    legacy = api.client.post("/api/portfolio/transactions", json={**original, "trade_time": "2025-01-01T00:00:00Z"})
    manual_price = api.client.post("/api/portfolio/transactions", json={**original, "execution_price": 1})
    second = api.client.post("/api/portfolio/transactions", json=original)
    assert first.status_code == second.status_code == 200
    assert legacy.status_code == manual_price.status_code == 422
    assert first.json()["duplicate"] is False
    assert second.json()["duplicate"] is True
    assert second.json()["transaction"]["id"] == first.json()["transaction"]["id"]
    assert len(api.db.list_transactions()) == 1


def test_long_short_fifo_open_and_cover(api):
    resolve_btc(api.client)
    opened = trade(api.client, intent="SELL_SHORT", amount=1200, fees=10)
    assert opened.status_code == 200, opened.text
    assert opened.json()["position"]["position_side"] == "SHORT"
    assert opened.json()["position"]["quantity"] == -10
    api.quotes.prices["crypto:BINANCE:BTCUSDT"] = 100
    covered = trade(api.client, intent="BUY_TO_COVER", amount=600, fees=6)
    assert covered.status_code == 200, covered.text
    assert covered.json()["position"]["quantity"] == -4
    assert covered.json()["position"]["realised_pnl"] == 108
    assert covered.json()["transaction"]["intent"] == "BUY_TO_COVER"


def test_us_listed_equity_uses_native_usd_accounting(api):
    resolved = api.client.get("/api/instruments/resolve", params={
        "symbol": "MSFT", "market": "global", "exchange": "NASDAQ",
    })
    assert resolved.status_code == 200, resolved.text
    instrument = resolved.json()["instrument"]
    assert instrument["currency"] == "USD"
    response = trade(api.client, instrument_id=instrument["instrument_id"], amount=1000, fees=1, currency="USD")
    assert response.status_code == 200, response.text
    assert response.json()["transaction"]["currency"] == "USD"
    assert response.json()["summary"]["markets"]["USD"]["net_profit"] == -1


def test_price_update_changes_native_net_but_preserves_closed_factor(api):
    resolve_btc(api.client)
    trade(api.client, amount=1200, fees=10)
    api.quotes.prices["crypto:BINANCE:BTCUSDT"] = 100
    closed = success(trade(api.client, intent="SELL", amount=1000, fees=1))
    assert closed["transaction"]["realised_pnl"] == pytest.approx(-211)
    opened = success(trade(api.client, amount=1000, fees=0))["summary"]
    assert opened["total_trades_taken"] == 2
    assert opened["combined_profit_factor"] == 0
    api.quotes.prices["crypto:BINANCE:BTCUSDT"] = 110
    updated = success(api.client.get("/api/portfolio/snapshot"))["summary"]
    assert updated["ledger_revision"] == opened["ledger_revision"]
    assert updated["combined_profit_factor"] == 0
    assert updated["markets"]["USDT"]["net_profit"] == pytest.approx(-111)


def test_deleting_close_rebuilds_lifecycle_and_revision(api):
    resolve_btc(api.client)
    opening = success(trade(api.client))["transaction"]
    closed = success(trade(api.client, intent="SELL", close_all=True))
    assert closed["summary"]["completed_trade_count"] == 1
    api.db.delete_transaction(closed["transaction"]["id"])
    restored = success(api.client.get("/api/portfolio/snapshot"))
    assert restored["ledger_revision"] > closed["summary"]["ledger_revision"]
    assert restored["summary"]["total_trades_taken"] == 1
    assert restored["summary"]["completed_trade_count"] == 0
    api.db.delete_transaction(opening["id"])
    assert success(api.client.get("/api/portfolio/summary"))["total_trades_taken"] == 0


def test_partial_close_quantity_is_preserved_exactly(api):
    resolve_btc(api.client)
    api.db.add_transaction(HoldingTransaction(
        symbol="BTCUSDT", market="crypto", exchange="BINANCE", instrument_id="crypto:BINANCE:BTCUSDT",
        side="BUY", quantity=1.23456789, price=100, trade_time=datetime.now(UTC), currency="USDT", fees=0,
    ))
    payload = transaction_payload(intent="SELL", amount=60, fees=0, close_quantity=0.5)
    preview = success(api.client.post("/api/portfolio/transactions/preview", json=payload))
    assert preview["valid"] is True
    assert preview["quantity"] == pytest.approx(0.5)
    saved = api.client.post("/api/portfolio/transactions", json={**payload, "preview_id": preview["preview_id"]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["transaction"]["quantity"] == pytest.approx(0.5)
    assert saved.json()["position"]["quantity"] == pytest.approx(0.73456789)


def test_close_all_uses_exact_remaining_quantity_without_step_residual(api):
    instrument = resolve_btc(api.client)
    api.db.add_transaction(HoldingTransaction(
        symbol="BTCUSDT", market="crypto", exchange="BINANCE", instrument_id=instrument["instrument_id"],
        side="BUY", quantity=1.23456789, price=100, trade_time=datetime.now(UTC), currency="USDT", fees=0,
    ))
    payload = transaction_payload(intent="SELL", amount=1, fees=0, close_all=True)
    preview = success(api.client.post("/api/portfolio/transactions/preview", json=payload))
    assert preview["valid"] is True
    assert preview["quantity"] == pytest.approx(1.23456789)
    saved = api.client.post("/api/portfolio/transactions", json={**payload, "preview_id": preview["preview_id"]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["transaction"]["quantity"] == pytest.approx(1.23456789)
    assert saved.json()["positions"] == []


def test_indian_equity_records_in_native_inr(api):
    reliance = api.client.get("/api/instruments/resolve", params={
        "symbol": "RELIANCE", "market": "india", "exchange": "NSE",
    })
    assert reliance.status_code == 200
    instrument = reliance.json()["instrument"]
    response = trade(api.client, instrument_id=instrument["instrument_id"], amount=1000, fees=10, currency="INR")
    assert response.status_code == 200, response.text
    assert response.json()["transaction"]["currency"] == "INR"
    assert response.json()["transaction"]["price"] == 100
    market = response.json()["summary"]["markets"]["INR"]
    assert market["net_profit"] == -10
    assert market["net_profit_pct"] == -1


def test_preview_confirmation_and_idempotency_conflict(api):
    resolve_btc(api.client)
    payload = transaction_payload()
    preview = success(api.client.post("/api/portfolio/transactions/preview", json=payload))
    assert preview["valid"]
    saved = api.client.post("/api/portfolio/transactions", json={**payload, "preview_id": preview["preview_id"]})
    assert saved.status_code == 200
    changed = api.client.post("/api/portfolio/transactions", json={
        **payload, "amount": 1500, "preview_id": preview["preview_id"],
    })
    assert changed.status_code == 409
    assert changed.json()["detail"]["code"] == "idempotency_conflict"


def test_concurrent_retry_is_stored_once(api):
    resolve_btc(api.client)
    payload = transaction_payload(idempotency_key="concurrent-key")
    preview = success(api.client.post("/api/portfolio/transactions/preview", json=payload))
    payload["preview_id"] = preview["preview_id"]
    with ThreadPoolExecutor(max_workers=5) as pool:
        responses = list(pool.map(lambda _: api.client.post("/api/portfolio/transactions", json=payload), range(5)))
    assert [response.status_code for response in responses] == [200] * 5
    assert all(response.json()["summary"]["total_trades_taken"] == 1 for response in responses)
    assert sum(response.json()["duplicate"] for response in responses) == 4
    assert len(api.db.list_transactions()) == 1


def test_preview_revision_conflict_prevents_stale_confirm(api):
    resolve_btc(api.client)
    payload = transaction_payload()
    preview = success(api.client.post("/api/portfolio/transactions/preview", json=payload))
    assert preview["valid"]
    api.db.add_transaction(HoldingTransaction(
        symbol="BTCUSDT", market="crypto", exchange="BINANCE", instrument_id="crypto:BINANCE:BTCUSDT",
        side="BUY", quantity=0.1, price=100, trade_time=datetime.now(UTC), currency="USDT", fees=0,
    ))
    response = api.client.post("/api/portfolio/transactions", json={**payload, "preview_id": preview["preview_id"]})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "preview_changed"

def test_algousdt_hedge_mode_accounts_and_quote_subscription_are_independent(api, monkeypatch):
    symbol = "crypto:BINANCE:ALGOUSDT"
    api.db.resolve_instrument("ALGOUSDT", "crypto", exchange="BINANCE")
    api.quotes.prices[symbol] = 0.0777
    short = success(trade(api.client, instrument_id=symbol, intent="SELL_SHORT", amount=999.999, fees=0))
    assert short["position"]["absolute_quantity"] == 12870
    api.quotes.prices[symbol] = 0.075
    long = success(trade(api.client, instrument_id=symbol, direction="LONG", action="OPEN", amount="750", fees=0))
    assert long["position"]["absolute_quantity"] == 10000

    def no_candles(*args, **kwargs):
        raise ValueError("No fixture candles")
    monkeypatch.setattr(api.app.state.market_service, "candles", no_candles)
    key = "/api/portfolio/positions/" + symbol
    assert api.client.get(key).status_code == 409
    for direction in ("SHORT", "LONG"):
        detail = success(api.client.get(key, params={"direction": direction}))
        assert detail["position"]["direction"] == direction
        assert [(row["direction"], row["action"]) for row in detail["transactions"]] == [(direction, "OPEN")]
    api.quotes.calls.clear()
    view = success(api.client.get("/api/portfolio/snapshot"))
    assert api.quotes.calls == [symbol]
    positions = {position["direction"]: position for position in view["positions"]}
    assert positions["SHORT"]["position_id"] != positions["LONG"]["position_id"]
    assert positions["SHORT"]["unrealized_pnl"] == 34.749
    assert positions["LONG"]["unrealized_pnl"] == 0

    for direction in ("LONG", "SHORT"):
        added = trade(api.client, instrument_id=symbol, direction=direction, action="OPEN", amount="75", fees=0)
        assert added.status_code == 200, added.text
        assert added.json()["transaction"]["activity"] == "INCREASE"
    closed = trade(api.client, instrument_id=symbol, direction="LONG", action="CLOSE",
                   lifecycle_id=positions["LONG"]["lifecycle_id"], close_all=True, amount=None, fees=0)
    assert closed.status_code == 200, closed.text
    assert [(p["direction"], p["absolute_quantity"]) for p in closed.json()["positions"]] == [("SHORT", 13870)]


def test_decimal_input_and_legacy_retry_fingerprint_are_preserved(api):
    from app.core.models import AmountTransactionRequest
    from app.services.transaction_confirmation import request_fingerprint

    resolve_btc(api.client)
    payload = transaction_payload(amount="1200.00000000000001", fees="0.000000000123456789")
    saved = trade(api.client, **payload)
    assert saved.status_code == 200, saved.text
    transaction = saved.json()["transaction"]
    assert transaction["amount_decimal"] == payload["amount"]
    assert transaction["fees_decimal"] == payload["fees"]

    legacy = transaction_payload(amount=120, fees=0)
    saved = success(trade(api.client, **legacy))["transaction"]
    model = AmountTransactionRequest.model_validate(legacy)
    with closing(api.db.connect()) as connection, connection:
        connection.execute("UPDATE holding_transactions SET request_fingerprint=? WHERE id=?",
                           (request_fingerprint(model, "USDT", legacy=True), saved["id"]))
    retry = api.client.post("/api/portfolio/transactions", json=legacy)
    assert retry.status_code == 200, retry.text
    assert retry.json()["duplicate"] is True
    conflict = api.client.post("/api/portfolio/transactions", json={**legacy, "amount": "120.00000000000001"})
    assert conflict.status_code == 409


def test_manual_recorded_price_uses_signed_preview_and_never_requests_a_quote(api):
    resolve_btc(api.client)
    api.quotes.fail = True
    entry = transaction_payload(recorded_price="120.005", amount="1200.05")
    preview = success(api.client.post("/api/portfolio/transactions/preview", json=entry))
    assert preview["valid"]
    assert preview["quote"]["quote_type"] == "manual"
    assert preview["quote"]["quote_time"] is None
    assert preview["quote"]["transaction_eligible"] is False
    signed = {**entry, "preview_id": preview["preview_id"]}
    changed = api.client.post("/api/portfolio/transactions", json={**signed, "recorded_price": "120.006"})
    assert changed.status_code == 409
    saved = api.client.post("/api/portfolio/transactions", json=signed)
    assert saved.status_code == 200, saved.text
    assert saved.json()["transaction"]["quote_provider"] == "Manual entry"
    assert saved.json()["transaction"]["price"] == 120.005
    assert not api.quotes.calls
    retried = api.client.post("/api/portfolio/transactions", json=signed)
    assert success(retried)["duplicate"] is True
    assert len(api.db.list_transactions()) == 1


@pytest.mark.parametrize(("fields", "error"), [
    ({"currency": "USD"}, "Currency is fixed"),
    ({"intent": "SELL", "close_all": True}, "open position is required"),
    ({"intent": "SELL", "close_all": True, "close_quantity": 1}, "not both"),
    ({"intent": "SELL", "lifecycle_id": 999}, "position has changed"),
])
def test_invalid_preview_does_not_authorize_or_write(api, fields, error):
    resolve_btc(api.client)
    revision = api.db.portfolio_revision()
    payload = transaction_payload(**fields)
    preview = success(api.client.post("/api/portfolio/transactions/preview", json=payload))
    assert preview["valid"] is False and error in preview["error"]
    assert "preview_id" not in preview
    assert api.db.portfolio_revision() == revision
    assert not api.db.list_transactions()


def test_delete_transaction_rebuilds_positions_and_missing_delete_is_read_only(api):
    resolve_btc(api.client)
    saved = success(trade(api.client))["transaction"]
    url = f"/api/portfolio/transactions/{saved['id']}"
    result = success(api.client.delete(url))
    assert result["removed"]["id"] == saved["id"]
    assert result["positions"] == result["transactions"] == []
    assert result["summary"]["total_trades_taken"] == 0
    revision = api.db.portfolio_revision()
    assert api.client.delete(url).status_code == 404
    assert api.db.portfolio_revision() == revision


@pytest.mark.parametrize("token, code", [("bad.signature", "preview_changed"), ("1.expired", "preview_expired")])
def test_malformed_or_expired_confirmation_cannot_commit(api, token, code):
    resolve_btc(api.client)
    payload = transaction_payload(preview_id=token)
    response = api.client.post("/api/portfolio/transactions", json=payload)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == code
    assert not api.db.list_transactions()


@pytest.mark.parametrize("failure,status", [
    ("LedgerRevisionChanged", 409), ("TransactionCancelled", 409), ("ValueError", 422),
])
def test_atomic_write_failure_does_not_record_a_trade(api, monkeypatch, failure, status):
    from app.core.database import LedgerRevisionChanged, TransactionCancelled

    resolve_btc(api.client)
    body = transaction_payload()
    url = "/api/portfolio/transactions"
    body["preview_id"] = success(api.client.post(url + "/preview", json=body))["preview_id"]
    errors = {cls.__name__: cls for cls in (LedgerRevisionChanged, TransactionCancelled, ValueError)}

    def reject(*args, **kwargs):
        raise errors[failure]("rejected")

    monkeypatch.setattr(api.db, "add_transaction_once", reject)
    assert api.client.post(url, json=body).status_code == status
    assert success(api.client.get(url))["transactions"] == []


@pytest.mark.parametrize("during_final_check", [True, False])
def test_provider_loss_after_preview_rejects_commit(api, monkeypatch, during_final_check):
    resolve_btc(api.client)
    url = "/api/portfolio/transactions"
    body = transaction_payload()
    body["preview_id"] = success(api.client.post(url + "/preview", json=body))["preview_id"]
    original = api.quotes.quote_for

    calls = []

    def unreliable(instrument, *, force=False, active=False):
        calls.append(force)
        if len(calls) == (2 if during_final_check else 1):
            raise RuntimeError("provider offline")
        return original(instrument, force=force, active=active)

    monkeypatch.setattr(api.quotes, "quote_for", unreliable)
    response = api.client.post(url, json=body)
    assert response.status_code == 422
    assert "provider offline" in response.json()["detail"]
    assert calls == ([True, True] if during_final_check else [True])
    assert success(api.client.get(url))["transactions"] == []


def test_transaction_list_includes_accounting_identity(api):
    resolve_btc(api.client)
    trade(api.client)
    row, = success(api.client.get("/api/portfolio/transactions"))["transactions"]
    assert (row["direction"], row["action"]) == ("LONG", "OPEN")
    assert row["position_id"] and row["lifecycle_id"]
