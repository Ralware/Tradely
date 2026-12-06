# Market synchronization progress

Market Sync appears immediately below Open Price Comparison. Its collapsed row shows ready series, required series, completion percentage and current state. `GET /api/market/synchronization` supplies those counts from the default watchlist scope. Cached optional history and source-only dependencies are available for inspection and excluded from the required denominator.

`WaveProgress` clips a white 20-pixel SVG wave to `ready / required`. A stationary dark track fills the remaining width. CSS moves the pattern by one wavelength every 1.9 seconds. At completion the wave fades into a stationary full-width white line. A paused, rate-limited or failed state preserves the earned segment. Empty watchlists use a neutral track. Reduced motion shows a stationary line at the same completion ratio. Hidden documents pause the animation and background UI polling.

The disclosure button exposes a series table, provider request counters, retries, watchlist or instrument synchronization, and history extension. The collapsed status polls the local API every 20 seconds while visible. The expanded status uses a five-second interval. Animation frames, countdown ticks and tooltip interactions make zero API requests. The progress bar exposes its numeric value and ready/total count to assistive technology.
