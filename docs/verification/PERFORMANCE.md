# Performance verification

See the [main branch cleanup measurements](CODE_CLEANUP_REPORT.md#performance) for observed times and limitations. Use disposable data throughout.

- Run `uv run --no-sync python scripts/benchmark_research.py` from the project root after installing locked dependencies. Set `TRADELY_BENCH_RUNS` to control repetitions. Compare revisions with the same interpreter, dependencies, synthetic frames and strategy parameters. Alternate the order to limit warmup and load bias.
- With Vite running locally and the browser extra installed, run `uv run --no-sync python scripts/benchmark_chart_engine.py --channel chromium` to measure chart paints, replay steps and canvas cleanup.
- After building the frontend, run `uv run --no-sync pytest -s frontend/tests/browser/test_superview.py -k ten_thousand_bars` to measure navigation, playback and heap use against the disposable server. The test also checks that returning from News does not refetch history.

Record the revision, machine, runtime versions, number of repetitions and any competing workloads. Synthetic fixtures exclude upstream provider latency.
