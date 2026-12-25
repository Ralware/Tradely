# Backtesting workspace

Choose a canonical instrument and a strategy. The workspace opens on 1D. The 1D, 4H and 1H research timeframes each have three independent candidate drafts. Each draft starts from the registry's untested settings. Saved presets and parameter edits persist in this browser.

Select a preset period, choose custom UTC evaluation dates, or use **Maximum available**. The end date is inclusive and the job stops at the latest confirmed observation within it. Preflight shows the estimated number of scheduled bars, required warm-up, local availability, provider retention and known quality issues. It uses local metadata and the exchange calendar. The job performs full validation after loading and repairing the historical data.

Strict mode is the default. For a range with an estimated exchange calendar, the preflight explains the refusal. Select exploratory history explicitly if the limitations are acceptable. A shortened session bar can execute orders, trigger stops and mark equity. The signal history counts only full-duration intraday bars.

The job status shows its current stage and elapsed time. **Cancel Backtest** requests cooperative cancellation. If you return to Backtesting in the same browser, the workspace reconnects to the active job while the local server is running. A failed or cancelled run leaves the prior result labeled as a previous result. The failure diagnostics show structured coverage and execution details.

If the server is busy, Backtesting retries the history check automatically. Use **Retry history check** if it still fails. After repeated job status failures, **Retry job status** reconnects to the existing job. **Stop tracking** releases the controls in the current tab while the server may continue running the job.

Results show the key metrics and equity curve in UTC. Open a second experiment to compare the pair. The comparison flags differing effective windows or execution conditions.

Use **Recent experiments** to search, filter and reopen a saved run. **Name and notes** stores annotations beside the saved experiment. Archive exports, exact replay, trade data and studies are available through the [API](../API_REFERENCE.md) and [research tools](../research/README.md).
