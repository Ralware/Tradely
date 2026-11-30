from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    host: str = "127.0.0.1"
    database_path: str = "./data/tradely.sqlite3"

    # The unofficial TradingView API runs in a local Node.js bridge because the
    # library is ESM/Node while this backend is Python.
    tradingview_bridge_url: str = "http://127.0.0.1:8010"
    tradingview_bridge_timeout_seconds: float = 60.0
    tradingview_candles_timeout_seconds: float = 50.0
    tradingview_quotes_timeout_seconds: float = 30.0
    tradingview_search_timeout_seconds: float = 15.0
    tradingview_live_search_enabled: bool = True
    # The bridge/library pages in 5,000-bar batches. Capping the request keeps
    # deep-history loads inside the bridge timeout while still covering several
    # years of daily bars and weeks of minute bars.
    tradingview_history_max_bars: int = 20_000
    tradingview_request_retries: int = 2
    tradingview_retry_backoff_seconds: float = 0.5

    market_cache_seconds: int = 300
    # Cached history is reused, but the newest bars are refreshed incrementally
    # after this many seconds so the chart is not pinned to a five-minute TTL.
    market_latest_refresh_seconds: int = 15
    # Provider calls are bounded independently of the analytics worker count.
    # TradingView's unofficial bridge is the bottleneck; more workers than this
    # only queue behind the same upstream connection.
    market_provider_max_concurrency: int = 4
    # Analytics jobs are coordinated through SQLite claims/leases. Two workers
    # are safe because each identity is claimed exactly once, and the market
    # layer coalesces identical provider requests.
    analytics_worker_concurrency: int = 2
    analytics_worker_poll_seconds: float = 2.0
    analytics_worker_lease_seconds: int = 300
    # One batched browser request may ask for many watchlist sparklines; the
    # backend still bounds the underlying provider fan-out.
    sparkline_max_concurrency: int = 4
    quote_crypto_ttl_seconds: int = 10
    quote_global_ttl_seconds: int = 300
    quote_india_ttl_seconds: int = 600
    # Active Portfolio subscriptions refresh faster; inactive watchlist/search
    # instruments keep the longer market-specific cache above.
    quote_active_ttl_seconds: int = 10
    portfolio_execution_max_quote_age_seconds: int = 30
    # Public Binance spot last-trade endpoint is a read-only freshness fallback
    # for Binance crypto quotes when the TradingView bridge is behind.
    binance_rest_quote_fallback_enabled: bool = True
    quote_backoff_base_seconds: int = 5
    quote_backoff_max_seconds: int = 300
    quote_stream_interval_seconds: float = 5.0
    portfolio_live_updates_enabled: bool = True

    news_cache_seconds: int = 300
    news_watchlist_refresh_seconds: int = 300
    news_refresh_cooldown_seconds: int = 30
    news_timeout_seconds: float = 8.0
    news_max_retries: int = 2
    news_max_concurrency: int = 3

    max_risk_fraction: float = 0.02

    # ------------------------------------------------------------------
    # Portable backups (essential user data only).
    # ------------------------------------------------------------------
    backup_enabled: bool = True
    # Retained as a secondary local mirror for backwards compatibility. It is
    # deliberately outside the repository tree: financial backups are never
    # committed to Git.
    backup_git_dir: str = "./data/local_backups/secondary"
    # Local-only snapshots and restore safety copies; never committed.
    backup_local_dir: str = "./data/local_backups"
    backup_on_startup: bool = True
    backup_on_shutdown: bool = True
    # Hard repository budget: 100 MB combined, warning from 75 MB, preferred
    # steady state 50-75 MB.
    backup_max_total_bytes: int = 100 * 1024 * 1024
    backup_warning_bytes: int = 75 * 1024 * 1024
    backup_max_single_bytes: int = 90 * 1024 * 1024
    backup_local_max_total_bytes: int = 400 * 1024 * 1024
    backup_git_retention: int = 2
    backup_local_retention: int = 10
    backup_lock_timeout_seconds: float = 30.0
    backup_lock_stale_seconds: float = 600.0
    backup_temp_stale_seconds: float = 3600.0

    # ------------------------------------------------------------------
    # SQLite maintenance.  Analytics snapshots are regenerable caches and are
    # bounded per instrument/interval; market bars are never pruned.
    # ------------------------------------------------------------------
    analytics_snapshot_retention_per_series: int = 2
    analytics_snapshot_retention_enabled: bool = True
    maintenance_checkpoint_on_shutdown: bool = True
    maintenance_vacuum_on_startup: bool = False
    maintenance_vacuum_min_free_bytes: int = 64 * 1024 * 1024

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("tradingview_bridge_url")
    @classmethod
    def validate_bridge_origin(cls, value: str) -> str:
        try:
            url = urlsplit(value)
            if (
                url.scheme == "http" and url.hostname in {"127.0.0.1", "localhost", "::1"}
                and url.netloc.isascii() and url.username is None and url.password is None
                and url.path in {"", "/"} and not url.query and not url.fragment
                and (url.port is None or url.port > 0)
                and not any(character.isspace() for character in value)
            ):
                return value
        except ValueError:
            pass
        raise ValueError("TradingView bridge must be a loopback HTTP origin")

    @property
    def database_file(self) -> Path:
        path = Path(self.database_path).expanduser()
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
