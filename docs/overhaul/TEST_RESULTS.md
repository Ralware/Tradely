# Test results

All suites were run after the final UI audit fixes and production rebuild.

| Suite | Command | Result |
|---|---|---|
| Frontend typecheck | `cd frontend && node node_modules/typescript/bin/tsc -b` | Passed (0 errors) |
| Frontend unit & component tests | `cd frontend && npm.cmd test` (Vitest) | **43 test files passed, 249 tests passed** |
| Frontend production build | `cd frontend && npm.cmd run build` | Passed (`theme.css` regenerated + Vite 7 build clean) |
| Backend tests | `cd backend && ..\.venv\Scripts\python.exe -m pytest -q` | **607 passed** (exit code 0) |
| Real-browser UI audit (Chromium) | Playwright audit across all 6 routes, dark & light, 1440x900 & 1280x800 + 1366x768 | **0 horizontal overflows, 0 input-icon overlaps, 0 table th/td padding mismatches, 0 app console errors** (News logs 10 pre-existing backend CSP violations for remote thumbnails) |

## Test updates

- `frontend/src/components/charts/CurrentPriceMarker.test.ts`: updated `axisLabelColor` assertions to expect `tokens.colors.accent` (`#2962FF`) matching TradingView's blue last-price axis badge. No tests were skipped or weakened.
