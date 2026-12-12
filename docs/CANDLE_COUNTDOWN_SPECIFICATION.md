# Candle close countdown

Analytics and SuperView use `CurrentPriceMarker` for the horizontal dashed price line, the native Lightweight Charts price-axis label and the countdown canvas view. The price is the latest reconciled candle’s closing price. Bullish, bearish and flat candles use the Tradely chart palette, with the configured structure coloring applied when enabled. The same marker instance updates when the forming candle changes direction.

The countdown uses the provider or exchange session close returned as `expected_close_at`. It subtracts the current time synchronized to the backend using the poll request midpoint. Countdown text is monospaced and shows `MM:SS`, `HH:MM:SS` or `Xd HH:MM:SS`. Zero waits for confirmation. A closed market or missing boundary suppresses the timer. Replay presents the cursor’s latest historical close and has no countdown or server clock dependency.

Lightweight Charts 5.3 accepts single-line native price-axis text. A supported series primitive draws the countdown adjacent to that native price label on the same price coordinate. The price axis manages its own width and label layout. The canvas countdown redraws at the new coordinate on scale or viewport changes and is suppressed when that coordinate falls outside the drawable pane. No HTML marker or private chart DOM manipulation is used.

The timer requests a redraw at the next whole-second boundary without mutating series, triggering an indicator calculation, or making a network request. It pauses when the tab is hidden and cancels on closure, replay entry and chart removal. Analytics also shows the expected close and provider observation time when present. SuperView displays exchange timezone and live freshness in the footer.
