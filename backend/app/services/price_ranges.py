"""Regular-session and UTC-day ranges from the shared daily candle series."""

from collections import OrderedDict
from datetime import timedelta
from operator import gt, lt
from threading import Lock

import pandas as pd

from app.core.sessions import exchange_timezone, regular_session_schedule, session_status
from app.core.timeframes import crypto_close

OPEN_PERIODS = {"daily": "1d", "weekly": "1wk", "monthly": "1mo"}


def period_start(day: pd.Timestamp, interval: str) -> pd.Timestamp:
    return (day - timedelta(days=day.weekday()) if interval == "1wk"
            else day.replace(day=1) if interval == "1mo" else day)


def change_from_open(opened: float | None, low: float | None, high: float | None, price: float | None) -> dict:
    change = price - opened if price is not None and opened else None
    span = high - low if high is not None and low is not None else None
    return {
        "absolute_change_from_open": change, "percent_change_from_open": change * 100 / opened if opened and change is not None else None,
        "open_position": (opened - low) / span if opened is not None and low is not None and span else None,
        "current_position": (price - low) / span if price is not None and low is not None and span else None,
        "direction": "unavailable" if change is None else "above" if change > 0 else "below" if change < 0 else "equal",
    }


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
        self._provisional: OrderedDict[tuple, dict[str, tuple[float, pd.Timestamp]]] = OrderedDict()
        self._hits = 0

    @property
    def cache_hits(self) -> int:
        with self._lock:
            return self._hits

    def _retain_extrema(self, scope: tuple, low: float, high: float, watermark: pd.Timestamp | None,
                        quote: tuple[float, pd.Timestamp] | None) -> dict[str, tuple[float, pd.Timestamp]]:
        with self._lock:
            previous = self._provisional.pop(scope, {})
            result = {}
            for side, native, more_extreme in (("low", low, lt), ("high", high, gt)):
                best = previous.get(side)
                if best and (not more_extreme(best[0], native) or watermark is not None and watermark > best[1]):
                    best = None
                if quote and more_extreme(quote[0], best[0] if best else native):
                    best = quote
                if best:
                    result[side] = best
            if result:
                self._provisional[scope] = result
                if len(self._provisional) > 768:
                    self._provisional.popitem(last=False)
            return result

    def open_comparison(self, instrument: dict, now: pd.Timestamp | None = None) -> dict:
        now = pd.Timestamp.now(tz="UTC") if now is None else now
        symbol, market, exchange = (instrument[field] for field in ("symbol", "market", "exchange"))
        timezone = exchange_timezone(market, exchange)
        day = now.tz_convert(timezone).normalize().tz_localize(None)
        schedule = regular_session_schedule(market, exchange)
        if schedule is not None:
            sessions = schedule.loc[:day]
            sessions = sessions[sessions.open <= now]
            day = sessions.index[-1] if len(sessions) else day
        current_session = schedule.loc[day] if schedule is not None and day in schedule.index else None
        status = session_status(market, now.to_pydatetime(), exchange)
        key = self.market.key(symbol, market, exchange, "1d")
        quote = self.quotes.cached_quote(key.instrument_id) or {}
        quote_time = pd.to_datetime(quote.get("quote_time"), utc=True, errors="coerce")
        quote_session = quote.get("provider_session")
        compatible = (quote.get("provider_symbol") == key.provider_symbol and quote.get("currency") == instrument["currency"]
                      and quote.get("provider") == instrument.get("provider") and not quote.get("is_stale")
                      and pd.notna(quote_time) and quote_time <= now + timedelta(seconds=5)
                      and quote_session == ("market" if market == "crypto" else "regular")
                      and isinstance(quote.get("price"), (int, float)) and 0 < quote["price"] < float("inf"))
        if compatible and schedule is not None:
            quote_day = quote_time.tz_convert(timezone).tz_localize(None).normalize()
            compatible = quote_day in schedule.index and schedule.loc[quote_day, "open"] <= quote_time <= schedule.loc[quote_day, "close"]
        periods = {}
        daily_frame = None
        daily_forming = None
        for period, interval in OPEN_PERIODS.items():
            key = self.market.key(symbol, market, exchange, interval)
            series, basis = self.market.series_state(key)
            start = period_start(day, interval)
            boundary = crypto_close(start, interval)
            if schedule is None:
                opened_at, ends_at = start.tz_localize("UTC"), boundary.tz_localize("UTC")
            else:
                expected = schedule.loc[start:boundary - timedelta(days=1)]
                opened_at = expected.open.iloc[0] if len(expected) else None
                ends_at = expected.close.iloc[-1] if len(expected) else None
            forming = self.market.forming(key) if basis[1] != "pending" else None
            current = self.market.repository.recent(series["id"], 3)
            if interval == "1d":
                daily_series, daily_basis = series, basis[0]
                daily_forming = forming
            matching = current.loc[[period_start(ts.tz_localize(None).normalize(), interval) == start for ts in current.index]]
            bar = matching.iloc[-1].to_dict() if len(matching) else None
            observation = ends_at if bar else None
            is_forming = False
            freshness = "confirmed" if bar else "unavailable"
            if (forming and bar is None
                    and period_start(pd.Timestamp(forming["timestamp"]).tz_localize(None).normalize(), interval) == start):
                bar = forming
                # Yahoo reports retrieval separately when the observation clock is unknown.
                observation = pd.Timestamp(forming["provider_observation_at"]) if forming.get("provider_observation_at") else None
                freshness = forming["freshness"]
                if pd.Timestamp(forming["expected_close_at"]) <= now:
                    freshness = "awaiting_confirmation"
                elif observation is not None and now - observation > timedelta(seconds=15):
                    freshness = "reconnecting"
                is_forming = True
            coverage = "available" if bar else "unavailable"
            if bar is None and interval != "1d" and basis[0] == daily_basis and opened_at is not None:
                # Build a provisional range from the actual first daily opening
                # when the native period has not arrived yet. A missing first
                # session cannot supply a higher-timeframe opening price.
                if daily_frame is None:
                    daily_frame = self.market.repository.recent(daily_series["id"], 35)
                left, right = start.tz_localize("UTC"), boundary.tz_localize("UTC")
                source = daily_frame[(daily_frame.index >= left) & (daily_frame.index < right)]
                bars = list(source.itertuples())
                first_day = (expected.index[0] if schedule is not None and len(expected) else start).tz_localize("UTC")
                if daily_forming and left <= pd.Timestamp(daily_forming["timestamp"]) < right:
                    live_day = pd.Timestamp(daily_forming["timestamp"])
                    if not len(source) or live_day > source.index[-1]:
                        addition = pd.DataFrame([daily_forming], index=[live_day])
                        bars.extend(addition.itertuples())
                if bars and bars[0].Index == first_day:
                    bar = {"open": bars[0].open, "low": min(row.low for row in bars),
                           "high": max(row.high for row in bars), "close": bars[-1].close}
                    coverage = "partial"
                    is_forming = now < ends_at
                    freshness = "provisional" if schedule is None else "delayed"
            op, low, high, price = (bar[name] for name in ("open", "low", "high", "close")) if bar else (None,) * 4
            authoritative_at = observation
            outside = False
            low_timestamp = high_timestamp = None
            within_period = (compatible and opened_at is not None and opened_at <= quote_time
                             and (quote_time < ends_at if schedule is None else quote_time <= ends_at))
            quote_extreme = None
            if within_period and bar and (observation is None or quote_time >= observation):
                price, observation, freshness = quote["price"], quote_time, quote["freshness"]
                if is_forming:
                    quote_extreme = (price, quote_time)
                else:
                    outside = price < low or price > high
            if is_forming and low is not None and high is not None:
                provisional = self._retain_extrema((key, start, basis[0]), low, high, authoritative_at, quote_extreme)
                if "low" in provisional:
                    low, timestamp = provisional["low"]
                    low_timestamp = timestamp.isoformat()
                if "high" in provisional:
                    high, timestamp = provisional["high"]
                    high_timestamp = timestamp.isoformat()
            periods[period] = {
                "period": period, "interval": interval, "period_start": opened_at.isoformat() if opened_at is not None else None,
                "period_end": ends_at.isoformat() if ends_at is not None else None,
                "open": op, "low": low, "high": high, "current_price": price,
                **change_from_open(op, low, high, price),
                "open_timestamp": opened_at.isoformat() if bar and opened_at is not None else None,
                "low_timestamp": low_timestamp, "high_timestamp": high_timestamp,
                "current_price_timestamp": observation.isoformat() if observation is not None else None,
                "authoritative_at": authoritative_at.isoformat() if authoritative_at is not None else None,
                "provider": key.provider_id, "provider_symbol": key.provider_symbol, "currency": instrument["currency"],
                "session_policy": key.session_policy, "adjustment_mode": key.adjustment_mode, "is_forming": is_forming,
                "outside_range": outside, "market_status": status, "freshness_status": freshness,
                "coverage_status": "partial" if bar and basis[1] == "incomplete" else coverage,
                "data_revision": series["revision"], "action_basis_revision": basis[0],
            }
        return {"instrument_id": key.instrument_id, "currency": instrument["currency"], "provider": instrument.get("provider"),
                "exchange_timezone": timezone, "market_status": status, "as_of": now.isoformat(), "periods": periods,
                "session_open": current_session.open.isoformat() if current_session is not None else None,
                "session_close": current_session.close.isoformat() if current_session is not None else None}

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
                            and (now >= closing or (not present_forming and opening is not None and now < opening + delay)))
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
