# Feature inventory (preserved)

Every item below exists on `main` and still exists after the overhaul. "Restyled" means the markup or CSS changed; no behaviour, calculation or API contract changed.

| Route | Feature | Status |
|---|---|---|
| `/` Watchlist | Instrument table with sort, filter, keyboard selection, row actions (remove, open analysis/SuperView), sparklines, refresh | Restyled |
| `/` Watchlist | Add Instrument dialog, Select symbol search | Restyled |
| `/analysis` | Symbol header, market status, observation time | Restyled |
| `/analysis` | Tabs: Overview, Technicals, Seasonals, Markets | Restyled |
| `/analysis` | Price chart, candle style selector, volume toggle, SMC/MLMA/SMA/EMA/Bollinger/RSI/MACD overlays, fullscreen chart | Restyled |
| `/analysis` | Intervals 1H-1M + Add interval, refresh, readiness state | Restyled |
| `/analysis` | Comparisons, derivatives, seasonality, price-range dashboard, provisional rating, stock news preview, technical gauge/table/distribution, indicator settings | Restyled |
| `/analysis` | Right analysis watchlist | Restyled |
| `/superview` | Timeframes, candle style, chart type, symbol selector, indicators + indicator settings, alerts, replay (select/play/pause/speed), undo/redo, layout controls, screenshot, theme toggle | Restyled (toolbar) |
| `/superview` | Drawing rail: cursor, crosshair, selection, line/shape/annotation/measurement/position tools, magnet, show, undo/redo, manage drawings, palettes, inspector, storage warning | Restyled (now always visible, as on TradingView) |
| `/superview` | Legend with OHLC/change, live candle countdown, last-price line, range presets, Go to date, Fit, UTC, zone clock, live/replay status, data freshness, unavailable gate | Restyled |
| `/portfolio` | Summary stats (Indian/International/Crypto P&L, trades, profit factor) | Restyled |
| `/portfolio` | Open positions, close position dialog, position detail with FIFO accounting and position chart, transactions ledger | Restyled |
| `/portfolio` | Open position form (long/short, notional, fees, notes, hedge mode, estimated size) | Restyled |
| `/backtesting` | Configuration (instrument, strategy, timeframe, variant, direction, data policy, capital, risk, commission, slippage, max position, history, evaluation window, venue constraints, strategy configuration, presets) | Restyled |
| `/backtesting` | Run backtest, job tracking, recent experiments library, results (statistics, trades, equity chart), research study | Restyled |
| `/news` | Filter rail (instrument, publication, date range), market feed with cached/updated state, refresh, article cards with symbol tags | Restyled |
| Global | Symbol selector, theme toggle, workspace error boundary/retry, 404 | Restyled |
