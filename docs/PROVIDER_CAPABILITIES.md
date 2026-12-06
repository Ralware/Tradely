# Provider capabilities

| Market | Candle and quote source | Streaming | History treatment |
| --- | --- | --- | --- |
| Binance Spot crypto | Exact pair, Spot listing and exchange filters, timestamped aggregate trades | Public native klines and aggregate trades | Provider-native unadjusted prices, UTC intervals |
| Indian equities | Yahoo Finance NSE and BSE listings | Delayed polling | Yahoo split-adjusted OHLCV. Dividends and stock splits are recorded separately. |
| International equities | Yahoo Finance exchange-specific listings | Delayed polling | Same equity policy. Adjust sub-unit quote currencies such as GBp to their major currency consistently. |

Binance supports native 1m, 3m, 5m, 15m, 30m, 1h, 2h, 4h, 6h, 8h, 12h, 1d, 3d, 1wk and 1mo. The service derives 45m from 15m observations.

Yahoo supports daily, weekly and monthly history. The configured intraday availability limits are 30 days for 1m, 60 days for 5m and 15m, and 730 days for 1h. Provider responses may cover less. Supported derivations are 3m from 1m, 30m and 45m from 15m, and 2h and 4h from 1h. Other intraday intervals are unsupported unless they are added to the registry and validated.

Price history defaults to `split_adjusted` for equities. The `total_return` adjustment mode creates a separate SQLite series. Current valuations use timestamped regular-session marks. Binance uses `PRICE_FILTER` for price precision and `LOT_SIZE` and notional filters for quantity rules.

Every supported interval remains available to eligible instruments. Only compatible 1H, 2H, 4H, 1D, 1W and 1M series are mandatory for permanent watchlist synchronization. Optional charts can open the other supported entries on demand. Yahoo limits older intraday retrieval, and rare listing-specific and venue-calendar exceptions can reduce effective coverage. When a split is detected after the old intraday window expires, Tradely preserves the original observations and identifies the compatible rebuilt range as incomplete.

Use `/api/instruments/{instrument_id}` for listing capabilities and `/api/providers/status` for measured request diagnostics.
