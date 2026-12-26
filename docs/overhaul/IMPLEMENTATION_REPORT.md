# Implementation report: TradingView-fidelity overhaul

Branch: `feat/tradely-workstation-overhaul`. Scope: presentation only (frontend). No new routes, features, data sources or financial logic; the backend is unchanged.

## Method

The owner asked that the redesign be based on the real TradingView interface rather than assumptions. The live TradingView site was therefore inspected in the owner's signed-in browser (chart workspace, chart + watchlist widget, and the BTCUSDT symbol page). Extracted values (colours, sizes, rail widths, tab and legend structure) are recorded in [references/TRADINGVIEW_REFERENCE.md](references/TRADINGVIEW_REFERENCE.md). Tradely's own pages were then rebuilt to those measurements, keeping Tradely's real data, indicators, drawing tools and controls.

## What changed

| Area | Change |
|---|---|
| Theme system | New `tokens.json` -> generated `theme.css` + typed runtime store `theme.ts`; dark theme re-based on TradingView's near-black palette (#000000 canvas, #262626 controls, #E0E0E0 text), light theme on TradingView light; runtime toggle, persisted, charts re-theme live |
| SuperView | 40px toolbar with TV tab strip (`1m 15m 1h 2h 4h D W M`), borderless tools, divider groups, symbol pill, indicators/alert/replay entries, undo/redo; 52px drawing rail always visible; TV legend (badge, bold name, interval, exchange, status, OHLC + change); dotted grid; blue last-price label with neutral countdown box; 32px bottom bar with range presets and zone clock |
| App shell | Chart workspace navigation moved to a 52px right icon rail with round 40px buttons; other workspaces keep the flat left rail (236px expanded) |
| Watchlist | 32px rows, Symbol / Last / 24h Change / 24h % / sparkline columns, coloured circular symbol badge, bold symbol + muted name, tabular right-aligned numbers, compact toolbar |
| Analysis | Symbol-page layout: symbol + large price header, underline tabs (Overview / Technicals / Seasonals / Markets), price-chart card, right watchlist, symbol details footer |
| Portfolio, Backtesting | Flat TradingView panels, 48px headers, compact 32px fields and selects; no form logic changes |
| News | Left filter rail plus card feed with TV panel surfaces |
| Shared components | Button, Select, Field, Dialog, PageHeader, States, Stat, Badge, Card, ColorSwatch re-specified to TV geometry (same props, same behaviour) |

## Notable bug found and fixed

Colour tokens are emitted as raw RGB channel triples. Several stylesheets and the shell stylesheet used `var(--c-x)` directly, which the browser discards, silently dropping backgrounds and borders. All such uses (about 210 across `superview.css`, `analytics.css`, `workspaces.css`, `index.css`, `indicatorCatalog.css`, agent stylesheets) were converted to `rgb(var(--c-x))`, and the design system doc now states the rule.

## Verification

- `tsc -b`: clean. `vitest`: 249/249. Backend `pytest`: unchanged suite passing.
- Real Chromium captures at 1420x706, 1440x900, 1366x768 and 1280x800, dark and light, of all six routes: no horizontal overflow, no console errors from the app.
- See [VISUAL_VERIFICATION.md](VISUAL_VERIFICATION.md), [PERFORMANCE_COMPARISON.md](PERFORMANCE_COMPARISON.md), [TEST_RESULTS.md](TEST_RESULTS.md).
