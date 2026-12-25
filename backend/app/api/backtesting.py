from __future__ import annotations

import hashlib
import json
import sqlite3
from csv import DictWriter
from datetime import UTC, date, datetime
from io import StringIO
from typing import Any, Literal

import pandas as pd
from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse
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
    dataset,
    experiment_list,
    export_experiment,
    remove_experiment,
    reopen,
    reproduce,
    simulate,
    store,
    summary,
    update_experiment_metadata,
)
from app.research.history import configuration, preflight, requested_range, warmup_start
from app.research.jobs import check_cancelled
from app.research.read_index import compact_experiment, price_window, trade_export, trade_page
from app.research.registry import STRATEGIES, research_variants
from app.research.request_identity import request_fingerprint
from app.research.study_requests import StudyRequest, research_dataset_root, run_study
from app.services.execution import ExecutionIncomplete
from app.services.observations import NoEvaluableSignals, observations
from app.services.technical_rating_cache import SnapshotCalculationCache
from app.services.tv_technical_rating import (
    ohlcv_fingerprint,
)

router = APIRouter()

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
            "execution_modes": strategy.modes, "direction_modes": strategy.directions,
            "required_fields": ("open", "high", "low", "close"),
            "conditional_fields": strategy.conditional_fields, "constraints": strategy.constraints,
            "search_space": strategy.search_space,
            "indicators": strategy.requirements, "parameters": strategy.parameters.model_json_schema(),
            "default_warmup": strategy.default_warmup(),
        } for strategy in STRATEGIES.values()],
        "variants": research_variants(),
    }


@router.post("/backtests/studies", status_code=202)
def start_study(request: Request, payload: StudyRequest, request_id: str | None = Header(
    None, alias="X-Tradely-Request-Id", pattern=r"^[0-9a-f]{32}$",
)) -> dict:
    try:
        configs = payload.configurations()
    except ValueError as exc:
        raise HTTPException(422, {"code": "invalid_study", "message": str(exc)}) from exc
    database = request.app.state.db.file_path
    return request.app.state.research_jobs.start(
        payload.model_dump_json(), "Parameter study",
        lambda: run_study(database, payload, configs),
        request_id=request_id, kind="study", trials_planned=payload.planned(len(configs)),
    )


@router.post("/backtests/preflight")
def backtest_preflight(request: Request, payload: BacktestRequest) -> dict:
    try:
        return preflight(request.app.state.market_service, payload, instrument_for(request, payload))
    except ValueError as exc:
        raise HTTPException(422, {"code": "invalid_history_configuration", "message": str(exc)}) from exc


@router.post("/backtests/jobs", status_code=202)
def start_backtest_job(request: Request, payload: BacktestRequest, request_id: str | None = Header(
    None, alias="X-Tradely-Request-Id", pattern=r"^[0-9a-f]{32}$",
)) -> dict:
    instrument = instrument_for(request, payload)
    normalized = payload.model_copy(update={"instrument_id": instrument["instrument_id"], "symbol": ""})
    strategy = configuration(normalized, instrument)

    def run() -> dict:
        try:
            check = preflight(request.app.state.market_service, normalized, instrument)
        except ValueError as exc:
            raise HTTPException(422, {"code": "invalid_history_configuration", "message": str(exc)}) from exc
        check_cancelled()
        if not check["runnable"]:
            raise HTTPException(409, {"code": "historical_preflight_rejected",
                                      "message": check["blocking_issues"][0],
                                      "recommended_start": check["recommended_start"]})
        return summary(_run(request, normalized, instrument))

    return request.app.state.research_jobs.start(
        request_fingerprint(normalized, instrument, strategy.version), f"{instrument['symbol']} · {payload.interval.upper()}",
        run, request_id=request_id, legacy_key=normalized.model_dump_json() if request_id else None,
    )


@router.get("/backtests/jobs")
def list_backtest_jobs(request: Request, kind: Literal["backtest", "study", "dataset"] | None = None) -> dict:
    return {"jobs": request.app.state.research_jobs.active(kind)}


@router.get("/backtests/jobs/{identity}")
def backtest_job(request: Request, identity: str) -> dict:
    return request.app.state.research_jobs.get(identity)


@router.delete("/backtests/jobs/{identity}")
def cancel_backtest_job(request: Request, identity: str) -> dict:
    return request.app.state.research_jobs.get(identity, cancel=True)


@router.post("/backtests/trend-breakout")
async def backtest_trend_breakout(request: Request, payload: BacktestRequest) -> dict[str, Any]:
    def run() -> dict[str, Any]:
        return _run(request, payload, instrument_for(request, payload))

    return await request.app.state.research_jobs.run_compatibility(run, request.is_disconnected)


@router.post("/backtests/research-datasets", status_code=202)
def register_research_dataset(request: Request, payload: BacktestRequest, request_id: str | None = Header(
    None, alias="X-Tradely-Request-Id", pattern=r"^[0-9a-f]{32}$",
)) -> dict:
    instrument = instrument_for(request, payload)
    configuration(payload, instrument)
    if payload.data_quality_policy != "strict_verified" or payload.execution_mode != "normalized":
        raise HTTPException(422, "Registration requires strict historical data and normalized execution")
    return request.app.state.research_jobs.start(
        payload.model_dump_json(), f"Register {instrument['symbol']} data",
        lambda: _run(request, payload, instrument, register_only=True), request_id=request_id, kind="dataset",
    )


def _run(request: Request, payload: BacktestRequest, instrument: dict, *, register_only: bool = False) -> dict[str, Any]:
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
                warmup, strict, require_volume=strategy.requires_volume(payload.strategy_config), now=now,
            )
        except CoverageError as exc:
            code = ("insufficient_warmup" if "insufficient warm-up" in exc.report["issues"] else
                    "no_evaluable_signals" if exc.report.get("evaluated_signal_bars") == 0 else "incomplete_history")
            raise HTTPException(409, {"code": code, "message": str(exc),
                                      "validation": exc.report}) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        execution, signals, ends = observations(frame, payload.interval, market, exchange=exchange)
        opens = pd.DatetimeIndex(execution.execution_open) if "execution_open" in execution else execution.index
        fingerprint = fingerprint_prices(execution)
        availability = hashlib.sha256(ends.as_unit("ns").asi8.tobytes()
                                      + opens.as_unit("ns").asi8.tobytes()
                                      + pd.DatetimeIndex(frame.signal_available_at).as_unit("ns").asi8.tobytes()
                                      + execution.index.isin(signals.index).tobytes()).hexdigest()
        if register_only:
            policy = {field: frame.attrs.get(field) for field in (
                "provider_id", "provider_symbol", "session_policy", "action_basis_revision",
                "aggregation_version", "price_basis_status",
            )}
            info = dict(
                instrument=instrument, market=market, exchange=exchange, interval=payload.interval,
                source=source, fingerprint=fingerprint, currency=instrument.get("currency"),
                adjustment_mode=mode, dataset_revision=frame.attrs.get("data_revision", fingerprint),
                dataset_policy=policy, data_quality_policy=payload.data_quality_policy,
                direction_mode=payload.direction_mode, execution_mode=payload.execution_mode,
                execution_assumptions={
                    "initial_capital": payload.initial_capital, "risk_fraction": payload.risk_fraction,
                    "max_position_fraction": payload.max_position_fraction,
                    "cost_bps_per_side": (payload.commission_bps_per_side if payload.commission_bps_per_side is not None
                                          else payload.cost_bps_per_side) + payload.slippage_bps_per_side,
                    "slippage_bps_per_side": payload.slippage_bps_per_side,
                },
            )
            snapshot = dataset(frame, info)
            snapshot["registered"] = info
            check_cancelled("saving_results")
            identity = store(research_dataset_root(request.app.state.db.file_path), snapshot)
            return {"kind": "research_dataset", "dataset_id": identity, "symbol": symbol,
                    "interval": payload.interval, "observation_count": len(frame)}
        settings = payload.model_dump_json(exclude={"variant", "instrument_id", "symbol", "provider"})
        key = (instrument["instrument_id"], (payload.interval, settings), strategy.version,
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
    except NoEvaluableSignals as exc:
        raise HTTPException(409, {"code": "no_evaluable_signals", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result.update({"cache_hit": cache_hit, "fingerprint": fingerprint, "availability_digest": availability,
                   "request_fingerprint": request_fingerprint(payload, instrument, strategy.version),
                   "local_series_revision": frame.attrs.get("data_revision"),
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
                   "strategy": strategy.name, "strategy_version": f"{strategy.name} V{strategy.version}",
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
    evaluation_offset = len(execution) - len(evaluation)
    publication = pd.DatetimeIndex(frame.signal_available_at)
    # A publication from the warm-up prefix can first become actionable inside
    # the evaluation window. Bind its price and timing to the comparison too.
    carries = ((execution.index < evaluation.index[0]) & execution.index.isin(signals.index)
               & (publication > opens[evaluation_offset - 1]))
    result["comparison_identity"] = {
        "schema": 2,
        **{field: result.get(field) for field in (
            "effective_start", "effective_end",
            "adjustment_mode", "signal_policy", "currency", "exchange", "market", "interval",
            "direction_mode", "strategy_id", "strategy_revision", "execution_assumptions", "rule_basis",
            "venue_rules", "rule_windows", "data_quality_policy",
        )},
        "instrument_id": instrument["instrument_id"], "source": source,
        "dataset_revision": frame.attrs.get("data_revision"),
        "session": {name: frame.attrs.get(name) for name in (
            "provider_id", "provider_symbol", "session_policy", "action_basis_revision",
            "aggregation_version", "price_basis_status",
        )},
        "warmup_policy": "causal_full_duration_prefix",
        "carry_in_prices": fingerprint_prices(execution.loc[carries]),
        "evaluation_fingerprint": fingerprint_prices(evaluation),
        "evaluation_timing": hashlib.sha256(
            opens[-len(evaluation):].as_unit("ns").asi8.tobytes()
            + ends[-len(evaluation):].as_unit("ns").asi8.tobytes()
            + publication[-len(evaluation):].as_unit("ns").asi8.tobytes()
            + evaluation.index.isin(signals.index).tobytes()
            + publication[carries].as_unit("ns").asi8.tobytes()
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
    except (OSError, ValueError, sqlite3.Error) as exc:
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
        path = request.app.state.db.file_path
        return compact_experiment(path, identity) if compact else reopen(path, identity)
    except FileNotFoundError as exc:
        raise HTTPException(404, "Experiment not found") from exc
    except (OSError, EOFError, ValueError, sqlite3.Error) as exc:
        raise HTTPException(422, "Invalid or damaged experiment") from exc


@router.get("/backtests/experiments/{identity}/trades")
def read_trades(request: Request, identity: str, offset: int = Query(0, ge=0),
                limit: int = Query(100, ge=1, le=500), direction: Literal["LONG", "SHORT"] | None = None,
                outcome: Literal["win", "loss", "even"] | None = None, reason: str | None = None,
                start: date | None = None, end: date | None = None, search: str = Query("", max_length=80),
                sort: Literal["entry_time", "net_pnl", "quantity", "total_costs"] = "entry_time",
                descending: bool = False, exit_start: date | None = None, exit_end: date | None = None) -> dict:
    try:
        return trade_page(
            request.app.state.db.file_path, identity, offset=offset, limit=limit, direction=direction,
            outcome=outcome, reason=reason, start=start.isoformat() if start else None,
            end=end.isoformat() + "~" if end else None, exit_start=exit_start.isoformat() if exit_start else None,
            exit_end=exit_end.isoformat() + "~" if exit_end else None, search=search, sort=sort, descending=descending,
        )
    except FileNotFoundError as exc:
        raise HTTPException(404, "Experiment not found") from exc
    except (OSError, EOFError, ValueError, sqlite3.Error) as exc:
        raise HTTPException(422, "Invalid or damaged experiment") from exc


@router.get("/backtests/experiments/{identity}/trades.csv")
def download_trades(request: Request, identity: str) -> Response:
    path = request.app.state.db.file_path
    try:
        with trade_export(path, identity):
            pass
    except FileNotFoundError as exc:
        raise HTTPException(404, "Experiment not found") from exc
    except (OSError, EOFError, ValueError, sqlite3.Error) as exc:
        raise HTTPException(422, "Could not export the trade ledger") from exc

    def csv_rows():
        output = StringIO(newline="")
        writer = DictWriter(output, fieldnames=[
            "currency", "direction", "signal_close", "signal_available_at", "decision_at", "entry_time", "exit_time",
            "exit_earliest", "exit_latest", "entry_price", "exit_price", "initial_stop", "quantity",
            "gross_pnl", "total_costs", "net_pnl", "r_multiple", "exit_reason",
        ], extrasaction="ignore")
        writer.writeheader()
        yield output.getvalue()
        with trade_export(path, identity) as (currency, rows):
            for batch in iter(lambda: rows.fetchmany(256), []):
                output.seek(0)
                output.truncate()
                for raw, in batch:
                    trade = {**json.loads(raw), "currency": currency}
                    writer.writerow({
                        key: "'" + value if isinstance(value, str) and value.lstrip()[:1] in ("=", "+", "-", "@")
                        else value for key, value in trade.items()
                    })
                yield output.getvalue()

    return StreamingResponse(csv_rows(), media_type="text/csv",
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
    except (OSError, EOFError, ValueError, sqlite3.Error) as exc:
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
async def reproduce_experiment(request: Request, identity: str) -> dict:
    def run() -> dict:
        try:
            return reproduce(request.app.state.db.file_path, identity)
        except FileNotFoundError as exc:
            raise HTTPException(404, "Experiment or input dataset missing") from exc
        except (OSError, EOFError, ValueError, KeyError, TypeError) as exc:
            raise HTTPException(409, "Original inputs or compatible engine unavailable") from exc

    return await request.app.state.research_jobs.run_compatibility(run, request.is_disconnected)
