import numpy as np
import pandas as pd
import pytest
from app.services.indicators import atr, compute_indicators, donchian, rsi, sma, validate_ohlcv


def test_sma_requires_full_lookback():
    values = pd.Series([1.0, 2.0, 3.0, 4.0])
    result = sma(values, 3)
    assert np.isnan(result.iloc[1])
    assert result.iloc[2] == pytest.approx(2.0)
    assert result.iloc[3] == pytest.approx(3.0)


def test_rsi_monotonic_up_is_100_after_warmup():
    result = rsi(pd.Series(range(30), dtype=float), 14)
    assert result.iloc[-1] == pytest.approx(100.0)


def test_rsi_flat_series_is_neutral_50():
    result = rsi(pd.Series([10.0] * 30), 14)
    assert result.iloc[-1] == pytest.approx(50.0)


def test_rsi_matches_wilder_reference_example():
    # Classic Wilder RSI example; first RSI(14) should be approximately 70.464.
    prices = [
        44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10,
        45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28,
        46.28, 46.00, 46.03, 46.41, 46.22, 45.64, 46.21,
    ]
    result = rsi(pd.Series(prices, dtype=float), 14)
    assert result.iloc[14] == pytest.approx(70.4641, abs=1e-3)


def test_donchian_excludes_current_candle():
    frame = pd.DataFrame({
        "open": [1, 2, 3, 4], "high": [2, 3, 4, 100],
        "low": [0.5, 1.5, 2.5, 3.5], "close": [1.5, 2.5, 3.5, 50],
        "volume": [100, 100, 100, 100],
    })
    result = donchian(frame, 2)
    assert result.iloc[2, 0] == pytest.approx(3.0)
    assert result.iloc[3, 0] == pytest.approx(4.0)


def test_atr_uses_gap_aware_true_range():
    index = pd.date_range("2025-01-01", periods=20, freq="D", tz="UTC")
    frame = pd.DataFrame({
        "open": [10.0] * 20,
        "high": [11.0] * 20,
        "low": [9.0] * 20,
        "close": [10.0] * 20,
        "volume": [1000.0] * 20,
    }, index=index)
    frame.loc[index[-1], ["open", "high", "low", "close"]] = [15.0, 16.0, 14.0, 15.0]
    result = atr(frame, 14)
    assert result.iloc[-1] > 2.0


def test_daily_vwap_is_unavailable_without_intraday_volume_distribution():
    index = pd.date_range("2025-01-01", periods=30, freq="D", tz="UTC")
    close = pd.Series(np.linspace(100, 120, len(index)), index=index)
    frame = pd.DataFrame({
        "open": close - 0.5, "high": close + 1.0, "low": close - 1.0,
        "close": close, "volume": 1000.0,
    }, index=index)
    result = compute_indicators(frame)
    assert result["vwap_session"].isna().all()

def test_sma_and_ema_100_series_are_available_for_chart_overlays():
    index = pd.date_range("2025-01-01", periods=220, freq="B", tz="UTC")
    close = pd.Series(np.linspace(100, 200, len(index)), index=index)
    frame = pd.DataFrame({
        "open": close - 0.5,
        "high": close + 1.0,
        "low": close - 1.0,
        "close": close,
        "volume": 1000.0,
    }, index=index)
    result = compute_indicators(frame)
    assert pd.notna(result["sma_100"].iloc[-1])
    assert pd.notna(result["ema_100"].iloc[-1])


def test_intraday_vwap_resets_at_new_session():
    index = pd.to_datetime([
        "2025-01-01T09:15:00Z", "2025-01-01T09:30:00Z",
        "2025-01-02T09:15:00Z", "2025-01-02T09:30:00Z",
    ])
    frame = pd.DataFrame({
        "open": [10, 11, 20, 21], "high": [11, 12, 21, 22],
        "low": [9, 10, 19, 20], "close": [10, 11, 20, 21],
        "volume": [100, 100, 100, 100],
    }, index=index)
    result = compute_indicators(frame)
    # On the first bar of a new session VWAP starts from that bar's typical price.
    expected = (21 + 19 + 20) / 3
    assert result.loc[index[2], "vwap_session"] == pytest.approx(expected)


def test_ohlcv_validation_rejects_inconsistent_candle():
    frame = pd.DataFrame({
        "open": [10], "high": [9], "low": [8], "close": [9], "volume": [100]
    })
    with pytest.raises(ValueError, match="Invalid OHLCV"):
        validate_ohlcv(frame)


def test_ohlcv_validation_sorts_and_deduplicates_before_indicators():
    index = pd.to_datetime(["2025-01-02", "2025-01-01", "2025-01-02"], utc=True)
    frame = pd.DataFrame({
        "open": [2, 1, 3], "high": [3, 2, 4], "low": [1, 0.5, 2],
        "close": [2, 1, 3], "volume": [20, 10, 30],
    }, index=index)
    result = validate_ohlcv(frame)
    assert result.index.is_monotonic_increasing
    assert not result.index.has_duplicates
    assert result.iloc[-1]["close"] == pytest.approx(3)


@pytest.mark.parametrize("period", [14, 7])
def test_stochastic_uses_standard_rsi_even_for_custom_strategy(period):
    from app.services.indicators import stochastic_rsi
    from app.services.strategy_config import StrategyConfig

    index = pd.date_range("2025", periods=80, freq="h", tz="UTC")
    close = pd.Series(100 + np.sin(np.arange(len(index)) / 3), index=index)
    frame = pd.DataFrame({"open": close, "high": close + 1, "low": close - 1,
                          "close": close, "volume": 100})
    result = compute_indicators(frame, strategy_config=StrategyConfig(rsi_period=period))
    pd.testing.assert_series_equal(result["stoch_rsi_14"], stochastic_rsi(close), check_names=False)
    pd.testing.assert_series_equal(result[f"rsi_{period}"], rsi(close, period), check_names=False)


def test_wilder_restarts_only_after_full_finite_window():
    from app.services.indicators import wilder_smooth

    values = pd.Series([1., 2., np.nan, 3., 6., 9., 12., np.inf, 1., 2., 3.])
    expected = pd.Series([np.nan] * 5 + [6., 8., np.nan, np.nan, np.nan, 2.])
    pd.testing.assert_series_equal(wilder_smooth(values, 3), expected)


@pytest.mark.parametrize("name", ["sma", "ema", "rsi", "wilder_smooth", "atr", "adx", "donchian"])
def test_nonpositive_period_rejected_before_reading_data(name):
    from app.services import indicators

    with pytest.raises(ValueError, match="period must be"):
        getattr(indicators, name)(pd.Series(dtype=float), 0)


def test_missing_or_empty_history_is_not_a_valid_frame():
    with pytest.raises(ValueError, match="Missing OHLCV columns"):
        validate_ohlcv(pd.DataFrame({"close": [100]}))
    with pytest.raises(ValueError, match="No valid OHLCV rows"):
        validate_ohlcv(pd.DataFrame(columns=["open", "high", "low", "close", "volume"]))


@pytest.mark.parametrize("field,low,high", [
    ("rsi_14", 30, 70), ("stoch_rsi_14", 20, 80), ("cci_20", -100, 100), ("mfi_14", 20, 80),
])
def test_conventional_thresholds_are_strict(field, low, high):
    from app.services.technicals import build_technical_summary

    for number, expected in [(low - 1, "Buy"), (low, "Neutral"), (high, "Neutral"), (high + 1, "Sell")]:
        result = build_technical_summary(pd.Series({field: number}), 100)
        row = next(item for item in result["oscillators"] if item["field"] == field)
        assert row["action"] == expected
        assert result["summary"]["moving_averages"]["neutral"] == 7


@pytest.mark.parametrize("sign,action", [(-1, "Sell"), (0, "Neutral"), (1, "Buy")])
def test_conventional_comparisons_and_bands(sign, action):
    from app.services.technicals import build_technical_summary

    values = pd.Series({
        "macd": sign, "macd_signal": 0, "cmf_20": sign, "vwap_session": 100 - sign,
        "bb_lower": 100 - sign * 2 - 1, "bb_upper": 100 - sign * 2 + 1, "ema_9": 100 - sign,
        "adx": 60, "rsi_14": "unavailable", "mfi_14": np.nan,
    })
    result = build_technical_summary(values, 100)
    actions = {row["field"]: row["action"] for row in result["oscillators"] + result["moving_averages"]}
    assert all(actions[field] == action for field in ("cmf_20", "macd", "vwap_session", "ema_9"))
    assert actions["bollinger"] == {-1: "Buy", 0: "Neutral", 1: "Sell"}[sign]
    assert actions["adx"] == actions["rsi_14"] == actions["mfi_14"] == "Neutral"
