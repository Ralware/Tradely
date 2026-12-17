from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

import pandas as pd
from fastapi import APIRouter, HTTPException, Request

from app.api.shared import (
    _is_adjusted,
    _is_stale,
    _market_target,
)
from app.core.models import (
    BacktestRequest,
)
from app.providers.base import ProviderError, get_adjustment_status
from app.research.experiments import archive, reopen
from app.research.registry import TREND
from app.services.backtest import run_trend_breakout_backtest, warmup_calendar_days
from app.services.observations import observations
from app.services.technical_rating_cache import SnapshotCalculationCache
from app.services.tv_technical_rating import (
    ohlcv_fingerprint,
)

router = APIRouter()

BACKTEST_STRATEGY_VERSION = f"Trend Donchian V{TREND.version}"
backtest_cache = SnapshotCalculationCache(max_entries=12)


@router.post("/backtests/trend-breakout")
def backtest_trend_breakout(request: Request, payload: BacktestRequest) -> dict[str, Any]:
    instrument = _market_target(
        request,
        symbol=payload.symbol or None,
        instrument_id=payload.instrument_id,
        market=payload.market,
        exchange=payload.exchange,
    )
    symbol = instrument["symbol"]
    market = instrument["market"]
    exchange = instrument["exchange"]
    try:
        history_days = payload.days
        evaluation_start = None
        evaluation_end = (pd.Timestamp(payload.evaluation_end, tz="UTC") + pd.Timedelta(1, unit="D")
                          if payload.evaluation_end else None)
        anchor = pd.Timestamp(payload.evaluation_end or datetime.now(UTC).date(), tz="UTC")
        if payload.days is not None:
            evaluation_start = anchor - pd.Timedelta(payload.days, unit="D")
        elif payload.evaluation_start is not None:
            evaluation_start = pd.Timestamp(payload.evaluation_start, tz="UTC")
        if evaluation_start is not None:
            history_days = min(3650, (anchor - evaluation_start).days + 1
                               + warmup_calendar_days(payload.strategy_config, market, payload.interval))
        frame, source = request.app.state.market_service.candles(
            symbol, market=market, exchange=exchange, interval=payload.interval,
            provider=payload.provider, full_history=history_days is None,
            **({"days": history_days} if history_days is not None else {}),
            **({"end_at": evaluation_end} if evaluation_end is not None else {}),
        )
        if frame.empty:
            raise HTTPException(status_code=422, detail="No market observations are available.")
        if evaluation_end is None and _is_stale(frame, market, payload.interval):
            raise HTTPException(
                status_code=409,
                detail="Backtest refused: the latest candle is stale for this market. Refresh data before evaluating results.",
            )
        # Persisted production series contain confirmed bars only. Legacy
        # inputs must explicitly confirm the last observation.
        confirmed = frame.attrs.get("last_bar_confirmed") is True
        if "is_final" in frame.columns:
            confirmed = bool(frame["is_final"].eq(True).fillna(False).iloc[-1])
        excluded_latest = bool(frame.attrs.get("forming_bar_excluded")) or not confirmed
        if not confirmed:
            frame = frame.iloc[:-1].copy()
        if frame.empty:
            raise HTTPException(status_code=422, detail="No completed candles are available for this timeframe.")
        adjustment_status = get_adjustment_status(frame)
        mode = frame.attrs.get("adjustment_mode", "unknown")
        verified = (adjustment_status == "adjusted" and mode in ("split_adjusted", "total_return")
                    and frame.attrs.get("price_basis_status") == "verified")
        if payload.venue_rules or payload.rule_windows:
            constraints = [w.rules for w in payload.rule_windows]
            if payload.venue_rules:
                constraints.append(payload.venue_rules)
            if any(rule.instrument_id != instrument["instrument_id"] for rule in constraints):
                raise HTTPException(status_code=422, detail="Trading assumptions belong to another instrument.")
            if market != "crypto" or mode not in ("raw", "unadjusted") or frame.attrs.get("price_basis_status") != "verified":
                raise HTTPException(status_code=409, detail="Venue simulation requires verified raw execution prices.")
        if market != "crypto" and not verified and payload.data_quality_policy == "strict_verified":
            detail = ("Backtest refused: historical corporate-action adjustment status could not be verified."
                      if adjustment_status != "unadjusted" else
                      "Backtest refused: equity history is known to be unadjusted.")
            raise HTTPException(status_code=409, detail=detail)
        if evaluation_start is not None and frame.attrs.get("history_truncated") and frame.index[0] > evaluation_start:
            raise HTTPException(status_code=409, detail="Provider history does not cover the requested evaluation start.")
        execution, signals, ends = observations(frame, payload.interval, market)
        if evaluation_end is not None:
            # Filter every close, including providers that ignored the requested cutoff.
            keep = ends <= evaluation_end
            execution, ends = execution.loc[keep], ends[keep]
            signals = signals.loc[signals.index.isin(execution.index)]
            frame = frame.loc[frame.index.isin(execution.index)]
        if execution.empty:
            raise HTTPException(status_code=422, detail="There are no completed candles in the requested range.")
        fingerprint = ohlcv_fingerprint(execution)
        availability = hashlib.sha256(ends.as_unit("ns").asi8.tobytes()
                                      + execution.index.isin(signals.index).tobytes()).hexdigest()
        key = (instrument["instrument_id"], payload.model_dump_json(), BACKTEST_STRATEGY_VERSION,
               source, fingerprint, adjustment_status, mode, availability,
               frame.attrs.get("session_policy"), frame.attrs.get("aggregation_version"),
               frame.attrs.get("action_basis_revision"), frame.attrs.get("data_revision"),
               len(frame), str(frame.index.dtype), evaluation_start, evaluation_end)
        result, cache_hit = backtest_cache.get_or_compute(
            key=key, scope=instrument["instrument_id"], ttl_seconds=600,
            compute=lambda: run_trend_breakout_backtest(
                frame, venue_rules=payload.venue_rules, rule_windows=tuple(payload.rule_windows),
                initial_capital=payload.initial_capital, risk_fraction=payload.risk_fraction,
                cost_bps_per_side=(payload.commission_bps_per_side if payload.commission_bps_per_side is not None else payload.cost_bps_per_side) + payload.slippage_bps_per_side,
                slippage_bps_per_side=payload.slippage_bps_per_side,
                max_position_fraction=payload.max_position_fraction,
                market=market,
                exchange=exchange,
                interval=payload.interval,
                direction_mode=payload.direction_mode,
                strategy_config=payload.strategy_config,
                evaluation_start=evaluation_start,
            ),
        )
    except HTTPException:
        raise
    except (ProviderError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result.update({"cache_hit": cache_hit, "fingerprint": fingerprint, "availability_digest": availability,
                   "requested_days": payload.days, "requested_evaluation_start": payload.model_dump(mode="json")["evaluation_start"],
                   "requested_evaluation_end": payload.model_dump(mode="json")["evaluation_end"], "coverage_quality": frame.attrs.get("coverage_quality"),
                   "symbol": symbol, "market": market, "instrument": instrument,
                   "interval": payload.interval, "excluded_latest_candle": excluded_latest, "history_bars": len(frame),
                   "source": source,
                   "adjustment_mode": mode, "dataset_revision": frame.attrs.get("data_revision", fingerprint),
                   "corporate_action_status": "not_applicable" if market == "crypto" else ("verified" if verified else "unverified"),
                   "calendar_estimated": exchange == "NSE", "currency": instrument.get("currency"),
                   "exchange": exchange,
                   "strategy": f"Trend + Donchian {payload.strategy_config.donchian_entry_period} Breakout", "strategy_version": BACKTEST_STRATEGY_VERSION,
                   "data_adjusted": _is_adjusted(frame), "adjustment_status": get_adjustment_status(frame),
                   "data_quality_policy": payload.data_quality_policy,
                   "data_quality_warning": (
                       "Exploratory result: corporate-action adjustment status is unverified. "
                       "Equity metrics may be distorted by splits or dividends."
                       if market != "crypto" and not verified
                       else None
                   ),
                   "date_range": {"start": execution.index[0].isoformat(), "end": execution.index[-1].isoformat()},
                   "executed_at": datetime.now(UTC).isoformat(),
                   "execution_assumptions": {"initial_capital": payload.initial_capital,
                       "risk_fraction": payload.risk_fraction, "max_position_fraction": payload.max_position_fraction,
                       "cost_bps_per_side": result["cost_bps_per_side"],
                       "commission_bps_per_side": payload.commission_bps_per_side if payload.commission_bps_per_side is not None else payload.cost_bps_per_side,
                       "slippage_bps_per_side": payload.slippage_bps_per_side}})
    result["dataset_policy"] = {field: frame.attrs.get(field) for field in (
        "provider_id", "provider_symbol", "session_policy", "action_basis_revision",
        "aggregation_version", "price_basis_status", "price_basis_warning",
    )}
    try:
        result["experiment_id"] = archive(request.app.state.db.file_path, result, payload.model_dump(mode="json"))
    except OSError as exc:
        raise HTTPException(503, "Could not save research record. Check local storage.") from exc
    return result


@router.get("/backtests/experiments/{identity}")
def read_experiment(request: Request, identity: str) -> dict:
    try:
        return reopen(request.app.state.db.file_path, identity)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Experiment not found") from exc
    except (OSError, EOFError, ValueError) as exc:
        raise HTTPException(422, "Invalid or damaged experiment") from exc
