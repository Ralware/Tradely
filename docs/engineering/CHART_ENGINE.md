# Chart engine

Tradely's shared chart infrastructure uses the pinned `lightweight-charts` npm package at version 5.3.0. The same foundation supports chart rendering, indicators, drawing tools and SuperView/replay experiences. The frontend production build includes the package's license and NOTICE assets and required attribution.

The browser chart is separate from the backend market-data provider architecture. Market data is supplied through active Binance Spot and Yahoo Finance services; supported derivatives statistics use Binance Futures. The unofficial TradingView data adapter and bridge are retired. Do not remove Lightweight Charts or its notices when cleaning up the old provider.

Detailed component APIs and implementation behavior are defined by the current frontend source and chart tests. See [third-party licenses](../THIRD_PARTY_LICENSES.md) for attribution and permissions.
