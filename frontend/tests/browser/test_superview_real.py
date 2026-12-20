"""Opt-in browser verification using the running Tradely app and its real candle feed."""
import os
from pathlib import Path
from urllib.parse import quote, urlencode

import pytest
from playwright.sync_api import expect

REAL_URL = os.getenv("TRADELY_REAL_URL")
ARTIFACTS = os.getenv("TRADELY_REAL_ARTIFACTS")
ALGO = "crypto:BINANCE:ALGOUSDT"
FORMATS = ("msedge", "chrome", "firefox")


def route(instrument=ALGO, interval="1d"):
    return "/superview?" + urlencode({"instrument": instrument, "interval": interval})


@pytest.mark.skipif(not REAL_URL, reason="Requires a running Tradely app with the actual market data database")
@pytest.mark.parametrize("engine", FORMATS)
def test_real_algo_replay_and_indicator_editor(engine, playwright_browser):
    with playwright_browser(engine) as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def capture(name):
            if ARTIFACTS:
                folder = Path(ARTIFACTS)
                folder.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=folder / f"{engine}-{name}.png", animations="disabled")

        page.goto(REAL_URL + route(), wait_until="domcontentloaded")
        section = page.get_by_role("region", name="SuperView", exact=True)
        chart = section.get_by_label("SuperView price and indicator chart")
        replay_button = section.get_by_role("button", name="Replay", exact=True)
        ticker = section.get_by_role("button", name="ALGOUSDT", exact=True)
        expect(replay_button).to_be_enabled(timeout=45_000)
        expect(section.locator(".research-readout")).to_contain_text("C ", timeout=45_000)
        expect(ticker).to_have_text("ALGOUSDT")
        assert ticker.locator("svg").count() == 0
        assert ticker.get_attribute("data-tooltip") is None
        assert ticker.get_attribute("title") is None
        expect(section.get_by_role("button", name="Watchlist", exact=True)).to_have_count(0)
        assert section.locator(".research-toolbar [data-tooltip], .research-footer [data-tooltip]").count() == 0
        assert section.locator(".research-toolbar [title], .research-footer [title]").count() == 0
        capture("live")

        ticker.hover()
        ticker.focus()
        capture("symbol-focus-hover")
        ticker.click()
        symbol = page.get_by_role("dialog", name="Symbol search")
        expect(symbol.get_by_role("combobox")).to_be_focused()
        capture("symbol-search")
        symbol.get_by_role("combobox").press("Escape")

        section.get_by_role("button", name="Indicators", exact=True).click()
        settings = page.get_by_role("dialog", name="Indicators")
        expect(settings.get_by_role("button", name="SuperTrend Inputs")).to_be_visible()
        for group in ("General", "Real Time Internal Structure", "Real Time Swing Structure", "Order Blocks", "EQH/EQL",
                      "Fair Value Gaps", "Highs & Lows MTF", "Premium & Discount Zones", "SuperTrend Inputs", "SuperTrend Style"):
            settings.get_by_role("button", name=group, exact=True).click()
            expect(settings.get_by_role("group", name=group, exact=True)).to_be_visible()
        settings.get_by_role("button", name="SuperTrend Inputs").click()
        atr = settings.get_by_role("spinbutton", name="ATR Period")
        expect(atr).to_have_value("10")
        atr.fill("14")
        capture("indicator-settings")
        settings.get_by_role("button", name="Reset to Tradely Research").click()
        expect(atr).to_have_value("10")
        settings.get_by_role("button", name="Squeeze Momentum", exact=True).click()
        settings.get_by_role("button", name="Inputs", exact=True).click()
        expect(settings.get_by_role("spinbutton", name="BB Length")).to_have_value("20")
        settings.get_by_role("button", name="Compatibility", exact=True).click()
        settings.get_by_role("button", name="Original Pine defaults").click()
        expect(settings.get_by_role("combobox", name="BB Multiplier Formula")).to_have_text("Original script")
        capture("squeeze-selected")
        settings.get_by_role("button", name="Cancel", exact=True).click()

        replay_button.click()
        selecting = section.get_by_label("Select replay start")
        expect(selecting).to_be_visible()
        expect(selecting).to_contain_text("Select a closed candle")
        expect(selecting.get_by_role("button", name="Start by date")).to_have_count(0)
        expect(section.locator(".research-chart")).to_have_attribute("data-crosshair", "selection")
        capture("replay-start")
        bounds = chart.bounding_box()
        page.mouse.click(bounds["x"] + bounds["width"] * .7, bounds["y"] + 190)
        replay = section.get_by_label("Replay controls")
        expect(replay).to_be_visible()
        expect(section.locator(".research-chart")).to_have_attribute("data-crosshair", "default")
        cursor = replay.locator("output")
        before = cursor.inner_text()
        page.mouse.move(3, 3)
        readout = section.locator(".research-readout .num")
        price_before = readout.inner_text()
        replay.get_by_role("button", name="Next candle").click()
        expect(cursor).not_to_have_text(before)
        expect(readout).not_to_have_text(price_before)
        replay.get_by_role("button", name="Previous candle").click()
        expect(cursor).to_have_text(before)
        replay.get_by_role("combobox", name="Playback speed").click()
        capture("playback-speed")
        page.get_by_role("option", name="0.5×", exact=True).click()
        replay.get_by_role("button", name="Play", exact=True).click()
        expect(replay.get_by_role("button", name="Pause", exact=True)).to_be_visible()
        expect(cursor).not_to_have_text(before)
        capture("replay-playing")
        replay.get_by_role("button", name="Pause", exact=True).click()
        paused = cursor.inner_text()
        page.wait_for_timeout(2300)
        expect(cursor).to_have_text(paused)
        replay.get_by_role("button", name="Restart", exact=True).click()
        expect(cursor).to_have_text(before)
        replay.get_by_role("combobox", name="Playback speed").click()
        page.get_by_role("option", name="10\u00d7", exact=True).click()
        replay.get_by_role("button", name="Play", exact=True).click()
        expect(replay.get_by_text("End of data", exact=True)).to_be_visible(timeout=15_000)
        expect(replay.get_by_role("button", name="Play", exact=True)).to_be_disabled()
        capture("replay-disabled")
        replay.get_by_role("button", name="Exit replay", exact=True).click()
        expect(replay).to_have_count(0)

        replay_button.click()
        bounds = chart.bounding_box()
        page.mouse.click(bounds["x"] + bounds["width"] * .7, bounds["y"] + 190)
        expect(replay).to_be_visible()
        replay.get_by_role("button", name="Exit replay", exact=True).click()
        ticker.click()
        symbol = page.get_by_role("dialog", name="Symbol search")
        expect(symbol.get_by_text("Watchlist", exact=True)).to_be_visible()
        # Rows may contain the operator's private watchlist. Evidence stays local.
        capture("symbol-watchlist")
        symbol.get_by_role("combobox").press("Escape")
        page.set_viewport_size({"width": 390, "height": 844})
        expect(section.get_by_role("button", name="Open navigation")).to_be_visible()
        assert section.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
        capture("mobile")
        requests = []
        page.on("request", lambda request: requests.append(request.url) if "/api/market/candles?" in request.url else None)
        menu = section.get_by_role("button", name="Open navigation")
        menu.click()
        page.get_by_role("dialog", name="Navigation").get_by_role("link", name="News", exact=True).click()
        expect(page.get_by_role("heading", name="News", exact=True)).to_be_visible()
        page.get_by_role("button", name="Open navigation").click()
        page.get_by_role("dialog", name="Navigation").get_by_role("link", name="SuperView", exact=True).click()
        expect(section.locator(".research-readout")).to_contain_text("C ", timeout=30_000)
        expect(replay_button).to_be_enabled()
        assert not any("instrument_id=crypto%3ABINANCE%3AALGOUSDT" in url for url in requests), requests
        ticker.click()
        symbol.get_by_role("combobox").fill("BTCUSDT")
        symbol.get_by_role("option").filter(has_text="BTCUSDT").first.click()
        page.wait_for_url("**/superview?**BTCUSDT**")
        expect(section.get_by_role("button", name="BTCUSDT", exact=True)).to_be_visible()
        assert not errors, errors

        if engine == "msedge":
            for instrument, interval in (("crypto:BINANCE:BTCUSDT", "2h"), ("crypto:BINANCE:ETHUSDT", "4h"),
                                         ("india:NSE:RELIANCE", "1h"), ("global:NASDAQ:AAPL", "1d")):
                page.goto(REAL_URL + route(instrument, interval), wait_until="domcontentloaded")
                expect(replay_button).to_be_enabled(timeout=70_000)
                expect(section.locator(".research-readout")).to_contain_text("C ", timeout=85_000)
                replay_button.click()
                expect(selecting).to_be_visible()
                bounds = chart.bounding_box()
                page.mouse.click(bounds["x"] + bounds["width"] * .68, bounds["y"] + 180)
                expect(replay).to_be_visible()
                replay.get_by_role("button", name="Next candle").click()
                replay.get_by_role("button", name="Exit replay", exact=True).click()
                print("Real replay", instrument, interval)

@pytest.mark.skipif(not REAL_URL, reason="Requires a running Tradely app with the actual market data database")
def test_real_algo_indexeddb_close_timestamp_migration(playwright_browser):
    with playwright_browser("msedge") as browser:
        page = browser.new_page()
        requested = page.request.get(REAL_URL + "/api/analytics/on-demand/" + quote(ALGO, safe="") + "/1d")
        assert requested.ok
        snapshot = requested.json()
        # Exercise an older cache schema using the same provider observations, price basis and fingerprint.
        for candle in snapshot["analysis"]["candles"]:
            candle.pop("expected_close_at", None)
        page.goto(REAL_URL + "/__tradely/launcher")
        page.evaluate("""snapshot => new Promise((resolve, reject) => {
          const request = indexedDB.open('tradely-prepared-analytics', 4);
          request.onupgradeneeded = () => {
            const db = request.result;
            db.createObjectStore('snapshots', {keyPath: ['instrumentId', 'interval']});
            db.createObjectStore('snapshotAccess', {keyPath: ['instrumentId', 'interval']}).createIndex('accessed', 'accessed');
          };
          request.onerror = () => reject(request.error);
          request.onsuccess = () => {
            const db = request.result;
            const tx = db.transaction('snapshots', 'readwrite');
            tx.objectStore('snapshots').put({instrumentId: snapshot.provenance.instrument_id, interval: '1d',
              fingerprint: snapshot.fingerprint, schemaVersion: snapshot.schema_version,
              syncedAt: new Date().toISOString(), payload: snapshot});
            tx.oncomplete = () => { db.close(); resolve(); };
            tx.onerror = () => reject(tx.error);
          };
        })""", snapshot)
        page.add_init_script("""(() => {
          const nativeFetch = window.fetch;
          const gate = new Promise(resolve => { window.releaseReplayMetadata = resolve; });
          window.fetch = async (...args) => {
            const url = new URL(String(args[0]), location.origin);
            if (url.pathname === '/api/market/candles' && url.searchParams.get('instrument_id') === 'crypto:BINANCE:ALGOUSDT') {
              window.replayMetadataRequested = true;
              await gate;
            }
            return nativeFetch(...args);
          };
        })()""")
        page.goto(REAL_URL + route(), wait_until="domcontentloaded")
        section = page.get_by_role("region", name="SuperView", exact=True)
        expect(section.locator(".research-readout")).to_contain_text("C ", timeout=15_000)
        expect(section.get_by_role("button", name="Replay", exact=True)).to_be_disabled()
        expect(section.get_by_text("Preparing replay history…", exact=True)).to_be_visible()
        # Playwright's string predicate can invoke eval under the production CSP.
        assert page.evaluate("""async () => {
          const deadline = performance.now() + 30000;
          while (!window.replayMetadataRequested && performance.now() < deadline) {
            await new Promise(resolve => setTimeout(resolve, 50));
          }
          return window.replayMetadataRequested === true;
        }""")
        page.evaluate("window.releaseReplayMetadata()")
        expect(section.get_by_role("button", name="Replay", exact=True)).to_be_enabled(timeout=30_000)
        metadata = page.evaluate("""async ([id, fingerprint]) => {
          const began = Date.now();
          while (Date.now() - began < 15000) {
            const record = await new Promise(resolve => {
              const open = indexedDB.open('tradely-prepared-analytics', 4);
              open.onsuccess = () => {
                const db = open.result;
                const get = db.transaction('snapshots').objectStore('snapshots').get([id, '1d']);
                get.onsuccess = () => {
                  const row = get.result;
                  db.close();
                  resolve({same: row?.fingerprint === fingerprint,
                    candles: row?.payload.analysis.candles.length,
                    withClose: row?.payload.analysis.candles.filter(candle => candle.expected_close_at).length});
                };
              };
            });
            if (record.same && record.withClose === record.candles) return record;
            await new Promise(resolve => setTimeout(resolve, 150));
          }
          return null;
        }""", [ALGO, snapshot["fingerprint"]])
        assert metadata and metadata["candles"] == len(snapshot["analysis"]["candles"])
        section.get_by_role("button", name="Replay", exact=True).click()
        expect(section.get_by_label("Select replay start")).to_be_visible()
        print("Real ALGOUSDT cache upgraded in IndexedDB:", len(snapshot["analysis"]["candles"]), "candles")
