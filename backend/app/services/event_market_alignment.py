"""UTC exchange-clock grid. Only scheduled boundaries are generated, never prices."""

from bisect import bisect_right
from dataclasses import dataclass
from typing import Any

import pandas as pd

from app.core.sessions import calendar_estimated, regular_session_windows
from app.core.timeframes import INTERVAL_SECONDS


@dataclass
class Timeline:
    published: float
    continuous: bool
    estimated: bool
    step: int
    opens: list[int]
    closes: list[int]
    anchor: int
    targets: dict[int, int]
    comparable: int | None

    @property
    def start(self) -> int:
        return self.opens[
            min(
                self.anchor - 3600 // self.step - 1,
                self.comparable if self.comparable is not None else self.anchor,
            )
        ]

    @property
    def stop(self) -> int:
        return self.closes[max(max(self.targets.values()), self.anchor + 3600 // self.step)]

    def request_end(self, now: float) -> int:
        return min(self.stop, int(now))


def timeline(
    instrument: dict, published: float, resolution: str, horizons: list[int]
) -> Timeline | None:
    market, exchange = instrument["market"], instrument["exchange"]
    step = INTERVAL_SECONDS[resolution]
    day = 86400
    t = int(published)
    continuous = market == "crypto"
    if continuous:
        start = t // step * step - 7200
        segments = [(start, start + max(horizons) * 60 + 14400)]
    else:
        schedule = regular_session_windows(market, exchange, t - 12 * day, t + 56 * day)
        segments = [(w["start"], w["end"]) for w in schedule["windows"]]
    opens: list[int] = []
    closes: list[int] = []
    comparable = None
    for start, end in segments:
        opens.extend(range(start, end, step))
        closes.extend(min(o + step, end) for o in range(start, end, step))
    anchor = bisect_right(closes, published)
    if anchor <= 3600 // step or anchor + 3600 // step >= len(opens):
        return None
    # Intrabar publications have a fractional first interval. The target is the
    # first scheduled close at or beyond the requested trading-clock duration.
    targets = {}
    elapsed = 0.0
    remaining = iter(sorted(horizons))
    minutes = next(remaining)
    for i in range(anchor, len(opens)):
        elapsed += closes[i] - max(opens[i], published)
        while elapsed >= minutes * 60:
            targets[minutes] = i
            minutes = next(remaining, 0)
            if not minutes:
                break
        if not minutes:
            break
    if minutes:
        return None
    if not continuous:
        first = anchor + int(opens[anchor] < published)
        for j, (start, end) in enumerate(segments):
            if start <= opens[first] < end and j and opens[first] + 3600 <= end:
                prev, stop = segments[j - 1]
                candidate = prev + opens[first] - start
                if candidate + 3600 <= stop and start - prev >= 12 * 3600:
                    comparable = bisect_right(opens, candidate) - 1
    return Timeline(
        published,
        continuous,
        calendar_estimated(exchange),
        step,
        opens,
        closes,
        anchor,
        targets,
        comparable,
    )


def final_bars(frame: pd.DataFrame, grid: Timeline, now: float) -> dict[int, tuple[float, ...]]:
    attrs = frame.attrs
    if attrs.get("price_basis_status", "verified") != "verified" or not attrs.get(
        "last_bar_confirmed", True
    ):
        return {}
    closed = attrs.get("closed_epochs", {})
    partial = {int(pd.Timestamp(t).timestamp()) for t in attrs.get("partial_times", ())}
    positions = {o: i for i, o in enumerate(grid.opens)}
    bars: dict[int, tuple[float, ...]] = {}
    for ts, op, hi, lo, cl, vol in frame[["open", "high", "low", "close", "volume"]].itertuples(
        name=None
    ):
        opened = int(ts.timestamp())
        i = positions.get(opened)
        if (
            i is None
            or opened in partial
            or grid.closes[i] > now
            or closed.get(ts.value) != grid.closes[i] * 1000
        ):
            continue
        if not (0 < lo <= min(op, cl) <= max(op, cl) <= hi < float("inf")):
            continue
        bars[i] = (op, hi, lo, cl, vol)
    return bars


def compatible(a: dict, b: dict) -> bool:
    from app.core.sessions import calendar_name

    return (
        a["instrument_id"] != b["instrument_id"]
        and a["market"] == b["market"]
        and bool(a.get("currency"))
        and a["currency"] == b.get("currency")
        and calendar_name(a["market"], a["exchange"]) == calendar_name(b["market"], b["exchange"])
        and not b["symbol"].endswith(".P")
    )


def verified_key(market: Any, instrument: dict, resolution: str):
    if (
        instrument["market"] not in {"crypto", "global", "india"}
        or instrument["symbol"].endswith(".P")
        or instrument.get("asset_type") in {"perpetual", "futures"}
    ):
        return None
    try:
        key = market.key(
            instrument["symbol"], instrument["market"], instrument["exchange"], resolution
        )
    except (ValueError, KeyError):
        return None
    return (
        key
        if key.instrument_id == instrument["instrument_id"]
        and key.provider_symbol == instrument["provider_symbol"]
        else None
    )
