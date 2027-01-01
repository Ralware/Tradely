"""Opt-in upstream contract probes. Invoke explicitly, outside offline CI."""
from contextlib import closing

import pandas as pd
import pytest
from app.core.candle_finality import drop_incomplete_final_bar
from app.core.sessions import has_regular_session
from app.providers.base import ProviderInvalidInstrument
from app.providers.binance import BinanceProvider
from app.providers.binance_futures import BinanceFuturesPublic
from app.providers.yahoo_finance import YahooFinanceProvider


def test_spot():
    with closing(BinanceProvider()) as provider:
        assert provider.symbol_info("BTCUSDT")["baseAsset"] == "BTC"
        now = provider.server_time()
        end = now.floor("4h")
        start = end - pd.Timedelta(days=2)

        def history(interval):
            frame = provider.fetch_candles("BTCUSDT", market="crypto", exchange="BINANCE",
                                           start=start, end=end, interval=interval)
            assert frame.index.equals(pd.date_range(start, end, freq=interval, inclusive="left"))
            assert len(drop_incomplete_final_bar(frame, interval, "crypto", now=now)) == len(frame)
            return frame

        hourly = history("1h")
        direct = history("4h")
        grouped = hourly.resample("4h").agg(dict(open="first", high="max", low="min", close="last"))
        pd.testing.assert_frame_equal(grouped, direct[grouped.columns], check_freq=False, check_dtype=False)
        with pytest.raises(ProviderInvalidInstrument):
            provider.symbol_info("TRADELYINVALIDUSDT")
        quote = provider.quote("BTCUSDT", "BINANCE")
        assert quote["price"] > 0
        assert abs(provider.server_time() - pd.Timestamp(quote["quote_time"])) < pd.Timedelta(minutes=2)
        pd.testing.assert_frame_equal(hourly, history("1h"))


def test_perpetual():
    with closing(BinanceFuturesPublic()) as provider:
        assert provider.snapshot("TRADELYINVALID", "USDT")["status"] == "unmapped"
        data = provider.snapshot("BTC", "USDT")
        assert data["contract"]["symbol"] == "BTCUSDT"
        assert data["mark"]["price"] > 0 and data["open_interest_history"] and data["funding_history"]
        assert abs(pd.Timestamp.now(tz="UTC") - pd.Timestamp(data["mark"]["observed_at"])) < pd.Timedelta(minutes=5)


def test_equity():
    with closing(YahooFinanceProvider()) as provider:
        now = pd.Timestamp.now(tz="UTC")
        frame = provider.fetch_candles("AAPL", market="global", exchange="NASDAQ", interval="1d",
                                       start=now - pd.Timedelta(days=180), end=now)
        assert frame.attrs["adjustment_mode"] == "split_adjusted"
        assert isinstance(frame.attrs["corporate_actions"], dict)
        closed = drop_incomplete_final_bar(frame, "1d", "global", exchange="NASDAQ", now=now)
        assert closed.index.is_unique and closed.index.is_monotonic_increasing and len(closed) > 100
        for stamp in closed.index:
            close = pd.Timestamp(frame.attrs["close_times"][stamp.isoformat()])
            assert close <= now and has_regular_session("global", "NASDAQ", close - pd.Timedelta(minutes=1), close)
        quote = provider.quote("AAPL", "NASDAQ")
        assert quote["price"] > 0 and quote["currency"] == "USD"
        assert abs(now - pd.Timestamp(quote["quote_time"])) < pd.Timedelta(days=5)
