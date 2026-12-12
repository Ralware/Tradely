# SuperView drawing tools

Open **Drawings** in the SuperView toolbar to reveal the drawing rail. Choose a line, shape, annotation, measurement, position, or fixed-profile tool. Click or tap the chart to set its anchors. A trendline uses two anchors, a parallel channel uses two baseline anchors and an offset price, and a long or short position uses entry, stop, and target in that order. The preview follows the pointer until the last anchor is placed.

Use **Drawing selection** to hit-test the rendered shape and drag its whole body or an individual handle. Blank chart space retains native panning. Standard cursor hides the crosshair. Crosshair gives ordinary chart navigation. Right-click a drawing to open its actions. The selected drawing toolbar exposes color, width, lock, settings, and delete. Settings include opacity, line pattern, applicable extensions, timeframe scope, visibility, and annotation text. **Manage drawings** lists hidden objects and warns about anchors saved against a different price basis.

Magnet mode checks the nearest loaded bar's open, high, low, and close, as well as visible drawing anchors. A gold outline marks the nearest candidate within 13 CSS pixels. The original price axis remains the anchor scale when the display changes to a close-based chart or volume. Anchors outside the exact active timeframe are projected on the shared time axis when cross-timeframe visibility is selected.

| Action | Control |
| --- | --- |
| Cancel placement, draft movement, or selection | Escape |
| Delete the selected drawing | Delete |
| Undo or redo the last drawing operation | Rail buttons or Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z while the rail is open |
| Step back or forward while in replay | Replay controls or arrow keys |
| Copy a drawing from replay | Copy to live chart in the drawing settings |

## Model and replay

Each versioned live record stores drawing ID, tool, canonical instrument ID, timeframe scope, market-data basis, time and price anchors, style, visibility, lock, creation and modification timestamps, and layer. On disk, anchors are UTC epoch seconds and finite prices. A dataset's routine observation revision does not change its basis. Provider, symbol, adjustment mode, session policy, corporate-action basis revision, and basis status determine compatibility. Listings and adjustment bases retain independent records. A changed basis calls for review because the workspace has no per-anchor corporate-action conversion.

Live records are local to the current browser profile. An in-memory journal isolates each replay session. Every creation, edit and deletion is effective at the candle close observed when it was made. Rewinding restores the prior visible revision and requires all referenced anchors to belong to the data available at the replay cursor. Live drawings remain outside every replay session. The explicit copy command transfers a replay drawing to live storage.

## Geometry and calculations

The drawing primitive renders in the chart's price pane, using Lightweight Charts v5 time and price conversions. It draws the geometry, annotation labels, hit-tested handles, live preview, and snap marker. Pointer handlers bind to the public pane element and capture the pointer for placement or a selected drawing movement. Settings and menus use Tradely's shared form, popover, and dialog components.

A price range is end minus start. Percentage change divides that signed difference by the absolute start price when nonzero. Candle count includes both endpoint bars. Elapsed time is the absolute difference between anchor timestamps. Long risk is entry minus stop, and long reward is target minus entry. For a short position they are stop minus entry and entry minus target. A valid position requires strictly positive risk and reward. The ratio divides reward by risk, with percentages measured against the absolute entry price.
