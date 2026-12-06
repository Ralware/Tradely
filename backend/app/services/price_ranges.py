"""Regular-session and UTC-day ranges from the shared daily candle series."""

from collections import OrderedDict
from datetime import timedelta
from threading import Lock

import pandas as pd

from app.core.sessions import regular_session_schedule


def range_distances(price: float | None, low: float | None, high: float | None) -> dict:
    above = price - low if price is not None and low is not None else None
    below = high - price if price is not None and high is not None else None
    span = high - low if high is not None and low is not None else None
    return {
        "range_position_percent": above * 100 / span if above is not None and span else None,
        "absolute_distance_from_low": above, "absolute_distance_from_high": below,
        "percent_above_low": above * 100 / low if above is not None and low else None,
        "percent_below_high": below * 100 / high if below is not None and high else None,
        "percent_move_to_low": -above * 100 / price if above is not None and price else None,
        "percent_move_to_high": below * 100 / price if below is not None and price else None,
        "flat": span == 0, "outside_range": bool((above is not None and above < 0) or
                                                (below is not None and below < 0)),
    }


class PriceRanges:
    def __init__(self, market, quotes):
        self.market = market
        self.quotes = quotes
        self._lock = Lock()
        self._extrema: OrderedDict = OrderedDict()
        self._hits = 0

    @property
    def cache_hits(self) -> int:
        with self._lock:
            return self._hits

    def get(self, instrument: dict, now: pd.Timestamp | None = None) -> dict:
        now = now if now is not None else pd.Timestamp.now(tz="UTC")
        market, exchange, symbol = (instrument[field] for field in ("market", "exchange", "symbol"))
        key = self.market.key(symbol, market, exchange, "1d")
        # If the daily series is already prepared, calculate directly from SQLite or its memory cache.
        frame, source = self.market.candles(symbol, market=market, exchange=exchange, interval="1d",
                                            days=400, full_history=False)
        quote = self.quotes.quote_for(instrument)
        price = quote.get("price")
        schedule = regular_session_schedule(market, exchange)
        timezone = "UTC"
        if schedule is not None:
            from app.core.sessions import exchange_timezone

            timezone = exchange_timezone(market, exchange)
        day = now.tz_convert(timezone).normalize().tz_localize(None)
        today = day.tz_localize("UTC")
        session = day
        if schedule is not None:
            recent = schedule.loc[:day]
            recent = recent[recent["open"] <= now]
            session = recent.index[-1] if len(recent) else None
        daily = session.tz_localize("UTC") if session is not None else today
        bounds = schedule.loc[day] if schedule is not None and day in schedule.index else None
        opening = bounds["open"] if bounds is not None else today if schedule is None else None
        closing = bounds["close"] if bounds is not None else today + timedelta(days=1) if schedule is None else None
        delay = timedelta(minutes=20) if schedule is not None else timedelta(seconds=10)
        current_session = opening is not None and opening <= now
        finalized_due = closing is not None and now >= closing + delay
        periods = {
            "daily": (daily, daily),
            "month_to_date": (today.replace(day=1), today),
            "trailing_month": (today - pd.DateOffset(months=1), today),
            "trailing_52_weeks": (today - timedelta(weeks=52), today),
            "year_to_date": (today.replace(month=1, day=1), today),
        }
        fingerprint = (key, frame.attrs.get("data_revision"), today, daily)
        with self._lock:
            base = self._extrema.get(fingerprint)
            if base is not None:
                self._hits += 1
                self._extrema.move_to_end(fingerprint)
        if base is None:
            base = {}
            for period, (start, end) in periods.items():
                subset = frame.loc[start:end]
                low = float(subset.low.min()) if len(subset) else None
                high = float(subset.high.max()) if len(subset) else None
                low_at = subset.low.idxmin().isoformat() if len(subset) else None
                high_at = subset.high.idxmax().isoformat() if len(subset) else None
                expected = (schedule.loc[start.date():end.date()].index
                            if schedule is not None else pd.date_range(start, end).tz_localize(None))
                if len(expected) and expected[-1] == day:
                    expected = expected[:-1]
                missing = len(expected.difference(subset.index.tz_localize(None)))
                base[period] = {"low": low, "high": high, "low_timestamp": low_at, "high_timestamp": high_at,
                                "missing_sessions": missing, "period_start": start.date().isoformat(),
                                "period_end": end.date().isoformat()}
            with self._lock:
                self._extrema[fingerprint] = base
                if len(self._extrema) > 256:
                    self._extrema.popitem(last=False)
        forming = frame.attrs.get("forming_candle")
        current_confirmed = today in frame.index
        forming_label = pd.Timestamp(forming["timestamp"]) if forming else None
        present_forming = bool(forming_label == today and current_session and not finalized_due and not current_confirmed
                               and all(pd.notna(forming.get(field)) for field in ("open", "high", "low", "close")))
        ranges = {}
        for period, values in base.items():
            item = dict(values)
            left, right = periods[period]
            includes_today = left <= today <= right and current_session
            includes = includes_today and present_forming
            awaiting = bool(includes_today and not current_confirmed and not finalized_due
                            and (now >= closing or (not present_forming and now < opening + delay)))
            if includes_today and not current_confirmed and (finalized_due or (not awaiting and not present_forming)):
                item["missing_sessions"] += 1
            if includes:
                if item["low"] is None or forming["low"] < item["low"]:
                    item.update(low=forming["low"], low_timestamp=forming["timestamp"])
                if item["high"] is None or forming["high"] > item["high"]:
                    item.update(high=forming["high"], high_timestamp=forming["timestamp"])
            coverage = ("partial" if item["low"] is not None and (item["missing_sessions"] or frame.attrs.get("sync_error")
                        or frame.attrs.get("price_basis_status") == "incomplete") else "pending" if awaiting
                        else "unavailable" if item["low"] is None else "available")
            ranges[period] = {**item, **range_distances(price, item["low"], item["high"]),
                              "range_definition": period, "coverage_status": coverage,
                              "includes_forming_candle": bool(includes), "awaiting_confirmation": awaiting}
        return {"instrument_id": key.instrument_id, "provider": source, "currency": instrument["currency"],
                "current_price": price, "current_price_timestamp": quote.get("quote_time"),
                "quote_freshness": quote.get("freshness"), "exchange_timezone": timezone,
                "adjustment_mode": key.adjustment_mode, "session_policy": key.session_policy,
                "data_fingerprint": f"{key.provider_id}:{frame.attrs.get('data_revision')}",
                "data_revision": frame.attrs.get("data_revision"),
                "price_basis_warning": frame.attrs.get("price_basis_warning"),
                "last_updated": now.isoformat(), "ranges": ranges}
