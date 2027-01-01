"""Run the opt-in provider matrix and fixed-budget research in a disposable workspace."""
import argparse
import json
import os
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from time import monotonic, sleep

from fastapi.testclient import TestClient


def report(**record):
    print(json.dumps(record, default=str), flush=True)


def matrix(client, end: date, *, us_control: bool = False):
    instruments = ("global:NASDAQ:AAPL",) if us_control else (
        "crypto:BINANCE:BTCUSDT", "global:NASDAQ:AAPL", "india:NSE:RELIANCE",
    )
    for identity in instruments:
        for interval in (("1h", "2h", "4h") if us_control else ("1h", "2h", "4h", "1d")):
            days = ({"1h": 16, "2h": 16, "4h": 1} if us_control
                    else {"1h": 30, "2h": 30, "4h": 60, "1d": 90})[interval]
            policies = ("strict_verified", "exploratory_unverified") if identity.startswith("india:") else ("strict_verified",)
            for policy in policies:
                body = dict(instrument_id=identity, interval=interval, data_quality_policy=policy,
                            evaluation_start=(end - timedelta(days=days)).isoformat(), evaluation_end=end.isoformat())
                started = monotonic()
                preflight = client.post("/api/backtests/preflight", json=body)
                plan = preflight.json()
                run = client.post("/api/backtests/trend-breakout", json=body) if plan.get("runnable") else preflight
                value = run.json()
                validation = value.get("validation", {})
                report(type="matrix", **body, status=run.status_code, runnable=plan.get("runnable"),
                       provider=plan.get("provider"), elapsed_seconds=round(monotonic() - started, 3),
                       effective_interval=value.get("interval"), effective_start=value.get("effective_start"),
                       effective_end=value.get("effective_end"), warmup=validation.get("available_warmup"),
                       history_bars=value.get("history_bars"), evaluation_bars=value.get("effective_bars"),
                       evaluated_signals=validation.get("evaluated_signal_bars"), trades=value.get("trade_count"),
                       coverage=validation.get("status"), detail=value.get("detail") or plan.get("blocking_issues"))
    if not us_control:
        response = client.post("/api/backtests/preflight", json={
            "instrument_id": "futures:BINANCE:BTCUSDT", "interval": "1h",
        })
        report(type="futures", status=response.status_code, detail=response.json().get("detail"))


def job(client, path, payload):
    response = client.post("/api/backtests/" + path, json=payload)
    if response.status_code != 202:
        return {"stage": "rejected", "error": response.json(), "result": None}
    identity = response.json()["id"]
    until = monotonic() + 300
    while monotonic() < until:
        snapshot = client.get("/api/backtests/jobs/" + identity).json()
        if snapshot["stage"] in {"completed", "partially_completed", "failed", "cancelled", "interrupted"}:
            return snapshot
        sleep(.5)
    client.delete("/api/backtests/jobs/" + identity)
    return {"stage": "timeout", "result": None}


def research(client, end: date):
    from app.research.registry import research_variants

    for interval, span, out_of_sample, holdout in (
        ("1d", 990, 350, 150), ("4h", 460, 150, 50), ("1h", 240, 70, 25),
    ):
        variants = research_variants()
        candidates = [variants[f"trend-donchian/{interval}/{name}"]["parameters"].model_dump() for name in "ABC"]
        base = dict(train_end=(end - timedelta(days=out_of_sample)).isoformat(),
                    holdout_start=(end - timedelta(days=holdout)).isoformat(),
                    step_days=out_of_sample - holdout, trial_budget=16, candidates=candidates,
                    criterion="sharpe_annualized", minimum_trades=3, seed=42)
        for commission in (0, 10):
            datasets = []
            for symbol in ("BTCUSDT", "ETHUSDT"):
                body = dict(instrument_id=f"crypto:BINANCE:{symbol}", interval=interval, direction_mode="long_short",
                            evaluation_start=(end - timedelta(days=span)).isoformat(), evaluation_end=end.isoformat(),
                            commission_bps_per_side=commission)
                outcome = job(client, "research-datasets", body)
                report(type="registration", **body, stage=outcome["stage"], result=outcome["result"],
                       error=outcome.get("error"))
                if outcome["result"]:
                    datasets.append(outcome["result"]["dataset_id"])
            if not datasets:
                continue
            body = {**base, "datasets": datasets}
            sealed = job(client, "studies", body)
            report(type="study", interval=interval, commission=commission, stage=sealed["stage"],
                   plan=body, result=sealed["result"], error=sealed.get("error"))
            if sealed["stage"] in {"completed", "partially_completed"} and commission == 0:
                revealed = job(client, "studies", {**body, "reveal_holdout": True})
                report(type="reveal", interval=interval, commission=commission, stage=revealed["stage"],
                       result=revealed["result"], error=revealed.get("error"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("matrix", "research", "us-control"))
    parser.add_argument("--end", type=date.fromisoformat, default=datetime.now(UTC).date() - timedelta(days=2))
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="tradely-phase-ii-", ignore_cleanup_errors=True) as folder:
        os.environ.update(DATABASE_PATH=str(Path(folder) / "live.sqlite"), BACKUP_ENABLED="false",
                          BACKUP_ON_STARTUP="false", BACKUP_ON_SHUTDOWN="false",
                          MARKET_STREAM_ENABLED="false", MARKET_WATCHLIST_SYNC_ENABLED="false",
                          MAINTENANCE_VACUUM_ON_STARTUP="false")
        from app.main import app

        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
            if options.action == "research":
                research(client, options.end)
            else:
                matrix(client, options.end, us_control=options.action == "us-control")


if __name__ == "__main__":
    main()
