# Analytics redesign

Analytics is Tradely’s symbol overview. The page uses the existing instrument selector, left navigation, market cache, quote subscription, indicators and right watchlist. Overview, Technicals, Seasonals and Markets are URL-backed sections. News appears when the selected listing reports news support. The overview preserves the existing open-to-current price range study and full technical tables, including their indicator drilldowns.

## Reference audit

The static audit inspected the supplied TradingView archive’s two HTML documents, 542 style sheets, image inventory, and script references. The dark capture supplies the page hierarchy. The light capture corroborates the top-level section structure. The captures use a leading symbol heading, a thin section strip above a dominant chart, a docked watchlist, and compact metric and table layouts. Watchlist styles in the dark capture specify a 210–320 px width range. Across the archived styles, 12, 14 and 16 px text and 4, 6 and 8 px corner radii recur. The chart styles use different heights for different embed sizes. These figures describe the archive inventory. Tradely uses its existing Inter stack, terminal tokens, and independently implemented controls.

Some inline source contained authentication and account-related markers. Inspection counted these markers without reading out field contents. Neither capture was rendered or executed. The archived screenshots, marks, fonts, styles, scripts, account payloads, and stale news were kept outside the application. The source review used archive readers and text parsing. The files remain reference materials and the visuals keep Tradely’s arrangement, palette, icons, and control styling.

| Area | Tradely behavior |
| --- | --- |
| Instrument | A ticker-only search pill, separate instrument name when available, venue and asset class, price and currency, signed change, session and observation timestamp. Tradely currently has no verified listing artwork feed. |
| Chart | Existing Lightweight Charts price plot with chart type, volume, timeframe, loaded-history range, crosshair, OHLC, fullscreen, live price marker and SuperView link. The loaded range is constrained by the selected dataset and viewport changes do not request fabricated bars. |
| Performance | Compact returns for the rolling crypto day or previous completed equity session, calendar intervals through five years, year to date and loaded history. |
| Key market data | Thin metric grid using provider quote fields, completed daily bars and the Binance rolling spot ticker where available. |
| Technicals | Three independent SVG dials and sell/neutral/buy counts, with the existing Tradely classifications and expandable moving average and oscillator rows. |
| Seasonals | Monthly average, actual low/high return, positive frequency and sample counts; a scrollable yearly table; two explicit year selectors. |
| Markets | User-selected comparison with normalized percentage performance, close ratio, close spread and correlation of returns across matched dates. A verified associated perpetual appears for supported Binance Spot listings. |
| News | Existing Yahoo Finance ingestion with publisher, timestamp, available description, related symbols and safe article links. |
| Watchlist | Shared service and quote subscribers, sortable last price and changes, text filtering, listing management, selected detail and a resizable dock. A keyboard-accessible drawer replaces the right dock at narrow widths. |

Tabular content sits in scoped scroll containers on narrow viewports. Selected states use a thin accent rule internally. Watchlist resize and desktop collapse preserve the main chart canvas and the desktop rail width is stored locally.

## Verification assets

Real-feed Edge evidence is under `.work/engineering-evidence`. The Analytics files include `analytics-overview.png`, `analytics-watchlist.png`, `analytics-performance.png`, `analytics-technical-analysis.png`, `analytics-seasonality.png`, `analytics-derivatives.png`, `analytics-comparison.png`, `analytics-mobile-overview.png` and `analytics-mobile-watchlist.png`. These captures can contain the local watchlist and stay outside tracked source. The real browser test exercises the same views and verifies chart type and range changes, volume, fullscreen, URL history and mobile drawer focus.
