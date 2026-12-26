# TradingView visual reference (observed 2026-12-26)

TradingView is the visual specification for this overhaul. Every value below was read from the live site in a signed-in Chromium session (the owner's browser) at 1420x706 and 1440x900, dark theme, using computed styles, bounding boxes and pixel crops. No screenshot files are committed; only these extracted values are recorded.

## Pages observed

| Page | URL | Use in Tradely |
|---|---|---|
| Chart workspace (SuperView) | `https://www.tradingview.com/chart/YRaE2i2H/?layout=Primary` | `SuperView` chart chrome: toolbar, drawing rail, legend, price scale, bottom range bar |
| Chart with watchlist panel | same chart, Watchlist widget opened on the right rail | `Watchlist` table rows, columns and symbol badge |
| Symbol page | `https://www.tradingview.com/symbols/BTCUSDT/` | `Analysis` workspace: symbol header, underline tabs, price chart card, right watchlist, symbol details |
| Watchlists | `/watchlists/` returned 404 for this account | Watchlist is only rendered as a right-panel widget; Tradely keeps its existing page and restyles it as that widget |

## Dark theme values

| Element | Observed value | Tradely token |
|---|---|---|
| App / chart background | `#000000` | `bg`, `sidebar`, `chart.background` |
| Panel (watchlist column, dialogs base) | `#0F0F0F` | `panel`, `input` |
| Control fill (selected tab, symbol pill hover, toolbar pills) | `#262626`, radius 6px | `surface2`, `border`, `tooltip` |
| Hover row | about `#1C1C1C` | `hover` |
| Primary text | `#E0E0E0`, 14px UI, 600 weight for symbol names | `text` |
| Secondary text | `#A6A6A6` | `muted`, `axisText` |
| Tertiary text (labels, time axis) | `#7A7A7A` | `faint` |
| Grid lines | dotted, `#1F1F1F` | `grid` |
| Last-price label and price line | `#2962FF`; countdown in a separate neutral box | `colors.accent`, `surface2` |
| Up / down | green / red candles and values | existing semantic up/down tokens (unchanged) |

## Geometry

| Element | Observed |
|---|---|
| Top toolbar | 40px tall, borderless text buttons, 1px dividers (`#262626`) between groups |
| Symbol pill | rounded-full, bold symbol, separate round "+" button |
| Timeframe tabs | plain muted text `1m 15m 1h 2h 4h D W M ⌄`; selected tab on a grey rounded rect |
| Drawing rail (left) | 52px wide, 40px icon targets, muted icons, hairline group dividers |
| Right icon rail | 52px wide, round 40px bordered buttons |
| Legend | icon badge, bold symbol, `· interval · exchange`, status line, then `O H L C` change row |
| Bottom bar | `1D 5D 1M 3M 6M YTD 1Y 5Y All`, Go to, clock `19:42:40 UTC+5:30` |
| Watchlist rows | about 31px, columns Symbol / Last / Chg / Chg%, bold symbol with muted name, coloured coin badge |

## Notes

The owner's TradingView chart uses a personal blue/white candle scheme and custom indicators; Tradely keeps its own candle colours and its own real indicators. TradingView's SELL/BUY order ticket, "Get real-time" upsell and USDT contract selector were deliberately not reproduced because Tradely has no trading, subscription or venue-selector feature.
