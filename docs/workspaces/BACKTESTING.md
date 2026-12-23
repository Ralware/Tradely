# Backtesting workspace

Choose a canonical instrument and a strategy. The workspace opens on 1D. The 1D, 4H and 1H research timeframes each have three independent candidate drafts. Each draft starts from the registry's untested settings. Saved presets and parameter edits persist in this browser.

Select a preset period, choose custom UTC evaluation dates, or use **Maximum available**. The end date is inclusive and the job stops at the latest confirmed observation within it. Preflight shows the estimated number of scheduled bars, required warm-up, local availability, provider retention and known quality issues. It uses local metadata and the exchange calendar. The job performs full validation after loading and repairing the historical data.

Strict mode is the default. For a range with an estimated exchange calendar, the preflight explains the refusal. Select exploratory history explicitly if the limitations are acceptable. A shortened session bar can execute orders, trigger stops and mark equity. The signal history counts only full-duration intraday bars.

The job status shows its current stage and elapsed time. **Cancel Backtest** requests cooperative cancellation. If you return to Backtesting in the same browser, the workspace reconnects to the active job while the local server is running. A failed or cancelled run leaves the prior result labeled as a previous result. The failure diagnostics show structured coverage and execution details.

Use the result navigation to inspect performance, zoom the equity and drawdown charts, and browse trades. The charts and trade ledger display UTC. The chart points preserve bucket extrema from the full valuation history. Trade pages support sorting and filters for dates, direction, trade outcome and exit reason. Select a trade's entry timestamp to inspect exact saved price observations and its execution markers. Open a second experiment to compare the pair. The comparison flags differing effective windows and execution conditions.

Use **Recent experiments** to search, filter and reopen a saved run. **Name and notes** stores mutable annotations beside the immutable experiment. **Export experiment** creates a portable bundle and **Reproduce from saved data** checks replay. **Remove from active archive** moves the confirmed manifest into the archive's `removed` directory. The saved input remains available for recovery. See [research records and validation](../research/README.md).

Use **Research studies** to test explicit candidates, a bounded grid or a seeded sample. Select verified saved datasets and declare training, validation and final holdout boundaries before running. The workspace shows each attempted trial, including failures. **Resume last plan** reuses compatible on-disk checkpoints.
