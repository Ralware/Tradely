# Market data provider migration

Canonical instrument IDs still identify an exchange listing. Binance resolves exact Spot pairs, such as `BTCUSDT`. Yahoo Finance resolves `RELIANCE.NS`, `RELIANCE.BO`, `AAPL` and `SHEL.L` as separate listings. Its adapter verifies returned identity and venue before publishing prices. LSE quotes in pence are converted to GBP with the source price unit accounted for.

The `auto` registry maps crypto to `binance` and both equity markets to `yahoo_finance`. Requests for incompatible combinations fail. Binance uses pooled public REST, exchange filters and multiplexed WebSocket streams. Yahoo uses yfinance 1.8.0, bounded concurrency and a throttling cooldown. Yahoo equity news remains on its existing path.

The launcher and application lifecycle start FastAPI and the frontend. The archived TradingView adapter, Node source and local technical rating formula remain available for reproducibility. The application does not load the adapter or use a bridge origin.

[Binance Spot REST API](https://developers.binance.com/en/docs/products/spot/rest-api) · [yfinance documentation](https://ranaroussi.github.io/yfinance/)
