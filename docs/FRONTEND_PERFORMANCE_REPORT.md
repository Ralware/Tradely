# Frontend performance report

The baseline (`ff8c98f`) and revised production bundles ran in Playwright Chromium on the same Windows 11 workstation with an Intel Core i7-1185G7. Both used the local FastAPI and SQLite fixture, a 1440 × 900 recording viewport, and identical warmed daily, weekly, and monthly datasets. The automated capture sampled animation frame gaps, layout shifts, DOM child-list mutations in the main region, and Chrome DevTools Protocol rendering metrics. [Capture runner](../frontend/tests/browser/test_workstation_visual.py)

## Comparable workloads

| Scenario | Build | Frame gap p95 | Largest frame gap | Gaps over 25 ms | CDP layouts | Layout time | Renderer task time |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Six cached timeframe switches | Baseline | 33.4 ms | 66.7 ms | 16 of 111 | 32 | 12.6 ms | 1,854 ms |
| Six cached timeframe switches | Revised | 33.3 ms | 50.0 ms | 6 of 90 | 25 | 9.6 ms | 996 ms |
| Five viewport width changes | Baseline | 33.4 ms | 33.4 ms | 7 of 45 | 55 | 23.0 ms | 289 ms |
| Five viewport width changes | Revised | 33.3 ms | 33.4 ms | 4 of 47 | 56 | 21.9 ms | 261 ms |

In this run, cached switches used 46% less measured renderer task time. Main-region child-list mutations fell from 48 to 25. Both builds held the same canvas through cached switches. The revised regression also held the canvas through a delayed instrument resolution, when previous prices and legend values cleared until the new dataset arrived. Viewport resizing had similar layout cost. The observed layout-shift entries coincided with recent input. The switch workload produced a larger sum of input-associated shift scores in the revised run, from 0.0008 to 0.0781. The chart's reserved area kept its height across switches.

## New layout interactions

| Revised scenario | Frame gap median | Frame gap p95 | Gaps over 25 ms | CDP layouts | Layout time | Main-region child-list mutations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Drag and reverse the Analytics watchlist divider | 16.7 ms | 33.3 ms | 7 of 95 | 237 | 131 ms | 0 |
| Reverse the sidebar six times at 100 ms intervals | 16.7 ms | 33.4 ms | 14 of 59 | 259 | 137 ms | 0 |

The browser reported zero Long Tasks API entries across the sampled workloads. The sidebar and divider change usable workspace width and still incur layout. A drag preview writes width at most once per frame, and the chart batches size changes before repainting. Its canvas identity survived the drag. The sidebar preserved canvas identity in its browser regression. Chart repaint stays synchronized with container dimensions. The median tracked a 60 Hz frame interval, with slower frames during both resize interactions. Results are specific to this capture and workstation.

## Rendering and bundle changes

- Timeframe changes apply a saved or default viewport once. The former screenshot cover and per-frame zoom interpolator no longer run. Current OHLC values render directly from the reconciled dataset.
- Legacy indicator lines are keyed by field, and RSI and MACD panes stay mounted while their inputs change. The existing candle synchronization can still update an individual live bar incrementally.
- The chart resize observer, pointer resize queue, visible-range subscription, crosshair subscription, and document listeners clean up on route exit. A chart's mobile watchlist subscribes when first opened. Baseline and revised fixture runs exercise the quote and candle paths. A long-duration renderer memory soak and latency against production data providers remain unmeasured.
- Vite reports 93.10 → 95.46 kB gzip for the main JavaScript chunk and 9.26 → 11.40 kB for CSS. The Lightweight Charts chunk remained 58.52 kB gzip. CSS and the existing chart library implement the motion system.

The numbers describe one capture per build. Chrome DevTools counters include fixture workload and rendering overhead across the sampled interaction window. Raw entries include frame gaps, layout-shift flags, style recalculations, and renderer task time. [Baseline samples](engineering/frontend-motion/before/frames.json) · [Revised samples](engineering/frontend-motion/after/frames.json)
