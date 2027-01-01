# Tradely icon migration

## Scope and conventions

All five workspaces use named imports from lucide-react 1.98.0. There are 88 distinct icon imports across the frontend and Vite configuration. The build includes the Lucide license under `dist/licenses`. The CSS tokens in `frontend/src/styles/index.css` set a 1.75 stroke, 18px standard size, 16px compact size, 20px navigation size, 24px large size and 12px metadata size. Inline icons inherit text color and are hidden from assistive technology. Existing accessible button labels, keyboard behavior and toggle state remain on the controls.

- **Navigation** uses List, ChartCandlestick, BriefcaseBusiness, FlaskConical and Newspaper, shared with the SuperView workspace menu. The existing small-screen sidebar still uses text-only navigation.
- **SuperView** uses a typed action map and a complete map keyed by the 23 drawing kinds. The system distinguishes exit fullscreen, exit focus, drawing visibility, replay stepping, drawing selection, undo, redo, date and chart fitting. The specialized drawing commands use the closest Lucide representation with their original labels.
- **Watchlist** uses Lucide controls for adding, filtering, closing, collapsing, sorting, refreshing and removing. The market status dot and stale clock use Lucide. Quote values and signs remain text.
- **Portfolio** uses Lucide for refresh, position details, closing, analysis, history, confirmation and transaction deletion. Buy and sell labels and financial values are unchanged.
- **Backtesting** covers configuration, running and cancelling, job states, disclosures, studies, statistics, trade history, pagination, exports and shared chart zoom and pan controls.
- **News** covers filtering, sorting, searching, refreshing, publication times, outbound links and existing bullish or bearish classifications. The clock is 12px with a 6px gap before the timestamp and additional clearance after the separator.
- **Shared controls** retain native select, checkbox, date, search and details behavior. Vite renders named Lucide components into local CSS image variables for form controls that cannot accept child SVG elements. The date indicator uses the native clickable picker area on WebKit and Chromium. Other engines retain their platform date picker. Progress strips and motion preferences remain intact.

## Removed and retained graphics

Removed the chart and workspace path strings, inline toolbar SVGs, CSS-drawn disclosure and select arrows, hand-authored checkbox and select data URLs and control glyphs for close, stale data, sort, links, pan, zoom, replay and overflow. No other icon library was present. The source scan found no remaining text-icon controls.

The Tradely mark in AppShell and tradely.svg is branding. TechnicalDistribution gauges, TimeSeriesChart plots and markers, chart canvases, indicator drawings and market annotations encode data. Layout separators, native form mechanics, active-state strips, loading bars and skeletons have no icon role. Mathematical characters, punctuation and data formatting are preserved. No backend, trading calculations or market adapters changed.

## Verification

The production build, TypeScript project build, ESLint and 260 Vitest tests passed. The two browser suite partitions passed 37 and 84 tests with nine opt-in cases skipped. The final focused rerun passed 15 tests with two opt-in cases skipped, including a passing additional timestamp regression at 390px and 1280px. Tests cover five navigation icons, chart control sizing and accessible names, all drawing group menus, Escape focus return, form affordances, responsive layouts and existing workspace interactions. Browser coverage uses Chromium and fixtures. No claim of exhaustive manual testing across browsers or live accounts is intended.

The main JS chunk changed from 108.94 to 111.48 kB gzip. SuperView changed from 50.83 to 54.15 kB gzip. Lazy loading remains enabled. No runtime registry or dynamic icon imports are used.

## Files

- `frontend/package-lock.json`
- `frontend/package.json`
- `frontend/src/components/analysis/StockNewsPreview.tsx`
- `frontend/src/components/analysis/Technicals.tsx`
- `frontend/src/components/backtesting/BacktestDisclosure.tsx`
- `frontend/src/components/backtesting/BacktestResults.tsx`
- `frontend/src/components/backtesting/ExperimentLibrary.tsx`
- `frontend/src/components/backtesting/ExperimentTrades.tsx`
- `frontend/src/components/backtesting/JobTrackingActions.tsx`
- `frontend/src/components/backtesting/ResearchStudy.tsx`
- `frontend/src/components/backtesting/StrategyPresets.tsx`
- `frontend/src/components/charts/ChartIcon.tsx`
- `frontend/src/components/charts/ResearchIndicatorSettings.tsx`
- `frontend/src/components/charts/TimeSeriesChart.tsx`
- `frontend/src/components/charts/drawing/DrawingTools.tsx`
- `frontend/src/components/common/States.tsx`
- `frontend/src/components/layout/AppShell.tsx`
- `frontend/src/components/layout/workspaces.ts`
- `frontend/src/components/portfolio/ClosePositionDialog.tsx`
- `frontend/src/components/portfolio/PositionDetailPanel.tsx`
- `frontend/src/components/tables/TradesTable.tsx`
- `frontend/src/components/tables/TransactionsTable.tsx`
- `frontend/src/components/watchlist/InstrumentOverview.tsx`
- `frontend/src/components/watchlist/WatchlistSidebar.tsx`
- `frontend/src/pages/BacktestingPage.tsx`
- `frontend/src/pages/NewsPage.tsx`
- `frontend/src/pages/PortfolioPage.tsx`
- `frontend/src/pages/SuperViewPage.tsx`
- `frontend/src/pages/WatchlistPage.tsx`
- `frontend/src/styles/index.css`
- `frontend/src/styles/superview.css`
- `frontend/src/styles/watchlist.css`
- `frontend/vite.config.ts`
- `frontend/tests/browser/test_icons.py`
- `docs/lucide-migration.md`
