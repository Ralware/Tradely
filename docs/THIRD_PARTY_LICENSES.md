# Third-party licenses

| Work | Use and attribution |
| --- | --- |
| TradingView Lightweight Charts™ | Copyright © 2025 TradingView, Inc. The frontend pins npm release 5.3.0 under Apache 2.0. Native chart attribution links to TradingView. The production build includes `licenses/lightweight-charts-LICENSE.txt` and `licenses/lightweight-charts-NOTICE.txt`. [Upstream project](https://github.com/tradingview/lightweight-charts/tree/v5.3.0) |
| Supplied Lightweight Charts master | Version 5.4.0 in the supplied archive. Its API contracts, documentation, example techniques and tests informed Tradely's implementation. The production frontend uses the npm build. See [chart plugin registry](CHART_PLUGIN_REGISTRY.md) for implementation provenance. |
| LuxAlgo Smart Money Concepts | © LuxAlgo. The existing source adaptation carries CC BY-NC-SA 4.0 attribution. The NonCommercial and ShareAlike terms apply to that adaptation. [LuxAlgo publication](https://www.tradingview.com/script/CnB3fSph-Smart-Money-Concepts-SMC-LuxAlgo/) · [License](https://creativecommons.org/licenses/by-nc-sa/4.0/) |
| SuperTrend | The existing implementation follows the supplied combined reference and retains source credit. The related upstream publication credits Kıvanç Özbilgiç and acknowledges Alex Orekhov. The permission chain for the appended section of the combined file is unverified. [Original publication](https://www.tradingview.com/script/r6dAP7yi/) |
| Squeeze Momentum | The existing TypeScript calculation credits LazyBear. The supplied text has no explicit license grant. Tradely retains the formula reference and credit. TradingView documents MPL 2.0 as the default for its open-source publications. Permission for redistribution of the exact supplied text has not been established. [LazyBear publication](https://www.tradingview.com/script/nqQ1DT5a-Squeeze-Momentum-Indicator-LazyBear/) · [TradingView publishing policy](https://www.tradingview.com/pine-script-docs/writing/publishing/) |

## Captured TradingView templates

The saved light and dark HTML contain embedded configuration and references related to accounts, sessions, watchlists and tracking. The audit classified these fields without recording their values. The HTML and companion files were read statically in the provided ZIP. Their scripts were never executed or connected to the live session. The captured resources are absent from the tracked source and deployable frontend. Charts use the attribution supplied by the chart library. Tradely's symbol pages use independently implemented markup, components, and styles.
