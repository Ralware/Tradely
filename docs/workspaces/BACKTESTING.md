# Backtesting workspace

Backtesting runs the strategies currently implemented in Tradely against historical market data and presents results such as performance statistics, equity curves and risk metrics. The supported Trend + Donchian Breakout strategy exposes configuration for its implemented indicators, direction, sizing and costs; consult the source and UI for the exact current options.

The simulator uses chronological candles, excludes explicitly unfinished bars, and evaluates signals using completed data with execution timing defined by the implementation. Data gaps, market sessions and warm-up requirements affect results. Backtests are simulations, not predictions or evidence of future profitability, and cannot model every fee, tax, borrow, liquidity, execution or settlement condition.

See [backtesting methodology](../BACKTESTING_METHODOLOGY.md) and [performance methodology](../FINANCIAL_CALCULATIONS.md).
## Execution and storage

Normalized simulations allow theoretical fractional units. The default commission and slippage are zero. For a raw crypto listing, select **Use venue constraints** and enter the source, lot size, tick, minimum size, optional maximum and minimum notional. Confirm the fractional and short-selling permissions explicitly. Changing instruments clears the assumption fields. Equity history is adjusted and cannot be used for venue simulation. Rejected entries appear with the reason and timestamp.

Select **Recent experiments** to reopen a run. Each opened result is available for comparison. A preset saves indicator settings for a specific interval. See [research records and validation](../research/README.md).
