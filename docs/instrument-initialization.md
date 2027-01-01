# Instrument initialization audit

A new SQLite database and browser profile start with an empty Watchlist and no instrument selected in Watchlist, SuperView, or Backtesting. Search starts when the user enters a query. A direct instrument link or a saved workspace selection can also open an instrument.

## Automatic initialization found

| Source | Previous behavior | Change |
| --- | --- | --- |
| `frontend/src/pages/BacktestingPage.tsx` | Missing or unreadable configuration selected Binance BTCUSDT. The page saved it to localStorage and sent it through history preflight. | The instrument starts empty. The empty state links to the existing search field, and history preflight and Run Backtest require a selected instrument. Valid saved targets and strategy settings still load. |
| `frontend/src/contexts/SelectedInstrumentContext.tsx` | Watchlist opened its first saved row in the absence of a stored selection. SuperView scanned saved rows until it found one with historical data. An in-memory selection could also follow navigation into another workspace and keep quotes active there. | Watchlist and SuperView restore their own saved targets or accept an instrument link. Selection quotes are scoped to Watchlist and start after the listing resolves. |
| `frontend/src/pages/SuperViewPage.tsx` and `frontend/src/styles/superview.css` | The chart stage showed a short placeholder if resolution produced no symbol. | The stage uses the shared empty state and opens the existing symbol picker directly. The toolbar and chart layout stay available. |
| `backend/app/main.py` and `backend/app/instruments/resolver.py` | Importing the backend inserted the bundled catalogue and its aliases into SQLite. | Catalogue initialization occurs on demand through instrument search or lookup. The bundled listing metadata and provider mappings remain available for discovery. |
| `frontend/src/services/analyticsViewStore.ts` | The Watchlist overview used sessionStorage for its last selection and range. Closing the browser could lose that selection. | The view saves to localStorage and migrates the old session value when available. Browser backup includes the new persistent key and can restore it under its existing merge rules. |

Older workspace preferences store instrument identities without recording how they were chosen. That includes Backtesting configurations containing BTCUSDT and Watchlist or SuperView selections made by earlier fallback logic. All valid saved identities are treated as existing selections so deliberate choices survive the upgrade.

## Startup, data, and restore paths reviewed

- **SQLite and migrations.** Schema initialization creates the tables. Identity and provider migrations normalize existing rows and references. No migration or launcher seeds Watchlist membership. Watchlist POST saves an explicit addition, and DELETE removes membership and cancels its queued Watchlist jobs. Removing a row leaves any separately selected chart and research history available.
- **Market data and analytics.** At startup, the backend refresh loops derive instruments from saved Watchlist memberships, open portfolio positions, and active chart viewers. On an empty database these sources yield no instruments. Browser quote polling requires retained IDs. Chart history, technicals, comparison studies, and Backtesting preflight use their workspace's selected or explicitly configured instruments. The browser snapshot warmer starts once the Watchlist contains a saved row, and its downloads are scoped to saved members.
- **News.** News starts with the current Watchlist. Market and asset-class feeds require an explicit choice. Instrument requests follow a News selection, an instrument overview, the current SuperView listing or a backend refresh of user-added Watchlist rows. See the [news guide](news-discovery.md).
- **Browser persistence.** SuperView keeps its own instrument and chart settings in localStorage. Backtesting has separate configuration, preset, draft, and job keys. Recents reflect resolved selections. IndexedDB stores identity-keyed analytics cache entries. Neither an analytics bundle nor a recent symbol becomes the active instrument on startup. Chart drawings, alerts, and study preferences retain their existing storage.
- **Backups.** Startup and shutdown backups create snapshots. A backend restore is explicit and merges rows from the supplied backup, including Watchlist and transactions. Browser restore copies supported keys after validation and only fills missing keys. Restored selections follow the same workspace loading rules as other saved selections.
- **Reference data and fixtures.** Currency metadata, supported quotes, exchange and provider mappings, financial calculations, and symbol examples remain available. Browser backtest scenarios and the browser benchmark explicitly supply their fixture targets.

## Verification

The regression in `frontend/tests/browser/test_fresh_install.py` starts Tradely with a new SQLite file and a new persistent Chromium profile. With background workers enabled, it checks empty workspaces, observes browser requests, and checks the database, browser cache, and stream status. It then adds and selects instruments through the UI, relaunches Chromium and the backend, verifies the three independent selections, and removes the final Watchlist row. It also verifies legacy session migration and that a new profile displays an existing Watchlist without selecting a row. The selection phase uses stubbed market-data responses so the persistence check is deterministic.

The browser suite shares its Playwright driver with the new persistent-profile test. The Backtesting scenarios and motion capture select their fixture instruments through the UI. The preference backup round-trip checks the Watchlist selection key. The browser benchmark supplies its instrument through fixture storage.

Verification passed across 260 frontend tests, 610 backend tests, and 117 standard browser tests. The seven opt-in live-market browser tests ran separately against a disposable database, and the opt-in motion capture passed. The production build, frontend lint, and the Backtesting browser benchmark smoke run also passed.
