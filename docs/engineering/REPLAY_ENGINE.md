# Replay engine

SuperView replay presents historical candle data in a controlled chart state. The replay experience should not expose future bars as available context while stepping through earlier history. Replay-safe drawings and independent navigation are workspace requirements; the current implementation and tests are authoritative for specific behavior.

See [Replay Engine Specification](../REPLAY_ENGINE_SPECIFICATION.md), [Replay Causality Audit](../REPLAY_CAUSALITY_AUDIT.md), and the [SuperView guide](../workspaces/SUPERVIEW.md).