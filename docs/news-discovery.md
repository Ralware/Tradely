# News discovery and verification

## What changed

News opens on **All News** sorted by **Latest**. With no saved instruments, only the Watchlist scope starts empty. Choose a topic, select a listing in News, follow a listing in Watchlist or select a chart in SuperView to request headlines. Removing the final Watchlist row leaves that feed empty even if the local database holds articles for other views. In SuperView, the **News** button on the top bar opens the listing’s headlines with pagination and sorting. The adjacent arrow opens [news marker settings](news-intelligence.md). **View All** takes that same listing to News.

### Audit of the previous implementation

- The Yahoo Finance provider searched Yahoo by ticker and company, with a symbol RSS fallback. Its filtering relied on Yahoo's related tickers and text checks. There was no independent discovery source, ranked cross-provider grouping or instrument-relative classification.
- NewsService already had a background watchlist worker, SQLite article associations, per-listing refresh state and a queue of futures. General results read the accumulated cache, so a remembered search could contribute headlines after the listing left the Watchlist.
- The News routes and the older instrument endpoint exposed overlapping retrieval logic. NewsPage and StockNewsPreview managed loading separately. The preview performed additional client-side selection checks. SuperView lacked an instrument feed.
- Tradely's listing resolver, alias catalogue, quote splitter and exchange mapping are the active metadata sources. The repository's TradingView material does not supply an active TradingView symbol service. This work adds exchange-qualified parsing within News. It leaves chart data, candle processing, indicators, order support, portfolio data and backup formats unchanged.

## How discovery works

1. Resolve the listing ID or search text. Prefer an existing listing and its aliases. Parse exchange, base, quote, contract suffix and class separately. Preserve the original trading symbol and identifier. The subject for `BINANCE:SOLUSDT.P` is Solana, with ticker SOL and a perpetual contract. The Yahoo lookup is SOL-USD. An FX pair uses currency metadata and the relevant central banks. Gold uses its entity name where there is no verified direct spot listing.
2. For an unfamiliar listing, use the existing resolver and Yahoo quote discovery. Check qualified exchanges against Yahoo venue codes and suffixes. External matches use `news:` identifiers. Those IDs grant no new chart or trading capability. Symbol conventions, currency metadata and some index translations are finite. Recognition still depends on the underlying catalogues and Yahoo coverage.
3. Create asset-specific terms, including financial context and, for FX, monetary-policy searches. Google News receives a URL-encoded compound RSS query with a 30-day window. Yahoo independently searches its Finance endpoint and falls back to its own RSS if needed. An optional Google Search adapter queries the authorized Custom Search JSON endpoint with a one-month limit. It consumes snippets and available PageMap metadata. The engine does not scrape search HTML or decode opaque Google redirect tokens.
4. The provider pool runs the enabled sources concurrently. Each successful result can reach SQLite before slower peers finish. The API reports provider availability, partial results, stale data, counts and refresh status separately. A successful empty response means the provider returned no eligible stories.
5. Normalize text, safe links and available publication times in UTC. The existing response uses `article_url`, `canonical_url`, `summary`, `thumbnail_url`, `first_seen_at` and `last_updated_at`. The latter two are observation times. Missing publication times stay null and cannot match an explicit time range. Additional fields include `id`, `providers`, `related_symbols`, `related_entities`, `categories`, `direct`, `asset_class`, `relevance_score`, `relevance_band`, `source_quality_score`, `sentiment` and `sentiment_confidence`.
6. Join the saved instrument associations to the actual Watchlist, or select a specific listing or topic. Group candidate stories before applying publisher, category, sentiment and text filters and pagination. The News page retains the previous calendar-month default and local date boundaries. It shows source, time, associated symbols, category, available summary and outbound link. Thumbnail metadata stays available in the API. The UI keeps the existing text layout and avoids external image requests.

### Endpoints

| Route | Purpose |
| --- | --- |
| `GET /api/news/search?q=...` | Listing and news-only identity search |
| `GET /api/news` | The API still defaults to Watchlist. The UI explicitly requests `all`. Other scopes include `world`, `politics`, `geopolitics`, `conflict`, `general`, `technology`, `economics`, `finance`, `market`, `crypto`, `equity`, `forex`, `commodity`, `index` and `etf` |
| `GET /api/news/{symbol}` | Instrument headlines. Supply `instrument_id` to disambiguate |
| `POST /api/news/{symbol}/refresh` | Schedule a refresh subject to freshness, queue and cooldown checks |
| `GET /api/news/status` | Per-source state and last retrieval times, optionally limited by instrument ID |
| `GET /api/instruments/{symbol}/news` | Compatibility wrapper over the same service |

Both feed routes accept `date_from`, `date_to`, `q`, `publisher`, `category`, `sentiment`, `sort`, `page` and `page_size`. The page limit is 50. The relevance sort prioritizes direct matches, score, source quality and time. Choose `newest` for chronology or `importance` for significance first. Use `geography` for an exact country or region from `locations`. A topic has no selected asset, so the UI disables instrument-relative sentiment there.

## Recognition and ranking

A mention must clear an entity and context check before scoring. The engine examines the title and short description, word boundaries, aliases, financial language, a 65-character window on either side of ticker matches, relevant asset-class terms and Yahoo tags. Ambiguous words such as ONE, NEAR, LINK and OP receive additional checks. Exclusions cover common fruit, jewellery, sports and advertising contexts. Relevant central bank policy can enter an FX feed as macro context.

| Factor | Weight |
| --- | ---: |
| Entity or alias | 30 |
| Contextual ticker | 15 |
| Financial context | 15 |
| Recency | 20 |
| Publisher quality | 10 |
| Instrument-specific detail | 10 |

Scores are computed at analysis time. Recency declines over seven days. Unknown publication time or publisher removes its weight from the denominator. Topic feeds omit entity and ticker weights. Named financial publishers, matching entities and investor relations sources receive a higher quality estimate. Unfamiliar outlets remain eligible. Promotional and speculative language lowers the quality estimate and subtracts 25 points. Publisher ranking does not verify reporting.

The bands are **highly relevant** at 80–100, **relevant** at 60–79 and **potentially relevant** at 40–59. Lower scores are excluded. Indirect policy coverage is capped at 59. Direct listings can receive several categories across price action, earnings, corporate and exchange announcements, regulation, macroeconomics, adoption, technology, security, partnerships, ETFs, monetary policy and analysis. The fallback is General news.

Directional labels require explicit headline wording tied to the subject. Flat or unchanged is neutral. Opposing moves for the same instrument can be mixed. Questions, conditional forecasts and insufficient evidence remain unclassified. Confidence is a rule-based value, with no calibration against future returns. One story can carry different labels for different listings. A watchlist story with conflicting directions across listings shows no single sentiment.

Grouping uses normalized and tracking-free URLs, normalized titles and long matching snippets with shared title terms. Fuzzy matches compare significant shared words, exact numeric tokens and sequence similarity. The fuzzy window is 72 hours when both times are known. Matching publishers slightly lower the required word overlap. The preferred version considers directness, relevance tier, publisher link, quality and metadata completeness. Providers, instruments, entities and categories are combined. This method can miss substantially rewritten syndication or group similar reports. It cannot guarantee perfect recognition or deduplication.

## Cache, performance and configuration

The backend adds nullable `analysis_json` on `news_article_symbols` and `providers_json` and `identity_json` on `news_symbol_cache`. No destructive migration or user data reset is needed. Older unscored cache associations become eligible when they are rediscovered and analyzed. Failed refreshes leave previous scored results available.

| Backend setting | Default | Behavior |
| --- | ---: | --- |
| `NEWS_IDENTITY_SECONDS` | 86400 | In-memory identity cache with up to 1,024 keys and SQLite snapshots for selected news-only listings |
| `NEWS_CACHE_SECONDS` | 300 | Listing refresh interval |
| `NEWS_GENERAL_SECONDS` | 600 | Topic refresh interval |
| `NEWS_WATCHLIST_REFRESH_SECONDS` | 300 | Background scan of saved listings, oldest attempts first |
| `NEWS_MAX_CONCURRENCY` | 3 | Provider workers, bounded between 2 and 16. Refresh workers are capped at 4 |
| `NEWS_QUEUE_SIZE` | 32 | Limit on active and queued listing or topic refreshes |
| `NEWS_TIMEOUT_SECONDS` | 8 | Provider HTTP timeout |
| `NEWS_MAX_RETRIES` | 2 | Yahoo transient retries |
| `NEWS_REFRESH_COOLDOWN_SECONDS` | 30 | Minimum interval between ordinary attempts |
| `NEWS_RETRY_SECONDS` | 60 | Failure backoff doubles up to one hour. HTTP 429 also pauses the affected provider across listings and considers Retry-After |
| `NEWS_RETENTION_DAYS` | 30 | Successful refresh cleanup of article cache, also limited to 500 associations per target |

The shared React hook aborts obsolete requests, checks the response identity and keeps 32 first-page listing snapshots for short-term reuse. It checks backend state at two-second intervals during a refresh and once per minute otherwise while visible on the first page. The backend coalesces requests for a given ID and honors provider TTLs independently. Candles, ticks and chart redraws do not trigger discovery.

Configure the backend through the repository-root `.env`. The [example](../.env.example) contains all defaults. `NEWS_WEIGHTS` accepts JSON overrides such as `{"entity":35,"recency":15}`. `NEWS_TEMPLATES` accepts up to four terms per class, for example `{"etf":["{name} fund flows","{ticker} ETF"]}`. Other substitutions are `{exchange}`, `{base}`, `{quote}`, `{base_bank}` and `{quote_bank}`.

## Security and external access

- Yahoo and Google News RSS work without credentials. `NEWS_GOOGLE_ENABLED=false` disables Google discovery. An existing authorized Programmable Search account can set `NEWS_GOOGLE_SEARCH_ENGINE` and `NEWS_GOOGLE_SEARCH_KEY` on the backend only. The key travels in a request header. Never set a Vite variable for it. Google has closed Custom Search JSON API access to new customers and lists January 1, 2027 as the transition deadline for existing customers. See [Google's API overview](https://developers.google.com/custom-search/v1/overview). The optional adapter is separate from RSS.
- The provider clients use fixed HTTPS endpoints and reject redirects. Responses are limited to 2,000,000 bytes and unexpected compression is rejected. Hardened XML parsing rejects DTDs and external entities. The backend strips HTML, limits text lengths and validates article links. The browser renders text and validates outbound links again. Some RSS links still open Google News because the original destination cannot be established safely.
- Publisher pages are disabled by default. Only add exact hostnames to `NEWS_PUBLISHER_HOSTS` if authorized. At most two eligible URLs per provider batch are considered. The optional client requires HTTPS, rejects non-public addresses and mixed DNS answers, pins the validated address while retaining TLS hostname checks, disables environment proxies and redirects, checks robots.txt, and limits each response to 96 KiB. Missing permission or unusable metadata leaves the feed information intact. Only short metadata fields are retained. No page bodies, cookies from the browser, login sessions or paywall workarounds are used.
- These services are designed for the local single-process workstation. Limits and in-flight coordination operate per process. Source availability, delays, feed licensing and API quotas vary. Do not expose the private workstation as a public news proxy.

## Verification on December 31, 2026

| Check | Result |
| --- | --- |
| `uv run --no-sync pytest backend/tests` | 644 passed, 91 warnings |
| `npm --prefix frontend test` | 260 passed across 44 files |
| `uv run --no-sync pytest frontend/tests/browser` | 119 standard tests passed. Eight existing opt-in checks were skipped, covering real market databases and motion capture. The final bundle also passed in two partitions of 37 and 82 tests |
| `TRADELY_NEWS_LIVE=1` with `pytest frontend/tests/browser/test_news_discovery.py` | All three passed, including the additional opt-in live case. This adds one distinct live test to the standard browser coverage |
| `npm --prefix frontend run build`, `npm --prefix frontend run lint` and TypeScript project checks | Passed |
| Ruff, mypy, `uv lock --check` and `git diff --check` | Passed |

Deterministic tests cover the requested symbol examples, Harmony, a London listing and a dynamically discovered ETF. They exercise missing and unsafe metadata, RSS attacks, provider isolation, HTTP errors, ambiguity, score thresholds, direction by entity, syndication, filter and date boundaries, parallel work, TTLs and watchlist removal. Browser tests hold back the old chart response during a switch and verify the new feed, filter requests, history and pagination. The existing fresh-install case checks browser persistence and the empty database.

### Live providers

Run `uv run --no-sync python scripts/live_news.py` separately from the deterministic suites. The script uses a temporary SQLite database and prints only counts. Each cell below shows candidates supplied by the adapter and candidates passing the analyzer, before cross-source grouping, date filtering and pagination. These counts change with provider responses and are not a human precision measurement.

| Listing | Yahoo received / accepted | Google News received / accepted |
| --- | ---: | ---: |
| NASDAQ:AAPL | 46 / 13 | 50 / 37 |
| BINANCE:SOLUSDT.P | 2 / 1 | 50 / 35 |
| NSE:RELIANCE | 0 / 0 | 39 / 13 |
| FX:EURUSD | 50 / 44 | 50 / 15 |
| OANDA:XAUUSD | 50 / 5 | 50 / 48 |

Yahoo returned no candidates for Reliance in this run. The independent Google source still supplied coverage. Both primary providers were exercised live. The credentialed Search path and publisher metadata were tested using mocked HTTP responses only. No external publisher was authorized for direct metadata retrieval.

### Build and local deployment

The Vite production bundle was served by a disposable FastAPI process bound to loopback. Chromium loaded News with an empty database and profile, verified an empty news cache, selected Apple and displayed live articles. Both primary providers reported available. The final browser run returned **47 grouped stories**. The document fit 1280- and 390-pixel viewports. After a server restart against the same database the count matched, the cache was fresh and the Watchlist feed remained empty. An earlier repeat encountered a Windows connection reset while reusing the same listener port. The reproducible live test obtains a fresh port for each process.

For a local reproduction on PowerShell, build the frontend first and run the following from the repository root.

```powershell
$env:TRADELY_NEWS_LIVE = "1"
uv run --no-sync pytest frontend/tests/browser/test_news_discovery.py -s
Remove-Item Env:TRADELY_NEWS_LIVE
```

The verification used temporary databases and browser contexts. No public deployment, production database migration or remote publication was performed.

## File inventory

### Added

| File | Purpose |
| --- | --- |
| `backend/app/providers/google_news.py` | Google News RSS and optional authorized Search |
| `backend/app/providers/publisher_metadata.py` | Opt-in publisher metadata with network and robots safeguards |
| `backend/app/services/news_identity.py` | Listing identity, venue mapping and query templates |
| `backend/app/services/news_analysis.py` | Entity checks, scoring, classification and story grouping |
| `backend/tests/test_news_engine.py` | Deterministic recognition, provider, cache and security tests |
| `frontend/src/hooks/useNewsFeed.ts` | Shared browser request lifecycle, cancellation and cache |
| `frontend/tests/browser/test_news_discovery.py` | Filter, switch and opt-in live restart tests |
| `scripts/live_news.py` | Live per-provider checks |
| `docs/news-discovery.md` | Audit, configuration, verification and limitations |

### Modified

| Files | Change |
| --- | --- |
| `backend/app/api/news_routes.py`, `backend/app/api/instrument_news.py` | Unified feed filters, errors and compatibility handler |
| `backend/app/core/config.py`, `.env.example` | Provider, ranking, retention and concurrency settings |
| `backend/app/core/database.py`, `backend/app/repositories/news.py` | Additive schema, instrument-specific results, scope queries and retention |
| `backend/app/instruments/capabilities.py` | Enable news on active crypto listings |
| `backend/app/providers/yahoo_news.py` | Bounded transport, throttling, safe parsing, quote metadata and discovery |
| `backend/app/services/news.py` | Identity lookup, provider orchestration, retries, status and unified feeds |
| `backend/tests/test_api.py`, `backend/tests/test_news_recovery.py` | Multisource API expectations, timestamps and watchlist membership |
| `frontend/src/components/analysis/StockNewsPreview.tsx`, `frontend/src/services/newsService.ts` | Shared preview, unified types, filters and safe links |
| `frontend/src/pages/NewsPage.tsx` | Feed, filters, sorting, loading and error states |
| `frontend/src/pages/SuperViewPage.tsx`, `frontend/src/components/charts/ChartIcon.tsx` | Chart news panel and toolbar control |
| `frontend/src/styles/index.css`, `frontend/src/styles/superview.css` | Responsive filters, skeleton and panel styles |
| `frontend/tests/browser/conftest.py` | Keep deterministic fixture server off Google |
| `pyproject.toml`, `uv.lock`, `requirements.txt` | Declare and pin defusedxml for safe RSS parsing |
| `README.md`, `docs/instrument-initialization.md` | Update entry points, empty-state behavior and operator guidance |

No files were removed. The former separate preview fetching and client-side matching were removed. The legacy route remains as a thin compatibility handler for existing callers.
