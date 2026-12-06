# Candle close countdown

The countdown is based on a known expected close boundary minus synchronized browser time, floored at zero. The browser estimates its offset from the local backend using request midpoint timing. It recomputes from absolute timestamps on every tick and when visibility returns.

Binance supplies a kline close boundary. Yahoo equity boundaries follow an exchange calendar and the requested timeframe. Weeks and months use calendar boundaries. A zero countdown means awaiting confirmation until a valid final observation arrives. Market closure is shown separately.

The price marker shows the current observed price and the countdown. The control also shows the expected closing time in exchange time, UTC, IST or system local time. The chosen display timezone is a local preference. A timer update has no network side effect.
