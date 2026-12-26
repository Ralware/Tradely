# Design system

## Source of truth

`frontend/src/styles/tokens.json` is the single source of design tokens. `frontend/scripts/build-theme.mjs` generates `frontend/src/styles/theme.css` (CSS custom properties for `:root[data-theme=dark]` and `light`) and the typed runtime store `frontend/src/styles/theme.ts` (`tokens.colors`, `tokens.chart`, `subscribeTheme`, `setTheme`). Do not edit `theme.css` by hand; edit `tokens.json` and run `npm run build:theme` (`npm run build` regenerates it first).

Colour tokens are emitted as raw RGB channel triples (`--c-bg: 0 0 0`). CSS must therefore always wrap them: `background: rgb(var(--c-bg))`, `color: rgb(var(--c-muted))`, `rgb(var(--c-surface2) / .6)`. Chart tokens (`--ch-*`) are full colour values (`--ch-background: #000000`) and are used directly.

## Semantic tokens

| Group | Tokens |
|---|---|
| Surfaces | `bg`, `sidebar`, `panel`, `surface`, `surface2`, `elevated`, `input`, `hover` |
| Lines | `border`, `borderSoft`, `borderStrong`, `borderActive`, `grid` |
| Text | `text`, `muted`, `faint`, `axisText` |
| Accent | `accent` (#2962FF), `accentInk`, `focus` |
| Market | `up`, `down`, `marketBlue`, `amber`, `warningBorder`, `positive/negative` text and fills |
| Chart | `chart.background`, `chart.grid`, `chart.border`, `chart.axisText`, `chart.crosshair`, `chart.tooltip`, candle up/down and wick colours |

Dark is the default theme (TV near-black). Light mirrors TradingView's light theme (white canvas, #F0F3FA panels). The `ThemeToggle` and the persisted `tradely.theme` preference switch both at runtime; charts re-read `tokens.chart` through `subscribeChartTheme`, so an open chart re-themes without reload.

## Components

| Component | Spec |
|---|---|
| Toolbar (`superview.css .tv-toolbar`) | 40px, borderless text buttons, 1px dividers, TV-style tabs |
| Drawing rail | 52px, 40px icon targets, pressed state = `surface2` fill |
| Right icon rail (`workstation.css`, chart workspaces only) | 52px, round 40px bordered buttons |
| Tables (`WatchlistTable`, `TradesTable`, `TransactionsTable`) | 32px rows, tabular numerals right aligned, sortable headers, keyboard selection |
| Buttons (`common/Button.tsx`) | 32px secondary/primary, 6px radius, accent-filled primary |
| Dialogs (`common/Dialog.tsx`) | flat 48px header, elevated surface, 4px option geometry |
| States (`common/States.tsx`) | compact muted loading/empty/error text, no illustrations |
| Badges | 11px, 4px radius, semantic tones |

## Typography and motion

System UI stack from `tokens.json` `fontFamily.sans` (-apple-system, BlinkMacSystemFont, Segoe UI, ...); 12px labels, 14px UI text, 18px page titles, 40px analysis price. Numerals use `font-variant-numeric: tabular-nums`. Motion stays at the existing durations and is disabled under `prefers-reduced-motion`.
