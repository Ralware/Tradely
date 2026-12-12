# Performance verification

This cleanup pass did not run a new performance benchmark, so it makes no new latency, throughput, or memory claims. Existing benchmark notes in this repository are historical measurements tied to their documented machine, fixtures and code revision; they should not be treated as current production guarantees.

For a reproducible local comparison, use the synthetic-data scripts under `backend/benchmarks/` and the frontend benchmark utilities under `frontend/` where applicable. Record the commit, Python/Node versions, machine, warm/cold state, input size, repetitions, and whether provider/network latency is included. Compare like-for-like runs and distinguish local processing from third-party response time.

Performance-sensitive changes should retain the existing profiling and replay tests. Do not run benchmarks against a user's live database or account data unless the fixture and side effects have been reviewed.
