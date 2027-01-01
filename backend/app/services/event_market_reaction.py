"""Descriptive event returns and matched, non-annualized one-hour windows."""

from math import isfinite

import numpy as np

from app.services.event_market_alignment import Timeline

Bars = dict[int, tuple[float, ...]]


def direction(value: float | None, threshold: float) -> str:
    if value is None:
        return "unavailable"
    if abs(value) <= threshold + 1e-12:
        return "neutral"
    return "positive" if value > 0 else "negative"


def change(price: float, base: float) -> float:
    return (price / base - 1) * 100


def blank(minutes: int, status: str) -> dict:
    return dict(
        minutes=minutes,
        status=status,
        return_pct=None,
        adjusted_pct=None,
        benchmark_pct=None,
        direction="pending" if status == "pending" else "unavailable",
        adjusted_direction="unavailable",
        reference_at=None,
        reference_price=None,
        observed_at=None,
        price=None,
        elapsed_seconds=None,
        target_at=None,
        source=None,
        resolution=None,
        completeness=0,
    )


def _sample(bars: Bars, start: int, n: int, grid: Timeline) -> np.ndarray | None:
    if not all(
        i in bars and grid.closes[i] - grid.opens[i] == grid.step for i in range(start, start + n)
    ):
        return None
    return np.array([bars[i] for i in range(start, start + n)], dtype=float)


def _volatility(values: np.ndarray, previous: float) -> tuple[float, float]:
    high, low, close = values[:, 1], values[:, 2], values[:, 3]
    prior = np.r_[previous, close[:-1]]
    tr = np.maximum(high, prior) - np.minimum(low, prior)
    return float(np.linalg.norm(np.log(close / prior)) * 100), float(tr.mean())


def diagnostics(grid: Timeline, bars: Bars, unit: str, now: float) -> dict:
    n = 3600 // grid.step
    a = grid.anchor
    first = a + int(grid.opens[a] < grid.published)
    end = first + n - 1
    metrics: dict = dict(
        window_minutes=60,
        window_end=grid.closes[end],
        volume_unit="unavailable",
        status="pending" if grid.closes[end] > now else "insufficient_data",
        volume_basis="previous session" if grid.comparable is not None else "preceding hour",
    )
    before = _sample(bars, a - n, n, grid)
    after = _sample(bars, first, n, grid)
    if a - 1 in bars and first in bars and first == a:
        metrics["gap_pct"] = change(bars[first][0], bars[a - 1][3])
    if after is None or grid.closes[end] > now:
        return metrics
    metrics["max_range"] = float((after[:, 1] - after[:, 2]).max())
    if before is not None and a - n - 1 in bars and first - 1 in bars:
        pre = bars[a - n - 1][3]
        post = bars[first - 1][3]
        v0, t0 = _volatility(before, pre)
        v1, t1 = _volatility(after, post)
        metrics.update(
            pre_volatility=v0,
            post_volatility=v1,
            expansion=v1 / v0 if v0 else None,
            pre_atr=t0,
            post_atr=t1,
            pre_trend_pct=change(before[-1, 3], pre),
            post_trend_pct=change(after[-1, 3], post),
            status="complete",
        )
    sample = _sample(bars, grid.comparable, n, grid) if grid.comparable is not None else None
    if sample is None:
        sample = before
        metrics["volume_basis"] = "preceding hour"
    if sample is None or unit not in ("base", "quote", "shares"):
        return metrics
    x, y = sample[:, 4], after[:, 4]
    if not (np.isfinite(x).all() and np.isfinite(y).all() and min(x.min(), y.min()) >= 0):
        return metrics
    avg, actual = float(x.mean()), float(y.mean())
    sd = float(x.std(ddof=1)) if n >= 20 else 0
    metrics.update(
        volume_unit=unit,
        pre_volume=avg,
        post_volume=actual,
        relative_volume=actual / avg if avg else None,
        volume_change_pct=change(actual, avg) if avg else None,
        peak_volume=float(y.max()),
        volume_z=(actual - avg) / sd if sd else None,
        spikes=[grid.opens[first + i] for i, v in enumerate(y) if sd and v > avg + 2 * sd],
    )
    return metrics


def calculate(
    grid: Timeline,
    bars: Bars,
    *,
    source: str,
    resolution: str,
    now: float,
    threshold: float,
    unit: str,
    benchmark: Bars | None = None,
    failed: bool = False,
) -> dict:
    a = grid.anchor
    ref = bars.get(a - 1)
    base = ref[3] if ref else None
    rows = []
    for minutes, i in grid.targets.items():
        target = grid.closes[i]
        status = (
            "pending" if target > now else "provider_unavailable" if failed else "insufficient_data"
        )
        row = blank(minutes, status)
        row.update(
            target_at=target,
            resolution=resolution,
            source=source,
            reference_at=grid.closes[a - 1] if ref else None,
            reference_price=base,
        )
        rows.append(row)
        if target > now:
            continue
        if minutes * 60 < grid.step:
            row["status"] = "unsupported"
            continue
        count = sum(k in bars for k in range(a - 1, i + 1))
        row["completeness"] = count / (i - a + 2)
        if not base or i not in bars:
            continue
        price = bars[i][3]
        raw = change(price, base)
        row.update(
            status="complete" if row["completeness"] == 1 else "partial",
            observed_at=target,
            price=price,
            elapsed_seconds=target - grid.published,
            return_pct=raw,
            direction=direction(raw, threshold),
        )
        if benchmark and all(k in benchmark for k in range(a - 1, i + 1)):
            relative = change(benchmark[i][3], benchmark[a - 1][3])
            row.update(
                benchmark_pct=relative,
                adjusted_pct=raw - relative,
                adjusted_direction=direction(raw - relative, threshold),
            )
    metrics = diagnostics(grid, bars, unit, now)
    if (
        metrics["status"] == "pending"
        and unit in {"base", "quote", "shares"}
        and any(isfinite(b[4]) for b in bars.values())
    ):
        metrics["volume_unit"] = unit
    first = a + int(grid.opens[a] < grid.published)
    last = max(
        (grid.targets[r["minutes"]] for r in rows if r["status"] in ("complete", "partial")),
        default=-1,
    )
    path = [i for i in range(first, last + 1) if i in bars]
    if base and path:
        high = max(path, key=lambda i: bars[i][1])
        low = min(path, key=lambda i: bars[i][2])
        prices = np.array([base] + [bars[i][3] for i in path])
        metrics.update(
            up_pct=max(0.0, change(bars[high][1], base)),
            down_pct=min(0.0, change(bars[low][2], base)),
            up_seconds=grid.closes[high] - grid.published if bars[high][1] > base else 0,
            down_seconds=grid.closes[low] - grid.published if bars[low][2] < base else 0,
            drawdown_pct=float((prices / np.maximum.accumulate(prices) - 1).min() * 100),
            largest_move_pct=max(abs(change(bars[i][3], bars[i][0])) for i in path),
            path_end=grid.closes[last],
            path_complete=len(path) == last - first + 1,
        )
    chart = [
        dict(
            time=grid.opens[i],
            open=b[0],
            high=b[1],
            low=b[2],
            close=b[3],
            volume=b[4] if isfinite(b[4]) and b[4] >= 0 else None,
        )
        for i in range(a - 3600 // grid.step, first + 3600 // grid.step)
        if (b := bars.get(i))
    ]
    labels = {r["direction"] for r in rows if r["direction"] in {"positive", "negative", "neutral"}}
    states = {r["status"] for r in rows}
    status = (
        next(iter(states))
        if len(states) == 1
        else "partial"
        if "complete" in states or "partial" in states
        else "provider_unavailable"
        if failed
        else "insufficient_data"
    )
    return dict(
        status=status,
        horizons=rows,
        metrics=metrics,
        chart=chart,
        observed_direction="mixed"
        if len(labels) > 1
        else next(iter(labels), "pending" if status == "pending" else "unavailable"),
        scheduled_open=grid.opens[a],
        session_closed_at_publication=grid.opens[a] > grid.published,
        target_precision_seconds=grid.step,
        first_tradable_at=next((grid.opens[i] for i in sorted(bars) if i >= first), None),
        clock="elapsed" if grid.continuous else "regular trading minutes",
        calendar_estimated=grid.estimated,
        threshold_pct=threshold,
        source=source,
        resolution=resolution,
        reduced_precision=resolution != "1m",
    )
