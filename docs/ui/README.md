# Workstation layout

The shared tokens in `frontend/src/styles/index.css` control the black canvas,
panel borders, neutral labels, keyboard focus and financial gains and losses.
Watchlist uses a resizable quote list beside the selected instrument, with a
drawer below 1024 CSS pixels. Technical ratings come from the backend snapshot.

SuperView uses a 38 px toolbar and footer, 52 px drawing rail and 45 px
utility rail. Keep the blue rising and white falling candles independent
of profit and loss colors. The chart owns its price and time scales.
Use the workspace menu when the main navigation is hidden.

Build the frontend before running the Playwright suite. Use the disposable
database in `frontend/tests/browser/conftest.py` and write review images to
`.screenshots/` or a temporary directory. Never commit signed-in browser data.
