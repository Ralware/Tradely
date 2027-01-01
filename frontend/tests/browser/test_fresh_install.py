"""Verify startup and persistence with a disposable server and Chromium profile."""
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from contextlib import closing, contextmanager
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

import pytest
from playwright.sync_api import expect


@contextmanager
def run_app(root, tmp_path, port, *, background_work):
    env = {
        **os.environ,
        "DATABASE_PATH": str(tmp_path / "tradely.sqlite3"),
        "BACKUP_ENABLED": "false",
        "MARKET_DISCOVERY_ENABLED": str(background_work).lower(),
        "MARKET_WATCHLIST_SYNC_ENABLED": str(background_work).lower(),
        "MARKET_STREAM_ENABLED": str(background_work).lower(),
    }
    dist = os.environ.get("TRADELY_TEST_FRONTEND_DIST", str(root / "frontend/dist"))
    start = (
        "from pathlib import Path; import uvicorn; from app import main; "
        f"main.FRONTEND_DIST = Path({dist!r}).resolve(); "
        "app = main.create_http_app(); app.state = main.app.state; "
        f"uvicorn.run(app, host='127.0.0.1', port={port}, log_level='error')"
    )
    origin = f"http://127.0.0.1:{port}"
    with open(tmp_path / "server.log", "w+", encoding="utf-8") as log:
        with subprocess.Popen([sys.executable, "-c", start], cwd=root, env=env, stdout=log, stderr=log) as server:
            try:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline and server.poll() is None:
                    try:
                        with urlopen(origin + "/api/health", timeout=1) as response:
                            if response.status == 200:
                                break
                    except (URLError, TimeoutError, ConnectionResetError):
                        time.sleep(0.1)
                else:
                    log.seek(0)
                    pytest.fail("Disposable Tradely server did not start.\n" + log.read())
                yield origin
            finally:
                if server.poll() is None:
                    server.terminate()
                    server.wait(timeout=10)


def test_fresh_install_and_instrument_persistence(tmp_path, pytestconfig, playwright_driver):
    root = pytestconfig.rootpath
    database = tmp_path / "tradely.sqlite3"
    profile = tmp_path / "chromium"
    assert not database.exists() and not profile.exists()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    @contextmanager
    def open_browser(profile_dir=profile):
        options = {"viewport": {"width": 1440, "height": 900}, "reduced_motion": "reduce"}
        context = playwright_driver.chromium.launch_persistent_context(str(profile_dir), **options)
        try:
            yield context.pages[0]
        finally:
            context.close()

    with run_app(root, tmp_path, port, background_work=True) as site, open_browser() as page:
        requests = []
        sockets = []
        page.on("request", lambda request: requests.append((request.method, urlsplit(request.url).path)))
        page.on("websocket", lambda websocket: sockets.append(websocket.url))
        page.goto(site)
        expect(page.get_by_text("Watchlist empty.", exact=False)).to_be_visible()
        expect(page.get_by_text("Select or add an instrument.", exact=True)).to_be_visible()

        page.goto(site + "/superview")
        expect(page.get_by_role("heading", name="Choose a symbol to open SuperView")).to_be_visible()
        page.get_by_role("button", name="Search instruments", exact=True).click()
        dialog = page.get_by_role("dialog", name="Symbol search")
        expect(dialog).to_be_visible()
        expect(dialog.get_by_role("option")).to_have_count(0)
        page.keyboard.press("Escape")

        page.goto(site + "/backtesting")
        expect(page.get_by_role("heading", name="Choose an instrument to backtest")).to_be_visible()
        expect(page.get_by_role("button", name="Run Backtest")).to_be_disabled()
        page.get_by_role("button", name="Find an instrument").click()
        search = page.get_by_role("combobox", name="Instrument Search")
        expect(search).to_be_focused()
        expect(search).to_have_value("")

        page.goto(site + "/portfolio")
        expect(page.get_by_role("heading", name="Portfolio", exact=True)).to_be_visible()
        page.goto(site + "/news?news_scope=watchlist")
        expect(page.get_by_role("heading", name="News", exact=True)).to_be_visible()
        allowed = {
            "/api/watchlist", "/api/backtests/jobs", "/api/backtests/strategies",
            "/api/portfolio/snapshot", "/api/portfolio/transactions", "/api/news",
            "/api/indicator-preferences",
        }
        assert [(method, path) for method, path in requests
                if path.startswith("/api/") and (method != "GET" or path not in allowed)] == []
        assert sockets == []
        assert page.evaluate("indexedDB.databases()") == []
        stream = page.request.get(site + "/api/market/synchronization").json()["stream"]
        assert stream["subscriptions"] == stream["connections"] == 0
        with closing(sqlite3.connect(database)) as connection:
            for table in ("instruments", "watchlist", "holding_transactions", "analytics_jobs",
                          "market_bars", "quote_snapshots", "news_symbol_cache"):
                assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (0,), table

    # Keep the selection and database writes real, with external market
    # endpoints stubbed so persistence is independent of provider access.
    def stub_data(page):
        for path in ("market/**", "news/*?**", "analytics/**", "backtests/preflight"):
            page.route(f"**/api/{path}", lambda route: route.fulfill(status=503, json={"detail": "Offline test"}))

    with run_app(root, tmp_path, port, background_work=False) as site, open_browser() as page:
        stub_data(page)
        page.goto(site)
        page.get_by_role("button", name="Add Instrument").click()
        page.get_by_role("combobox", name="Instrument Search").fill("AAPL")
        page.get_by_role("option").filter(has_text="AAPL").first.click()
        expect(page.get_by_role("button", name="AAPL · NASDAQ", exact=True)).to_be_visible()
        expect(page.get_by_role("heading", name="Apple Inc.", exact=True)).to_be_visible()

        page.goto(site + "/superview")
        expect(page.get_by_role("heading", name="Choose a symbol to open SuperView")).to_be_visible()
        page.get_by_role("button", name="Search instruments", exact=True).click()
        page.get_by_role("combobox", name="Ticker or instrument name").fill("ETHUSDT")
        page.get_by_role("option").filter(has_text="ETHUSDT").first.click()
        expect(page.get_by_role("button", name="ETHUSDT", exact=True)).to_be_visible()
        expect(page.get_by_label("SuperView price and indicator chart")).to_be_attached()

        page.goto(site + "/backtesting")
        search = page.get_by_role("combobox", name="Instrument Search")
        search.fill("RELIANCE")
        page.get_by_role("option").filter(has_text="RELIANCE").first.click()
        expect(page.get_by_text("india:NSE:RELIANCE", exact=True)).to_be_visible()

        with open_browser(tmp_path / "new-profile") as other:
            stub_data(other)
            other.goto(site)
            expect(other.get_by_role("button", name="AAPL · NASDAQ", exact=True)).to_be_visible()
            expect(other.get_by_text("Select or add an instrument.", exact=True)).to_be_visible()
            other.goto(site + "/superview")
            expect(other.get_by_role("heading", name="Choose a symbol to open SuperView")).to_be_visible()
            other.evaluate("""sessionStorage.setItem('tradely:analytics-view:v1', JSON.stringify({
                instrumentId: 'global:NASDAQ:AAPL', interval: '1d', days: 3650
            }))""")
            other.goto(site)
            expect(other.get_by_role("button", name="AAPL · NASDAQ", exact=True)).to_have_attribute(
                "aria-current", "true",
            )
            assert other.evaluate("JSON.parse(localStorage.getItem('tradely:analytics-view:v1')).instrumentId") == (
                "global:NASDAQ:AAPL"
            )

    with run_app(root, tmp_path, port, background_work=False) as site, open_browser() as page:
        stub_data(page)
        page.goto(site + "/backtesting")
        expect(page.get_by_role("combobox", name="Instrument Search")).to_have_value("RELIANCE")
        page.goto(site + "/superview")
        expect(page.get_by_role("button", name="ETHUSDT", exact=True)).to_be_visible()
        page.goto(site)
        row = page.get_by_role("button", name="AAPL · NASDAQ", exact=True)
        expect(row).to_have_attribute("aria-current", "true")
        row.hover()
        page.get_by_role("button", name="Remove AAPL · NASDAQ", exact=True).click()
        expect(page.get_by_text("Watchlist empty.", exact=False)).to_be_visible()
        page.reload()
        expect(page.get_by_text("Watchlist empty.", exact=False)).to_be_visible()
        assert page.request.get(site + "/api/watchlist").json() == {"items": []}

    with run_app(root, tmp_path, port, background_work=True) as site:
        with urlopen(site + "/api/watchlist", timeout=5) as response:
            assert json.load(response) == {"items": []}
