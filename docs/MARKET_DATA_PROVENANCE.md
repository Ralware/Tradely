# Market data provenance

| Surface | Source and interpretation |
| --- | --- |
| Main price and candles | The existing Tradely instrument resolver and market service select the canonical listing, provider, session policy, corporate-action price basis and dataset revision. Cached and delayed observations retain their status. Candle data and quote updates use the existing shared services. |
| Equity header and market stats | Timestamped regular-session provider quotes and completed daily bars. Yahoo Finance reports session range, volume and 52-week levels when present in verified quote metadata. A 52-week range computed from daily candles requires coverage extending to the lookback boundary and at least 220 observations. Twenty-session average volume requires twenty reported non-null volumes. |
| Spot insights | Binance Spot’s public 24-hour rolling ticker supplies the opening reference, window high and low, base volume and quote volume. Its window close time and provider label appear with those metrics. Read access is scoped to a canonical verified Binance Spot pair, using the existing Binance provider. [Binance Spot ticker contract](https://github.com/binance/binance-spot-api-docs/blob/master/rest-api.md#24hr-ticker-price-change-statistics) |
| Technical ratings | Existing Tradely technical calculations on confirmed candles, using the selected timeframe and the snapshot’s price basis. The provisional ratings panel continues to identify forming-candle calculations. |
| News | Yahoo Finance through the existing Tradely news service, including publisher attribution and the feed status. Article links retain the external article’s provider. |

## Return construction

History uses completed provider daily candles from the shared market client, in the current API’s bounded history window of up to 3,650 days. Crypto’s 24-hour value uses the rolling spot observation. Equity’s one-session value compares the last two completed trading closes. Longer periods use `100 × (last close / baseline close − 1)`. The baseline is the completed close at or before a calendar-adjusted date. Crypto requires the exact UTC date. An equity anchor can shift back by up to six days for weekends or holidays. An unsupported anchor yields an unavailable value. Year to date uses the prior year-end close and available-history return uses the first available recorded close. Histories show adjustment and staleness status where available.

Completed-month seasonality uses the prior month-ending close as its denominator. Crypto months require every UTC date. Equity months require plausible trading-session endpoints and at least 14 observations. Complete-year returns compound twelve valid monthly returns. A currently forming month and unsupported samples stay outside the statistics. The sample table reports actual extrema and positive frequency along with the mean. These are historical price-return statistics and do not include dividend reinvestment.

Comparison accepts an explicitly chosen listing of the same market, asset class and quote currency. Both histories require a verified compatible adjustment and session policy. The calculation intersects completed session dates. The first aligned observation is 0% in each normalized series. Price ratio divides the selected listing’s close by the peer close. Spread subtracts those closes in their shared currency. Correlation is Pearson correlation of period-over-period percent changes between matched observations, with at least three return pairs and nonzero variance. Calendar, currency and adjustment checks occur before any series is plotted.

## Associated derivatives

The market backend reads public Binance USDⓈ-M endpoints. A perpetual is associated with a selected Binance Spot listing only after both catalogues establish an active exact base, quote and margin match. The resulting panels use explicit futures identity, contract type, source and provider timestamps. Collateral variants, delivery contracts, multiplied underliers and unmatched listings stay outside the mapping.

| Data | Binance USDⓈ-M endpoint |
| --- | --- |
| Contract identity | `/fapi/v1/exchangeInfo` |
| Mark and last funding rate | `/fapi/v1/premiumIndex` |
| Current open interest | `/fapi/v1/openInterest` |
| Rolling futures volume | `/fapi/v1/ticker/24hr` |
| Daily open interest | `/futures/data/openInterestHist` |
| Settled funding | `/fapi/v1/fundingRate` |
| Daily long/short accounts | `/futures/data/globalLongShortAccountRatio` |
| Daily top trader positions | `/futures/data/topLongShortPositionRatio` |
| Daily taker buy and sell volume | `/futures/data/takerlongshortRatio` |

History requests are bounded to 30 daily observations or 30 funding settlements. Binance documents a roughly one-month maximum and 1,000 requests per five minutes per IP for these futures statistics endpoints. Funding history has a separate 500-per-five-minute allowance for requests of at most 200 entries. Tradely caps its public futures calls at 120 per five minutes, uses a separate futures transport from Spot, and applies provider cooldown. The catalogue, spot statistics and futures snapshots have short, bounded request caches. Partial provider failures retain available fields and show missing observations. Futures snapshots are loaded on demand from the Markets view and never enter the quote, backtest or replay dataset. [Binance USDⓈ-M market data contracts](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data)

Binance's sampled liquidation stream publishes at most one snapshot per symbol within a 1,000 ms interval. Global crypto market cap, circulating supply, fully diluted valuation, company valuation ratios and aggregate liquidation totals are outside the verified provider coverage. The UI omits unsupported figures or marks them unavailable. [Binance USDⓈ-M liquidation stream](https://developers.binance.info/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/ws-streams/market#all-market-liquidation-order-streams)
