# Architecture

Tradely runs locally as a React and Vite interface served by FastAPI or a Vite development proxy. FastAPI owns instrument resolution, portfolio calculations, market-data policy, analytics jobs, and storage. SQLite stores both user records and regenerable datasets. The Node.js bridge connects the Python provider adapter to the vendored TradingView library over loopback HTTP.

Portfolio preview and confirmation share the same validated inputs. The backend signs a preview against the requested values and current ledger revision. The confirmation verifies its signature and the quote, then writes through the SQLite ledger. The browser stores the unresolved request key before sending. Recovery reads the durable ledger or commits a cancellation under the same SQLite write lock that protects recording.

Backtesting computes indicators from the complete loaded candle frame and begins simulation at the effective evaluation boundary. Trade logic uses candle data, while risk ratios use a return sequence selected for the market and interval. See [backtesting methodology](BACKTESTING_METHODOLOGY.md).
