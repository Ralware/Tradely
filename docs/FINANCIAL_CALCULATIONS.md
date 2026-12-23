# Financial calculations

Portfolio holdings are replayed in transaction order using FIFO lots. Fees are allocated to the acquired or disposed quantity. Long sales and short covers close the corresponding side of the ledger. Prices, quantities, fees, amounts, and actual amounts have decimal shadow columns. FIFO consumes the exact values when present and reads legacy numeric records when necessary.

The Portfolio forms send decimal strings for amounts, fees, and custom close quantities. The ledger preserves those values and uses direction-specific FIFO. Provider observations can still originate as binary floating-point values, and compatibility display fields remain numeric. The metadata tick fix applies to chart and display calculations.

Portfolio performance keeps INR, USD, and USDT results separate. Position responses include exact decimal text fields for the current mark, valuation and P&L. Native-currency totals aggregate exact unrealized values before formatting the compatibility fields. A missing eligible mark makes net P&L unavailable for that currency. The compatibility field `net_profit_pct` is also available as `pnl_over_lifetime_opening_notional_pct`. The denominator is the gross lifetime opening notional for that currency.

The combined profit factor shown in Portfolio divides the sum of winning closed-trade percentage returns by the absolute sum of losing closed-trade percentage returns. It does not convert currencies. Cash-flow-based investment returns and historical currency conversions remain open. The ledger records manual exposures.

## Simulation timestamps and metric names

The close-marked performance module is documented in the [financial verification report](verification/FINANCIAL_CORRECTNESS.md). New clients should use sharpe_annualized and sortino_annualized with risk_return_frequency. The historical daily-named fields are compatible aliases and can represent weekly sampling.
## Backtest result reconciliation

Completed simulations check that initial capital plus realized net P&L equals final equity. Gross P&L less total fees and modeled slippage equals net P&L. The last equity mark must equal finalized account equity. Reconciliation uses an absolute tolerance of `1e-8` and a relative tolerance of `1e-10`.

Gross gain and gross loss use trade P&L before costs. Win rate, payoff ratio and net profit factor use realized P&L after costs. A positive gain with zero losses has infinite profit factor. An empty trade ledger leaves trade ratios undefined. Intrabar exits preserve lower and upper holding-time bounds for exposure calculations.
