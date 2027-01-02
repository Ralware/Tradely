# Smart Screener reliability audit

2 January 2027 · Market crypto · 1D · Confirmed · Bullish FVG within 5 candles

## Outcome

The reproduction returned the same four matches and the same 16 errors. All 71 candle requests succeeded with HTTP 200. The original 71 scanned label counted attempts. Only 55 listings had usable results (77.46%). After the fix 68 were fully evaluated (95.77%), four matched, 64 did not match, three were skipped as unsupported and there were zero partial, failed or cancelled listings. All 71 were attempted. Three unavailable conditions overlap with the three skipped instruments.

The catalogue contained 71 distinct canonical Binance Spot crypto IDs, with no duplicate, wrong-market, malformed or mismatched provider symbols. All were locally listed. A batch exchangeInfo check returned 68 TRADING and three BREAK. The latter are unavailable today. That status alone does not establish permanent delisting. No pair was hidden. There was no 429, timeout, short listing history, indicator exception or filter exception in this reproduction.

## Failure ledger

Every row below is BINANCE 1D, HTTP 200, zero retries, with the exact pre-fix error message before the 1D suffix. The worker duration includes queue time. The full request was the 3,650-day SuperView window. Eight confirmed bars are the minimum for a negative within-five finding, including age zero and the two prior candles. A native active formation itself proves a positive even if the listing is newer. The engine uses all available history for its cumulative threshold.

| Instrument | Stage | Original exception | Category before | Bars / minimum | ms | Recovery |
|---|---|---|---|---:|---:|---|
| ADABTC | History validation | Gap in candle history | MISSING_CANDLES | 3320 / 8 | 1702.3 | Verified interruption |
| BNBBTC | History validation | Gap in candle history | MISSING_CANDLES | 3459 / 8 | 516.4 | Verified interruption |
| BNBETH | History validation | Gap in candle history | MISSING_CANDLES | 3433 / 8 | 603.3 | Verified interruption |
| BNBUSDT | History validation | Gap in candle history | MISSING_CANDLES | 3344 / 8 | 841.8 | Verified interruption |
| BTCUSDT | History validation | Gap in candle history | MISSING_CANDLES | 3425 / 8 | 572.6 | Verified interruption |
| BTCUSDC | History validation | Incomplete history | MISSING_CANDLES | 2777 / 8 | 1017.1 | Verified interruption |
| EOSUSDT | Freshness | Stale data | STALE_DATA | 2556 / 8 | 398.5 | BREAK, no retry |
| ETHBTC | History validation | Gap in candle history | MISSING_CANDLES | 3459 / 8 | 768.3 | Verified interruption |
| ETHUSDT | History validation | Gap in candle history | MISSING_CANDLES | 3425 / 8 | 244.9 | Verified interruption |
| ETHUSDC | History validation | Incomplete history | MISSING_CANDLES | 2777 / 8 | 544.9 | Verified interruption |
| LINKETH | History validation | Gap in candle history | MISSING_CANDLES | 3383 / 8 | 656.5 | Verified interruption |
| LTCUSDT | History validation | Gap in candle history | MISSING_CANDLES | 3307 / 8 | 459.4 | Verified interruption |
| MKRUSDT | Freshness | Stale data | STALE_DATA | 1881 / 8 | 464.1 | BREAK, no retry |
| NEOUSDT | History validation | Gap in candle history | MISSING_CANDLES | 3330 / 8 | 691.9 | Verified interruption |
| TONUSDT | Freshness | Stale data | STALE_DATA | 692 / 8 | 521.6 | BREAK, no retry |
| XRPBTC | History validation | Gap in candle history | MISSING_CANDLES | 3348 / 8 | 608.0 | Verified interruption |

* Eleven adjacent 8–9 February 2018 UTC daily labels failed a strict equality check between the previous close and next open. The provider recorded an early shutdown close around 00:28:14–16 UTC on 8 February. The existing Binance session calendar knows this interruption. These series have no missing daily label.
* BTCUSDC and ETHUSDC each reported 163 absent labels. Their 29 September 2022 candle closed at 03:00 UTC. The next daily bucket is 12 March 2023. Verified adjacent klines agree with the [Binance removal notice](https://www.binance.com/en/support/announcement/detail/e62f703604a94538a1f1bc803b2d579f) and [reopening notice](https://www.binance.com/en/support/announcement/detail/0f1a3f8a7af640b6bd296752ec3d0ada). The calendar check requires the exact pair, interval, adjacent bucket labels and recorded close. Only those certified slots are offset against provider quality counts. Additional gaps still fail. No prices were interpolated or timestamps moved.
* EOSUSDT, MKRUSDT and TONUSDT last opened daily buckets on 26 May 2025, 15 September 2025 and 30 June 2026 respectively, all closing at 03:00 UTC. Their current classification is UNSUPPORTED_INSTRUMENT. Retry is disabled for BREAK. A later refresh can recheck provider state. Historical scans still evaluate the requested period.

## Direct SuperView check

For each instrument a separate chart study was created using the saved settings and the captured OHLCV. The same formation ID, direction, bounds and confirmation were present in native activeZones and the two chart box drawings. There were no invalidations through the cutoff. Formation opened 31 December 2026 at 00:00 UTC, confirmed 1 January 2027 at 00:00 UTC. The latest confirmed candle opened 1 January and closed 2 January at 00:00 UTC. The confirmed data timestamp is this close. Developing rows use the forming open. Processing time is recorded separately.

| Symbol | First daily open | Bars | Latest index − formation index | Active lower–upper |
|---|---|---:|---|---|
| DASHUSDT | 2019-03-28 | 2,837 | 2,836 − 2,835 = 1 | 29.87–33.28 |
| NEARUSDT | 2020-10-14 | 2,271 | 2,270 − 2,269 = 1 | 2.314–2.478 |
| XTZUSDT | 2019-09-24 | 2,657 | 2,656 − 2,655 = 1 | 0.1828–0.1876 |
| ZECUSDT | 2019-03-21 | 2,844 | 2,843 − 2,842 = 1 | 891.9–965.6 |

Saved inputs included chart-timeframe gaps with automatic threshold, swing length 50, internal confluence off, ATR order-block filter, high/low mitigation, equal-level confirmation 3 with threshold 0.1 and corrected Squeeze BB 20/2, KC 20/1.5 with true range. Neither the formulas nor the thresholds were adjusted.

## Timing and network

Production Chromium, local FastAPI and persisted market history, with the post-fix runs on a private SQLite backup. Cold client means a new worker and empty browser caches. The first run also started a new server. No production database was cleared. HTTP counts below cover scan candle and dataset endpoints, excluding catalogue and page startup. They are browser-to-Tradely counts, not an upstream exchange request trace.

| Run | Worker wall time | Browser action through render wait | HTTP requests |
|---|---:|---:|---:|
| Reported incident | 46.680 s | unknown | unknown |
| Before, new client | 16.725 s | 16.944 s | 71 full |
| Before, immediate repeat | 15.096 s | 15.427 s | 71 identity checks |
| After, first server and client | 22.043 s | 22.719 s | 71 full |
| After, new client on primed service | 16.415 s | 16.970 s | 71 full |
| After, immediate repeat | 0.051 s | 0.149 s | 0 |
| After, forced refresh | 15.106 s | 15.220 s | 71 deltas, zero changed bars |

The original incident had no retained per-request trace. The failures reproduced, but the 46.68 s duration did not. On the original build concurrent HTTP durations summed to 36.86 s cold and 3.44 s warm. A separate Node profile of the original 55 usable series (121,412 bars) spent 1,095 ms validating, 9,214 ms in studies and analytics, 4.67 ms filtering and 29.38 ms cloning. It materialized 1,805,898 events. Retaining all those old calculators for profiling took about 1 GB of JS heap. Pacing every lookup at 200 ms imposed about 14 seconds even on local reuse. The old 45,000-bar cache also churned. The cold path remains dominated by paced retrieval. The new repeat used 71 candle-cache hits and 68 snapshot hits. An immediate repeat on the fresh server took 66.7 ms worker time.

| Post-fix measurement in ms | New client, primed server | Immediate repeat |
|---|---:|---:|
| Aggregate retrieval | 15,111.6 | 0 |
| Cache lookup | 1.9 | 0.9 |
| Aggregate provider queue wait | 28,400.9 | 0 |
| History validation | 909.8 | 0.2 |
| Indicators and derived indexing | 4,303.3 | 12.5 |
| Filter evaluation | 3.6 | 0.8 |
| Detail preparation | 36.9 | 21.4 |
| Worker postMessage serialization | 12.0 | 8.1 |
| Completion message through two animation frames | 11.8 | 22.4 |

Lane times overlap and cannot be summed as wall time. The two-frame measurement includes scheduling and is a UI completion proxy. Rows render progressively throughout. The browser action includes Playwright waits. These are measured runs, not a latency guarantee.

## Changes and safeguards

* The paginated catalogue retains unavailable entries. Listing identity, market, provider symbol, capabilities, OHLCV, chronology, price basis, freshness and supported intervals are checked separately. Errors carry listing, frame, optional rule, stage, category, sanitized message, counts, HTTP status when present, retry count and time. A shared worker processes three lanes. One rule or timeframe can fail without discarding the others. AND, OR and NOT preserve unknown readings.
* A filter reuses a snapshot across ordinary rule edits. Full native history is retained. Only unrequested derived interaction histories are bounded to recent detail entries. Requesting those interactions rebuilds their index using the shared native outputs. The chart and screener use the same study factory and incremental prefix checks. Changed data can rebuild derived analytics. Corrected prefixes invalidate study state.
* The history planner starts with SuperView defaults and extends for lookback and higher-timeframe inputs. Readiness uses configured swing length, internal pivots, ATR 200 where applicable, equal-level confirmation, Squeeze lengths, momentum regression, event lookback and native source completion. Cumulative volatility and FVG thresholds run from the same first bar. Confirmed replay checks the original window, basis and timestamps. A missing measurement is distinct from a negative. Forming data can change.
* Spacing is 200 ms for Binance and 500 ms for Yahoo. Local cache hits bypass the provider queue. A request times out at 30 s. Transient failures receive at most two exponential retries with jitter and a shared Retry-After cooldown. Truncated responses request a full window. Revision deltas are verified against policy, basis, revision and range, with full fallback. Force refresh bypasses the 60-second local reuse window. Cache corrections within that interval may require Refresh.
* The worker is reused when idle. Cancellation terminates active work and invalidates stale replies. Already accepted server work can finish. Live cycles are scheduled after completion. Unknown rows do not overwrite the last valid alert state. Retry replaces only recoverable instrument/frame combinations. Permanent errors remain inspectable. Diagnostics expose category, venue and frame filters, copy, JSON export and chart links.

## Verification and files

The production build and ESLint passed. Vitest passed 295 tests in 49 files. Backend pytest passed 705 with 91 warnings and 85.97% coverage. Browser pytest passed 151 with 10 skipped and six warnings. The screener browser journeys also passed separately. These are suite results from the audit, before subsequent theme work.

| Area | Files |
|---|---|
| Backend | backend/app/api/market_data.py, backend/app/api/screener.py, backend/app/core/binance_sessions.py, backend/app/core/candle_repository.py, backend/app/providers/binance.py, backend/app/services/market.py |
| Chart integration under frontend/src | indicators/prepareStudies.ts, indicators/smc.ts, pages/SuperViewPage.tsx, pages/ScreenerPage.tsx |
| Screener under frontend/src/screener | Coverage.tsx, Results.tsx, diagnostics.ts, registry.ts, retrieval.ts, scan.ts, snapshot.ts, useScan.ts, worker.ts |
| Shared client under frontend/src | services/api.ts, services/marketService.ts, styles/screener.css, types/api.ts |
| Tests | backend/tests/test_screener.py, frontend/src/screener/parity.test.ts, frontend/src/screener/reliability.test.ts, frontend/tests/browser/test_screener.py |
| Documentation | docs/smart-screener.md, docs/screener-verification.md, docs/screener-matrix.md, docs/screener-reliability-audit.md |

Local screenshots are in .screenshots/screener-audit/market.png (market data) and diagnostics-retry.png (controlled stale-response fixture). The guide documents window and memory ceilings. Large universes can evict entries. A provider window or unavailable historical period can still prevent evaluation. Unknown outages are never automatically certified. The revised backend and frontend must run together to recognize the session metadata.