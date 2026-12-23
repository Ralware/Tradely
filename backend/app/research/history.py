"""Resolve the requested period and inspect local availability without downloading history."""
from datetime import UTC, datetime

import pandas as pd
from fastapi import HTTPException

from app.core.candle_finality import publication_delay
from app.core.candle_repository import epoch, stamp
from app.core.models import BacktestRequest
from app.core.sessions import calendar_estimated
from app.core.timeframes import BINANCE_TIMEFRAMES, HISTORY_DAYS, YAHOO_TIMEFRAMES, retention_start
from app.instruments.capabilities import capabilities_for
from app.research.coverage import windows
from app.research.registry import STRATEGIES
from app.services.backtest import warmup_calendar_days


def configuration(payload: BacktestRequest, instrument: dict):
    strategy = STRATEGIES.get(payload.strategy_id)
    capabilities = capabilities_for(instrument)
    if not capabilities.backtesting_eligible:
        raise HTTPException(422, {"code": "instrument_ineligible", "message": "Choose an active instrument eligible for backtesting."})
    if (strategy is None or payload.interval not in strategy.intervals
            or payload.interval not in capabilities.supported_intervals):
        raise HTTPException(422, {"code": "unsupported_strategy_timeframe",
                                 "message": "Choose a timeframe supported by this instrument and strategy."})
    if payload.venue_rules or payload.rule_windows:
        rules = [window.rules for window in payload.rule_windows]
        if payload.venue_rules:
            rules.append(payload.venue_rules)
        if instrument["market"] != "crypto" or any(rule.instrument_id != instrument["instrument_id"] for rule in rules):
            raise HTTPException(422, {"code": "invalid_trading_assumptions",
                                     "message": "Venue assumptions require the matching raw-price crypto instrument."})
    return strategy


def requested_range(payload: BacktestRequest):
    anchor = pd.Timestamp(payload.evaluation_end or datetime.now(UTC).date(), tz="UTC")
    end = anchor + pd.Timedelta(1, unit="D") if payload.evaluation_end else None
    start = None
    if payload.days is not None:
        start = anchor - pd.Timedelta(payload.days, unit="D")
    elif payload.evaluation_start:
        start = pd.Timestamp(payload.evaluation_start, tz="UTC")
    return start, end


def warmup_start(payload: BacktestRequest, instrument: dict, start: pd.Timestamp, warmup: int) -> pd.Timestamp:
    market, exchange = instrument["market"], instrument["exchange"]
    estimated = start - pd.Timedelta(warmup_calendar_days(payload.strategy_config, market, payload.interval), unit="D")
    try:
        expected = windows(market, exchange, payload.interval, estimated, start)
    except ValueError:
        return estimated
    eligible = expected.index[expected.full & (expected.index < start)]
    return eligible[-warmup] if len(eligible) >= warmup else estimated


def preflight(service, payload: BacktestRequest, instrument: dict) -> dict:
    strategy = configuration(payload, instrument)
    market, exchange = instrument["market"], instrument["exchange"]
    key = service.key(instrument["symbol"], market, exchange, payload.interval, payload.provider)
    capability = (BINANCE_TIMEFRAMES if market == "crypto" else YAHOO_TIMEFRAMES)[payload.interval]
    now = pd.Timestamp.now(tz="UTC")
    start, end = requested_range(payload)
    cutoff = min(end or now, now - publication_delay(key.provider_id))
    boundary = retention_start(now, capability)
    warmup = strategy.warmup(payload.strategy_config)
    required_start = warmup_start(payload, instrument, start, warmup) if start is not None else None
    series = service.repository.series(key)
    earliest, latest = service.repository.bounds(series["id"])
    retained = stamp(earliest) if earliest is not None else None
    left = min(retained, boundary) if retained is not None and boundary is not None else retained or boundary
    horizon = cutoff.normalize() - pd.Timedelta(HISTORY_DAYS[payload.interval], unit="D")
    estimate_start = left if left is not None and boundary is not None else required_start or horizon
    strict = payload.data_quality_policy == "strict_verified"
    issues: list[str] = []
    warnings: list[str] = []
    if calendar_estimated(exchange, required_start or estimate_start, cutoff):
        (issues if strict else warnings).append(
            f"{exchange} session coverage includes estimates. Choose another verified period or explicitly select exploratory history.")
    quality = service.repository.quality(series["id"], epoch(required_start or estimate_start), epoch(cutoff))
    if quality.get("missing_observations") or quality.get("incomplete_aggregation"):
        warnings.append("Local gaps will be checked for targeted repair before simulation.")
    if quality.get("unavailable_observations"):
        warnings.append("Some recorded gaps are outside the provider retention window.")
    if market != "crypto" and (earliest is None or service.repository.basis(series["id"])[1] != "verified"):
        warnings.append("The split-adjustment basis must be confirmed when history is loaded.")
    estimated = None
    recommended = None
    try:
        expected = windows(market, exchange, payload.interval, estimate_start, cutoff)
        observed_windows = expected.loc[(expected.index >= estimate_start) & (expected.closed <= cutoff)]
        eligible = observed_windows.index[observed_windows.full]
        estimated = len(eligible)
        evaluation = observed_windows.index[observed_windows.index > eligible[warmup - 1]] if estimated >= warmup else []
        if len(evaluation):
            candidate = evaluation[0]
            recommended = candidate.date().isoformat()
            if boundary is not None:
                recommended = candidate.ceil("D").date().isoformat()
        else:
            issues.append(f"The calendar and provider window allow an estimated {estimated} full-duration bars. This strategy needs {warmup} for warm-up and at least one following evaluation bar.")
        if start is not None and not (observed_windows.index >= start).any():
            issues.append("The requested dates contain no completed evaluation observations.")
    except ValueError as exc:
        (issues if strict else warnings).append(str(exc))
    if start is not None and boundary is not None and (left is None or start < left or (required_start is not None and required_start < left)):
        message = "The requested range and warm-up begin before locally retained or remotely obtainable history."
        (issues if strict else warnings).append(message)
    first_trade = service.yahoo.first_trade_at(key.provider_symbol, payload.interval) if key.provider_id == "yahoo_finance" else None
    if start is not None and first_trade is not None and start < first_trade and (retained is None or retained >= first_trade):
        (issues if strict else warnings).append("The requested evaluation starts before the provider's first trade for this listing.")
    recent = service.repository.recent(series["id"], 1) if latest is not None else None
    volume_status = "unknown" if recent is None or recent.empty else (
        "missing_in_latest" if recent.volume.isna().any() else "present_in_latest")
    if payload.strategy_config.use_volume_filter and volume_status == "missing_in_latest":
        warnings.append("The latest retained bar has no reported volume. Volume-dependent signals require reported volume.")
    return {
        "runnable": not issues, "blocking_issues": issues, "warnings": warnings,
        "required_warmup": warmup, "minimum_observations": warmup + 1,
        "estimated_available_observations": estimated, "required_warmup_start": required_start,
        "earliest_local": retained, "latest_confirmed": recent.attrs.get("latest_close_at") if recent is not None else None,
        "provider_retention_start": boundary, "recommended_start": recommended,
        "provider": key.provider_id, "quality_policy": payload.data_quality_policy, "recorded_gaps": quality,
        "price_basis": key.adjustment_mode, "volume_availability": volume_status,
        "provider_first_trade": first_trade,
        "requested_start": start, "requested_end_exclusive": end, "effective_cutoff": cutoff,
        "data_quality_status": "blocked" if issues else "pending_validation",
    }
