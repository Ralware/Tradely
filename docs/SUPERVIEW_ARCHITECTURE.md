# SuperView architecture

Open SuperView from the sidebar, Analytics, or a watchlist row’s actions. A canonical URL includes the listing identifier and can include a timeframe.

```text
/superview?instrument=crypto%3ABINANCE%3ABTCUSDT&interval=2h
```

The selected-instrument provider resolves URLs and validates listings through the existing instrument service. On a bare SuperView route, it checks the last SuperView listing, the current resolved listing, and finally the watchlist. An explicit unavailable listing stays selected and shows its error. The symbol dialog uses the same resolver, shows watchlist and recent listings, and cancels obsolete requests. Select a result with the arrow keys and Enter. Escape returns focus to the launcher.

The page owns toolbar, drawing controls, and modal state. The renderer owns one Lightweight Charts instance, a persistent OHLC anchor, and optional study panes on a shared time scale. Native separators resize the panes. Horizontal zoom and scroll are stored by instrument and timeframe with a timestamp anchor so prepending data preserves the viewport. The chart’s price axis handles vertical scaling and double-click reset. Focus mode removes the application sidebar. Browser fullscreen is available under Chart settings. See [chart engine architecture](CHART_ENGINE_ARCHITECTURE.md) for rendering and [drawing tools](DRAWING_TOOLS_SPECIFICATION.md) for the interaction model.

## Market data

SuperView reads the application candle cache and then the prepared Analytics cache, including its IndexedDB copy. The raw candle path accepts a prepared snapshot based on listing, timeframe, and dataset identity without requiring its indicator series. It validates provider, provider symbol, session and adjustment policy, aggregation version, dataset revision, and corporate-action basis against the current market dataset. Cache misses and progressively requested history use the shared market candle service and the repository’s coverage table. A request for a wider range can return a full-bounds payload while only uncovered or repairable windows require provider downloads.

The Analytics and SuperView charts share the adaptive candle subscription by canonical listing and interval. Polls deliver a bounded finalized tail and a separate forming candle. A request error preserves the last compatible observation and marks it stale. Equity interruptions, closed sessions, hidden tabs, and offline behavior follow the existing market service and polling controller. A changed corporate-action basis invalidates the previous basis before the next chart series can use it.

Finalized OHLC responses include the repository’s stored closing timestamp when available. Historical requests can carry a timezone-aware end bound. The API caps the returned completed series at that bound and omits the forming candle for those requests. IndexedDB data written before this change can display immediately, then refresh from the candle endpoint to get authoritative close timestamps.

## Preferences and rendering

The versioned original study preferences live under `superview_smc_v1` and `superview_squeeze_v1` in the existing indicator preference table and backup format. Analytics uses its existing keys. The toolbar saves display and viewport preferences locally. The shared symbol search provides watchlist and recent listings. See [indicator settings](INDICATOR_SETTINGS_SPECIFICATION.md) for the settings lifecycle.

Both chart workspaces use one shared current-price marker. It uses the latest rendered bar’s close and body color. The library owns the price line and axis label. The countdown is canvas-drawn at the same price coordinate just inside the chart pane.
