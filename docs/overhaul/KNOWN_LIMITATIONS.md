# Known limitations

- Fidelity is measured against the TradingView pages observed on 2026-12-26 in the owner's account (chart workspace, chart with watchlist widget, BTCUSDT symbol page). TradingView's free/personal account layouts differ by plan; Pro-only panels (order ticket, paper trading, multi-chart layout picker contents) were not reproduced.
- TradingView features that Tradely does not have were deliberately not faked: order ticket, Trade/Paper Trading, Upgrade/Premium, "Get real-time", contract selector, broker widget, watchlist symbol-details panel, YTD/5Y range presets.
- The drawing rail uses Unicode glyphs in place of TradingView's proprietary icon set; shapes are similar but not identical.
- Right-side navigation is used only in the chart workspace (as TradingView does inside the chart); the other workspaces keep a left icon rail.
- Indicator colours inside study panes (for example the Squeeze Momentum histogram) are the indicators' own values and are not re-themed.
- The lightweight-charts attribution logo is drawn in the library's fixed colour; it is less visible on the light theme.
- News thumbnails are blocked by the backend CSP in production (pre-existing).
- Performance figures were measured on one Windows machine against a local fixture database with cold provider caches; they show no regression but are not a controlled benchmark.
