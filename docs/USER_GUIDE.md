# User guide

## Recover a transaction

Open **Portfolio** in the same browser after an interrupted submission. Tradely automatically checks the stored submission key against the ledger. If the transaction was recorded, Portfolio shows the transaction ID and reloads positions and history. **Check status** repeats the lookup when the connection returns.

If the outcome remains uncertain, **Cancel pending submission** asks the backend to resolve the request atomically. If the transaction has already been recorded, the backend confirms it. Otherwise the request is cancelled and a late commit using that key is rejected. You can then review a fresh preview and submit a new entry.

## Read backtest results

Check the effective simulation start and any warm-up limitations. The Sharpe and Sortino rows show the frequency and number of observations used. A missing ratio can reflect insufficient observations, a missing session calendar, or a zero denominator. See [backtesting methodology](BACKTESTING_METHODOLOGY.md) for the assumptions applied by the simulator.
