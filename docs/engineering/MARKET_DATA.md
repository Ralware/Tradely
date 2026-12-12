# Market data

Active provider dispatch routes cryptocurrency candles and quotes through Binance Spot and equity candles and quotes through Yahoo Finance. Binance Futures supports the derivatives statistics available in the application. Yahoo Finance also supplies supported news. Provider capabilities, freshness, history depth and adjustment behavior vary; see [Provider Capabilities](../PROVIDER_CAPABILITIES.md) and [Market Data Provenance](../MARKET_DATA_PROVENANCE.md).

Normalized market history, coverage and dataset identity are shared across Analytics, charting and backtesting. Candle services preserve finality and historical coverage according to their tested rules. Historical records may retain old provider identifiers as provenance for compatibility. Those identifiers do not imply that the old provider is active.

The unofficial TradingView market-data adapter and bridge are retired. Lightweight Charts is a separate frontend charting dependency; preserve version 5.3.0 and its attribution, license and NOTICE.