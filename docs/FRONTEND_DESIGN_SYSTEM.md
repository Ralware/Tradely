# Frontend design system

`frontend/src/styles/tokens.json` is the source for Tailwind's Tradely colors and chart defaults. All major workspace surfaces, the sidebar, the header, and the chart use pure black. A visible separator indicates the edge of a panel. Inputs, hover, and selected states carry the elevation and focus cues.

| Role | Color |
| --- | --- |
| Background, sidebar, panel, surface | `#000000` |
| Input, hover, selected | `#080808`, `#101010`, `#141414` |
| Border, strong border | `#202020`, `#292929` |
| Primary, secondary text | `#F5F5F5`, `#A1A1AA` |
| Accent, positive, negative, warning | `#1685FF`, `#00C78A`, `#F04452`, `#C4A15A` |
| Bullish and bearish chart candles | `#1685FF`, `#F5F5F5` |

## Workspace structure

Desktop navigation is a 56 px rail by default and expands to 208 px. Global ticker search stays in the 48 px workspace header. Under 640 px a native drawer exposes the same destinations. Sidebar expansion is the shell-level preference. Indicator and strategy settings remain in their relevant workspaces.

Analytics keeps the plot first, with a resizable watchlist on wide viewports, and technical research and news below. Watchlist and Portfolio use compact, aligned table rows with horizontally scrollable wrappers where needed. Backtesting groups setup, performance, curves, trades, and comparison by task. News places date and instrument filtering next to the headlines. Core titles, actions, status, and loading share spacing and typography across workspaces.

## Numbers and interaction states

Use tabular numerals and right alignment for financial columns. Keep precision, units, and sign from the existing formatter for the underlying data. An icon, label, or sign supplements color for any critical financial state. Hover, selected, keyboard focus, pending, provider error, partial results, and empty results use distinct treatments. Preserve valid data during refreshes when its instrument, timeframe, and request identity are current.

The global focus outline uses accent blue. Filled blue actions and small chart labels use black text for contrast. Overlay controls keep readable labels and visible focus states. Compact desktop typography uses the existing Inter/system stack, and mobile controls have enlarged targets where dense workspace geometry permits.
