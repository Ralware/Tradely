# Frontend motion system

`frontend/src/styles/index.css` owns interactive duration and easing tokens. Tailwind transition utilities use the standard duration and curve. Component CSS names the properties that change.

| Duration token | Value | Use |
| --- | --- | --- |
| `--motion-instant` | 0 ms | Immediate state and reduced motion |
| `--motion-press` | 80 ms | Press feedback |
| `--motion-fast` | 120 ms | Hover, label opacity, and floating surface exit |
| `--motion-standard` | 150 ms | Route content fade, controls, and overlay entry |
| `--motion-moderate` | 200 ms | Technical readouts and data indicators |
| `--motion-panel` | 240 ms | Sidebar and watchlist geometry |
| `--motion-extended` | 300 ms | Larger workspace disclosures |

| Easing token | Value |
| --- | --- |
| `--ease-standard` | `cubic-bezier(.2, 0, 0, 1)` |
| `--ease-enter` | `cubic-bezier(.22, 1, .36, 1)` |
| `--ease-exit` | `cubic-bezier(.4, 0, 1, 1)` |
| `--ease-continuous` | `linear` |

## Navigation and resizing

The left rail transitions width because the workspace gains or loses usable space. The nav icons hold their x position. Labels fade independently, and the selection marker translates on the y-axis. A route entry fades inside the main region for 150 ms. Query changes such as chart intervals keep the current route instance. CSS interpolates from the current value on reversal. The chart's resize observer defers canvas work to the next frame, and the drag handle writes a width preview at most once per frame.

## Overlays and controls

Native dialogs use opacity, a four-pixel translation, and a fading backdrop. Native popovers use anchored geometry and a three-pixel offset. In current Chromium, discrete `display` and `overlay` transitions keep the exit visible after dismissal. Pointer hit testing ends on close. Supported browsers without the Popover API use a fixed-position fallback. Escape, keyboard navigation, focus containment, and focus return follow the semantic control in use. Financial confirmation remains under the owning component's pending guard.

## Data and loading

The short route fade and optional chart cover communicate a presentation change. Candle bodies, OHLC labels, portfolio marks, and calculation outputs use the values in the current dataset. The open-range geometry and gauge can move independently of their numerical readouts. A persistent status region communicates requests and refreshes. A finite skeleton sweep uses `--motion-shimmer-cycle`. The synchronization wave uses `--motion-wave-cycle` and pauses when its viewport or document is hidden. Its progress value and labels remain available while the drawing is static.

## Reduced motion

`prefers-reduced-motion` sets CSS animation and transition time to zero, disables the skeleton sweep, and leaves keyboard and pointer state changes immediate. The chart, countdown, and synchronization components check relevant visibility and motion preferences for presentation work. Canvas data updates and server subscriptions retain their existing semantics.
