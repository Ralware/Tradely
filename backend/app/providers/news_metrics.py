"""Per-job counters. Never retain request URLs, keys or response content."""

from contextvars import ContextVar

metrics: ContextVar[dict | None] = ContextVar("news_metrics", default=None)


def received(count: int) -> None:
    stats = metrics.get()
    if stats is not None:
        stats["retrieved"] = stats.get("retrieved", 0) + count


def record(**values) -> None:
    stats = metrics.get()
    if stats is not None:
        stats.update(values)
