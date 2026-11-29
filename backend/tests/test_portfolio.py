from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from app.services.portfolio import build_ledger, detail_view, position_view, summary_view

BASE = datetime(2026, 1, 1, tzinfo=UTC)


def row(
    identifier: int,
    side: str,
    quantity: float,
    price: float,
    *,
    offset_days: int = 0,
    fees: float = 0.0,
    symbol: str = "BTCUSDT",
    market: str = "crypto",
    exchange: str = "BINANCE",
    currency: str = "USDT",
) -> dict:
    return {
        "id": identifier,
        "instrument_id": f"{market}:{exchange}:{symbol}",
        "symbol": symbol,
        "instrument_name": symbol,
        "market": market,
        "exchange": exchange,
        "currency": currency,
        "asset_type": "crypto" if market == "crypto" else "equity",
        "provider": "test",
        "provider_symbol": f"{exchange}:{symbol}",
        "side": side,
        "quantity": quantity,
        "price": price,
        "fees": fees,
        "trade_time": (BASE + timedelta(days=offset_days)).isoformat(),
        "notes": None,
    }


def quote(instrument_id: str, price: float, currency: str = "USDT", **extra) -> dict:
    market = "crypto" if instrument_id.startswith("crypto:") else "india"
    return {
        "instrument_id": instrument_id,
        "price": price,
        "currency": currency,
        "quote_type": "real_time",
        "quote_time": datetime.now(UTC).isoformat(),
        "freshness": "live",
        "market_status": "24/7" if market == "crypto" else "open",
        "provider_session": "market", "delay_seconds": 0,
        "delay_status": "verified", "is_tradable": True,
        **extra,
    }


def test_buy_fees_are_included_in_cost_basis_and_average_cost():
    ledger = build_ledger([row(1, "BUY", 10, 100, fees=20)])
    account = ledger.accounts["crypto:BINANCE:BTCUSDT"]
    assert float(account.quantity) == 10
    assert float(account.cost_basis) == 1020
    assert float(account.average_cost) == 102
    assert float(account.buy_fees) == 20


def test_sell_realised_pnl_deducts_sell_fees_and_keeps_position_when_partial():
    ledger = build_ledger([
        row(1, "BUY", 10, 100, fees=10, offset_days=0),
        row(2, "SELL", 4, 150, fees=4, offset_days=1),
    ])
    account = ledger.accounts["crypto:BINANCE:BTCUSDT"]
    assert float(account.realised_pnl) == 192
    assert float(account.quantity) == 6
    assert float(account.cost_basis) == 606
    assert account.is_open


def test_fifo_consumes_oldest_lots_first():
    ledger = build_ledger([
        row(1, "BUY", 5, 100), row(2, "BUY", 5, 120, offset_days=1),
        row(3, "SELL", 6, 130, offset_days=2),
    ])
    account = ledger.accounts["crypto:BINANCE:BTCUSDT"]
    assert float(account.realised_pnl) == 160
    assert float(account.quantity) == 4
    assert float(account.cost_basis) == 480


def test_full_sell_closes_position_but_keeps_realised_pnl():
    ledger = build_ledger([row(1, "BUY", 2, 100, fees=4), row(2, "SELL", 2, 110, fees=4, offset_days=1)])
    account = ledger.accounts["crypto:BINANCE:BTCUSDT"]
    assert not account.is_open
    assert float(account.quantity) == 0
    assert float(account.cost_basis) == 0
    assert float(account.realised_pnl) == 12


def test_oversell_raises_instead_of_creating_short_position():
    with pytest.raises(ValueError, match="sell larger than recorded holdings"):
        build_ledger([row(1, "BUY", 1, 100), row(2, "SELL", 2, 100, offset_days=1)])


def test_short_fifo_lots_and_partial_cover_include_fees_in_realised_pnl():
    ledger = build_ledger([
        row(1, "SELL_SHORT", 2, 100, fees=2),
        row(2, "SELL_SHORT", 3, 120, fees=3, offset_days=1),
        row(3, "BUY_TO_COVER", 3, 90, fees=3, offset_days=2),
    ])
    account = ledger.accounts["crypto:BINANCE:BTCUSDT"]
    assert account.position_side == "SHORT"
    assert float(account.quantity) == -2
    assert float(account.cost_basis) == 238
    assert float(account.realised_pnl) == 44
    assert len(account.short_lots) == 1
    assert float(account.short_lots[0].quantity) == 2
    assert account.long_lots == []


def test_short_position_view_and_summary_mark_exposure_and_pnl_in_usdt():
    ledger = build_ledger([row(1, "SELL_SHORT", 10, 100, fees=10)])
    account = ledger.accounts["crypto:BINANCE:BTCUSDT"]
    mark = quote("crypto:BINANCE:BTCUSDT", 90)
    position = position_view(account, mark)
    assert position["position_side"] == "SHORT"
    assert position["cost_basis_type"] == "net_short_opening_proceeds"
    assert position["quantity"] == -10
    assert position["absolute_quantity"] == 10
    assert position["cost_basis"] == 990
    assert position["market_value"] == 900
    assert position["unrealized_pnl"] == 90
    assert position["order_execution"] is False
    summary = summary_view(ledger, {"crypto:BINANCE:BTCUSDT": mark}, base_currency="INR", transactions_count=1,
                          fx_rates={"USD": {"rate": 1, "status": "live", "execution_usable": True},
                                    "USDT": {"rate": 0.999, "status": "live", "execution_usable": True}})
    bucket = summary["currencies"][0]
    assert summary["base_currency"] == "USD"
    assert len(summary["currencies"]) == 1
    assert bucket["currency"] == "USDT"
    assert bucket["long_cost_basis"] == 0
    assert bucket["long_market_value"] == 0
    assert bucket["short_market_value"] == 900
    assert bucket["gross_market_value"] == 900
    assert bucket["unrealized_pnl"] == 90


def test_cover_cannot_overclose_or_reverse_short_position():
    with pytest.raises(ValueError, match="cover larger than recorded short holdings"):
        build_ledger([row(1, "SELL_SHORT", 1, 100), row(2, "BUY_TO_COVER", 2, 90, offset_days=1)])
    with pytest.raises(ValueError, match="reverse an open SHORT"):
        build_ledger([row(1, "SELL_SHORT", 1, 100), row(2, "BUY", 1, 90, offset_days=1)])
    with pytest.raises(ValueError, match="reverse an open LONG"):
        build_ledger([row(1, "BUY", 1, 100), row(2, "SELL_SHORT", 1, 90, offset_days=1)])


def test_summary_preserves_native_currencies_and_marks_legacy_usd_conversions_unresolved():
    ledger = build_ledger([
        row(1, "BUY", 10, 100, fees=10, market="india", symbol="RELIANCE", exchange="NSE", currency="INR"),
        row(2, "BUY", 2, 50),
        row(3, "SELL", 1, 60, offset_days=1),
    ])
    quotes = {
        "india:NSE:RELIANCE": quote("india:NSE:RELIANCE", 120, "INR"),
        "crypto:BINANCE:BTCUSDT": quote("crypto:BINANCE:BTCUSDT", 40),
    }
    summary = summary_view(ledger, quotes, base_currency="INR", transactions_count=3, fx_rates={
        "USD": {"rate": 1, "status": "live", "execution_usable": True},
        "INR": {"rate": 0.012, "status": "live", "execution_usable": True},
        "USDT": {"rate": 0.999, "status": "live", "execution_usable": True},
    })
    assert summary["base_currency"] == "USD"
    assert [bucket["currency"] for bucket in summary["currencies"]] == ["INR", "USDT"]
    inr, crypto = summary["currencies"]
    assert inr["long_cost_basis"] == 1010
    assert inr["long_market_value"] == 1200
    assert crypto["long_cost_basis"] == 50
    assert crypto["realized_pnl"] == 10
    assert crypto["long_market_value"] == 40
    assert crypto["unrealized_pnl"] == -10
    assert summary["valuation_complete"] is True
    assert summary["realized_conversion_complete"] is False
    assert summary["fee_conversion_complete"] is False
    assert summary["summary_status"] == "partial"


def test_summary_separates_live_priced_and_unpriced_invested_value():
    ledger = build_ledger([row(1, "BUY", 10, 100), row(2, "BUY", 1, 100, symbol="ETHUSDT", offset_days=1)])
    summary = summary_view(
        ledger,
        {"crypto:BINANCE:BTCUSDT": quote("crypto:BINANCE:BTCUSDT", 110)},
        base_currency="USDT", transactions_count=2,
    )
    bucket = summary["currencies"][0]
    assert bucket["priced_positions"] == 1
    assert bucket["unpriced_positions"] == 1
    assert bucket["long_market_value"] == 1100
    assert bucket["long_cost_basis"] == 1100


def test_position_view_refuses_non_usdt_quote_for_usdt_holding():
    account = build_ledger([row(1, "BUY", 1, 100)]).accounts["crypto:BINANCE:BTCUSDT"]
    view = position_view(account, quote("crypto:BINANCE:BTCUSDT", 100, "USD"))
    assert view["current_price"] is None
    assert view["market_value"] is None
    assert "does not match native USDT" in view["valuation_error"]


def test_position_view_values_fresh_streaming_quote_without_numeric_delay():
    account = build_ledger([row(1, "BUY", 2, 100)]).accounts["crypto:BINANCE:BTCUSDT"]
    observed = datetime.now(UTC) - timedelta(seconds=45)
    live = quote(
        "crypto:BINANCE:BTCUSDT", 110, "USDT",
        quote_time=observed.isoformat(), delay_seconds=None,
        delay_status="streaming", update_mode="streaming",
    )
    view = position_view(account, live)
    assert view["current_price"] == 110
    assert view["market_value"] == 220


def test_position_view_rejects_streaming_observation_older_than_live_window():
    account = build_ledger([row(1, "BUY", 2, 100)]).accounts["crypto:BINANCE:BTCUSDT"]
    observed = datetime.now(UTC) - timedelta(seconds=61)
    live = quote(
        "crypto:BINANCE:BTCUSDT", 110, "USDT",
        quote_time=observed.isoformat(), delay_seconds=None,
        delay_status="streaming", update_mode="streaming",
    )
    view = position_view(account, live)
    assert view["current_price"] is None
    assert view["market_value"] is None


def test_usdt_position_view_refuses_delayed_or_stale_marks():
    account = build_ledger([row(1, "BUY", 1, 100)]).accounts["crypto:BINANCE:BTCUSDT"]
    delayed = quote("crypto:BINANCE:BTCUSDT", 110, freshness="delayed", quote_type="delayed")
    stale = quote("crypto:BINANCE:BTCUSDT", 110, quote_time=(datetime.now(UTC) - timedelta(seconds=60)).isoformat())
    assert position_view(account, delayed)["current_price"] is None
    assert position_view(account, stale)["current_price"] is None


def test_position_view_reports_unavailable_quote_without_inventing_a_price():
    account = build_ledger([row(1, "BUY", 1, 100)]).accounts["crypto:BINANCE:BTCUSDT"]
    view = position_view(account, None)
    assert view["current_price"] is None
    assert view["market_value"] is None
    assert view["unrealized_pnl"] is None
    assert view["valuation_error"]


def test_detail_view_exposes_history_and_remaining_lots():
    ledger = build_ledger([row(1, "BUY", 10, 100, fees=10), row(2, "SELL", 4, 150, fees=4, offset_days=1)])
    account = ledger.accounts["crypto:BINANCE:BTCUSDT"]
    detail = detail_view(account, quote("crypto:BINANCE:BTCUSDT", 140))
    assert len(detail["purchase_history"]) == 1
    assert len(detail["sale_history"]) == 1
    assert detail["remaining_lots"][0]["remaining_quantity"] == 6
    assert detail["totals"]["total_bought"] == 10
    assert detail["totals"]["total_sold"] == 4
    assert detail["totals"]["realised_pnl"] == 192
    assert detail["position"]["current_price"] == 140
    assert detail["position"]["market_value"] == 840


def test_partial_short_close_preserves_negative_net_opening_proceeds():
    ledger = build_ledger([row(1, "SELL_SHORT", 2, 2, fees=6), row(2, "BUY_TO_COVER", 1, 1)])
    account = ledger.accounts["crypto:BINANCE:BTCUSDT"]
    assert account.cost_basis == -1
    assert account.realised_pnl == -2


def test_conflicting_currency_for_one_identity_is_rejected():
    with pytest.raises(ValueError, match="conflicting currencies"):
        build_ledger([row(1, "BUY", 1, 100), row(2, "BUY", 2, 100, currency="USD")])

def test_return_normalized_combined_markets():
    rows = []
    for market, currency, winner, loser in [
        ("india", "INR", 10, 4), ("global", "USD", 8, 3), ("crypto", "USDT", 12, 5)
    ]:
        for entry, exit_, price in [("BUY", "SELL", 100 + winner),
                                    ("SELL_SHORT", "BUY_TO_COVER", 100 + loser)]:
            for side, fill in [(entry, 100), (exit_, price)]:
                rows.append(row(len(rows), side, 1, fill, market=market, currency=currency))
    performance = build_ledger(rows).performance
    assert performance["total_trades_taken"] == performance["completed_trade_count"] == 6
    assert performance["combined_profit_factor"] == 2.50


def test_lifecycle_increases_fees_partial_close_and_reconstruction():
    rows = [row(1, "SELL_SHORT", 2, 100, fees=2), row(2, "BUY_TO_COVER", 1, 80, fees=1),
            row(3, "SELL_SHORT", 1, 200), row(4, "BUY_TO_COVER", 2, 100, fees=1),
            row(5, "BUY", 1, 100), row(6, "SELL", 1, 90)]
    partial = build_ledger(rows[:3]).performance
    assert partial["total_trades_taken"] == 1
    assert partial["completed_trade_count"] == 0
    assert partial["profit_factor_status"] == "undefined"
    assert build_ledger(rows[:4]).performance["profit_factor_status"] == "infinite"
    full = build_ledger(rows).performance
    assert full["total_trades_taken"] == full["completed_trade_count"] == 2
    assert full["combined_profit_factor"] == pytest.approx((116 / 400) / 0.1)
    assert build_ledger(rows[:-1]).performance["completed_trade_count"] == 1


@pytest.mark.parametrize("opening,closing,status,value", [
    (0, 5, "incomplete", None), (10, 10, "undefined", None),
    (10, 5, "finite", 0), (10, 15, "infinite", None),
])
def test_profit_factor_edge_cases(opening, closing, status, value):
    metrics = build_ledger([row(1, "BUY", 1, opening), row(2, "SELL", 1, closing)]).performance
    assert metrics["profit_factor_status"] == status
    assert metrics["combined_profit_factor"] == value


def test_break_even_with_repeating_per_unit_fees():
    rows = [row(1, "BUY", 3, 100, fees=1), row(2, "SELL", 3, 101, fees=2)]
    ledger = build_ledger(rows)
    assert ledger.performance["profit_factor_status"] == "undefined"
    assert ledger.transactions[-1]["realised_pnl"] == 0
