# Financial calculations

Portfolio holdings are replayed in transaction order using FIFO lots. Fees are allocated to the acquired or disposed quantity. Long sales and short covers close the corresponding side of the ledger. Prices, quantities, fees, amounts, and actual amounts have decimal shadow columns. FIFO consumes the exact values when present and reads legacy numeric records when necessary.

The Portfolio forms send decimal strings for amounts, fees, and custom close quantities. The ledger preserves those values and uses direction-specific FIFO. Provider observations can still originate as binary floating-point values, and compatibility display fields remain numeric. The metadata tick fix applies to chart and display calculations.

Portfolio performance keeps INR, USD, and USDT results separate. USD normalization depends on eligible FX observations and can be incomplete. The existing ledger records manual exposure and has no order execution path.
