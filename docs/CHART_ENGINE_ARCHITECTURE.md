# Chart engine architecture

Analytics and SuperView use the npm release of Lightweight Charts 5.3.0. The lockfile already resolved this version when work began. The supplied 5.4.0 master source served as a reference for the public series, pane and primitive interfaces. The installed 5.3.0 declarations govern the implementation. [Series documentation](https://tradingview.github.io/lightweight-charts/docs/series-types) · [Series primitive documentation](https://tradingview.github.io/lightweight-charts/docs/plugins/series-primitives)

| Layer | Responsibility |
| --- | --- |
| Market services and candle storage | Load by canonical listing, timeframe and verified price basis. Reuse prepared snapshots, persisted history and shared live subscriptions. |
| Candle reconciliation | Resolve the finalized and forming observations into one unique chronological series. The live marker reads the same observation as the chart. |
| Chart series synchronization | Compare the unchanged prefix once. Update the newest observation or append a bar through `update`. Remove a trailing replay suffix through `pop` when retained bars and colors match. Replace data on identity changes and corrections to retained historical bars. |
| Chart display | Keep a single OHLC anchor for the price scale, marker and attached primitives. Render the active chart type on the same pane and shared time scale. Restore the logical range when changing type. |
| Research studies | Consume the active source and publish overlays or additional panes. Squeeze momentum owns a pane by reference so it can be removed independently of other studies. |
| Drawing and research plugins | Use the public pane and chart APIs and the anchor's price conversions. Share the active source for magnet, measurement or volume calculations. |
| Viewport | Preserve the live viewport by instrument and interval. Keep replay viewport state independent of the cursor and suspend following on manual chart navigation. |

The native views use OHLC for candles and bars, close for line, area and baseline, and observed volume for the histogram. Baseline uses the first loaded close as its reference. The histogram has its own labeled scale, and unavailable volume is omitted. OHLC remains the coordinate basis for price drawings and the current-price marker. Analytics can also show a compact volume overlay without changing its price chart type.

The marker owns one native price line and price-axis label. Its canvas primitive paints the countdown immediately beside the axis at the same price coordinate. Authoritative forming-bar close metadata and a synchronized clock are required to start the timer. Countdown refreshes redraw the primitive with no candle ingestion. Replay uses the latest revealed close and suspends the live countdown.

Analytics fullscreen resizes the current chart through its existing observer. SuperView uses native multi-pane resizing and supports browser fullscreen and application focus mode. The chart remains mounted when selecting another type, changing study settings or stepping replay.
