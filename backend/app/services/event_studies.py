"""Descriptive samples only. Thin correlated observations before computing estimates."""

import numpy as np


def study(items: list[dict], minutes: int, quality: float) -> dict:
    eligible = []
    seen = set()
    for event in sorted(
        items, key=lambda e: (e["published_at"] or 0, e["event_id"], e["instrument_id"])
    ):
        row = next(
            (r for r in event["reaction"].get("horizons", []) if r["minutes"] == minutes), None
        )
        if not row or row["status"] not in {"complete", "partial"} or row["completeness"] < quality:
            continue
        if event["event_id"] in seen:
            continue
        seen.add(event["event_id"])
        eligible.append((event, row))
    kept = []
    end = 0
    for event, row in eligible:
        if row["reference_at"] >= end:
            kept.append((event, row))
            end = row["observed_at"]
    n = len(kept)
    result: dict = dict(
        status="ready",
        minutes=minutes,
        matched=len(items),
        independent_events=len(seen),
        effective_n=n,
        overlaps=len(eligible) - n,
        statistics=None,
        timeline=[
            dict(
                event_id=e["event_id"],
                published_at=e["published_at"],
                title=e["title"],
                return_pct=r["return_pct"],
            )
            for e, r in kept[-50:]
        ],
    )
    if n < 5:
        return result
    values = np.array([r["return_pct"] for _, r in kept])
    adjusted = [r["adjusted_pct"] for _, r in kept if r["adjusted_pct"] is not None]
    stats = dict(
        mean=float(values.mean()),
        median=float(np.median(values)),
        sd=float(values.std(ddof=1)),
        positive_pct=float(100 * (values > 0).mean()),
        negative_pct=float(100 * (values < 0).mean()),
        percentiles=np.percentile(values, [5, 25, 50, 75, 95]).tolist(),
        adjusted_n=len(adjusted),
        mean_adjusted=float(np.mean(adjusted)) if len(adjusted) >= 5 else None,
    )
    for key in ("relative_volume", "expansion"):
        data = [
            v
            for e, r in kept
            if (v := e["reaction"].get("metrics", {}).get(key)) is not None
            and e["reaction"]["metrics"]["window_end"] <= r["observed_at"]
        ]
        stats[key + "_n"] = len(data)
        stats[key] = float(np.mean(data)) if len(data) >= 5 else None
    if n >= 20:
        rng = np.random.default_rng(0)
        means = [rng.choice(values, size=n).mean() for _ in range(1000)]
        stats["mean_ci"] = np.percentile(means, [2.5, 97.5]).tolist()
    counts, edges = np.histogram(values, bins=min(15, round(n**0.5)))
    stats["distribution"] = [
        dict(low=float(edges[i]), high=float(edges[i + 1]), count=int(count))
        for i, count in enumerate(counts)
    ]
    curve: dict[int, list[float]] = {}
    for event, _ in kept:
        for row in event["reaction"]["horizons"]:
            if row["minutes"] <= minutes and row["status"] == "complete":
                curve.setdefault(row["minutes"], []).append(row["return_pct"])
    stats["curve"] = [
        dict(minutes=m, mean=float(np.mean(v)), n=len(v))
        for m, v in sorted(curve.items())
        if len(v) >= 5
    ]
    result["statistics"] = stats
    return result
