from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.services.currency_conversion import CurrencyConversionService, _candidate_rate, _rate_instruments


def candidate(currency: str, index: int = 0):
    return _rate_instruments(currency)[index]


def quote_for(instrument: dict, price: float, *, observed_at: datetime | None = None, **extra):
    return {
        "instrument_id": instrument["instrument_id"],
        "currency": instrument["currency"],
        "price": price,
        "quote_time": (observed_at or datetime.now(UTC)).isoformat(),
        "retrieved_at": datetime.now(UTC).isoformat(),
        "freshness": "live",
        "quote_type": "real_time",
        "market_status": "open",
        "provider_session": "market",
        "delay_seconds": 0,
        "delay_status": "verified",
        "is_tradable": True,
        **extra,
    }


def evaluate(currency: str, instrument: dict, quote: dict, *, now: datetime | None = None):
    now = now or datetime.now(UTC)
    return _candidate_rate(
        currency, instrument, quote, now=now,
        live_max_age_seconds=60, display_max_age_seconds=7 * 24 * 60 * 60,
    )


def test_direct_inr_usd_rate_is_live_only_with_verified_current_observation():
    instrument = candidate("INR")
    result = evaluate("INR", instrument, quote_for(instrument, 0.012))
    assert result["rate"] == 0.012
    assert result["status"] == "live"
    assert result["execution_usable"] is True


def test_inverse_usd_inr_rate_is_normalized_as_reciprocal():
    instrument = candidate("INR", 1)
    result = evaluate("INR", instrument, quote_for(instrument, 83.25))
    assert result["rate"] == 1 / 83.25
    assert result["rate_direction"] == "INR->USD"
    assert result["execution_usable"] is True


def test_usdt_rate_is_observed_not_assumed_equal_to_usd():
    instrument = candidate("USDT")
    result = evaluate("USDT", instrument, quote_for(instrument, 0.9987))
    assert result["rate"] == 0.9987
    assert result["rate"] != 1
    assert result["status"] == "live"


def test_usdt_streaming_rate_without_numeric_delay_is_usable_at_observed_rate():
    instrument = candidate("USDT")
    quote = quote_for(
        instrument, 0.9992, delay_seconds=None, delay_status="streaming",
        update_mode="streaming",
    )
    result = evaluate("USDT", instrument, quote)
    assert result["rate"] == 0.9992
    assert result["status"] == "live"
    assert result["execution_usable"] is True


def test_unknown_missing_delay_is_not_promoted_by_a_recent_timestamp():
    instrument = candidate("USDT")
    quote = quote_for(
        instrument, 0.9992, delay_seconds=None,
        delay_status="unknown", update_mode="unknown",
    )
    result = evaluate("USDT", instrument, quote)
    assert result["rate"] == 0.9992
    assert result["status"] == "delayed"
    assert result["execution_usable"] is False


def test_stale_observation_can_be_displayed_but_is_not_execution_usable():
    instrument = candidate("INR")
    result = evaluate(
        "INR", instrument,
        quote_for(instrument, 0.012, observed_at=datetime.now(UTC) - timedelta(minutes=2)),
    )
    assert result["rate"] == 0.012
    assert result["status"] == "stale"
    assert result["execution_usable"] is False


def test_closed_or_delayed_observations_are_never_live():
    instrument = candidate("USDT")
    closed = evaluate("USDT", instrument, quote_for(instrument, 1.001, provider_session="out_of_session"))
    delayed = evaluate("USDT", instrument, quote_for(instrument, 1.001, delay_seconds=60))
    assert closed["status"] == "market_closed"
    assert not closed["execution_usable"]
    assert delayed["status"] == "delayed"
    assert not delayed["execution_usable"]


def test_quote_identity_and_currency_mismatches_are_rejected():
    instrument = candidate("INR")
    wrong_id = quote_for(instrument, 0.012, instrument_id="global:FX_IDC:USDINR")
    wrong_currency = quote_for(instrument, 0.012, currency="INR")
    assert evaluate("INR", instrument, wrong_id)["rate"] is None
    assert evaluate("INR", instrument, wrong_currency)["rate"] is None


def test_usd_identity_conversion_needs_no_external_quote():
    class NoQuotes:
        def quotes_for(self, *args, **kwargs):
            raise AssertionError("USD identity must not call the provider")

    rate = CurrencyConversionService(NoQuotes()).rate_for("USD")
    assert rate["rate"] == 1
    assert rate["status"] == "live"
    assert rate["execution_usable"] is True
