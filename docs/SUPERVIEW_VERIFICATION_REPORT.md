# SuperView verification report

## Implementation

SuperView adds a lazy, chart-first workspace at `/superview`. It shares Tradely’s canonical symbol resolution, watchlist, candle cache, polling controller and price-marker implementation. The renderer receives a distinct completed-bar source in replay. Market responses carry the close times already stored by the candle repository.

| Area | Changed source |
| --- | --- |
| Workspace, navigation and search | `App.tsx`, `SuperViewPage.tsx`, `AppShell.tsx`, `Sidebar.tsx`, `WorkspaceHeader.tsx`, `workspaces.ts`, `WatchlistPage.tsx`, `WatchlistTable.tsx`, `SelectedInstrumentContext.tsx`, `SymbolSelector.tsx`, `InstrumentSearch.tsx`, `instrumentService.ts`, `recentSymbols.ts`, `navigation.ts`, workspace styles and route manifest |
| Charting and live data | `ResearchChart.tsx`, `PriceChart.tsx`, `CurrentPriceMarker.ts`, `CandleCountdown.tsx`, `chartSeriesSync.ts`, `liveCandleUtils.ts`, `AnalysisWorkspace.tsx`, `useChartCandles.ts`, `candlePolling.ts`, `liveCandleSubscription.ts`, `marketService.ts`, `datasetIdentity.ts`, `useQuotes.ts`, `ResearchWatchlist.tsx`, `superViewStore.ts`, API types |
| Indicators and preferences | `smc.ts`, `supertrend.ts`, `squeezeMomentum.ts`, `periods.ts`, `ohlc.ts`, `researchRegistry.ts`, `researchPrimitives.ts`, `preferences.ts`, `useResearchIndicators.ts`, `ResearchIndicatorSettings.tsx`, shared setting controls |
| Replay, persistence and API | `replayEngine.ts`, `backend/app/services/chart_indicators.py`, `backend/app/api/routes.py`, `backend/app/core/candle_repository.py`, `backend/app/services/market.py` |
| Verification | `researchIndicators.test.ts`, `replayEngine.test.ts`, `CurrentPriceMarker.test.ts`, `test_superview.py`, selected existing browser and backend cases, checked-in Vite build, and the reports and screenshots linked here |

## Numerical verification

The references were the two user-supplied Pine files. Tests use hand-derived results and independent prefix runs. TradingView reference exports were unavailable.

| Area | Verified behavior |
| --- | --- |
| SMC | Gap price bounds, mitigation, confirmed aggregate timing, missing constituent bars, structural event categories, current-prefix and backward behavior, and previous-period levels. |
| SuperTrend | True Range sequence `2, 2, 2, 6, 8`. Wilder ATR `—, 2, 2, 4, 6`. SMA ATR `—, —, 2, 4, 7`. Exact recursive bands and two direction reversals match the independent fixture. Confirmed and provisional higher-frame observations are tested separately. |
| Squeeze Momentum | BB `[8, 16]` versus `[9, 15]` in the original compatibility case. KC `[9, 15]`. Strict squeeze equality, OLS endpoint and the unchanged momentum sequence are tested. |
| Replay and countdown | Seeded future-suffix mutations yield identical outputs at the same cursor for all three calculators. Tests cover frozen data, missing and shortened close times, replay cursor and timeframe boundaries, backward steps, intrabar colors, synchronized timing and cleanup. |

See [indicator mathematics and compatibility](SUPERVIEW_INDICATORS.md) and the [replay causality audit](REPLAY_CAUSALITY_AUDIT.md) for deliberate Pine differences and availability rules.

## Automated checks and performance

- Frontend type check and Vite production build passed. Vitest passed 190 tests.
- The full backend suite passed 379 tests. The market and cache subset covers authoritative close serialization and the replay query’s historical end bound.
- The production-bundle Edge suite passed 59 tests with one opt-in visual capture skipped. A separate Edge case passed after that run and covered native pane dragging, indicator setting persistence, and fullscreen entry and exit. The three SuperView cases in the full run covered replay start and timeframe changes, polling isolation, keyboard and symbol dialog behavior, focus and mobile layout, and an intrabar marker transition. The initial browser pass caught an Analytics width overflow during resize and a replay route transition race. Both are covered by the passing checks.
- In Edge with a deterministic 10,000-bar feed, cold chart presentation took 1,096 ms and returning through the warm candle cache took 379 ms with no extra full-history request. At 10×, 121 replay steps took 12,238 ms. CDP reported 19.1 MiB after collection at the live baseline, 48.7 MiB before collection at the end of playback, and 21.7 MiB retained afterward. These are observed fixture timings from one machine.
- A calculation-only run with 10,000 input bars measured 66.50 ms to initialize the three calculators on 9,800 revealed candles, 1,863.80 ms total for 200 further cursor advances, and 34.24 ms to rewind to 4,501 bars. That run measured application calculations and prefix allocation. It did not include chart painting or establish a frame-rate target.

## Screenshots

The desktop captures are from Edge at 1480 × 930. The mobile capture is 390 × 844. They show 4,386 real Binance Spot BTCUSDT 2-hour candles from Tradely’s local market feed. The screenshot browser used a public example watchlist. The blue and white marker captures use two different completed historical candles.

- [Live](engineering/superview/live.png)
- [Replay](engineering/superview/replay.png)
- [Indicator settings](engineering/superview/indicator-settings.png)
- [Symbol search](engineering/superview/symbol-search.png)
- [Watchlist overlay](engineering/superview/watchlist.png)
- [Focus mode](engineering/superview/focus.png)
- [Bullish marker](engineering/superview/bullish-marker.png) and [bearish marker](engineering/superview/bearish-marker.png)
- [Mobile](engineering/superview/mobile.png)

## Known limitations

- The native price-axis API supports one text line. The countdown is a chart-rendered block adjacent to the axis price instead of a stacked native label.
- Provider history availability and the presence of authoritative close timestamps limit replay. Wider history can require another browser payload. Split-session venues do not support custom intraday aggregation in the indicators. For equity periods whose exact aggregate close cannot be inferred from the active lower-timeframe observations, publication waits for a later boundary.
- Historical provider publication delays and superseded versions are outside the completed-bar research model. The app freezes the dataset revision it has resolved for each visited timeframe.
- An extended-memory soak and the full matrix of exchanges, browsers, and TradingView exports were unavailable. Published indicator source terms are documented in the [attribution and licensing notes](SUPERVIEW_INDICATORS.md#attribution-and-distribution).
