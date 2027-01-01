from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    host: str = "127.0.0.1"
    database_path: str = "./data/tradely.sqlite3"

    market_discovery_enabled: bool = True
    market_stream_enabled: bool = True
    market_watchlist_scan_seconds: float = 60.0
    market_watchlist_sync_enabled: bool = True

    market_cache_seconds: int = 300
    # Cached history is reused, but the newest bars are refreshed incrementally
    # after this many seconds so the chart is not pinned to a five-minute TTL.
    market_latest_refresh_seconds: int = 15
    # Provider calls are bounded independently of the analytics worker count.
    market_provider_max_concurrency: int = 4
    # Analytics jobs are coordinated through SQLite claims/leases. Two workers
    # are safe because each identity is claimed exactly once, and the market
    # layer coalesces identical provider requests.
    analytics_max_snapshot_bars: int = 20_000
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
    quote_backoff_base_seconds: int = 5
    quote_backoff_max_seconds: int = 300
    quote_stream_interval_seconds: float = 5.0
    portfolio_live_updates_enabled: bool = True

    event_worker_enabled: bool = True
    event_poll_seconds: float = Field(default=2, ge=0.25, le=300)
    event_retention_days: int = Field(default=730, ge=31, le=3650)
    event_max_records: int = Field(default=5000, ge=50, le=50000)
    event_download_days: int = Field(default=30, ge=0, le=60)
    event_neutral_pct: float = Field(default=0.1, ge=0, le=10)
    event_horizons: list[int] = [5, 15, 30, 60, 120, 240, 720, 1440, 4320, 10080]
    event_benchmarks: dict[str, str] = {}

    news_cache_seconds: int = 300
    news_identity_seconds: int = 86400
    news_general_seconds: int = 600
    news_discovery_days: int = Field(default=7, ge=1, le=30)
    news_retry_seconds: int = 60
    news_retention_days: int = 30
    news_links_per_instrument: int = Field(default=500, ge=1, le=50000)
    news_queue_size: int = 32
    news_google_enabled: bool = True
    news_google_search_key: SecretStr = SecretStr("")
    news_google_search_engine: str = ""
    news_publisher_hosts: list[str] = []
    news_weights: dict[str, float] = {}
    news_gdelt_enabled: bool = True
    news_official_enabled: bool = True
    news_rank_weights: dict[str, dict[str, float]] = {}
    news_research_targets: dict[str, list[str]] = {}
    news_templates: dict[str, list[str]] = {}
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
    # Secondary local mirror under the ignored data directory. The legacy
    # setting name is retained for compatibility. No Git operation is involved.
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

    @field_validator("news_rank_weights")
    @classmethod
    def validate_news_ranking(
        cls, values: dict[str, dict[str, float]]
    ) -> dict[str, dict[str, float]]:
        from app.services.news_ranking import FACTORS, PROFILES, score

        for profile, overrides in values.items():
            if profile not in PROFILES or set(overrides).difference(FACTORS):
                raise ValueError("Unknown news profile or factor")
            score(dict.fromkeys(FACTORS, 0.0), profile, overrides)
        return values

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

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
