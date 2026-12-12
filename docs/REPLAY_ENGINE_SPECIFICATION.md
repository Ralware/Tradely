# Replay engine specification

Replay uses completed provider bars and their authoritative close timestamps. Select **Replay**, then choose a completed candle on the chart or enter a UTC start time. The date selector chooses the last completed candle at or before the entered time. The selected candle is the first visible replay observation. Arrow keys step in either direction and Space toggles playback when focus is outside interactive controls. The footer provides explicit buttons, speeds from 0.25× to 10×, restart and exit.

| State | Available transitions |
| --- | --- |
| Live | Select a starting candle |
| Selecting start | Begin from a valid candle or cancel |
| Paused | Step, play, restart, switch timeframe or exit |
| Playing | Tick, pause, step, restart or exit |
| Finished | Step backward, restart, switch timeframe or exit |

`freezeTimeline` holds validated chronological candle copies, their close times, and the dataset identity. Its prefix view implements the rendering boundary. A replay chart source has no live quote, forming candle, server clock offset, or market status. The playback interval drives the reducer only. All market time shown during replay comes from the timeline.

The renderer and each calculator get the prefix ending at the current cursor. SMC and SuperTrend preserve committed forward state where possible. Squeeze reuses unchanged prior points. Backward movement truncates compatible state or recomputes from the current prefix. Restart uses the clock and candle for the selected start. Settings changes refresh the calculations from the same prefix.

A timeframe switch pauses the session. Its request is bounded by the original session’s last completed close. The new timeline must be for the same listing, provider, adjusted-price basis, and session policy. The new cursor includes only bars closed by the existing replay instant. Each visited timeframe retains its frozen dataset. Provider retention can make another timeframe unavailable at the current cursor. It stays on the existing timeline when that occurs. Selecting another instrument requires exiting the current session.

Replay requires completed bars with valid close boundaries. Legacy or invalid rows without these boundaries are excluded and reported. The current charting front end supports completed-bar research. A historical OHLC bar supplies no observation of the path between its open and close.
