# SuperView indicator settings

## Catalog and persistence

Open **Indicators** to search by study name or a common alias. Select an entry to enable, disable, hide, show or remove it. Disable retains the configured inputs. Hide leaves the study enabled and clears its renderer. Remove clears the chart and restores that study’s inputs to their defaults. Restoring defaults in the settings editor prepares a draft that takes effect on **Apply**.

The default chart starts with the existing SMC, SuperTrend and Squeeze Momentum research settings. The two research packages retain their server keys, `superview_smc_v1` and `superview_squeeze_v1`. Optional studies start disabled. Volume Profile and Session Highlighting can also be enabled from **Chart studies**, which owns their study-specific parameters.

Research settings use the existing versioned `GET /api/indicator-preferences` and `POST /api/indicator-preferences/{kind}` endpoints. The frontend compares both schemas against the generated registry and checks loaded and saved values before use. The backend validates the changed fields and merges them under a SQLite write transaction. The editor shows loading, incompatible response, request failure, saving and save failure states. A bounded request and explicit retry prevent a stalled editor. Validated defaults and session-only changes are available when a settings response fails. Successful saves are read back from the server on reload.

Optional study inputs, visibility, the comparison listing and presets use the versioned browser key `tradely.superview.indicators.v1`. Browser storage failures leave the current chart usable and expose a session-only notice in the editor. A preset captures enabled studies, visibility, optional inputs, the comparison listing, and both sets of research inputs. Applying it restores the local study layout and previews its research inputs for the current session. Open a research package and choose **Apply** to persist its inputs to the backend. The catalog keeps up to 20 named presets in the current browser profile.

## Calculations

The study engine and the chart renderer are separate. Calculations use unrounded market values and their available timestamps. The chart uses public Lightweight Charts v5.3.0 line and histogram series and a shared time scale. Dedicated study panes can be resized. Warm-up or missing values appear as chart whitespace. Overlay studies share the price pane.

| Study | Formula and availability |
| --- | --- |
| SMA | Arithmetic mean of the latest full close window. |
| EMA | First close seeds the recurrence with weight `2 / (length + 1)`. Output starts after the full warm-up, consistent with the existing Tradely EMA. |
| Bollinger Bands | SMA basis with a configurable multiple of the population standard deviation on each side. |
| RSI | Wilder-smoothed gains and losses seeded from the first full delta window. A flat window gives 50 and an all-gain window gives 100. |
| MACD | Fast EMA minus slow EMA, with an EMA signal and line-minus-signal histogram. The line and signal have separate warm-ups. |
| ATR | Wilder-smoothed true range seeded with the first full true-range window. True range includes the prior-close gaps where available. |
| Volume | Provider-reported candle volume. Missing observations stay blank. Reported zero stays zero. |
| VWAP | Intraday cumulative typical price, `(high + low + close) / 3`, weighted by reported candle volume. Resets on the exchange-local trading date. Missing volume leaves the balance of that session unplotted. |
| Momentum | Current close minus the close `length` bars earlier. |
| Rate of change | Percent change from the close `length` bars earlier. |
| Percentage change | Percent change from the first candle in the loaded chart history. The origin follows history expansion. |
| Correlation | Pearson correlation of rolling, close-to-close percentage returns from aligned pairs. Missing observations restart the full-window warm-up. An effectively constant series has no coefficient. |
| Ratio and Spread | Division or subtraction of contemporaneous closes. Ratio requires a nonzero denominator. Spread is in the common quotation currency. |
| Volume profile and session highlighting | The chart study plugins own data allocation, session calendars and the overlay settings. See [Chart plugin registry](CHART_PLUGIN_REGISTRY.md). |

Existing SMC pivot timing, break classification, order blocks, equal levels, gaps, equilibrium and zone logic use the same rules as the earlier research engine. Incremental period tracking retains the earliest observation when levels tie. It rolls back forming-bar extrema and removes repeated period scans during replay. Existing SuperTrend bands, ATR choices, configurable signals and higher-timeframe availability use the original calculation path.

The Squeeze Momentum pane retains both Bollinger compatibility modes, the original momentum regression, all four histogram states and all three squeeze marker states. The supplied Pretty Histogram Series example was reviewed alongside the public histogram API. The implementation uses native per-bar histogram colors and pixel-aligned baseline markers. The canvas renderer consumes the calculated values independently of the compatibility mode. Details and attribution are in [SuperView indicators](SUPERVIEW_INDICATORS.md).

## Comparison data and replay

Ratio, spread and correlation share one explicitly selected canonical comparison listing. The quote currencies must match. The secondary dataset uses the existing market service and candle validation. The lookup requires equal candle opening times and confirmed secondary closes available by the primary candle’s confirmed close. An unmatched observation creates a gap. The comparison calculations use an exact timestamp join for the causal contract. The supplied Lightweight Charts comparison examples demonstrate nearest-timestamp matching, which has different availability semantics.

The replay request is bounded by the frozen session ceiling. The secondary history is frozen by comparison listing and timeframe within the open replay session. The calculator receives only aligned values for the currently revealed primary prefix. Future candles therefore contribute neither points nor scale ranges. On rewind, the calculator truncates its working state. An edited historical candle recalculates from its first changed index, while a new observation updates the tail. Some market and interval combinations have few common openings or limited closed-bar coverage. The chart reports no aligned data when it cannot produce a paired series.

## Verification

- Frontend unit cases cover every numerical study, warm-up boundaries, zero and missing volume, daily VWAP reset, matching close timestamps, correlation under gaps and constant values, preset/schema validation, same-timeframe and higher-timeframe SMC levels, tied extrema, a forming preview, and forward and backward replay prefix parity.
- The 10,000-bar SMC, SuperTrend and Squeeze replay profile measured 353.21 ms to initialize, 378.90 ms to advance 200 candles, and 105.17 ms to recalculate after rewind on the development machine.
- Opt-in Playwright verification used Edge with the real ALGOUSDT and BTCUSDT Binance 2-hour datasets. It exercised search, enable and hide, RSI input persistence through reload, preset creation and application, listing resolution, secondary history, pane resizing, bounded replay history, step and rewind, and study removal. Screenshots were saved to `.work/superview-upgrade-evidence`.
