"""Measure local startup, median/p95 API and browser timings against a disposable ledger."""

import argparse
import math
import os
import pathlib
import socket
import statistics
import subprocess
import sys
import tempfile
import time

import httpx
from playwright.sync_api import sync_playwright


def report(name, values):
    print(
        name,
        round(statistics.median(values), 2),
        round(sorted(values)[math.ceil(0.95 * len(values)) - 1], 2),
        values,
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("before", "after"))
    parser.add_argument("--output", type=pathlib.Path)
    options = parser.parse_args()
    out = options.output if options.output is not None else pathlib.Path(".work/refinement") / options.phase
    out.mkdir(exist_ok=True, parents=True)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with (
        tempfile.TemporaryDirectory() as tmp,
        httpx.Client(base_url=url, trust_env=False) as client,
    ):
        env = dict(
            os.environ,
            DATABASE_PATH=tmp + "/test.sqlite3",
            BACKUP_ENABLED="false",
            BACKUP_ON_STARTUP="false",
            BACKUP_ON_SHUTDOWN="false",
            MARKET_STREAM_ENABLED="false",
            MARKET_DISCOVERY_ENABLED="false",
            MARKET_WATCHLIST_SYNC_ENABLED="false",
            PYTHONPATH="backend",
        )
        times = []
        for i in range(4):
            start = time.perf_counter()
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--port",
                    str(port),
                    "--log-level",
                    "warning",
                ],
                env=env,
            )
            try:
                while True:
                    assert proc.poll() is None and time.perf_counter() - start < 90
                    try:
                        client.get("/").raise_for_status()
                        break
                    except (httpx.ConnectError, httpx.ReadError):
                        time.sleep(0.03)
                times.append(round(1000 * (time.perf_counter() - start)))
                print("ready", times, flush=True)
                if i < 3:
                    continue
                report("restart", times[1:])
                for path in ["/api/watchlist", "/api/instruments/search?q=BTCUSDT"]:
                    vals = []
                    for _ in range(21):
                        r = client.get(path).raise_for_status()
                        vals.append(round(r.elapsed.total_seconds() * 1000, 2))
                    report(path, vals[1:])
                with sync_playwright() as pw:
                    browser = pw.chromium.launch()
                    page = None
                    for mode in ["cold", "warm"]:
                        vals = []
                        for _ in range(7):
                            if mode == "cold":
                                if page is not None:
                                    page.close()
                                page = browser.new_page(viewport=dict(width=1366, height=768))
                                page.on("pageerror", lambda e: print("ERROR", e))
                            assert page is not None
                            page.goto(url, wait_until="domcontentloaded")
                            page.locator(".watchlist-panel").wait_for()
                            page.locator(".watchlist-table-loading").wait_for(state="hidden")
                            vals.append(round(page.evaluate("performance.now()")))
                        report(mode, vals)
                        print(
                            page.evaluate(
                                "performance.getEntriesByType('resource').map(r=>[r.name,r.transferSize])"
                            )
                        )
                    for path in ["", "analysis", "superview", "portfolio", "backtesting", "news"]:
                        page.goto(url + "/" + path)
                        page.wait_for_timeout(1200)
                        print(
                            path,
                            page.locator("main").inner_text()[:130].encode("ascii", "replace"),
                            flush=True,
                        )
                        for w, h in [
                            (1366, 768),
                            (1280, 720),
                            (1920, 1080),
                            (2560, 1440),
                            (3840, 2160),
                            (3440, 1440),
                            (768, 1024),
                            (390, 844),
                        ]:
                            page.set_viewport_size(dict(width=w, height=h))
                            page.wait_for_timeout(140)
                            if page.evaluate("document.documentElement.scrollWidth>innerWidth"):
                                print("overflow", path, w)
                            if w in [1366, 390]:
                                page.screenshot(path=out / f"{path or 'watchlist'}-{w}.png")
                    browser.close()
            finally:
                proc.terminate()
                proc.wait()


if __name__ == "__main__":
    main()
