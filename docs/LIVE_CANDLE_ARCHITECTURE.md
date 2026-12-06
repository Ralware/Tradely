# Live candle architecture

Completed bars are sourced from the authoritative candle repository. Forming bars live in a separate bounded process cache and are recovered from incoming Binance stream observations or Yahoo history after restart.

Binance kline updates carry the opening time, closing boundary, actual exchange event timestamp, cumulative volume and explicit finality. The adapter normalizes the inclusive close millisecond to a boundary. Older forming observations cannot overwrite newer ones. Final events write idempotently and clear the matching forming state. The next forming bar begins with the next upstream observation.

Yahoo uses regular-session history, provider publication lag and exchange-calendar boundaries. Retrieval and observation timestamps are separate. Yahoo history may lack a tick timestamp. The frontend presents that absence without substituting the browser clock. A forming observation is excluded from confirmed technical indicators and backtests.

The local chart polling endpoint reads the latest confirmed tail and forming state. Existing chart series update in place when only the newest candle changes.
