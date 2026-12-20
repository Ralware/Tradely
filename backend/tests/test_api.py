import numpy as np
import pandas as pd
from app.main import app
from conftest import loopback_client

client = loopback_client(app)


def test_health_reports_private_no_ai_no_paper_trading():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["mode"] == "private-single-user"
    assert response.json()["ai"] is False
    assert response.json()["paper_trading"] is False
    assert response.json()["order_execution"] is False


def test_precomputed_get_is_persistence_only(monkeypatch):
    identity = "global:NASDAQ:MSFT"
    expected = {"interval": "1d", "fingerprint": "stored", "analysis": {"candles": []}}
    monkeypatch.setattr(app.state.analytics_precompute, "get_snapshot", lambda instrument_id, interval: expected)

    def forbidden(*args, **kwargs):
        raise AssertionError("Prepared GET must not retrieve or calculate Analytics")

    monkeypatch.setattr(app.state.market_service, "candles", forbidden)
    response = client.get(f"/api/analytics/precomputed/{identity}/1d")
    assert response.status_code == 200
    assert response.json() == expected


def test_precomputed_page_pins_revision_and_projects_indicator_fields(monkeypatch):
    revision = "a" * 32
    rows = [
        {"timestamp": f"2026-11-{day:02d}T00:00:00+00:00", "open": day, "sma_20": day + 1, "rsi_14": 50}
        for day in range(1, 6)
    ]
    payload = {
        "snapshot_id": revision, "fingerprint": "fixture", "schema_version": 3, "interval": "1d",
        "analysis": {"candles": rows}, "indicator_series": {"series": rows},
    }
    monkeypatch.setattr(app.state.analytics_precompute, "get_snapshot", lambda *_: payload)
    url = "/api/analytics/precomputed/crypto:BINANCE:BTCUSDT/1d/page"
    first = client.get(url, params={"limit": 2}).json()
    assert first["next_offset"] == 2 and first["total_count"] == 5
    assert first["rows"] == rows[-2:]
    second = client.get(url, params={
        "snapshot_id": revision, "offset": 2, "limit": 2, "section": "indicators", "indicator": "sma_20",
    }).json()
    assert second["rows"] == [
        {"timestamp": row["timestamp"], "sma_20": row["sma_20"]} for row in rows[1:3]
    ]
    assert second["next_offset"] == 4
    assert client.get(url, params={"snapshot_id": "b" * 32, "offset": 2}).status_code == 409
    assert client.get(url, params={"offset": 2}).status_code == 422
    assert client.get(url, params={"section": "indicators", "indicator": "open"}).status_code == 422


def test_on_demand_analytics_uses_canonical_identity_and_returns_persisted_bundle(monkeypatch):
    identity = "global:NASDAQ:MSFT"
    expected = {"interval": "1d", "fingerprint": "stable", "provenance": {"instrument_id": identity}}
    monkeypatch.setattr(app.state.instrument_resolver, "get", lambda instrument_id: {
        "instrument_id": identity, "symbol": "MSFT", "market": "global",
    } if instrument_id == identity else None)
    calls = []
    monkeypatch.setattr(app.state.analytics_precompute, "get_or_compute_snapshot",
                        lambda instrument_id, interval, refresh_latest: calls.append((instrument_id, interval, refresh_latest)) or expected)

    response = client.get(f"/api/analytics/on-demand/{identity}/1d")

    assert response.status_code == 200
    assert response.json() == expected
    assert calls == [(identity, "1d", False)]


def test_non_watchlisted_search_miss_fetches_persists_and_reuses_complete_analytics(monkeypatch):
    import numpy as np
    import pandas as pd

    identity = "global:NASDAQ:MSFT"
    instrument = app.state.db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    frame_index = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("D"), periods=260, freq="D")
    close = pd.Series(100 + np.arange(260) * 0.2 + np.sin(np.arange(260) / 5), index=frame_index)
    frame = pd.DataFrame({"open": close - .1, "high": close + 1, "low": close - 1,
                          "close": close, "volume": 1000 + np.arange(260)}, index=frame_index)
    frame.attrs.update({"is_adjusted": True, "last_bar_confirmed": True})
    calls = []
    monkeypatch.setattr(app.state.instrument_resolver, "get", lambda _id: app.state.db.instrument_for_id(identity))
    monkeypatch.setattr(app.state.market_service, "candles",
                        lambda *args, **kwargs: calls.append(kwargs) or (frame.copy(), "mock-live"))

    first = client.get(f"/api/analytics/on-demand/{instrument.instrument_id}/1d")
    second = client.get(f"/api/analytics/on-demand/{instrument.instrument_id}/1d")

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.headers["content-encoding"] == "gzip"
    assert "accept-encoding" in first.headers["vary"].lower()
    assert len(first.json()["analysis"]["candles"]) == 260
    assert first.json()["technical_ratings"]["fingerprint"] == first.json()["fingerprint"]
    assert first.json()["fingerprint"] == second.json()["fingerprint"]
    assert len(calls) == 1
    assert all(item.get("instrument_id") != identity for item in app.state.db.get_watchlist())
    assert app.state.analytics_precompute.get_snapshot(identity, "1d") is not None


def test_watchlist_add_confirms_prefetch_registration_after_persisting(monkeypatch):
    identity = "global:NASDAQ:MSFT"
    registration = {"instrument_id": identity, "registered": True, "reused": 1, "queued": 2}
    monkeypatch.setattr(app.state.analytics_precompute, "register_watchlist_instrument",
                        lambda instrument_id: registration)
    response = client.post("/api/watchlist", json={"instrument_id": identity})

    assert response.status_code == 200
    body = response.json()
    assert body["instrument_id"] == identity
    assert body["prefetch_registration"] == registration
    assert any(item["instrument_id"] == identity for item in app.state.db.get_watchlist())
    removed = client.delete(f"/api/watchlist/instruments/{identity}")
    assert removed.status_code == 200


def test_watchlist_membership_survives_prefetch_registration_failure_and_can_be_retried(monkeypatch):
    identity = "global:NASDAQ:AAPL"
    monkeypatch.setattr(
        app.state.analytics_precompute,
        "register_watchlist_instrument",
        lambda instrument_id: (_ for _ in ()).throw(RuntimeError("temporary queue failure")),
    )
    failed = client.post("/api/watchlist", json={"instrument_id": identity})
    assert failed.status_code == 503
    assert failed.json()["detail"]["watchlist_saved"] is True
    assert any(item["instrument_id"] == identity for item in app.state.db.get_watchlist())

    monkeypatch.setattr(app.state.analytics_precompute, "register_watchlist_instrument", lambda _id: {
        "instrument_id": identity, "registered": True, "reused": 0, "queued": 3,
    })
    retried = client.post("/api/watchlist", json={"instrument_id": identity})
    assert retried.status_code == 200
    assert retried.json()["prefetch_registration"]["registered"] is True
    assert client.delete(f"/api/watchlist/instruments/{identity}").json()["removed"] is True


def test_root_serves_react_production_build():
    response = client.get("/")
    assert response.status_code == 200
    assert 'id="root"' in response.text


def test_client_side_routes_serve_the_spa_and_unknown_api_paths_stay_404():
    for route in ("/analysis", "/portfolio", "/backtesting"):
        response = client.get(route)
        assert response.status_code == 200
        assert 'id="root"' in response.text
    assert client.get("/api/unknown-route").status_code == 404


def test_backtest_validates_risk_budget_before_fetching_data():
    for risk in (-0.01, 0, 0.03):
        response = client.post("/api/backtests/trend-breakout", json={
            "symbol": "MSFT", "market": "global", "risk_fraction": risk,
        })
        assert response.status_code == 422


def test_backtest_accepts_selected_intraday_interval_and_excludes_newest_candle(monkeypatch):
    instrument = app.state.db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    from app.research.coverage import windows
    now = pd.Timestamp.now(tz="UTC")
    bars = windows("global", "NASDAQ", "2h", now - pd.Timedelta(180, unit="D"), now)
    index = bars.index[bars.closed <= now][-359:].append(bars.index[bars.closed > now][:1])
    close = pd.Series(100 + np.arange(360) * 0.1, index=index)
    frame = pd.DataFrame({
        "open": close - 0.05, "high": close + 0.2, "low": close - 0.2,
        "close": close, "volume": 1000 + np.arange(360),
    }, index=index)
    frame.attrs.update({"adjustment_status": "adjusted", "is_adjusted": True,
                        "adjustment_mode": "split_adjusted", "price_basis_status": "verified"})
    received = {}
    monkeypatch.setattr(app.state.market_service, "candles",
                        lambda *args, **kwargs: received.update(kwargs) or (frame.copy(), "mock"))

    response = client.post("/api/backtests/trend-breakout", json={
        "instrument_id": instrument.instrument_id, "interval": "2h",
    })

    assert response.status_code == 200
    body = response.json()
    assert received["full_history"] is True
    assert received.get("bypass_cache", False) is False
    assert received["interval"] == "2h"
    assert body["interval"] == "2h"
    assert body["excluded_latest_candle"] is True
    assert body["date_range"]["end"] == index[-2].isoformat()


def test_market_candles_route_passes_bounded_days_to_provider(monkeypatch):
    instrument = app.state.db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    index = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("D"), periods=2, freq="D")
    frame = pd.DataFrame({"open": [1., 2.], "high": [2., 3.], "low": [.5, 1.5],
                          "close": [1.5, 2.5], "volume": [10., 20.]}, index=index)
    forming = {"timestamp": index[-1].isoformat(), "open": 2.5, "high": 3.,
               "low": 2., "close": 2.75, "volume": 7.}
    frame.attrs["forming_candle"] = forming
    received = {}
    monkeypatch.setattr(app.state.market_service, "candles",
                        lambda *args, **kwargs: received.update(kwargs) or (frame, "test-provider"))
    monkeypatch.setattr(app.state.market_service, "price_metadata", lambda *args, **kwargs: {})

    response = client.get("/api/market/candles", params={
        "instrument_id": instrument.instrument_id, "days": 7, "refresh_latest": True,
    })

    assert response.status_code == 200
    assert received["days"] == 7
    assert received["full_history"] is False
    assert received["refresh_latest"] is True
    assert response.json()["forming_candle"] == forming


def test_batched_sparkline_route_bounds_and_reuses_market_candles(monkeypatch):
    instrument = app.state.db.resolve_instrument("MSFT", "global", exchange="NASDAQ")
    index = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("h"), periods=3, freq="h")
    frame = pd.DataFrame({
        "open": [1., 2., 3.], "high": [2., 3., 4.], "low": [.5, 1.5, 2.5],
        "close": [1.5, 2.5, 3.5], "volume": [10., 20., 30.],
    }, index=index)
    calls = []
    monkeypatch.setattr(
        app.state.market_service,
        "candles",
        lambda *args, **kwargs: calls.append(kwargs) or (frame, "test-provider"),
    )

    response = client.post("/api/sparklines", json={
        "instrument_ids": [instrument.instrument_id],
        "interval": "1h",
        "days": 1,
    })

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"][instrument.instrument_id]["closes"] == [1.5, 2.5, 3.5]
    assert calls[0]["full_history"] is False
    assert calls[0]["days"] == 7


def test_unknown_indian_adjustment_suppresses_analysis_and_refuses_backtest(monkeypatch):
    instrument = app.state.db.resolve_instrument("RELIANCE", "india", exchange="NSE")
    index = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("D"), periods=260, freq="D")
    close = pd.Series(100 + np.arange(260) * .2 + np.sin(np.arange(260) / 5), index=index)
    frame = pd.DataFrame({"open": close - .1, "high": close + 1, "low": close - 1,
                          "close": close, "volume": 1000 + np.arange(260)}, index=index)
    frame.attrs.update({"adjustment_status": "unknown", "is_adjusted": True})
    monkeypatch.setattr(app.state.market_service, "candles", lambda *args, **kwargs: (frame.copy(), "mock"))

    analysis = client.get(f"/api/instruments/{instrument.symbol}/analysis", params={"instrument_id": instrument.instrument_id})
    assert analysis.status_code == 200
    body = analysis.json()
    assert body["adjustment_status"] == "unknown"
    assert body["is_adjusted"] is None
    assert any("could not be verified" in warning for warning in body["warnings"])

    backtest = client.post("/api/backtests/trend-breakout", json={
        "instrument_id": instrument.instrument_id, "interval": "1d", "days": 365,
    })
    assert backtest.status_code == 409
    assert "could not be verified" in backtest.json()["detail"]

    exploratory = client.post("/api/backtests/trend-breakout", json={
        "instrument_id": instrument.instrument_id, "interval": "1d", "days": 365,
        "data_quality_policy": "exploratory_unverified",
    })
    assert exploratory.status_code == 200, exploratory.text
    assert exploratory.json()["data_quality_policy"] == "exploratory_unverified"
    assert "unverified" in exploratory.json()["data_quality_warning"]


def test_removed_endpoints_return_not_found():
    assert client.get("/api/scanner/watchlist").status_code == 404
    assert client.post("/api/risk/position-size", json={}).status_code == 404
    assert client.get("/api/crypto/markets").status_code == 404
    assert client.get("/api/instruments/AAPL/fundamentals?market=global").status_code == 404
    assert client.get("/api/instruments/AAPL/events?market=global").status_code == 404
    assert client.get("/api/us/issuers/0000320193/filings").status_code == 404
    assert client.get("/api/signals/history").status_code == 404
    assert client.get("/api/watchlist/quotes").status_code == 404
    assert client.get("/api/instruments/india:NSE:RELIANCE/quote").status_code == 404
    assert client.get("/api/instruments/india:NSE:RELIANCE/history").status_code == 404
    assert client.get("/api/instruments/india:NSE:RELIANCE/capabilities").status_code == 404
    assert client.post("/api/instruments/catalogue/refresh").status_code == 404


def test_provider_status_reports_binance_and_yahoo():
    response = loopback_client(app).get("/api/providers/status")
    assert response.status_code == 200
    providers = response.json()["providers"]
    assert [provider["id"] for provider in providers] == ["binance", "yahoo_finance"]
    assert all(provider["configured"] for provider in providers)
    assert all(isinstance(provider["requests"], int) for provider in providers)


def test_legacy_news_route_returns_explicit_yahoo_only_empty_result(monkeypatch):
    monkeypatch.setattr(app.state.news_service, "request_refresh", lambda *args, **kwargs: False)
    response = client.get("/api/instruments/AAPL/news?market=global")
    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "AAPL"
    assert body["market"] == "global"
    assert body["items"] == []
    assert body["count"] == 0
    assert body["providers"] == {"Yahoo Finance": "unknown"}
    assert "only from Yahoo Finance" in body["note"]


def test_news_accepts_an_instrument_id(monkeypatch):
    monkeypatch.setattr(app.state.news_service, "request_refresh", lambda *args, **kwargs: False)
    response = client.get(
        "/api/instruments/RELIANCE/news",
        params={"instrument_id": "india:NSE:RELIANCE"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["instrument"]["instrument_id"] == "india:NSE:RELIANCE"
    assert body["count"] == 0


def test_news_api_feed_filters_and_status_use_canonical_instrument(monkeypatch):
    monkeypatch.setattr(app.state.news_service, "request_refresh", lambda *args, **kwargs: False)
    feed = client.get("/api/news/AAPL", params={
        "instrument_id": "global:NASDAQ:AAPL", "q": "earnings",
        "date_from": "2024-01-01", "date_to": "2024-01-31", "page_size": 5,
    })
    assert feed.status_code == 200
    assert feed.json()["symbol"] == "AAPL"
    assert feed.json()["items"] == []
    assert feed.json()["page_size"] == 5
    status = client.get("/api/news/status", params={"instrument_id": "global:NASDAQ:AAPL"})
    assert status.status_code == 200
    assert status.json()["provider"] == "Yahoo Finance"


def test_general_news_api_normalizes_timezone_aware_date_bounds(monkeypatch):
    received = {}

    def capture_feed(**kwargs):
        received.update(kwargs)
        return {"items": [], "count": 0, "page": 1, "page_size": 20}

    monkeypatch.setattr(app.state.news_service, "general_feed", capture_feed)
    response = client.get("/api/news", params={
        "date_from": "2026-10-23T00:00:00+05:30",
        "date_to": "2026-11-23T23:59:59.999999+05:30",
    })

    assert response.status_code == 200
    assert received["date_from"] == "2026-10-22T18:30:00+00:00"
    assert received["date_to"] == "2026-11-23T18:29:59.999999+00:00"
    invalid = client.get("/api/news", params={"date_from": "not-a-date"})
    assert invalid.status_code == 422


def test_news_instrument_search_and_manual_refresh_are_yahoo_service_backed(monkeypatch):
    monkeypatch.setattr(app.state.news_service, "search_instruments", lambda query: {
        "query": query,
        "items": [{"instrument_id": "global:NASDAQ:AAPL", "symbol": "AAPL", "name": "Apple Inc."}],
        "count": 1,
        "provider": "Yahoo Finance",
    })
    search = client.get("/api/news/search", params={"q": "Apple"})
    assert search.status_code == 200
    assert search.json()["items"][0]["symbol"] == "AAPL"
    monkeypatch.setattr(app.state.news_service, "request_refresh", lambda *args, **kwargs: True)
    refresh = client.post("/api/news/AAPL/refresh", params={"instrument_id": "global:NASDAQ:AAPL"})
    assert refresh.status_code == 200
    assert refresh.json()["status"] == "queued"


def test_indicator_series_is_additive_and_uses_backend_calculations(monkeypatch):
    import numpy as np
    import pandas as pd
    from app.main import app

    index = pd.date_range("2025-01-01", periods=260, freq="D", tz="UTC")
    close = pd.Series(np.linspace(100.0, 200.0, 260), index=index)
    frame = pd.DataFrame(
        {"open": close, "high": close + 2, "low": close - 2, "close": close, "volume": 1000.0},
        index=index,
    )
    frame.attrs["is_adjusted"] = True

    monkeypatch.setattr(app.state.market_service, "candles", lambda *args, **kwargs: (frame, "test"))

    response = client.get("/api/instruments/TEST/indicators?market=india&limit=120")

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 120
    assert body["source"] == "test"
    assert body["is_adjusted"] is True
    assert body["series"][-1]["close"] == 200.0
    assert "sma_200" in body["series"][-1]
    assert "rsi_14" in body["series"][-1]


def test_intraday_analysis_returns_indicators_for_requested_interval(monkeypatch):
    import numpy as np
    import pandas as pd
    from app.main import app

    end = pd.Timestamp.now(tz="UTC").floor("4h")
    index = pd.date_range(end=end, periods=320, freq="4h")
    close = pd.Series(np.linspace(100.0, 200.0, 320), index=index)
    frame = pd.DataFrame(
        {"open": close, "high": close + 2, "low": close - 2, "close": close, "volume": 1000.0},
        index=index,
    )
    frame.attrs["is_adjusted"] = True

    monkeypatch.setattr(app.state.market_service, "candles", lambda *args, **kwargs: (frame, "test"))

    response = client.get(
        "/api/instruments/BTCUSDT/analysis?market=crypto&exchange=BINANCE&interval=4h"
    )

    assert response.status_code == 200
    body = response.json()
    assert body["interval"] == "4h"
    assert len(body["candles"]) == 320
    assert body["indicators"]["sma_200"] is not None
    assert body["latest"]["close"] == frame.iloc[-1]["close"]


def test_completed_weekly_and_monthly_bars_use_interval_aware_freshness():
    from datetime import timedelta

    import pandas as pd
    from app.api.shared import _is_stale

    now = pd.Timestamp.now(tz="UTC")
    weekly = pd.DataFrame({"close": [1.0]}, index=pd.DatetimeIndex([now - timedelta(days=7)]))
    monthly = pd.DataFrame({"close": [1.0]}, index=pd.DatetimeIndex([now - timedelta(days=45)]))
    old_weekly = pd.DataFrame({"close": [1.0]}, index=pd.DatetimeIndex([now - timedelta(days=15)]))
    old_monthly = pd.DataFrame({"close": [1.0]}, index=pd.DatetimeIndex([now - timedelta(days=63)]))

    assert _is_stale(weekly, "crypto", "1wk") is False
    assert _is_stale(monthly, "crypto", "1mo") is False
    assert _is_stale(old_weekly, "crypto", "1wk") is True
    assert _is_stale(old_monthly, "crypto", "1mo") is True


def test_technicals_endpoint_classifies_existing_values_without_writing_signals(monkeypatch):
    import numpy as np
    import pandas as pd
    from app.main import app

    index = pd.date_range("2024-01-01", periods=320, freq="D", tz="UTC")
    close = pd.Series(np.linspace(100.0, 220.0, 320), index=index)
    frame = pd.DataFrame(
        {"open": close, "high": close + 2, "low": close - 2, "close": close, "volume": 1000.0},
        index=index,
    )
    frame.attrs["is_adjusted"] = True

    monkeypatch.setattr(app.state.market_service, "candles", lambda *args, **kwargs: (frame, "test"))
    prior_transactions = app.state.db.list_transactions()

    response = client.get("/api/instruments/TEST/technicals?market=india&interval=1d")

    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "TEST"
    assert body["source"] == "test"
    assert app.state.db.list_transactions() == prior_transactions
    assert body["close"] == 220.0
    assert "strategy" not in body
    assert "method" in body

    allowed = {"Buy", "Sell", "Neutral"}
    rows = body["oscillators"] + body["moving_averages"]
    assert len(body["moving_averages"]) == 7
    assert len(body["oscillators"]) >= 8
    assert {row["action"] for row in rows} <= allowed
    assert all(row["value"] is not None for row in body["moving_averages"])
    assert all(row["action"] == "Buy" for row in body["moving_averages"])

    for key in ("oscillators", "moving_averages", "overall"):
        summary = body["summary"][key]
        assert summary["sell"] + summary["neutral"] + summary["buy"] > 0
        assert -1.0 <= summary["score"] <= 1.0
    assert body["summary"]["moving_averages"]["buy"] == 7
    assert body["summary"]["moving_averages"]["sell"] == 0


def test_global_equity_basis_and_adjusted_benchmark(monkeypatch):
    from app.core.sessions import regular_session_schedule
    sessions = regular_session_schedule("global", "NASDAQ")
    index = sessions.index[sessions.close <= pd.Timestamp.now(tz="UTC")][-260:].tz_localize("UTC")
    frame = pd.DataFrame(dict(open=50., high=51., low=49., close=50., volume=200), index=index)
    frame.attrs.update(last_bar_confirmed=True, adjustment_status="adjusted", price_basis_status="verified")
    monkeypatch.setattr(app.state.market_service, "candles", lambda *a, **kw: (frame.copy(), "fixture"))
    endpoint = "/api/backtests/trend-breakout"
    payload = {"instrument_id": "global:NASDAQ:MSFT"}
    for mode in ("unknown", "raw", "dividend_adjusted"):
        frame.attrs["adjustment_mode"] = mode
        assert client.post(endpoint, json=payload).status_code == 409
    # Prices already represent constant split-adjusted units. Reapplying the
    # split, reverse split or cash dividend would create a spurious return.
    frame.attrs.update(adjustment_mode="split_adjusted", corporate_actions={
        index[230].isoformat(): {"stock_splits": 2},
        index[240].isoformat(): {"stock_splits": .5},
        index[250].isoformat(): {"dividends": 1},
    })
    result = client.post(endpoint, json=payload).json()
    assert result["buy_hold_return_pct"] == 0
    assert result["corporate_action_status"] == "verified"
    assert result["cost_bps_per_side"] == 0
    saved = client.get("/api/backtests/experiments/" + result["experiment_id"])
    assert saved.json() == result
    frame["close"] = 999.
    replay = client.post("/api/backtests/experiments/" + result["experiment_id"] + "/reproduce")
    assert replay.json()["matches"], replay.text
    frame.attrs["price_basis_status"] = "incomplete"
    assert client.post(endpoint, json=payload).status_code == 409


def test_quote_identity_deduplication_and_archive_failure_states(monkeypatch):
    calls = []

    def quotes(items, **kwargs):
        calls.append(items)
        return [{"price": None, "provider": "fixture"} for item in items]

    monkeypatch.setattr(app.state.quote_service, "quotes_for", quotes)
    identity = "global:NASDAQ:MSFT"
    assert client.get("/api/market/quotes").json()["quotes"] == []
    result = client.get("/api/market/quotes", params={"instrument_id": [identity, identity]})
    assert len(calls[0]) == 1
    assert result.json()["quotes"][0]["instrument_id"] == identity
    assert result.json()["quotes"][0]["valuation_eligible"] is False
    assert client.get("/api/backtests/experiments/" + "a"*64).status_code == 404
    assert client.get("/api/backtests/experiments/invalid").status_code == 422


def test_quote_stream_yields_snapshot_and_closes_producer(monkeypatch):
    import asyncio
    import json
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.api.streaming import quote_stream

    identity = "global:NASDAQ:MSFT"
    request = SimpleNamespace(app=app, is_disconnected=AsyncMock(return_value=False))
    monkeypatch.setattr(app.state.quote_service, "quotes_for",
                        lambda instruments, **kwargs: [{"price": 42., "provider": "fixture"}])
    monkeypatch.setattr(app.state.quote_service, "wait_for_update", lambda sequence, interval: sequence)

    async def read():
        response = await quote_stream(request, instrument_id=[identity, identity])
        iterator = response.body_iterator
        assert response.media_type == "text/event-stream"
        assert (await anext(iterator)).startswith("retry:")
        message = await asyncio.wait_for(anext(iterator), timeout=5)
        assert message.startswith("event: quote")
        quote = json.loads(message.split("data: ")[1])
        assert quote["instrument_id"] == identity and quote["price"] == 42
        assert await anext(iterator) == ": keep-alive\n\n"
        await iterator.aclose()
        assert len(asyncio.all_tasks()) == 1

    asyncio.run(read())


def test_precomputed_bundle_and_refresh_validate_the_same_intervals(monkeypatch):
    engine = app.state.analytics_precompute
    row = {"supported_intervals": '["1h", "1d"]'}
    jobs = []
    monkeypatch.setattr(app.state.db, "instrument_for_id", lambda _: row)
    monkeypatch.setattr(app.state.db, "get_watchlist", lambda: [{"instrument_id": "x"}])
    monkeypatch.setattr(engine, "get_snapshot", lambda _, interval: {"ok": True} if interval == "1h" else None)

    def enqueue(identity, interval, **options):
        jobs.append((identity, interval, options))
        return len(jobs)

    monkeypatch.setattr(engine, "enqueue", enqueue)
    bundle = "/api/analytics/precomputed/x/bundle"
    refresh = "/api/analytics/precompute/refresh?instrument_id=x"
    assert client.get(bundle).json()["snapshots"] == {"1h": {"ok": True}}
    assert client.post(refresh).json() == {"status": "QUEUED", "job_ids": [1, 2], "watchlisted": True}
    assert jobs == [("x", interval, {"priority": 100, "job_type": "FULL_REFRESH"}) for interval in ("1h", "1d")]
    assert client.post(refresh + "&interval=1w").status_code == 422
    for malformed in ('"1h"', 'null', '{', '{}', [None, 1, {}, " "]):
        row["supported_intervals"] = malformed
        assert client.get(bundle).json()["snapshots"] == {}
        assert client.post(refresh).status_code == 422
    assert len(jobs) == 2
    monkeypatch.setattr(app.state.db, "instrument_for_id", lambda _: None)
    assert client.get(bundle).status_code == 404
    assert client.post(refresh).status_code == 404


def test_spot_statistics_reject_missing_time_and_cache_valid_observation(monkeypatch):
    from app.api import market_intelligence_routes as routes
    from app.services.technical_rating_cache import SnapshotCalculationCache

    monkeypatch.setattr(routes, "spots", SnapshotCalculationCache(max_entries=2))
    calls = []

    def ticker(symbol):
        calls.append(symbol)
        return {} if len(calls) == 1 else {"closeTime": 1735689600000, "highPrice": "101.5"}

    monkeypatch.setattr(app.state.market_service.binance, "rolling_ticker", ticker)
    url = "/api/market/spot-statistics?instrument_id="
    assert client.get(url + "global:NASDAQ:MSFT").status_code == 422
    btc = url + "crypto:BINANCE:BTCUSDT"
    assert client.get(btc).status_code == 502
    stats = client.get(btc).json()
    assert stats["high"] == 101.5 and stats["low"] is None
    assert client.get(btc).json() == stats
    assert calls == ["BTCUSDT", "BTCUSDT"]


def test_dated_strict_coverage_and_exploratory_replay(monkeypatch):
    index = pd.date_range("2024", periods=260, freq="D", tz="UTC")
    frame = pd.DataFrame(dict(open=100., high=101., low=99., close=100., volume=300.), index=index)
    frame.attrs.update(last_bar_confirmed=True, adjustment_mode="raw", price_basis_status="verified")
    payload = dict(instrument_id="crypto:BINANCE:BTCUSDT", evaluation_start=str(index[220].date()),
                   evaluation_end=str(index[-1].date()))
    endpoint = "/api/backtests/trend-breakout"
    monkeypatch.setattr(app.state.market_service, "candles", lambda *a, **kw: (frame.copy(), "fixture"))
    verified = client.post(endpoint, json=payload)
    assert verified.status_code == 200, verified.text
    assert verified.json()["validation"]["status"] == "verified"
    frame.drop(index[[222, 259]], inplace=True)
    blocked = client.post(endpoint, json=payload)
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["validation"]["missing_count"] == 2
    result = client.post(endpoint, json={**payload, "data_quality_policy": "exploratory_unverified"}).json()
    assert result["validation"]["missing_count"] == 2
    assert len(result["validation"]["missing_ranges"]) == 2
    assert "incomplete" in result["data_quality_warning"]
    assert result["effective_end"] == index[-1].isoformat()
    assert client.post("/api/backtests/experiments/" + result["experiment_id"] + "/reproduce").json()["matches"]
