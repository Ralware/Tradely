# Drawing tools

Drawing tools are part of the shared frontend chart infrastructure used by SuperView. The implemented tool set includes trendlines, rectangles, channels and risk/reward tools. Exact interaction behavior, persistence and supported chart states are determined by current source and tests; this guide does not treat historical repair reports as current verification.

Drawing behavior must remain compatible with symbol changes, independent chart navigation and historical replay. See the [SuperView workspace guide](../workspaces/SUPERVIEW.md), [chart engine](CHART_ENGINE.md), and [replay engine](REPLAY_ENGINE.md).