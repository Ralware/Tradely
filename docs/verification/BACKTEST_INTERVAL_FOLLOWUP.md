# Backtesting interval verification

The saved BTCUSDT 1D jobs had failed with an off-calendar close and zero missing observations. The retained February 8, 2018 bar closed at 00:28:14.789 UTC. A fresh Binance request returned the same close. ETHUSDT, BNBUSDT and LTCUSDT showed the same shutdown with listing-specific last trade times. The exchange announced trading would resume at 10:00 UTC on February 9. Daily and 4H provider labels can precede that reopening. [Binance trading resumption notice](https://www.binance.com/es-LA/support/announcement/detail/360000737572)

The backtest uses the actual close for the shortened bar and suppresses strategy signals from shortened buckets. Reopening fills use the verified trading open and fully closed buckets are excluded from coverage expectations. Undocumented short or missing observations still fail strict validation. The release engine is `2.3.1`.

Yahoo Finance supplied the two verified 15-minute bars for an exhausted AAPL hourly gap on November 27, 2026. Backtests now give eligible exhausted hourly gaps one bounded alternate-source attempt and rebuild derived intervals when the source changes. An older repair keeps the latest-refresh clock intact. Unavailable lower-timeframe data leaves the gap unresolved.

## Live checks

The replay used disposable workspaces seeded with relevant market data from the existing cache. Recent data was checked with the live providers.

| Listing | 1H | 2H | 4H | 1D | 1W |
| --- | --- | --- | --- | --- | --- |
| BTCUSDT, strict latest and fixed | Passed | Passed | Passed | Passed | Passed |
| ETHUSDT, strict latest | Passed | Passed | Passed | Passed | Passed |
| ALGOUSDT, strict latest | Passed | Passed | Passed | Passed | Passed |
| AAPL, strict latest and fixed samples | Missing provider observations | Missing provider observations | Missing provider observations | Passed | Passed |
| AAPL, strict dated control | Passed | Passed | Passed | — | — |
| RELIANCE, exploratory latest | Passed | Passed | Passed | Passed | Passed |
| RELIANCE, strict latest | Estimated calendar | Estimated calendar | Estimated calendar | Estimated calendar | Estimated calendar |

Default BTCUSDT 1D evaluated 3,195 signals and completed 25 trades. The AAPL intraday controls ran October 27 through November 4, 2026 with a 30-bar slow SMA. The wider AAPL samples include a November 5 hourly gap that Yahoo did not return at either 1H or 15m and older unrecoverable early-close gaps. Strict NSE coverage still requires a verified calendar for the requested dates.

A strict BTCUSDT replay spanning February 6–12, 2018 also passed at 1H, 2H, 4H and 1D. Those runs evaluated 134, 67, 33 and 5 signals respectively. The weekly control used the separate latest and fixed windows in the table.
