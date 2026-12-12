# Analytics workspace

Analytics combines instrument research with interactive charts, historical performance, technical ratings, market statistics, supported derivatives statistics, seasonality, comparisons, news and a resizable watchlist. It uses canonical instrument identities and shared market-data services; available features and history depend on provider coverage.

Watchlist synchronization prepares supported instrument/timeframe datasets in the background. Prepared snapshots and candle history are cached in SQLite, with browser memory and IndexedDB acting as validated accelerators. See [watchlist synchronization](../WATCHLIST_SYNCHRONIZATION.md), [provider capabilities](../PROVIDER_CAPABILITIES.md), and [market-data provenance](../MARKET_DATA_PROVENANCE.md).

Indicator availability and calculations should be checked against the current indicator implementation and tests. Historical provider provenance is retained where necessary for existing datasets; the retired unofficial provider is not an active data source.
