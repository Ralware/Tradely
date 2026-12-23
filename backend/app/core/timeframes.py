from dataclasses import dataclass

import pandas as pd

INTERVAL_SECONDS = {
    "1m": 60, "3m": 180, "5m": 300, "15m": 900, "30m": 1800, "45m": 2700,
    "1h": 3600, "2h": 7200, "4h": 14400, "6h": 21600, "8h": 28800,
    "12h": 43200, "1d": 86400, "3d": 259200, "1wk": 604800, "1mo": 2592000,
}

HISTORY_DAYS = {
    "1m": 30, "3m": 90, "5m": 180, "15m": 365, "30m": 730, "45m": 730,
    "1h": 1095, "2h": 1095, "4h": 1825, "6h": 1825, "8h": 1825,
    "12h": 1825, "1d": 3650, "3d": 3650, "1wk": 3650, "1mo": 3650,
}

DEFAULT_PERSISTENT_INTERVALS = ("1h", "2h", "4h", "1d", "1wk", "1mo")
WATCHLIST_JOB_TYPES = ("INITIAL_COMPUTATION", "WATCHLIST_PREFETCH", "WATCHLIST_REFRESH")
OPTIONAL_CHART_DAYS = {"1m": 5, "3m": 20, "5m": 30, "15m": 30, "30m": 30, "45m": 30,
                       "6h": 365, "8h": 365, "12h": 365, "3d": 3650}


def persistent_intervals(configured: list[str] | str | None) -> tuple[str, ...]:
    if isinstance(configured, str):
        import json

        try:
            configured = json.loads(configured)
        except ValueError:
            configured = None
    supported = configured if isinstance(configured, list) and configured else ("1d", "1wk", "1mo")
    return tuple(interval for interval in DEFAULT_PERSISTENT_INTERVALS if interval in supported)


@dataclass(frozen=True)
class TimeframeCapability:
    kind: str
    upstream: str
    history_days: int | None = None


def retention_start(instant: pd.Timestamp, capability: TimeframeCapability) -> pd.Timestamp | None:
    if capability.history_days is None:
        return None
    return instant.ceil("min") - pd.Timedelta(capability.history_days, unit="D") + pd.Timedelta(1, unit="min")


BINANCE_TIMEFRAMES = {
    interval: TimeframeCapability("NATIVE", {"1wk": "1w", "1mo": "1M"}.get(interval, interval))
    for interval in INTERVAL_SECONDS if interval != "45m"
}
BINANCE_TIMEFRAMES["45m"] = TimeframeCapability("DERIVED", "15m")

YAHOO_TIMEFRAMES = {
    "1m": TimeframeCapability("LIMITED_HISTORY", "1m", 30),
    "3m": TimeframeCapability("DERIVED", "1m", 30),
    "5m": TimeframeCapability("LIMITED_HISTORY", "5m", 60),
    "15m": TimeframeCapability("LIMITED_HISTORY", "15m", 60),
    "30m": TimeframeCapability("DERIVED", "15m", 60),
    "45m": TimeframeCapability("DERIVED", "15m", 60),
    "1h": TimeframeCapability("LIMITED_HISTORY", "1h", 730),
    "2h": TimeframeCapability("DERIVED", "1h", 730),
    "4h": TimeframeCapability("DERIVED", "1h", 730),
    "1d": TimeframeCapability("NATIVE", "1d"),
    "1wk": TimeframeCapability("NATIVE", "1wk"),
    "1mo": TimeframeCapability("NATIVE", "1mo"),
}


def canonical_interval(interval: str) -> str:
    interval = interval.strip()
    if interval == "1M":
        return "1mo"
    value = interval.lower()
    return {"1w": "1wk"}.get(value, value)


def interval_seconds(interval: str) -> int | None:
    return INTERVAL_SECONDS.get(canonical_interval(interval))


def crypto_close(opened: pd.Timestamp, interval: str) -> pd.Timestamp:
    if interval == "1mo":
        return opened + pd.offsets.MonthBegin(1)
    return opened + pd.Timedelta(INTERVAL_SECONDS[interval], unit="s")
