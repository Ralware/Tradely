# Replay engine specification

Replay uses completed provider bars and their authoritative close timestamps. Select **Replay**, click a completed candle on the chart, then select **Play**. The native crosshair snaps its three-pixel white selection line to the eligible candle. A click chooses a start while dragging or zooming remains available. The selected candle becomes the replay cursor. Arrow keys step in either direction and Space toggles playback when focus is outside interactive controls. The footer provides explicit buttons, speeds from 0.25× to 10×, restart and exit. **Go to date** is ordinary chart navigation.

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

The viewport keeps its own following state. Initial replay preserves the view's existing mode. Wheel zoom, a drag or double-click scale reset releases following. The explicit **Follow cursor** control recenters the chart and reactivates following. Manual range restoration uses existing timestamps to account for replaced data. The chart library constrains the requested range when rewinding removes every bar at the previously visible time.

Replay requires completed bars with valid close boundaries. Legacy or invalid rows without these boundaries are excluded and reported. The current charting front end supports completed-bar research. A historical OHLC bar supplies no observation of the path between its open and close.
