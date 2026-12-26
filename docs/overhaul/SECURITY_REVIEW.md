# Security review

## Scope

Frontend-only changes (React components, CSS, design tokens, `index.html` / `preferences.html`, `vite.config.ts` public allowlist). No API routes, authentication, middleware or data access changed.

## Findings and actions

| Finding | Severity | Action |
|---|---|---|
| Pre-paint theme script was inline and blocked by the backend CSP `script-src 'self'` (production console error; a saved light theme would flash dark) | Low (correctness, not exposure) | Moved to same-origin `public/theme-boot.js` and added it to the explicit public-asset allowlist in `vite.config.ts`. CSP unchanged and still strict. |
| Raw `var(--c-x)` colour tokens in plain CSS were invalid | None (visual bug) | Converted to `rgb(var(--c-x))`; no security impact |
| New stylesheets and components | - | No `dangerouslySetInnerHTML`, no `eval`, no new external origins, no new network requests (API call counts unchanged) |
| Screenshots, browser profiles and DB files produced during verification | - | Written outside the repository (`D:\tradely_tools\`); local `redesign_*` folders are gitignored; no capture files are committed |
| Secret scan of the diff | - | Only `.env.example` style files are tracked; no secret-like strings in the diff |

## Pre-existing (not changed)

- The backend blocks remote news thumbnails with `img-src 'self' data: blob:`; the News page logs CSP violations for Yahoo-hosted images. Fixing this is a backend policy decision and was left out of scope.
- `LocalAccessMiddleware` remains loopback-only with Origin / Sec-Fetch checks and rate limits.
