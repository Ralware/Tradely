from __future__ import annotations

import hashlib
from csv import DictWriter
from datetime import UTC, date, datetime
from io import StringIO
from typing import Any, Literal

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.shared import (
    _is_adjusted,
    _market_target,
)
from app.core.models import (
    BacktestRequest,
)
from app.providers.base import ProviderError, get_adjustment_status
from app.research.coverage import CoverageError, validate_history
from app.research.experiments import (
    archive,
    experiment_list,
    export_experiment,
    price_window,
    remove_experiment,
    reopen,
    reproduce,
    simulate,
    summary,
    update_experiment_metadata,
)
from app.research.history import configuration, preflight, requested_range, warmup_start
from app.research.jobs import check_cancelled
from app.research.registry import STRATEGIES, TREND, research_variants
from app.research.study_requests import StudyRequest, run_study
from app.services.execution import ExecutionIncomplete
from app.services.observations import observations
from app.services.technical_rating_cache import SnapshotCalculationCache
from app.services.tv_technical_rating import (
    ohlcv_fingerprint,
)

router = APIRouter()

BACKTEST_STRATEGY_VERSION = f"Trend Donchian V{TREND.version}"
# Simulation values are read-only after computation. API metadata is attached to a new top-level mapping.
backtest_cache = SnapshotCalculationCache(
    max_entries=8, clone=dict, max_weight=64 * 1024 * 1024,
    weight=lambda value: len(value["equity_curve"]) * 360 + len(value["trades"]) * 2800
    + len(value["rejected_entries"]) * 400,
)


def instrument_for(request: Request, payload: BacktestRequest) -> dict:
    return _market_target(
        request,
        symbol=payload.symbol or None,
        instrument_id=payload.instrument_id,
        market=payload.market,
        exchange=payload.exchange,
    )


@router.get("/backtests/strategies")
def strategies() -> dict:
    return {
        "strategies": [{
            "id": strategy.id, "name": strategy.name, "version": strategy.version,
            "description": strategy.description, "intervals": strategy.intervals,
            "execution_modes": strategy.modes, "direction_modes": ("long_only", "short_only", "long_short"),
            "required_fields": ("open", "high", "low", "close"),
            "conditional_fields": {"use_volume_filter": ["volume"]},
            "indicators": strategy.requirements, "parameters": strategy.parameters.model_json_schema(),
            "default_warmup": strategy.warmup(strategy.parameters()),
        } for strategy in STRATEGIES.values()],
        "variants": research_variants(),
    }


@router.post("/backtests/studies", status_code=202)
def start_study(request: Request, payload: StudyRequest) -> dict:
    try:
        configs = payload.configurations()
    except ValueError as exc:
        raise HTTPException(422, {"code": "invalid_study", "message": str(exc)}) from exc
    database = request.app.state.db.file_path
    return request.app.state.research_jobs.start(
        payload.model_dump_json(), "Parameter study",
        lambda: run_study(database, payload, configs),
    )


@router.post("/backtests/preflight")
def backtest_preflight(request: Request, payload: BacktestRequest) -> dict:
    try:
        return preflight(request.app.state.market_service, payload, instrument_for(request, payload))
    except ValueError as exc:
        raise HTTPException(422, {"code": "invalid_history_configuration", "message": str(exc)}) from exc


@router.post("/backtests/jobs", status_code=202)
def start_backtest_job(request: Request, payload: BacktestRequest) -> dict:
    instrument = instrument_for(request, payload)
    try:
        check = preflight(request.app.state.market_service, payload, instrument)
    except ValueError as exc:
        raise HTTPException(422, {"code": "invalid_history_configuration", "message": str(exc)}) from exc
    if not check["runnable"]:
        raise HTTPException(409, {"code": "historical_preflight_rejected",
                                  "message": check["blocking_issues"][0],
                                  "recommended_start": check["recommended_start"]})
    normalized = payload.model_copy(update={"instrument_id": instrument["instrument_id"], "symbol": ""})
    return request.app.state.research_jobs.start(
        normalized.model_dump_json(), f"{instrument['symbol']} · {payload.interval.upper()}",
        lambda: summary(_run(request, normalized, instrument)),
    )


@router.get("/backtests/jobs/{identity}")
def backtest_job(request: Request, identity: str) -> dict:
    return request.app.state.research_jobs.get(identity)


@router.delete("/backtests/jobs/{identity}")
def cancel_backtest_job(request: Request, identity: str) -> dict:
    return request.app.state.research_jobs.get(identity, cancel=True)


@router.post("/backtests/trend-breakout")
def backtest_trend_breakout(request: Request, payload: BacktestRequest) -> dict[str, Any]:
    return _run(request, payload, instrument_for(request, payload))


def _run(request: Request, payload: BacktestRequest, instrument: dict) -> dict[str, Any]:
    strategy = configuration(payload, instrument)
    symbol = instrument["symbol"]
    market = instrument["market"]
    exchange = instrument["exchange"]
    try:
        evaluation_start, evaluation_end = requested_range(payload)
        warmup = strategy.warmup(payload.strategy_config)
        required_start = warmup_start(payload, instrument, evaluation_start, warmup) if evaluation_start is not None else None
        check_cancelled("fetching_history")
        frame, source = request.app.state.market_service.candles(
            symbol, market=market, exchange=exchange, interval=payload.interval,
            provider=payload.provider, full_history=evaluation_start is None,
            start_at=required_start, end_at=evaluation_end, repair_history=True,
            available_history=payload.history_mode == "available",
        )
        if frame.empty:
            raise HTTPException(status_code=422, detail="No market observations are available.")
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
        verified = (adjustment_status == "adjusted" and mode == "split_adjusted"
                    and frame.attrs.get("price_basis_status") == "verified")
        if payload.venue_rules or payload.rule_windows:
            constraints = [w.rules for w in payload.rule_windows]
            if payload.venue_rules:
                constraints.append(payload.venue_rules)
            if any(rule.instrument_id != instrument["instrument_id"] for rule in constraints):
                raise HTTPException(status_code=422, detail="Trading assumptions belong to another instrument.")
            if market != "crypto" or mode not in ("raw", "unadjusted") or frame.attrs.get("price_basis_status") != "verified":
                raise HTTPException(status_code=409, detail="Venue simulation requires verified raw execution prices.")
        if market == "crypto" and payload.data_quality_policy == "strict_verified" and (
                mode not in ("raw", "unadjusted") or frame.attrs.get("price_basis_status") != "verified"):
            raise HTTPException(409, "Strict crypto simulation requires verified raw prices")
        if market != "crypto" and not verified and payload.data_quality_policy == "strict_verified":
            detail = ("Backtest refused: historical corporate-action adjustment status could not be verified."
                      if adjustment_status != "unadjusted" else
                      "Backtest refused: equity history is known to be unadjusted.")
            raise HTTPException(status_code=409, detail=detail)
        strict = payload.data_quality_policy == "strict_verified"
        now = pd.Timestamp.now(tz="UTC")
        if observed := frame.attrs.get("research_request_started_at"):
            now = min(now, pd.Timestamp(observed))
        check_cancelled("validating")
        try:
            frame, validation = validate_history(
                frame, market, exchange, payload.interval, evaluation_start,
                min(now, evaluation_end) if evaluation_end is not None else now,
                warmup, strict, require_volume=payload.strategy_config.use_volume_filter, now=now,
            )
        except CoverageError as exc:
            raise HTTPException(409, {"code": "incomplete_history", "message": str(exc),
                                      "validation": exc.report}) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        execution, signals, ends = observations(frame, payload.interval, market)
        opens = pd.DatetimeIndex(execution.execution_open) if "execution_open" in execution else execution.index
        fingerprint = fingerprint_prices(execution)
        availability = hashlib.sha256(ends.as_unit("ns").asi8.tobytes()
                                      + opens.as_unit("ns").asi8.tobytes()
                                      + pd.DatetimeIndex(frame.signal_available_at).as_unit("ns").asi8.tobytes()
                                      + execution.index.isin(signals.index).tobytes()).hexdigest()
        settings = payload.model_dump_json(exclude={"variant", "instrument_id", "symbol", "provider"})
        key = (instrument["instrument_id"], (payload.interval, settings), BACKTEST_STRATEGY_VERSION,
               source, fingerprint, adjustment_status, mode, availability,
               frame.attrs.get("session_policy"), frame.attrs.get("aggregation_version"),
               frame.attrs.get("action_basis_revision"), frame.attrs.get("data_revision"),
               len(frame), str(frame.index.dtype), evaluation_start, evaluation_end)
        result, cache_hit = backtest_cache.get_or_compute(
            key=key, scope=instrument["instrument_id"], ttl_seconds=600,
            compute=lambda: simulate(frame, payload, market, exchange, evaluation_start,
                                     cache_scope=instrument["instrument_id"]),
        )
    except HTTPException:
        raise
    except ProviderError as exc:
        raise HTTPException(422, {"code": "historical_provider_unavailable", "message": str(exc),
                                  "action": "Check historical preflight and try an available period."}) from exc
    except ExecutionIncomplete as exc:
        raise HTTPException(409, exc.report) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result.update({"cache_hit": cache_hit, "fingerprint": fingerprint, "availability_digest": availability,
                   "requested_days": payload.days, "requested_evaluation_start": payload.model_dump(mode="json")["evaluation_start"],
                   "requested_evaluation_end": payload.model_dump(mode="json")["evaluation_end"], "coverage_quality": frame.attrs.get("coverage_quality"),
                   "symbol": symbol, "market": market, "instrument": instrument,
                   "interval": payload.interval, "excluded_latest_candle": excluded_latest, "history_bars": len(frame),
                   "source": source,
                   "adjustment_mode": mode, "dataset_revision": frame.attrs.get("data_revision", fingerprint),
                   "corporate_action_status": "not_applicable" if market == "crypto" else ("verified" if verified else "unverified"),
                   "calendar_estimated": validation["calendar_estimated"], "currency": instrument.get("currency"),
                   "exchange": exchange,
                   "variant": payload.variant,
                   "required_warmup_start": required_start.isoformat() if required_start is not None else None,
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
    evaluation = execution.loc[opens >= pd.Timestamp(result["effective_start"])]
    result["comparison_identity"] = {
        **{field: result.get(field) for field in (
            "effective_start", "effective_end", "requested_start", "requested_evaluation_end",
            "adjustment_mode", "signal_policy", "currency", "exchange", "market", "interval",
            "direction_mode", "strategy_id", "strategy_revision", "execution_assumptions", "rule_basis",
            "venue_rules", "rule_windows", "data_quality_policy",
        )},
        "instrument_id": instrument["instrument_id"], "source": source,
        "evaluation_fingerprint": fingerprint_prices(evaluation),
        "evaluation_timing": hashlib.sha256(
            opens[-len(evaluation):].as_unit("ns").asi8.tobytes()
            + ends[-len(evaluation):].as_unit("ns").asi8.tobytes()
            + evaluation.index.isin(signals.index).tobytes()
        ).hexdigest(),
    }
    result["validation"] = validation
    if not strict:
        result["data_quality_warning"] = (
            (result["data_quality_warning"] or "Exploratory result.") +
            f" {validation['missing_count']} missing observations. Execution and risk statistics may be incomplete."
        )
    result["dataset_policy"] = {field: frame.attrs.get(field) for field in (
        "provider_id", "provider_symbol", "session_policy", "action_basis_revision",
        "aggregation_version", "price_basis_status", "price_basis_warning",
    )}
    try:
        check_cancelled("saving_results")
        result["experiment_id"] = archive(request.app.state.db.file_path, result, payload.model_dump(mode="json"), frame)
    except (OSError, ValueError, EOFError) as exc:
        raise HTTPException(503, "Could not save research record. Check local storage.") from exc
    return result


def fingerprint_prices(frame: pd.DataFrame) -> str:
    return ohlcv_fingerprint(frame if "volume" in frame else frame.assign(volume=float("nan")))


@router.get("/backtests/experiments")
def list_experiments(request: Request, offset: int = Query(0, ge=0), query: str = Query("", max_length=80),
                     interval: str | None = None, variant: str | None = None, strategy: str | None = None,
                     start: date | None = None, end: date | None = None) -> dict:
    try:
        return experiment_list(request.app.state.db.file_path, offset=offset, query=query, interval=interval,
                               variant=variant, strategy=strategy,
                               start=start.isoformat() if start else "", end=end.isoformat() if end else "")
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Experiment archive unavailable") from exc


class ExperimentMetadata(BaseModel):
    title: str = Field(default="", max_length=100)
    notes: str = Field(default="", max_length=1200)


@router.post("/backtests/experiments/{identity}/metadata")
def annotate_experiment(request: Request, identity: str, payload: ExperimentMetadata) -> dict:
    try:
        return update_experiment_metadata(request.app.state.db.file_path, identity, payload.title, payload.notes)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Experiment not found") from exc
    except (OSError, EOFError, ValueError) as exc:
        raise HTTPException(422, "Could not update experiment metadata") from exc


@router.get("/backtests/experiments/{identity}")
def read_experiment(request: Request, identity: str, compact: bool = False) -> dict:
    try:
        result = reopen(request.app.state.db.file_path, identity, verify_inputs=not compact)
        return summary(result) if compact else result
    except FileNotFoundError as exc:
        raise HTTPException(404, "Experiment not found") from exc
    except (OSError, EOFError, ValueError) as exc:
        raise HTTPException(422, "Invalid or damaged experiment") from exc


@router.get("/backtests/experiments/{identity}/trades")
def read_trades(request: Request, identity: str, offset: int = Query(0, ge=0),
                limit: int = Query(100, ge=1, le=500), direction: Literal["LONG", "SHORT"] | None = None,
                outcome: Literal["win", "loss", "even"] | None = None, reason: str | None = None,
                start: date | None = None, end: date | None = None, search: str = Query("", max_length=80),
                sort: Literal["entry_time", "net_pnl", "quantity", "total_costs"] = "entry_time",
                descending: bool = False) -> dict:
    try:
        record = reopen(request.app.state.db.file_path, identity, verify_inputs=False)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Experiment not found") from exc
    except (OSError, EOFError, ValueError) as exc:
        raise HTTPException(422, "Invalid or damaged experiment") from exc
    rows = []
    for trade in record["trades"]:
        position = trade["direction"]
        day = trade["entry_time"][:10]
        exit_reason = trade["exit_reason"]
        pnl = trade["net_pnl"]
        trade_outcome = "win" if pnl > 0 else "loss" if pnl < 0 else "even"
        if ((direction is None or position == direction) and (outcome is None or outcome == trade_outcome)
                and (reason is None or exit_reason == reason)
                and (start is None or day >= start.isoformat()) and (end is None or day <= end.isoformat())
                and (not search or search.casefold() in " ".join((position, day, exit_reason)).casefold())):
            rows.append(trade)
    rows.sort(key=lambda trade: trade[sort], reverse=descending)
    return {"total": len(rows), "trades": rows[offset:offset + limit],
            "exit_reasons": sorted({trade["exit_reason"] for trade in record["trades"]})}


@router.get("/backtests/experiments/{identity}/trades.csv")
def download_trades(request: Request, identity: str) -> Response:
    try:
        record = reopen(request.app.state.db.file_path, identity, verify_inputs=False)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Experiment not found") from exc
    except (OSError, EOFError, ValueError) as exc:
        raise HTTPException(422, "Could not export the trade ledger") from exc
    output = StringIO(newline="")
    writer = DictWriter(output, fieldnames=[
        "currency", "direction", "signal_close", "signal_available_at", "entry_time", "exit_time",
        "exit_earliest", "exit_latest", "entry_price", "exit_price", "initial_stop", "quantity",
        "gross_pnl", "total_costs", "net_pnl", "r_multiple", "exit_reason",
    ], extrasaction="ignore")
    writer.writeheader()
    writer.writerows({**trade, "currency": record.get("currency")} for trade in record["trades"])
    return Response(output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="trades-{identity}.csv"'})


@router.get("/backtests/experiments/{identity}/prices")
def read_experiment_prices(request: Request, identity: str, anchor: datetime | None = None,
                           limit: int = Query(512, ge=1, le=1000)) -> dict:
    try:
        if anchor is not None and anchor.tzinfo is None:
            raise ValueError("Price chart anchor requires a timezone")
        return {"candles": price_window(request.app.state.db.file_path, identity,
                                        pd.Timestamp(anchor) if anchor else None, limit)}
    except FileNotFoundError as exc:
        raise HTTPException(404, "Experiment or input dataset missing") from exc
    except (OSError, EOFError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/backtests/experiments/{identity}/export")
def download_experiment(request: Request, identity: str) -> Response:
    try:
        data = export_experiment(request.app.state.db.file_path, identity)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Experiment not found") from exc
    except (OSError, EOFError, ValueError) as exc:
        raise HTTPException(422, "Could not export the experiment") from exc
    return Response(data, media_type="application/gzip",
                    headers={"Content-Disposition": f'attachment; filename="tradely-{identity}.research.gz"'})


@router.delete("/backtests/experiments/{identity}", status_code=204)
def discard_experiment(request: Request, identity: str) -> Response:
    try:
        remove_experiment(request.app.state.db.file_path, identity)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Experiment not found") from exc
    except (OSError, EOFError, ValueError) as exc:
        raise HTTPException(422, "Experiment could not be removed") from exc
    return Response(status_code=204)


@router.post("/backtests/experiments/{identity}/reproduce")
def reproduce_experiment(request: Request, identity: str) -> dict:
    try:
        return reproduce(request.app.state.db.file_path, identity)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Experiment or input dataset missing") from exc
    except (OSError, EOFError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(409, "Original inputs or compatible engine unavailable") from exc
