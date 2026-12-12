# SuperView chart plugins

| Plugin | Surface | Data and controls |
| --- | --- | --- |
| Drawings and annotation | Price-pane primitive | Canonical drawing anchors, drawing rail, selected drawing toolbar and dialogs |
| Visible-range volume profile | Price-pane primitive | Loaded bars inside the chart's logical viewport, toggled via Indicators or Chart studies |
| Fixed-range volume profile | Price-pane primitive | Loaded bars between two drawing anchors, selected with Position and range tools |
| Market sessions | Price-pane background | Candle opens, configured IANA timezones, and the existing exchange-calendar service |
| Browser price alerts | Price-pane lines and local history | Accepted forming-candle observations for the current live instrument |

## Volume profile

Tradely allocates each candle's reported volume across fixed-width bins in proportion to the overlap between a bin and that candle's low-to-high range. A flat candle contributes to one bin. It excludes unknown and zero volumes. Fully covered bins use a cumulative difference array, and partial edge bins use exact overlap. The result conserves the reported volume subject to floating-point precision.

The point of control is the midpoint of the highest-volume bin. When volume is tied, the lower bin wins. The value area expands contiguously from that bin, taking the higher-volume neighboring bin on each step and using the lower neighbor for ties until the configured volume share is reached. The outside edges of the lowest and highest included bins are VAL and VAH. The chart labels the profile as an OHLCV estimate. Replay supplies its revealed candle prefix to the calculation, including for fixed-range profiles.

## Session highlighting

Asia, London, New York, and Custom are configurable IANA clock windows, with daylight-saving transitions applied by the browser. They shade open times of loaded intraday candles. Exchange regular windows use the existing backend calendar and include its published holidays, early closes, and split-session breaks. The market session-windows endpoint returns UTC session windows for the selected listing and requested date coverage. The UI reports calendars that are partial, unsupported, or continuous. Tradely's existing exchange-calendar mappings approximate NSE with the XBOM cash-session calendar and NASDAQ-family calendars with XNYS. Exceptional venue sessions depend on the bundled calendar. Profiles and session highlights share only the candle prefix visible to replay.

## Price alerts

An above alert triggers when the preceding observation is at or below the level and the next observation is above it. A below alert uses the inverse. An alert triggers once and stores the observed value and browser trigger time. An optional expiration prevents new triggers after it expires. The price-alert panel supports creation, active-alert editing and removal, and triggered history.

This is browser monitoring for the selected live SuperView instrument. Alert settings and history are saved in this browser, and monitoring resumes using new observations as its baseline. Browser alerts generate an in-app notification. They remain paused in historical replay and whenever the listing's live chart is closed.

## Implementation references

The supplied Lightweight Charts source was inspected for trend lines, rectangles, vertical and partial lines, anchored text, user price lines, volume profiles, session highlighting, and price-alert examples. Tradely implements its own pane renderers and storage using the public pane, time-scale, and coordinate APIs. The interaction pattern is a native renderer with separate public pane pointer events. See [third-party licenses](THIRD_PARTY_LICENSES.md) for the chart library's distribution terms.
