# Tradely redesign contract (TradingView visual language)

TradingView is the visual spec; the Tradely repo is the functional spec. Do not add, remove or rename features, routes, columns, buttons or data. Never fabricate data or add placeholder controls. Keep every existing test passing (`aria-label`s, roles, text that tests query). Do not edit files outside your ownership list.

## Tokens (single source: `frontend/src/styles/tokens.json` -> generated `frontend/src/styles/theme.css`)

CSS variables (already mapped to Tailwind as `terminal-*` colours):

| Use | Dark | Light |
|---|---|---|
| App/chart background | `var(--c-bg)` `#131722` | `#FFFFFF` |
| Sidebar | `var(--c-sidebar)` | same as bg |
| Panel / card | `var(--c-panel)` `#1E222D` | `#F8F9FD` |
| Input | `var(--c-input)` `#131722` | `#FFFFFF` |
| Secondary surface (pills, segmented buttons, raised buttons) | `var(--c-surface2)` `#2A2E39` | `#E0E3EB` |
| Hover | `var(--c-hover)` `#2A2E39` | `#F0F3FA` |
| Border | `var(--c-border)` `#2A2E39` | `#E0E3EB` |
| Strong border | `var(--c-border-strong)` `#363A45` | `#D1D4DC` |
| Text | `var(--c-text)` `#D1D4DC` | `#131722` |
| Muted text | `var(--c-muted)` `#B2B5BE` | `#5D606B` |
| Accent (links, selected, focus) | `var(--c-accent)` `#2962FF` | `#2962FF` |
| Positive / Negative | `var(--c-green)` `#089981` / `var(--c-red)` `#F23645` | same |
| Amber / warning | `var(--c-amber)` | `#E08A00` |
| Radii | `var(--radius-control)` 4px, `var(--radius-card)` 6px, `var(--radius-pill)` 20px | |

Font: `var(--font-sans)` (system / Trebuchet / Roboto). Never hardcode hex colours in components; use tokens or the Tailwind `terminal-*` / `chart-*` classes. In TS use `tokens.colors.*` / `tokens.chart.*` from `src/styles/theme.ts`.

## TradingView component specs (observed 2026-12-26 on tradingview.com, dark + light)

- Base font 14px; tables and dense UI 12–13px; section labels 12px, weight 500, muted, **normal case** (no uppercase tracking).
- Page/workspace header bar: height 48px, background = app background, 1px bottom border `--c-border`, title 16–20px weight 600 (no oversized display headings). Toolbar buttons: height 32–34px, radius 6–8px.
- Buttons: secondary = `--c-surface2` fill, no border, text `--c-text`, radius 6px, padding 0 12px, height 32px. Primary = `--c-accent` fill, white text. Icon button: 32–40px square, radius 6px (pill 20px only for round icon buttons), hover `--c-hover`.
- Segmented controls (timeframes, ranges): contiguous pills with 1px gaps, height 34px, radius 8px, selected = `--c-surface2` + 1px inset `--c-border-strong` + weight 600.
- Inputs/selects: height 32px, background `--c-input`, 1px `--c-border` border, radius 4px, 14px text, focus = 1px `--c-accent` border + subtle ring.
- Tables: header 12px weight 500 muted, normal case, row height 30–36px, 1px `--c-border` header rule, hairline row separators (`--c-border-soft`), hover row `--c-hover`, numbers right aligned tabular. Avoid enclosing every table in a bordered card; use flat panels with a single border or none.
- Tabs: underline style — 14px, selected weight 700 with 2px `--c-accent` bottom border; hover text `--c-text`.
- Dialogs/popovers: background `--c-elevated` (dark `#2A2E39`), radius 6–8px, 1px `--c-border-strong`, shadow `var(--shadow-overlay)`, title 16px 600, padding 16px.
- Menus: item height 30px, radius 4px, hover `--c-hover`, 13px.
- Badges: 12px, radius 4px, muted background.
- No glassmorphism, gradients, big cards around sections, oversized headings, or decorative shadows.

## Verification (mandatory)

1. `cd D:\Tradely\frontend; npm.cmd test` (vitest; must stay green) and `node node_modules\typescript\bin\tsc -b` (no output = ok).
2. Screenshots: a fixture app is already running at `http://127.0.0.1:5273` (Vite, fixture backend on :8011). Use the repo venv python (has Playwright):
   `$env:TRADELY_BASE='http://127.0.0.1:5273'; & D:\Tradely\.venv\Scripts\python.exe D:\tradely_tools\capture.py <outdir> --width 1440 --height 900 --theme dark --pages watchlist,analysis,superview,portfolio,backtesting,news --wait 5000`
   (`--pages` accepts comma list; `--theme light` for light). Then open the PNGs with the image viewer and actually compare against the TradingView references in `D:\tradely_tools\tv_ref\*.png` (and the user's chart screenshot `C:\Users\Ral\.manus-desktop\prod\uploads\7fh1do5Q485ovYut9JNwuL\CNjP9v1swFnVygdyQzX1DZ\1-pasted_file_qinYNW_image.png`). Never write into `D:\Tradely\frontend` via capture. Do not commit screenshots.
3. Repeat capture/compare at 1280x800 and 1366x768 for your workspace; check light theme for unreadable text.
