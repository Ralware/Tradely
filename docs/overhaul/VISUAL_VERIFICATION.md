# Visual verification

Method: headless Chromium (Playwright) against the production build served by the FastAPI app with a local fixture database, logged-out, dark and light, plus the live TradingView session in the owner's browser as the reference. All measurements below are computed from the DOM at run time, not estimated.

## Viewports captured

| Viewport | Routes | Result |
|---|---|---|
| 1420x706 (TradingView chart reference size) | superview | No horizontal overflow; toolbar 40px; drawing rail 52px; legend single row |
| 1440x900 | all six routes, dark and light | No horizontal overflow; watchlist row height 32px; zero app console errors (News logs 10 pre-existing CSP violations for remote thumbnails) |
| 1366x768 | all six routes | No horizontal overflow |
| 1280x800 | all six routes | No horizontal overflow |

## SuperView measured geometry

| Element | Tradely (measured) | TradingView (observed) |
|---|---|---|
| Top toolbar height | 40px | 40px |
| Drawing rail width | 52px | 52px |
| Right icon rail | 52px at x=1388 on a 1440 viewport | 52px |
| Right rail button targets | 40px round, 1px border | 40px round, 1px border |
| Chart background (dark) | #000000 | #000000 |
| Selected tab / control fill | #262626 | #262626 |
| Last-price label | #2962FF with neutral countdown box | #2962FF with separate countdown box |
| Bottom bar | range presets (1D...All), Go to date, Fit, UTC, zone clock | same set |

## Differences accepted on purpose

| TradingView element | Reason not reproduced |
|---|---|
| SELL/BUY order ticket, Trade button | Tradely has no trading/execution feature |
| "Get real-time", "Premium", Upgrade, paper-trading panel | No subscription or paper-trading features |
| USDT contract selector, broker/exchange widget | No venue selection feature |
| Watchlist symbol-details panel below the table | Would add a new feature to the Watchlist page |
| Personal candle colour scheme | Tradely keeps its semantic up/down colours |
| `YTD` / `5Y` range presets | Tradely exposes only the ranges the backend already supports |

## Accessibility checks

Keyboard focus stays visible (semantic focus ring); the right rail expands with Enter and remains tabbable; tables keep their ARIA sort/selection roles; dialogs keep focus trapping.
