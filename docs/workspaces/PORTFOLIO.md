# Portfolio workspace

Portfolio is a local manual transaction ledger, not a brokerage connection. Users record long and short opens and closes for supported instruments. The backend validates a transaction preview against instrument rules, quote eligibility and ledger revision before recording the transaction. Idempotency and recovery behavior protect interrupted submissions.

Open lots are accounted for FIFO. Fees are allocated to lots and closes, and realized and unrealized P&L are reported in each instrument's native currency. Tradely does not silently convert INR, USD and USDT into a combined monetary total. Prices are provider observations or explicitly signed manual-price references, subject to validation rules.

See [financial calculations](../FINANCIAL_CALCULATIONS.md), [backup and recovery](../BACKUP_AND_RECOVERY.md), and [security](../SECURITY.md). Portfolio values are research records, not statements from a broker or tax authority.
