from contextlib import closing
from threading import Event

import pandas as pd
import pytest
from app.research.experiments import archive, reopen
from app.research.registry import TREND, register
from app.research.validation import Plan, resample, walk_forward
from app.services.strategy_config import StrategyConfig


def test_archive_roundtrip_and_damage(tmp_path):
    path = tmp_path / "test.sqlite3"
    original = {"trades": [{"quantity": 1.25}]}
    key = archive(path, original, {"interval": "1d"})
    assert reopen(path, key) == {**original, "experiment_id": key}
    with pytest.raises(ValueError):
        reopen(path, "../portfolio")
    next(tmp_path.rglob("*.gz")).write_bytes(b"broken")
    with pytest.raises(OSError):
        reopen(path, key)


def test_registry_and_bootstrap():
    with pytest.raises(ValueError):
        register(TREND)
    assert resample([], 1) is None
    assert resample([4, 4], 10) == [8, 8, 8]
    assert resample([-4, 2, 8], 42) == resample([-4, 2, 8], 42)


def test_blind_holdout_uses_only_closed_training_rows_and_all_trials():
    index = pd.date_range("2024", periods=8, tz="UTC")
    frame = pd.DataFrame({"expected_close_at": index + pd.Timedelta(1, unit="D")}, index=index)
    plan = Plan((StrategyConfig(), StrategyConfig(min_adx=30)), index[3], index[6], 2, 9, 42)

    def run(data, strategy_config, evaluation_start=None):
        return {"last": data.index[-1], "net_return_pct": strategy_config.min_adx, "trades": []}

    results = list(walk_forward({"test": frame}, plan, Event(), run))
    assert len(results) == 9
    assert [row["result"]["last"] for row in results if row["stage"] == "train"] == list(index[[2,2,4,4,5,5]])
    assert results[-1]["stage"] == "holdout"
    assert results[-1]["config"]["min_adx"] == 30
    assert results[-1]["corrected_alpha"] == pytest.approx(.05 / 6)
    stop = Event()
    stop.set()
    assert not list(walk_forward({"test": frame}, plan, stop, run))


def test_training_rank_excludes_a_bar_published_after_its_cutoff():
    index = pd.date_range("2025", periods=7, tz="UTC")
    close = index + pd.Timedelta(1, unit="D")
    frame = pd.DataFrame({"expected_close_at": close,
                          "signal_available_at": close + pd.Timedelta(20, unit="min")}, index=index)
    plan = Plan((StrategyConfig(),), index[3], index[5], 2, 4, 42)

    def run(data, strategy_config, evaluation_start=None):
        return {"last_label": data.index[-1], "net_return_pct": 0, "trades": []}

    outcomes = list(walk_forward({"test": frame}, plan, Event(), run))
    assert outcomes[0]["result"]["last_label"] == index[1]
    assert outcomes[-1]["stage"] == "holdout"
    assert outcomes[-1]["result"]["last_label"] == index[-1]


def test_independent_wilder_seeding_cci_and_channel_period():
    from app.services.indicators import cci, compute_indicators, wilder_smooth

    values = pd.Series([2, 4, 6, 10, float("nan"), 2, 3, 4])
    result = wilder_smooth(values, 3)
    assert result.iloc[[2, 3, 7]].tolist() == [4, 6, 3]
    assert result.iloc[4:7].isna().all()
    frame = pd.DataFrame({key: range(1, 101) for key in ("open", "high", "low", "close", "volume")},
                         index=pd.date_range("2025", periods=100, tz="UTC"))
    assert cci(frame, 3).iloc[-1] == pytest.approx(100)
    result = compute_indicators(frame, strategy_config=StrategyConfig(donchian_entry_period=55))
    assert result.donchian_upper_55.iloc[-1] == 99


def test_invalidating_all_cannot_restore_inflight_first_request():
    from app.services.technical_rating_cache import SnapshotCalculationCache

    cache = SnapshotCalculationCache()

    def refresh():
        cache.invalidate()
        return {"revision": 1}

    key = ("asset", "1h")
    cache.get_or_compute(key=key, scope="asset", ttl_seconds=30, compute=refresh)
    assert cache.info()["entries"] == 0
    result, hit = cache.get_or_compute(key=key, scope="asset", ttl_seconds=30, compute=lambda: {"revision": 2})
    assert not hit and result["revision"] == 2


def test_lot_tick_and_cost_limits():
    from app.core.models import BacktestRequest, VenueAssumptions
    from app.services.execution import size_order, stop_price

    options = dict(quantity_step=.25, min_quantity=.5, max_quantity=1.4, source="fixture",
                   min_notional=10, price_tick=.05, short_allowed=False, fractional=True,
                   instrument_id="crypto:BINANCE:BTCUSDT")
    rules = VenueAssumptions(**options)
    assert stop_price(98.032, "LONG", rules) == 98
    assert stop_price(101.012, "SHORT", rules) == 101.05
    assert size_order(1000, .01, 1, 100, 98, .001, "LONG", rules)["quantity"] == 1.25
    capital = size_order(1000, .02, .5, 100, 99.99, .001, "LONG", None)
    assert capital["quantity"] == pytest.approx(500 / (100 * 1.001))
    short = size_order(1000, .01, 1, 100, 102, .001, "SHORT", None)
    assert short["quantity"] == pytest.approx(10 / (2 + 0.001 * (100 + 102)))
    for equity, entry, stop, side, error in [
        (0, 100, 98, "LONG", "equity"), (1000, 100, 100, "LONG", "stop"),
        (1000, 100, 102, "SHORT", "Short"), (1000, 100.01, 98, "LONG", "tick"),
        (1000, 5, 4, "LONG", "notional"),
    ]:
        with pytest.raises(ValueError, match=error):
            size_order(equity, .01, 1, entry, stop, .001, side, rules)
    for invalid in (dict(fractional=False), dict(is_fallback=True), dict(max_quantity=.1)):
        with pytest.raises(ValueError):
            VenueAssumptions(**{**options, **invalid})
    with pytest.raises(ValueError, match="assumptions"):
        BacktestRequest(execution_mode="venue")


@pytest.mark.parametrize(("exchange", "interval", "opening", "closing", "partial"), [
    ("NSE", "1h", "2025-01-06 09:45", "2025-01-06 10:00", True),
    ("NSE", "2h", "2025-01-06 07:45", "2025-01-06 09:45", False),
    ("NSE", "4h", "2025-01-06 07:45", "2025-01-06 10:00", True),
    ("NASDAQ", "1h", "2025-07-03 16:30", "2025-07-03 17:00", True),
    ("NYSE", "1d", "2025-03-07", "2025-03-07 21:00", False),
    ("NYSE", "1d", "2025-03-10", "2025-03-10 20:00", False),
    ("NYSE", "1wk", "2025-06-30", "2025-07-03 17:00", False),
    ("NYSE", "1mo", "2025-08-01", "2025-08-29 20:00", False),
    ("HKEX", "2h", "2025-01-06 03:30", "2025-01-06 04:00", True),
])
def test_session_boundaries(exchange, interval, opening, closing, partial):
    from app.core.candle_finality import final_bar_is_forming, session_close_times
    from app.services.observations import observations

    start, end = (pd.Timestamp(t, tz="UTC") for t in (opening, closing))
    market = "india" if exchange == "NSE" else "global"
    frame = pd.DataFrame({"close": [1]}, index=[start])
    closes, shortened = session_close_times(frame.index, market, exchange, interval)
    assert closes == {start.isoformat(): end.isoformat()}
    assert bool(shortened) == partial
    frame.attrs["close_times"] = closes
    execution, signals, times = observations(frame, interval, market)
    assert len(execution) == 1 and len(signals) == int(not partial)
    assert times[0] == end
    assert final_bar_is_forming(frame, interval, market, exchange=exchange, now=end-pd.Timedelta(1, unit="s"))
    assert not final_bar_is_forming(frame, interval, market, exchange=exchange, now=end)


def test_continuous_and_invalid_close_times():
    from app.core.candle_finality import session_close_times
    from app.services.observations import observations

    index = pd.date_range("2025-07-04", periods=2, freq="h", tz="UTC")
    assert session_close_times(index[:1], "global", "NYSE", "1d") == ({}, [])
    frame = pd.DataFrame({"expected_close_at": index + pd.Timedelta(1, unit="h")}, index=index)
    assert len(observations(frame, "1h", "crypto")[1]) == 2
    frame["is_partial_duration"] = [False, True]
    with pytest.raises(ValueError, match="Shortened"):
        observations(frame, "1h", "crypto")
    frame.loc[index[0], "expected_close_at"] = index[1] + pd.Timedelta(1, unit="min")
    with pytest.raises(ValueError, match="overlapping"):
        observations(frame, "1h", "global")


def test_invalid_research_plans_and_failed_trials_are_reported():
    index = pd.date_range("2025", periods=5, tz="UTC")
    frame = pd.DataFrame({"expected_close_at": index + pd.Timedelta(1, unit="D")}, index=index)
    plan = Plan((StrategyConfig(),), index[2], index[3], 1, 4, 123)
    frame[["open", "high", "low", "close", "volume"]] = 100.
    failed = list(walk_forward({"asset": frame}, plan, Event(), market="crypto"))
    assert len(failed) == 2 and all("candles are required" in r["error"] for r in failed)
    from dataclasses import replace

    for bad in (replace(plan, trial_budget=1), replace(plan, alpha=2), replace(plan, step_days=0)):
        with pytest.raises(ValueError):
            list(walk_forward({"asset": frame}, bad, Event()))
    with pytest.raises(ValueError, match="closing times"):
        list(walk_forward({"asset": frame.drop(columns="expected_close_at")}, plan, Event()))


@pytest.mark.parametrize("interval", ["1h", "4h", "1d"])
def test_checkpoint_recovery_and_isolation(interval, tmp_path, monkeypatch):
    import sqlite3

    from app.research import studies

    index = pd.date_range("2021", periods=270, freq=interval, tz="UTC")
    frame = pd.DataFrame(dict(open=100., high=102., low=98., close=100., volume=1000.,
                              expected_close_at=index + (index[1] - index[0])), index=index)
    plan = Plan((StrategyConfig(), StrategyConfig(min_adx=30)), index[242], index[254], 20, 12, 42)
    cancel = Event()
    universe = {"A": frame, "B": frame.copy()}

    def run(directory=tmp_path):
        return studies.study(directory, universe, plan, ("base", "higher"), cancel, interval=interval)

    iterator = run()
    first = next(iterator)
    assert "result" in first and first["result"]["total_fees"] == 0
    cancel.set()
    assert not list(iterator)
    cancel.clear()
    complete = list(run())
    assert len(complete) == 12 and complete[0] == first
    assert [r["instrument_id"] for r in complete if r["stage"] == "holdout"] == ["A", "B"]
    assert complete == list(run(tmp_path / "reproduce"))
    universe["B"].attrs["dataset_revision"] = 2
    assert next(run())["study_id"] != first["study_id"]
    universe["B"].attrs.clear()
    monkeypatch.setattr(studies, "run_trend_breakout_backtest", lambda *a, **kw: pytest.fail("reran trial"))
    assert complete == list(run())
    with closing(sqlite3.connect(tmp_path / (first["study_id"] + ".sqlite3"))) as db, db:
        db.execute("UPDATE trials SET outcome='{}' WHERE id=1")
    with pytest.raises(RuntimeError, match="Corrupt"):
        next(run())


def test_independent_candidates():
    from app.research.registry import research_variants
    variants = research_variants()
    assert len(variants) == len({id(v["parameters"]) for v in variants.values()}) == 9
    assert all(v["qualification"] == "untested" for v in variants.values())


def test_verified_bundle_and_reproduction(tmp_path):
    from app.core.models import BacktestRequest
    from app.research.experiments import directory, reproduce, simulate
    from app.research.recovery import export_bundle, restore_bundle
    from app.research.studies import study, study_inputs

    source, dest = tmp_path / "source.db", tmp_path / "dest.db"
    index = pd.date_range("2024", periods=270, tz="UTC")
    frame = pd.DataFrame(dict(open=100., high=101., low=99., close=100., volume=1000.,
                              is_final=True, is_partial_duration=False,
                              expected_close_at=index + pd.Timedelta(1, unit="D")), index=index)
    request = BacktestRequest()
    params = request.model_dump(mode="json")
    result = simulate(frame, request, "crypto", "BINANCE", None)
    result.update(market="crypto", exchange="BINANCE")
    key = archive(source, result, params, frame)
    archive(source, dict(result, cache_hit=True), params, frame)
    assert len(list((directory(source) / "datasets").glob("*.gz"))) == 1
    plan = Plan((StrategyConfig(),), index[242], index[254], 20, 8, 42)
    studies = tmp_path / "studies"
    original = list(study(studies, {"asset": frame}, plan, ("base",), Event()))
    bundle = tmp_path / "test.research-bundle"
    export_bundle(source, bundle, studies)
    assert restore_bundle(dest, bundle) == dict(datasets=1, experiments=2, studies=1)
    assert not directory(dest).exists()
    restore_bundle(dest, bundle, apply=True)
    inputs = study_inputs(tmp_path / "dest.db.studies", original[0]["study_id"])
    assert inputs["asset"].close.tolist() == frame.close.tolist()
    assert list(study(tmp_path / "dest.db.studies", inputs, plan, ("base",), Event())) == original
    frame.iloc[0, 0] = 999
    assert reproduce(dest, key)["matches"]
    next((directory(dest) / "datasets").glob("*.gz")).write_bytes(b"damaged")
    with pytest.raises(OSError):
        reopen(dest, key)
    bundle.write_bytes(b"broken")
    with pytest.raises(OSError):
        restore_bundle(dest, bundle, apply=True)
    assert reproduce(source, key)["matches"]


def test_legacy_reproduction_and_bundle_reference_failures(tmp_path):
    from app.research.experiments import encode, reproduce
    from app.research.recovery import digest, verify

    database = tmp_path / "test.db"
    key = archive(database, {"trades": []}, {})
    with pytest.raises(ValueError, match="Legacy"):
        reproduce(database, key)
    with pytest.raises(ValueError, match="Unsupported"):
        verify({"version": 999})
    record = {"dataset_id": "a"*64}
    bundle = dict(version=1, datasets={}, experiments={digest(encode(record)): record}, studies={})
    with pytest.raises(ValueError, match="Missing experiment dataset"):
        verify(bundle)
    record["dataset_id"] = "b"*64
    with pytest.raises(ValueError, match="checksum"):
        verify(bundle)
    bundle.update(experiments={}, studies={"a"*64: {"manifest": "{}"}})
    with pytest.raises(ValueError, match="Study identity"):
        verify(bundle)
    bundle["studies"] = {digest(b"{}"): {"manifest": "{}", "trials": [[1, "{}", "bad"]]}}
    with pytest.raises(ValueError, match="Study trial"):
        verify(bundle)
