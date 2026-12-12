# SuperView functional repair

## Root causes

The local Vite frontend on port 5173 was proxying to a Tradely API process on port 8001 that had started before the SuperView backend changes. The proxy was forwarding requests correctly. In Edge on ALGOUSDT 1D, both requests returned HTTP 200. The preferences response had only `mlma`, `smc` and `legacy`, so the editor waited indefinitely for packages the server could never return. The candle response carried a valid Binance dataset identity and prices, but its completed rows omitted `expected_close_at`, so the replay timeline correctly rejected them.

A separate compatibility issue remained after the API restart. The real prepared ALGOUSDT snapshot had 2,730 prices from dataset revision 5 and zero close timestamps. The raw market response for the same revision had all 2,730 authoritative closes. The database and its price records were available. The missing metadata came from the older serialized snapshot. Some incomplete browser-cache entries could also be reused from the candle service after a nominal refresh. Finally, the replay handler had an early return for absent identity and chart selection required one exact library event shape.

The old local services were stopped and restarted through the Tradely launcher. The current instance at `http://127.0.0.1:5173` serves both research packages and the repaired candle data through the real API.

## Repairs

- `SymbolSelector.tsx`, `AnalysisWorkspace.tsx`, `SuperViewPage.tsx`, `AppShell.tsx`, and `PageHeader.tsx` now place the accessible ticker-only pill in each chart workspace. Analytics places the instrument name beside it and the quote beneath it. The global topbar is gone. Mobile navigation sits inside each workspace’s existing header.
- `chart_indicators.py` defines the versioned settings contract. `scripts/export_indicator_schema.py` exports a checked-in browser fallback, checked for drift by the backend test suite. The browser validates both API definitions and values. It distinguishes loading, persistence-ready, incompatible, request-failed, saving and save-failed states. A failed or outdated API still offers the complete editor and explicitly labels session-only changes.
- `useChartCandles.ts`, `replayHistoryMetadata.ts`, and `replayEngine.ts` validate identity and basis, finality, authoritative timestamps, chronological ordering, and playable count before enabling Replay. Legacy caches can still display their prices during refresh. The repair bypasses the stale response and backfills eligible prepared browser rows only when the dataset revision and entire OHLCV observation match the authoritative row. It retains the fingerprint and never infers exchange close times from a nominal duration.
- `ResearchChart.tsx` accepts supported chart time representations and uses the actual price pane geometry when an event omits its pane index. It reports invalid targets, follows newly revealed bars until the user pans away, and offers a return to the cursor. The render and indicator inputs still contain only the revealed prefix.
- SuperView uses Tradely’s custom Select for timeframe, playback speed and timezone. The UTC date/time field uses the shared calendar picker. Indicator settings use shared inputs, checkbox styling, focus treatment and inline validation. Date pickers, menus, tooltips, overlays, numeric controls, scrollbars and color sliders were reviewed across the workspaces.

## Real market evidence

All 20 direct requests returned the expected canonical listing, verified dataset basis, and authoritative close times throughout the returned history. Counts include completed candles in the requested 14-day window.

| Instrument | 1H | 2H | 4H | 1D |
| --- | ---: | ---: | ---: | ---: |
| ALGOUSDT · Binance Spot | 349 | 174 | 87 | 14 |
| BTCUSDT · Binance Spot | 349 | 174 | 87 | 14 |
| ETHUSDT · Binance Spot | 349 | 174 | 87 | 14 |
| RELIANCE · NSE | 70 | 40 | 20 | 10 |
| AAPL · NASDAQ | 70 | 40 | 20 | 10 |

The browser suite used the running Tradely app and its existing candle database. Actual provider observations were used for ALGOUSDT in Edge, Chrome, and Firefox. Edge also exercised the replay workflow on BTCUSDT 2H, ETHUSDT 4H, RELIANCE 1H and AAPL 1D. Both raw and refresh reads for full ALGOUSDT 1D returned all 2,730 close times. Returning to the chart through the sidebar reused the browser candle cache. An Edge run loaded the real legacy ALGOUSDT snapshot from IndexedDB before releasing the market request, showed preparation with Replay disabled, then persisted all 2,730 authoritative closes under the original fingerprint. Replay started after validation.

## Verification and evidence

On real ALGOUSDT candles in Edge, saving ATR and KC changes repainted both indicators without replacing the chart canvas or moving the replay cursor. Both values survived a browser reload. The real-app check restored the earlier preference values afterward. The settings endpoints saved both packages on an isolated SQLite database served by FastAPI. An invalid ATR value returned HTTP 422. A full server process restart preserved both changes and the Analytics preferences. Browser regression cases verify persisted settings, temporary settings without a write, request and save failures, missing dataset identity, incomplete close metadata, API recovery, and settings changes during replay without replacing its chart canvas or moving its cursor.

Evidence is in the local `.work/superview-repair-evidence` directory. The screenshots include ALGOUSDT 1D settings, replay start-selection and playback in all three browsers, plus the calendar, symbol dialog, selected settings, disabled end-of-data playback, mobile views and the major workspace surfaces. Screens showing the user's watchlist are retained locally.


## Limits

Replay is available only for confirmed observations whose dataset and close times can be verified. A provider outage or an archive without reliable close times keeps Replay unavailable until a usable response arrives. The visual review covered Edge, Chrome and Firefox. It used desktop and phone-width browser viewports.

## Changed files

The Vite build also regenerated the checked-in \`frontend/dist\` assets.

- \`backend/app/services/chart_indicators.py\`
- \`backend/tests/test_chart_indicators.py\`
- \`docs/SUPERVIEW_REPAIR_VERIFICATION.md\`
- \`frontend/src/components/analysis/AnalysisWorkspace.tsx\`
- \`frontend/src/components/analysis/IndicatorSettings.tsx\`
- \`frontend/src/components/charts/CandleCountdown.tsx\`
- \`frontend/src/components/charts/ResearchChart.tsx\`
- \`frontend/src/components/charts/ResearchIndicatorSettings.tsx\`
- \`frontend/src/components/common/DateTimeField.tsx\`
- \`frontend/src/components/common/PageHeader.tsx\`
- \`frontend/src/components/instruments/InstrumentSearch.tsx\`
- \`frontend/src/components/instruments/SymbolSelector.tsx\`
- \`frontend/src/components/layout/AppShell.tsx\`
- \`frontend/src/components/layout/WorkspaceHeader.tsx\`
- \`frontend/src/hooks/useChartCandles.ts\`
- \`frontend/src/hooks/useResearchIndicators.ts\`
- \`frontend/src/indicators/indicatorSchema.generated.json\`
- \`frontend/src/indicators/researchRegistry.ts\`
- \`frontend/src/indicators/researchSettings.test.ts\`
- \`frontend/src/indicators/researchSettings.ts\`
- \`frontend/src/pages/SuperViewPage.tsx\`
- \`frontend/src/services/replayEngine.ts\`
- \`frontend/src/services/replayHistoryMetadata.test.ts\`
- \`frontend/src/services/replayHistoryMetadata.ts\`
- \`frontend/src/styles/index.css\`
- \`frontend/src/styles/superview.css\`
- \`frontend/src/styles/symbol-selector.css\`
- \`frontend/src/styles/workstation.css\`
- \`frontend/tests/browser/test_chart_transitions.py\`
- \`frontend/tests/browser/test_journeys.py\`
- \`frontend/tests/browser/test_superview.py\`
- \`frontend/tests/browser/test_superview_real.py\`
- \`frontend/tests/browser/test_workstation_visual.py\`
- \`scripts/export_indicator_schema.py\`
