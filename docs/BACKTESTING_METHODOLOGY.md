# Backtesting methodology

The simulator computes deterministic indicators from completed candles. Signals execute at the next bar open. Stops are checked against the known bar range and can fill at the open after an adverse gap. Fee and slippage assumptions are charged per side. End-of-test liquidation uses the last completed close. Portfolio accounting and backtest calculations are separate.

A request with a day count evaluates from the corresponding UTC date. The fetch includes earlier history estimated from the configured indicator periods and expected session frequency, within the provider and application limits. No position opens before the effective evaluation boundary. Strict API requests require enough full signal bars before a dated start. The coverage check enumerates completed windows through the earlier of now and the requested inclusive end date's next UTC midnight. It checks the entire supplied warm-up prefix and evaluation period. An undated run begins after warm-up within the available history. Only exploratory runs may shift a requested start for insufficient warm-up. Check their effective bounds and validation warnings.

For intraday equities, Sharpe and Sortino use regular-session-close equity, including scheduled early closes. Daily equity data is aligned to the regular session calendar, and intraday and daily crypto data use UTC days. Returns across missing days or sessions are excluded. Unknown equity calendars leave daily risk ratios unavailable. For longer intervals the simulator uses the available candle observations. The risk metrics require at least 30 observations and positive equity throughout, with a nonzero denominator where applicable. The risk-free rate and downside target are both zero. CAGR requires at least 365 elapsed days and positive final equity.

The API also reports annualized sample volatility, average-win divided by absolute average-loss payoff ratio, the longest drawdown in evaluation bars, and recovery factor measured as net profit over the largest absolute peak-to-trough equity decline. Break-even trades end both win and loss streaks. An undefined ratio is returned as null.

Cash-hours calendars for US and Indian equities use the existing XNYS and XBOM mappings. NSE exceptional sessions and nonstandard timestamps can reduce the usable sample. NSE times are estimated from XBOM. Funding, stock borrow and intrabar sequencing are excluded.

## Signal and execution clocks

Persisted bars carry actual close timestamps. Forming bars and aggregates missing expected source observations cannot execute. Indicators, rolling channels, warm-up and trailing stops use only full intraday observations. A completed short session bar can fill a prior order, trigger protection or mark equity. It cannot generate a signal. The simulator rejects overlapping closes. A full signal is consumed only at the next eligible open, including an open coincident with the preceding close. Daily, weekly and monthly provider bars use the last scheduled close in the calendar period. Direct Python callers must supply confirmed bars with closing metadata for irregular sessions. Without it the simulator assumes nominal interval spacing.

## Price basis

Strict equity simulations require a verified split-adjusted series and a supported calendar. Estimated NSE schedules and total-return prices require exploratory mode. A split-adjusted series uses constant adjusted units for prices, positions and the benchmark. No split multiplier or cash dividend is applied again. A total-return series embeds the dividend adjustment in the historical price path. Neither basis represents historical raw fills. A raw, dividend-only, unknown or incomplete equity basis is refused in strict mode. Exploratory results carry a warning. Verification relies on provider metadata and local basis revisions.

## Risk and costs

Commission and slippage default to zero. Both entry and exit are taker fills. With per-side combined rate c, entry P and stop S, each unit risks abs(P - S) + c(P + S). Divide current equity times risk fraction by that value and cap the result at allocated capital divided by P(1 + c). Round down to the permitted step. Research uses eight theoretical decimal places. Venue simulations require explicit instrument-bound tick, lot step, minimum quantity and notional, fractional eligibility, short permission and optional maximum size on raw crypto data. A protective price is rounded away from entry before sizing. Venue assumptions are caller supplied, not inferred from the manual ledger defaults.

Realized R equals net P&L divided by initial modeled risk. Gap excess reports the gross adverse difference between the active stop and its gap fill. Fees and slippage are recorded separately. Intrabar stop times are assigned to the bar opening timestamp because the crossing instant is unknown. Final liquidation uses the closing timestamp.

## Evidence and observation times

Calendar labels stay in the dataset. Scheduled equity opens govern execution and close times govern equity marks. The initial capital point precedes the first closing valuation. Intrabar stops report an interval and null exact time and duration. A known opening gap uses the open. See the [financial report](verification/FINANCIAL_CORRECTNESS.md) for examples and limits. The low-level Python simulator expects prepared inputs. Use the API or the validated study path for coverage enforcement.
