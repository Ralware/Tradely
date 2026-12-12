# Replay causality audit

| Boundary | Enforcement |
| --- | --- |
| Provider | The candle repository stores completed observations and closing times. Historical queries use a timezone-aware end bound. |
| Session | Replay freezes a compatible completed dataset and excludes forming observations, invalid timestamps and nonchronological closes. |
| Cursor | The clock is the authoritative close of the latest available bar or the retained instant after a timeframe change. |
| Render | Only the prefix is passed through the replay variant of the chart contract. Native autoscaling, crosshair, OHLC and the current-price marker read that series. |
| Live services | Replay releases its shared candle poll subscription. The chart render contract contains frozen history only. |
| Structure | Later pivot confirmation can add a drawing anchored to a prior pivot. Rewinding reconstructs the earlier drawing set without later pivots or mitigations. |
| Higher timeframes | Aggregates use available source candles only. Crypto confirmation requires the declared bucket close and complete contiguous coverage. Other markets use a conservative period transition when the aggregate’s exact boundary is absent. |
| Price marker | Reads the most recent revealed close and the candle body color, including any enabled SMC recolor. Replay does not subscribe to the countdown timer. |
| Additional chart types | The active type projects the same OHLC anchor prefix into bars, closes or measured volumes. The view switch replays the existing prefix into the selected native series. |
| Comparison studies | The secondary history is frozen within the replay session. Comparison values require matching opening timestamps and a secondary candle confirmed by the primary close. |
| Drawing tools | Replay drawing edits have an effective close. Magnet and measurements use available bars. Rewind restores the revision at the earlier close. The chart- and data-basis-scoped live store changes only through the explicit copy action. |
| Volume profile and alerts | Profile bins use revealed OHLCV and the selected range. Browser price alerts consume compatible live observations only. |
| Viewport | Manual panning and zooming suspend following. Changing the visible range never changes the replay clock or reveals another observation. |

The randomized suffix tests run all three calculators against frozen timelines with drastically altered future candles. They compare rendered indicator data and SMC drawings with clean independent prefix calculations across forward and backward cursor movements. Fixed tests cover invalid close times, high-frame confirmation, gap invalidation, Bollinger compatibility, historical clock preservation, replay transitions and marker timer cleanup.

Historical observation time in completed-bar mode means the bar’s exchange close. Provider publication timestamps and all historical versions of revised bars are not retained as a point-in-time feed. A frozen session uses the dataset revision available when it starts and applies that revision consistently. A compatible new timeframe can use a separately frozen revision from the bounded request. The system does not reconstruct the introduction time of every historical correction or split adjustment.
