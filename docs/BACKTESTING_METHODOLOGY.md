# Backtesting methodology

The simulator computes deterministic indicators from completed candles. Signals execute at the next bar open. Stops are checked against the known bar range and can fill at the open after an adverse gap. Fee and slippage assumptions are charged per side. End-of-test liquidation uses the last completed close. Portfolio accounting and backtest calculations are separate.

A request with a day count evaluates from the corresponding UTC date. The fetch includes earlier history estimated from the configured indicator periods and expected session frequency, within the provider and application limits. No position opens before the effective evaluation boundary. If too few completed candles precede the requested start, the result reports the shorter effective range and the available warm-up count. Requests for the latest data still enforce the current freshness rule.

For intraday equities, Sharpe and Sortino use regular-session-close equity, including scheduled early closes. Daily equity data is aligned to the regular session calendar, and intraday and daily crypto data use UTC days. Returns across missing days or sessions are excluded. Unknown equity calendars leave daily risk ratios unavailable. For longer intervals the simulator uses the available candle observations. The risk metrics require at least 30 observations and positive equity throughout, with a nonzero denominator where applicable. The risk-free rate and downside target are both zero. CAGR requires at least 365 elapsed days and positive final equity.

The API also reports annualized sample volatility, average-win divided by absolute average-loss payoff ratio, the longest drawdown in evaluation bars, and recovery factor measured as net profit over the largest absolute peak-to-trough equity decline. Break-even trades end both win and loss streaks. An undefined ratio is returned as null.

Cash-hours calendars for US and Indian equities use the existing XNYS and XBOM mappings. NSE exceptional sessions and nonstandard timestamps can reduce the usable sample. Funding, stock borrow, intrabar sequencing, and venue order filters are outside the current execution model.
