from dataclasses import replace
from time import monotonic, sleep

import numpy as np
import pandas as pd
import pytest
from app.research.coverage import CoverageError, validate_history, windows
from app.research.registry import STRATEGIES, TREND, Decisions
from app.services.backtest import run_trend_breakout_backtest
from app.services.market import MarketService
from conftest import loopback_client

HALT_LABEL = pd.Timestamp("2018-02-08T00:00Z")
HALT_CLOSE = pd.Timestamp("2018-02-08T00:28:14.789Z")
REOPEN = pd.Timestamp("2018-02-09T10:00Z")


def interrupted_history(interval: str, start: str, end: str) -> pd.DataFrame:
    labels = pd.date_range(start, end, freq=interval, tz="UTC")
    width = pd.Timedelta(interval)
    labels = labels[~((labels > HALT_LABEL) & (labels + width <= REOPEN))]
    frame = pd.DataFrame(dict(open=100., high=101., low=99., close=100., volume=100.), index=labels)
    frame["expected_close_at"] = labels + width
    frame.loc[HALT_LABEL, "expected_close_at"] = HALT_CLOSE
    frame.attrs.update(last_bar_confirmed=True, provider_id="binance", adjustment_mode="unadjusted",
                       price_basis_status="verified")
    return frame


@pytest.mark.parametrize(("interval", "resume_label", "partials"), [
    ("1h", "2018-02-09T10:00Z", 1),
    ("2h", "2018-02-09T10:00Z", 1),
    ("4h", "2018-02-09T08:00Z", 2),
    ("1d", "2018-02-09T00:00Z", 2),
])
def test_verified_binance_shutdown_keeps_real_observations(interval, resume_label, partials):
    frame = interrupted_history(interval, "2018-02-07", "2018-02-11")
    end = frame.expected_close_at.iloc[-1]
    checked, report = validate_history(frame, "crypto", "BINANCE", interval, None, end, 0, True)
    assert report["status"] == "verified"
    assert report["missing_count"] == 0
    assert report["partial_count"] == partials
    assert list(checked.index) == list(frame.index)
    assert checked.loc[HALT_LABEL, "expected_close_at"] == HALT_CLOSE
    assert checked.loc[HALT_LABEL, "is_partial_duration"]
    resumed = pd.Timestamp(resume_label)
    assert checked.get("execution_open", checked.index.to_series()).loc[resumed] == REOPEN
    assert MarketService._coverage_issues(
        frame, frame, "crypto", "BINANCE", interval, frame.index[0].value // 1_000_000,
        end.value // 1_000_000, end,
    ) == ()
    bad = frame.drop(frame.index[-2])
    with pytest.raises(CoverageError, match="missing observations"):
        validate_history(bad, "crypto", "BINANCE", interval, None, end, 0, True)


def test_unknown_shortened_daily_bar_remains_unverified():
    frame = interrupted_history("1d", "2018-02-07", "2018-02-11")
    wrong = pd.Timestamp("2018-02-10T00:00Z")
    frame.loc[wrong, "expected_close_at"] = wrong + pd.Timedelta(hours=2)
    with pytest.raises(CoverageError, match="off-calendar") as failure:
        validate_history(frame, "crypto", "BINANCE", "1d", None, frame.expected_close_at.iloc[-1], 0, True)
    assert failure.value.report["off_calendar_observations"] == [
        [wrong.isoformat(), frame.loc[wrong, "expected_close_at"].isoformat()],
    ]


def test_daily_gap_stop_waits_for_the_verified_reopening(monkeypatch):
    frame = interrupted_history("1d", "2018-02-05", "2018-02-11")
    label = REOPEN.normalize()
    frame.loc[label, ["open", "high", "low", "close"]] = [89., 90., 88., 89.]
    checked, _ = validate_history(frame, "crypto", "BINANCE", "1d", HALT_LABEL,
                                  frame.expected_close_at.iloc[-1], 3, True)

    def decide(signals, *_):
        enter = signals.index == HALT_LABEL - pd.Timedelta(days=1)
        assert HALT_LABEL not in signals.index and label not in signals.index
        flags = np.zeros(len(signals), dtype=bool)
        distance = np.full(len(signals), 5.)
        return Decisions(enter, flags, flags, flags, distance, distance, "fixture", {})

    monkeypatch.setitem(STRATEGIES, TREND.id, replace(TREND, warmup=lambda _: 3, decide=decide))
    result = run_trend_breakout_backtest(checked, market="crypto", exchange="BINANCE", interval="1d",
                                         evaluation_start=HALT_LABEL)
    trade, = result["trades"]
    assert trade["entry_time"] == HALT_LABEL.isoformat()
    assert trade["exit_time"] == REOPEN.isoformat() and trade["exit_price"] == 89.


def test_default_daily_job_completes_and_reopens_with_retained_shutdown_candle(monkeypatch):
    from app.main import app

    frame = interrupted_history("1d", "2017-08-17", "2018-06-01")
    frame.attrs["closed_epochs"] = {label.value: close.value // 1_000_000
                                    for label, close in frame.expected_close_at.items()}
    frame = frame.drop(columns="expected_close_at")
    frame.attrs["research_request_started_at"] = "2018-06-02T12:00:00Z"
    monkeypatch.setattr(app.state.market_service, "candles", lambda *args, **kwargs: (frame.copy(), "Binance Spot"))
    client = loopback_client(app)
    payload = {"instrument_id": "crypto:BINANCE:BTCUSDT", "interval": "1d", "history_mode": "available"}
    accepted = client.post("/api/backtests/jobs", json=payload)
    assert accepted.status_code == 202, accepted.text
    status_url = "/api/backtests/jobs/" + accepted.json()["id"]
    deadline = monotonic() + 10
    while monotonic() < deadline:
        status = client.get(status_url).json()
        if status["stage"] in {"completed", "failed"}:
            break
        sleep(.02)
    assert status["stage"] == "completed", status
    result = status["result"]
    assert result["validation"]["partial_count"] == 2
    assert result["validation"]["evaluated_signal_bars"] > 0
    assert result["requested_evaluation_end"] is None
    archive = "/api/backtests/experiments/" + result["experiment_id"]
    assert client.get(archive, params={"compact": "true"}).json()["comparison_hash"] == result["comparison_hash"]
    assert client.post(archive + "/reproduce").json()["matches"]


def test_windows_exclude_the_actual_shutdown_from_intraday_coverage():
    start, end = pd.Timestamp("2018-02-08T00:00Z"), pd.Timestamp("2018-02-09T16:00Z")
    schedule = windows("crypto", "BINANCE", "4h", start, end)
    assert schedule.index[:2].tolist() == [start, pd.Timestamp("2018-02-09T08:00Z")]
    assert schedule.opened.iloc[1] == REOPEN
    assert schedule.full.iloc[:3].tolist() == [False, False, True]
