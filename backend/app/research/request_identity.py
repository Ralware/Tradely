"""Identity of a backtest request, independent of the observations it runs on."""
import hashlib
from datetime import UTC

from app.core.models import BacktestRequest
from app.instruments.provider_mapping import provider_key_for
from app.research.experiments import encode


def _normalize_zero(value):
    if isinstance(value, dict):
        return {key: _normalize_zero(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalize_zero(item) for item in value]
    if isinstance(value, float) and value == 0:
        return 0.0
    return value


def request_fingerprint(payload: BacktestRequest, instrument: dict, strategy_version: str) -> str:
    # Validated models include effective defaults. Resolve aliases through the
    # canonical instrument, and normalize the legacy cost representation.
    fields = payload.model_dump(mode="json", exclude={"symbol", "instrument_id", "market", "exchange"})
    commission = payload.commission_bps_per_side
    if commission is None:
        commission = payload.cost_bps_per_side
    fields.update(
        instrument_id=instrument["instrument_id"], market=instrument["market"], exchange=instrument["exchange"],
        strategy_version=strategy_version, evaluation_end_mode="latest" if payload.evaluation_end is None else "fixed",
        provider=provider_key_for(instrument) if payload.provider == "auto" else payload.provider,
        commission_bps_per_side=commission, cost_bps_per_side=commission + payload.slippage_bps_per_side,
    )
    # Rule-window order is significant to validation. Only normalize the time zone.
    for saved, window in zip(fields["rule_windows"], payload.rule_windows, strict=True):
        saved["effective_from"] = window.effective_from.astimezone(UTC).isoformat()
        saved["effective_until"] = window.effective_until.astimezone(UTC).isoformat()
    return "v1:" + hashlib.sha256(encode(_normalize_zero(fields))).hexdigest()
