# Tradely documentation

This index points to current user and engineering guidance. The source code, tests and CI workflow are authoritative when a prose description disagrees with implementation. Audit and verification reports from earlier work are retained as historical records unless and until their unique technical findings have been migrated; they are not guarantees about the current build.

## Current implementation

- [Remediation and verification](verification/COMPREHENSIVE_REMEDIATION.md) · [Financial correctness](verification/FINANCIAL_CORRECTNESS.md) · [Security](verification/SECURITY_REMEDIATION.md) · [Benchmarks](verification/PERFORMANCE_REMEDIATION.md)

- [Main cleanup checkpoint](verification/CODE_CLEANUP_REPORT.md) and [file inventory](verification/CODE_CLEANUP_FILE_INVENTORY.csv)

- [API and persistence boundaries](architecture/README.md)
- [Reproducible research](research/README.md)
- [Local data protection and historical findings](security/README.md)
- [December verification](verification/OVERHAUL_2026_12.md)
- [Historical reports](archive/README.md)

## Core

- [Architecture](ARCHITECTURE.md) — current frontend, backend, provider and storage boundaries.
- [User Guide](USER_GUIDE.md) — operating the application and user workflows.
- [API Reference](API_REFERENCE.md) — route groups and live OpenAPI entry points.
- [Development](DEVELOPMENT.md) — environment setup, tests, browser checks and repository guards.
- [Security](SECURITY.md) — local access, privacy and security considerations.
- [Third-party licenses](THIRD_PARTY_LICENSES.md) — attribution, license notices and unresolved permissions.
- [Market-data provenance](MARKET_DATA_PROVENANCE.md) and [provider capabilities](PROVIDER_CAPABILITIES.md).
- [Backup and recovery](BACKUP_AND_RECOVERY.md) and [startup recovery](STARTUP_RECOVERY.md).

## Workspaces

- [Analytics](workspaces/ANALYTICS.md)
- [SuperView](workspaces/SUPERVIEW.md)
- [Portfolio](workspaces/PORTFOLIO.md)
- [Backtesting](workspaces/BACKTESTING.md)

## Engineering

- [Chart engine](engineering/CHART_ENGINE.md)
- [Indicators](engineering/INDICATORS.md)
- [Drawing tools](engineering/DRAWING_TOOLS.md)
- [Replay engine](engineering/REPLAY_ENGINE.md)
- [Market data](engineering/MARKET_DATA.md)
- [Storage and caching](engineering/STORAGE_AND_CACHING.md)
- [Design system](engineering/DESIGN_SYSTEM.md)

## Verification

- [Project audit](verification/PROJECT_AUDIT_2026_12_25.md) and [backtesting interval verification](verification/BACKTEST_INTERVAL_FOLLOWUP.md).
- [Test report](verification/TEST_REPORT.md) — cleanup validation results and checks not run.
- [Performance verification](verification/PERFORMANCE.md) — benchmark method and evidence limitations.

Supporting specifications and technical notes that still describe implemented behavior include [backtesting methodology](BACKTESTING_METHODOLOGY.md), [financial calculations](FINANCIAL_CALCULATIONS.md), [replay causality](REPLAY_CAUSALITY_AUDIT.md), [watchlist synchronization](WATCHLIST_SYNCHRONIZATION.md), and [chart transition architecture](CHART_TRANSITION_ARCHITECTURE.md). Older audit/checklist reports and implementation snapshots may be outdated; consult the code and tests for current status.

## Known limitations

Provider coverage, delays and historical depth vary by market and upstream service. Cold-cache analytics may take time, and retained market history can grow as the watchlist expands. Tradely is a local single-user workstation, not a multi-tenant service or brokerage. Portfolio records are manually entered research data, and backtests do not represent future returns or all market frictions. Some third-party indicator adaptations have unresolved redistribution permissions; details are in [Third-party licenses](THIRD_PARTY_LICENSES.md).

The current API schema is served at `/openapi.json` by the local FastAPI service; interactive API documentation is available at `/docs`.
