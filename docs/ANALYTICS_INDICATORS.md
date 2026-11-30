# Analytics indicator integration

## Using MLMA and SMC

Analytics keeps the order **SMC, MLMA, SMA, EMA, Bollinger, RSI, MACD**. The SMC and MLMA names toggle drawings. Their adjacent gears open settings while either indicator is hidden. Apply stores edited values, Cancel discards the draft, and Reset to Defaults resets that indicator's draft. A reset preserves its current visibility. On a fresh SQLite configuration, SMC and MLMA are enabled and the other five toolbar indicators are disabled.

Schema 13 adds the optional portable-backup table `indicator_preferences`. SQLite owns the global MLMA, SMC, and existing toolbar preferences. The first Analytics visit can import the existing browser-session toolbar choices if another client has not already initialized them. Writes merge one indicator's changed keys in an immediate transaction. Invalid payloads leave saved settings intact. Incomplete saved records merge with defaults. Settings persist across instrument and timeframe changes, and across SQLite reopen and portable restore.

## Source adaptations

**MLMA.** NumPy constructs the RBF training kernel, adds sigma squared to its diagonal, computes the symmetric pseudoinverse, and multiplies by the requested testing row. Only that row is computed because the other rows do not affect the output. A bounded server cache reuses rows by Window, Forecast, and Sigma. The chart uses chronological source values, the original strict warm-up guard, the rolling mean and absolute error, and the persistent trend conditions. Confirmed output is reused when the forming candle changes. The chart draws the trend-colored average, gradient fills, optional boundary lines, and transition circles.

**SMC.** The bar-by-bar engine maintains independent swing, internal, and equal-level leg state. It tracks BOS and CHoCH, swings, strong and weak extremes, ATR-filtered or cumulative-range order blocks, mitigation, equal levels, fair value gaps, previous-period levels, zones, and the original event types. It keeps the unusual source confluence comparison. Internal candle coloring is taken before the current structure update. The engine checkpoints a temporary forming candle and restores the confirmed state after producing the provisional drawings. Corrections to earlier candles cause replay. Alert events are computed locally and include a confirmation flag.

The two overlays attach as a Lightweight Charts primitive. They use the existing time and price scales and stay on the existing candle pane. SMC drawing counts are capped at 500 each for lines, boxes, and labels. The existing chart reconciler remains responsible for candle finality and correction ordering. Hiding the indicator clears its drawings and its candle coloring while preserving settings.

## Compatibility and limits

- MLMA Window is capped at 300 and must be at least 1. Forecast is bounded from −299 to 300 and Window plus Forecast must be positive. The original 0.01 Sigma default and 0.1 step are retained. Color transparency is stored to the nearest 8-bit alpha value.
- SMC retains the source defaults and exposes its input groups. Swing and equal-level lookbacks are capped at 500 and the FVG extension is capped at 100 to bound local work.
- Higher-timeframe FVGs use the available chart candles and can appear provisionally while the period forms. A confirmed event waits for the next period boundary. This deliberately differs from the supplied script's unshifted higher-timeframe high and low with `lookahead_on`, which can use future data on historical candles. Lower-timeframe reconstruction and timeframe pairs that would require splitting chart candles display an unavailable message. Aggregation uses UTC crypto periods and regular US or Indian cash-session conventions. Custom exchange schedules, truncated histories, and independently supplied higher-timeframe datasets can produce differences from TradingView.
- No TradingView export with matched candles and settings was supplied. Mathematical fixtures check individual formulas and state transitions. They do not establish pixel or bar-for-bar parity with TradingView. Source alert events remain internal. TradingView alert subscriptions and delivery are outside this integration.
- Neither the application process restart sequence in Playwright nor long-duration, high-load chart rendering was measured. The browser test covers reload, navigation, chart selections, and toggles. The backend test independently reopens SQLite and restores the configuration into a fresh database.

## Measurements

Local Windows run on an Intel Core i7-1185G7, using 10,000 deterministic synthetic one-minute candles. The MLMA replay used a fixed fixture vector of the production Window length. NumPy kernel timing is measured separately. Forming updates are medians of 20 replacements in one Node process. Measurements exclude browser paint, provider latency, memory profiling, and instrument switching.

| Calculation | Initial | Cached forming update |
| --- | ---: | ---: |
| MLMA | 7.57 ms | 0.25 ms |
| SMC | 20.89 ms | 1.48 ms |

The cold NumPy weight calls measured 2.20 ms at Window 100, 2.81 ms at 150, and 16.06 ms at 300. Their response bodies before compression were 2,257, 3,394, and 6,846 bytes. The SMC fixture produced 496 drawing descriptors. Higher-timeframe aggregation and many simultaneously active gap features were outside this benchmark.

## Files and verification

- Added `backend/app/services/chart_indicators.py` and `backend/tests/test_chart_indicators.py`. Updated database initialization, API routing, and portable backup classification, export, and restore.
- Added `frontend/src/indicators/` for the two engines, canvas drawing, settings transport, and engine regressions. Added `IndicatorSettings.tsx`. Updated the Analytics workspace, price chart, chart-series synchronization, browser tests, documentation, and the checked-in production bundle.
- Verified the production build, Ruff, 312 backend tests, 166 frontend tests, and 26 Chromium journeys locally. Hosted CI has no result for these working-tree changes.

## Attribution and licensing

© LuxAlgo. Tradely adapts the supplied Pine Script v5 sources into Python, TypeScript, and Lightweight Charts. The adaptations retain CC BY-NC-SA 4.0. Commercial use requires separate permission from the rights holder. Redistributed adaptations must retain attribution and follow the share-alike terms. [MLMA original](https://www.tradingview.com/script/JkwUPCwp-Machine-Learning-Moving-Average-LuxAlgo/) · [SMC original](https://www.tradingview.com/script/CnB3fSph-Smart-Money-Concepts-SMC-LuxAlgo/) · [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode.en)
