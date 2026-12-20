# Security

Tradely opens directly on loopback without sign-in. Processes running locally can call its API. The backend validates the connected peer, Host and exact browser Origin, rejects cross-site API requests, limits writes to 120 per minute and concurrency to 32 ordinary API requests, 8 streams, 2 research requests and 4 on-demand analytics requests per process, and caps JSON request bodies at 256 KiB. The launchers disable forwarded peer headers and access logs. The retired market-data bridge is not part of current startup or runtime dispatch.

Keep provider credentials and financial files in ignored local storage. The repository guards check staged Git blobs and GitHub Actions checks each introduced revision, including intermediate commits. The checks report finding locations and categories. Review the historical exposure and follow the owner remediation procedure. [Overhaul report](OVERHAUL_REPORT.md#owner-required-security-remediation)

The history audit confirmed that six portable backup versions and SQLite files are reachable from the public `main` history. Five backups contain transaction and watchlist rows. The audit also found a historical `.env` path and potential credential-pattern matches limited to four vendored TradingView paths. A pattern match alone does not establish exposure of a live credential. See the [audit report](FINAL_AUDIT_REPORT.md) for scan limits and repository-owner remediation.

Portfolio recovery keeps only the opaque submission key in browser storage. Signed preview checks continue to protect financial recording. Status returns a transaction ID when the request is committed. Cancelling an uncommitted request records a durable block against later commits with the same key.

See the [current security report](verification/SECURITY_REMEDIATION.md) for the redacted history review, guard checks and outstanding owner actions.
