# SuperView workspace

SuperView is Tradely's advanced charting and research workspace. It uses the shared chart engine backed by Lightweight Charts and supports chart types, configurable studies, volume profile, session highlighting, drawing tools, browser price alerts and historical bar replay.

The drawing tools include trendlines, rectangles, channels and risk/reward tools. Replay uses historical bars and is intended to avoid look-ahead in replay-visible chart state. Drawings can be kept safe across replay, and chart navigation is independent of replay and symbol switching. Consult the [replay engine specification](../REPLAY_ENGINE_SPECIFICATION.md), [replay causality audit](../REPLAY_CAUSALITY_AUDIT.md), and current source/tests for implementation details.

Third-party study attributions and unresolved permissions are listed in [Third-party licenses](../THIRD_PARTY_LICENSES.md). The chart package's attribution, Apache license and NOTICE are preserved in the production distribution.
