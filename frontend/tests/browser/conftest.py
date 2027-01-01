"""Browser fixtures run FastAPI on loopback with a disposable SQLite database."""
import os
import socket
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import uvicorn
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="session")
def write_window():
    return {"offset": 0}


@pytest.fixture(autouse=True)
def independent_write_window(write_window):
    # Each browser case starts in its own rate-limit window even though FastAPI and SQLite are shared.
    write_window["offset"] += 61


@pytest.fixture(scope="session")
def site(tmp_path_factory, write_window):
    dist = Path(os.environ.get("TRADELY_TEST_FRONTEND_DIST", str(ROOT / "frontend/dist"))).resolve()
    if not (dist / "index.html").exists():
        pytest.fail("Build the frontend before running browser tests")
    folder = tmp_path_factory.mktemp("tradely-browser")
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(ROOT / "backend"))
        for key, value in {
            "DATABASE_PATH": str(folder / "browser.sqlite3"), "BACKUP_ENABLED": "true",
            "BACKUP_GIT_DIR": str(folder / "portable"), "BACKUP_LOCAL_DIR": str(folder / "local"),
            "BACKUP_ON_STARTUP": "false", "BACKUP_ON_SHUTDOWN": "false",
            "NEWS_GOOGLE_ENABLED": "false", "NEWS_GDELT_ENABLED": "false", "NEWS_OFFICIAL_ENABLED": "false",
            "MARKET_DISCOVERY_ENABLED": "false", "MARKET_STREAM_ENABLED": "false",
        }.items():
            patch.setenv(key, value)

        from app import main
        from app.core.local_access import LocalAccessMiddleware

        patch.setattr(main, "FRONTEND_DIST", dist)
        app = main.create_http_app()
        original = main.app
        for name in ("db", "backup_manager", "market_service", "analytics_precompute", "news_service",
                     "market_stream", "quote_service", "price_ranges", "instrument_resolver", "binance_futures"):
            setattr(app.state, name, getattr(original.state, name))

        access = next(middleware for middleware in app.user_middleware if middleware.cls is LocalAccessMiddleware)
        patch.setitem(access.kwargs, "monotonic", lambda: time.monotonic() + write_window["offset"])
        assert Path(app.state.db.file_path).resolve() == (folder / "browser.sqlite3").resolve()
        market = app.state.market_service

        def candles(symbol, **kwargs):
            n = 320
            freq = {"1m": "min", "3m": "3min", "5m": "5min", "15m": "15min", "30m": "30min",
                    "1h": "h", "2h": "2h", "4h": "4h", "1wk": "7D", "1mo": "30D"}.get(kwargs.get("interval"), "D")
            index = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor(freq) - pd.tseries.frequencies.to_offset(freq),
                                  periods=n, freq=freq)
            if kwargs.get("repair_history") and symbol == "ETHUSDT":
                from app.research.jobs import check_cancelled

                for _ in range(50):
                    time.sleep(0.05)
                    check_cancelled()
            if kwargs.get("repair_history") and kwargs.get("market") != "crypto":
                from app.research.coverage import windows

                now = pd.Timestamp.now(tz="UTC")
                n = 360
                bars = windows(kwargs["market"], kwargs["exchange"], kwargs["interval"], now - pd.Timedelta(600, unit="D"), now)
                index = bars.index[bars.closed <= now][-n:]
            price = 100 + np.arange(n) * 0.1 + np.sin(np.arange(n))
            frame = pd.DataFrame({"open": price, "high": price + 2, "low": price - 2,
                                  "close": price + 1, "volume": 2000.0}, index=index)
            if kwargs.get("repair_history") and symbol == "SOLUSDT":
                step = np.arange(n) % 96
                price = 100 + step * .5 - 40 * (step >= 48)
                frame[["open", "high", "low", "close"]] = np.column_stack((price, price + .3, price - .3, price))
            key = market.key(symbol, kwargs["market"], kwargs["exchange"], kwargs["interval"],
                             adjustment_mode=kwargs.get("adjustment_mode"))
            identity = market.dataset_identity(key)
            frame.attrs.update(identity, data_revision=identity["dataset_revision"])
            frame.attrs.update(is_adjusted=True, adjustment_status="adjusted", last_bar_confirmed=True)
            return frame, "browser-test-fixture"

        def quote(instrument):
            seconds = int(datetime.now(UTC).timestamp()) - 1
            return {"price": 100, "previous_close": 95, "quote_time": datetime.fromtimestamp(seconds, UTC).isoformat(),
                    "delay_seconds": 0, "delay_status": "exchange_timestamp", "quote_type": "real_time",
                    "currency": instrument["currency"]}

        patch.setattr(market, "candles", candles)
        patch.setattr(market, "quote", quote)
        patch.setattr(market.binance, "rolling_ticker", lambda symbol: {
            "symbol": symbol, "closeTime": int(time.time() * 1000), "openPrice": "99",
            "highPrice": "111", "lowPrice": "90", "priceChangePercent": "1.0101",
            "volume": "2000", "quoteVolume": "198000",
        })
        patch.setattr(market, "symbol_info", lambda *args: {"filters": [
            {"filterType": "LOT_SIZE", "stepSize": "0.000001", "minQty": "0.000001", "maxQty": "100000"},
            {"filterType": "NOTIONAL", "minNotional": "1"},
        ]})
        patch.setattr(market, "price_metadata", lambda *args, **kwargs: {})
        provider = app.state.news_service.provider
        patch.setattr(provider, "get_symbol_articles", lambda *args: [])
        patch.setattr(provider, "search_instruments", lambda *args: [])
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(app, log_level="error", timeout_graceful_shutdown=3))
            thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()
            try:
                deadline = time.monotonic() + 30
                while not server.started:
                    if not thread.is_alive() or time.monotonic() > deadline:
                        pytest.fail("Disposable backend failed to start")
                    time.sleep(0.05)
                yield f"http://127.0.0.1:{port}"
            finally:
                server.should_exit = True
                thread.join(timeout=12)


@pytest.fixture(scope="session")
def playwright_driver():
    with sync_playwright() as driver:
        yield driver


@pytest.fixture(scope="session")
def playwright_browser(playwright_driver):
    @contextmanager
    def launch(channel=None):
        instance = (playwright_driver.firefox.launch() if channel == "firefox"
                    else playwright_driver.chromium.launch(channel=channel))
        try:
            yield instance
        finally:
            instance.close()

    return launch


@pytest.fixture(scope="session")
def browser(playwright_browser):
    with playwright_browser(os.getenv("TRADELY_TEST_BROWSER_CHANNEL") or None) as instance:
        yield instance


@pytest.fixture
def page(browser):
    options = {"viewport": {"width": 1280, "height": 850}, "reduced_motion": "reduce"}
    if recording := os.getenv("TRADELY_BROWSER_RECORD_DIR"):
        options["record_video_dir"] = recording
    context = browser.new_context(**options)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    yield page
    video = page.video
    title = page.url
    context.close()
    if recording and video and os.getenv("PYTEST_CURRENT_TEST"):
        name = os.environ["PYTEST_CURRENT_TEST"].split("::")[-1].split(" ", 1)[0]
        if name and "/analysis" in title:
            video.save_as(Path(recording) / f"{name}.webm")
    assert not errors


@pytest.fixture
def select_backtest_instrument(page):
    def select(symbol):
        search = page.locator("form").get_by_role("combobox", name="Instrument Search")
        search.fill(symbol)
        page.locator('[role="option"]').filter(has_text=symbol).first.wait_for()
        search.press("Enter")
        # Wait for resolution, not just for the typed draft to match the ticker.
        page.wait_for_function("""symbol =>
          JSON.parse(localStorage.getItem('tradely.backtest.configuration'))?.instrument?.symbol === symbol
          && document.querySelector('#backtest-instrument')?.getAttribute('aria-expanded') === 'false'
        """, arg=symbol)

    return select
