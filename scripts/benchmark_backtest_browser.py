"""Measure saved backtest results in Chromium against two local frontend builds."""
import argparse
import json
import statistics
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import numpy as np
import pandas as pd
from app.research.experiments import summary
from app.services.backtest import run_trend_breakout_backtest
from app.services.strategy_config import StrategyConfig
from playwright.sync_api import sync_playwright

FIXTURE_REQUEST = "v1:" + "f" * 64


class Frontend(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/backtesting":
            self.path = "/index.html"
        super().do_GET()

    def log_message(self, format, *args):
        pass


def result_for(size):
    bars = np.arange(size)
    prices = 100 + (bars % 96) * 0.5 - 40 * ((bars % 96) >= 48)
    frame = pd.DataFrame({
        "open": prices, "high": prices + .3, "low": prices - .3, "close": prices, "volume": 1000 + bars % 123,
    }, index=pd.date_range("2013-01-01", periods=size, freq="h", tz="UTC"))
    config = StrategyConfig(sma_fast_period=4, sma_slow_period=12, atr_period=4, min_adx=0, rsi_period=3,
                            donchian_entry_period=3, donchian_exit_period=3, min_rvol=0)
    result = run_trend_breakout_backtest(frame, market="crypto", interval="1h",
                                         direction_mode="long_short", strategy_config=config)
    return {**result, "symbol": "BTCUSDT", "market": "crypto", "interval": "1h", "source": "fixture",
            "strategy": "Trend + Donchian", "strategy_version": "fixture", "data_adjusted": False,
            "experiment_id": "f" * 64, "history_bars": size,
            "request_fingerprint": FIXTURE_REQUEST, "local_series_revision": 1}


def measure(browser, directory, result, repeats, compact):
    handler = partial(Frontend, directory=str(directory.resolve()))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        url = f"http://127.0.0.1:{server.server_port}/backtesting"
        payload = summary(result) if compact else result
        job = {"id": "benchmark", "stage": "completed", "label": "BTCUSDT", "elapsed_seconds": 0,
               "result": payload, "error": None}

        def intercept(route):
            path = urlsplit(route.request.url).path
            endpoints = {
                "/api/backtests/strategies": {"strategies": [], "variants": {}},
                "/api/backtests/preflight": {"runnable": True, "required_warmup": 220,
                                             "request_fingerprint": FIXTURE_REQUEST, "local_series_revision": 1,
                                             "blocking_issues": [], "warnings": []},
                "/api/backtests/experiments": {"items": [], "total": 0},
                "/api/backtests/trend-breakout": payload,
                "/api/backtests/jobs": {"jobs": []} if route.request.method == "GET" else job,
                "/api/backtests/jobs/benchmark": job,
            }
            route.fulfill(json=endpoints.get(path, {}))

        results = []
        try:
            for _ in range(repeats):
                context = browser.new_context(viewport={"width": 1366, "height": 900})
                try:
                    page = context.new_page()
                    page.route("**/api/**", intercept)
                    page.add_init_script("""localStorage.setItem('tradely.backtest.configuration', JSON.stringify({
                        instrument: { instrument_id: 'crypto:BINANCE:BTCUSDT', symbol: 'BTCUSDT', market: 'crypto', exchange: 'BINANCE' }
                    }))""")
                    page.goto(url)
                    run = page.get_by_role("button", name="Run Backtest", exact=True)
                    run.evaluate("""element => {
                        window.backtestLongTasks = [];
                        new PerformanceObserver(list => window.backtestLongTasks.push(...list.getEntries()))
                            .observe({type: 'longtask', buffered: false});
                        element.addEventListener('click', () => { window.backtestClick = performance.now(); }, {once: true});
                    }""")
                    run.click()
                    page.get_by_label("Backtest Equity Curve", exact=True).wait_for()
                    results.append(page.evaluate("""async () => {
                        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
                        return {
                            latency: performance.now() - window.backtestClick,
                            longest: Math.max(0, ...window.backtestLongTasks.filter(task => task.startTime >= window.backtestClick)
                                .map(task => task.duration)),
                            heap: performance.memory?.usedJSHeapSize ?? null,
                        };
                    }"""))
                finally:
                    context.close()
        finally:
            server.shutdown()
            worker.join()
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 5000, 10000, 25000, 50000, 100000])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--both-compact", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        with playwright.chromium.launch(args=["--enable-precise-memory-info"]) as browser:
            for size in args.sizes:
                result = result_for(size)
                for label, compact, directory in (
                    ("baseline", args.both_compact, args.baseline), ("current", True, args.current)
                ):
                    samples = measure(browser, directory, result, args.repeats, compact)
                    print(json.dumps({"candles": size, "build": label, "result": "compact" if compact else "full",
                                      "median_ms": round(statistics.median(s["latency"] for s in samples), 1),
                                      "p95_ms": round(float(np.percentile([s["latency"] for s in samples], 95)), 1),
                                      "longest_task_ms": max(s["longest"] for s in samples),
                                      "max_js_heap_bytes": max((s["heap"] or 0) for s in samples)}), flush=True)
