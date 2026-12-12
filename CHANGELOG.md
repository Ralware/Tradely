# Changelog

## Unreleased

- Retire the unofficial TradingView market-data provider and Node bridge. Current dispatch uses Binance Spot for cryptocurrency, Yahoo Finance for equities and supported news, and Binance Futures for supported derivatives statistics. Preserve historical provider identifiers needed for stored provenance and database compatibility.
- Preserve and improve SQLite candle persistence, coverage and dataset revisions, shared market services, background watchlist synchronization, browser snapshot validation and backup/recovery behavior.
- Continue Analytics and SuperView chart, indicator, drawing, replay and workspace improvements. Keep Lightweight Charts 5.3.0, required attribution, Apache license and NOTICE assets.
- Maintain local-first long/short portfolio transactions, exact decimal FIFO accounting, fees, native-currency P&L, interrupted-submission recovery and supported historical backtesting.
- Maintain startup recovery, locked dependencies, cross-platform CI, browser journeys, committed frontend build consistency, and secret and backup safeguards.
- Consolidate current repository documentation and update the README and architecture references to match the active application.

Earlier bridge queue limits, WebSocket streaming, retries and provider adapter details belong to the retired implementation and are not current capabilities. Git history retains those implementation milestones.
