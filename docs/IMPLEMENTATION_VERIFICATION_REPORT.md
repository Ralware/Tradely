# Analytics and SuperView implementation verification

The upgrade started from clean commit `dffed0d` (`SuperView Beta 4`). The supplied archives were audited in place. The dark and light TradingView captures were inspected as static references. The chart source audit covered the public API, examples, documentation, tests, agent skills, Apache license, and NOTICE. Tradely pins the already installed stable version 5.3.0. The resulting UI uses Tradely styles and assets.

## Baseline

The original frontend typecheck and production build passed. Fifty-two focused backend tests and nine Edge SuperView browser tests passed. The 194-test frontend baseline had one timeout during concurrent checks. Its 10,000-bar SMC replay profile exceeded the 5-second assertion budget. Subsequent profiling identified repeated completed-period extrema calculations. The new incremental period state retains existing extrema and equal-price tie behavior, and the existing independent-prefix numerical tests remain in place.

Baseline real-feed screenshots are in `.work/engineering-baseline`. At 1,440 × 900, the Analytics price canvas was 1,036 × 460 and the SuperView chart canvas was 1,384 × 832.

## Verification scope

- The final frontend typecheck and production build passed, along with 219 frontend unit tests and all 384 backend tests. The rebuilt frontend includes the upstream Lightweight Charts license file and attribution notice.
- The production browser checks exercise persisted watchlists and settings, existing workspaces, native series items, and replay position through staging fixtures. The fixture price stream is disposable.
- Live loopback tests use Tradely's SQLite database and its existing market feeds. Edge checks include Binance ALGOUSDT, BTCUSDT, and ETHUSDT where applicable. Analytics verified chart-type switching, range, volume, fullscreen, watchlist, responsive layout, comparison and Binance associated perpetual data. AAPL and RELIANCE.NS quote metadata were checked against the equity provider.
- The SuperView real check covers drawing placement, anchor dragging, style, risk and reward, profile, session bands, undo and redo, deletion, persistence after refresh, browser price-alert CRUD and rewind isolation. The real optional study check covers search, RSI length across reload, presets, comparison history, multiple panes, resize and causal replay.
- The book of numerical checks covers existing and new indicators, normalized returns, seasonality, ratio, spread, correlation, candle reconciliation, volume estimates, risk and reward and replay. [Chart benchmark](PERFORMANCE_BENCHMARKS.md) · [Replay causality audit](REPLAY_CAUSALITY_AUDIT.md)

## Screenshot index

The files are actual application captures on the local machine. The evidence directory stays outside tracked source because the screens can include locally selected instruments and watchlist entries.

| View | Capture |
| --- | --- |
| Analytics overview | [Overview](../.work/engineering-evidence/analytics-overview.png) |
| Analytics technical analysis | [Technicals](../.work/engineering-evidence/analytics-technical-analysis.png) |
| Analytics watchlist | [Watchlist](../.work/engineering-evidence/analytics-watchlist.png) |
| Analytics performance | [Performance](../.work/engineering-evidence/analytics-performance.png) |
| Analytics derivatives | [Associated perpetual](../.work/engineering-evidence/analytics-derivatives.png) |
| Analytics seasonality | [Seasonals](../.work/engineering-evidence/analytics-seasonality.png) |
| Provider news | [AAPL news](../.work/engineering-evidence/analytics-news.png) |
| SuperView standard chart | [SuperView](../.work/engineering-evidence/superview-standard.png) |
| SuperView drawing tools | [Drawing rail](../.work/engineering-evidence/superview-drawing-tools.png) |
| Trendline editing | [Trendline](../.work/engineering-evidence/superview-trendline-editing.png) |
| Rectangle drawing | [Rectangle](../.work/engineering-evidence/superview-rectangle-drawing.png) |
| Risk and reward | [Long position](../.work/engineering-evidence/superview-risk-reward.png) |
| Volume profile | [Visible range](../.work/engineering-evidence/superview-volume-profile.png) · [Fixed range](../.work/engineering-evidence/superview-fixed-volume-profile.png) |
| Session highlighting | [Session bands](../.work/engineering-evidence/superview-session-highlighting.png) |
| Indicator settings | [Indicator settings](../.work/engineering-evidence/msedge-indicator-settings.png) · [Optional indicators](../.work/superview-upgrade-evidence/msedge-indicator-catalog-rsi.png) |
| Symbol search | [Symbol search](../.work/engineering-evidence/superview-symbol-search.png) |
| Replay candle selection | [Selection line](../.work/engineering-evidence/superview-replay-selection.png) |
| Active replay | [Playback](../.work/engineering-evidence/superview-replay-active.png) |
| Fullscreen | [Fullscreen](../.work/engineering-evidence/superview-fullscreen.png) |
| Focus mode | [Focus mode](../.work/engineering-evidence/superview-focus.png) |
| Mobile layout | [SuperView mobile](../.work/engineering-evidence/superview-mobile.png) · [Analytics mobile](../.work/engineering-evidence/analytics-mobile-overview.png) |

## Limits

- Drawings, optional study layouts, and presets are browser-local. Alerts monitor compatible fresh observations while SuperView is open. Replay-created drawings use a separate journal scoped to the session and its revealed cursor.
- Volume profile estimates the distribution using reported OHLCV. The app has no historical trade-by-trade volume-at-price feed.
- Binance perpetual data describes the separately verified futures contract. Global supply, company valuations, listings with no legitimate logo feed, and aggregate liquidation history are excluded when unavailable. [Market data provenance](MARKET_DATA_PROVENANCE.md)
- Archive comparisons use static inspection and equivalent layout proportions. Both captured applications remain offline. [Analytics redesign](ANALYTICS_REDESIGN.md) · [Third-party licenses](THIRD_PARTY_LICENSES.md)
