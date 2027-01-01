from __future__ import annotations

import math
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal, cast

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    SerializeAsAny,
    ValidationInfo,
    field_validator,
    model_validator,
)

HOLDING_QUANTITY_TOLERANCE = Decimal("1e-12")

Market = Literal["india", "global", "crypto"]
TransactionIntent = Literal["BUY", "SELL", "SELL_SHORT", "BUY_TO_COVER"]
Side = TransactionIntent
DirectionMode = Literal["long_only", "short_only", "long_short"]
BacktestInterval = Literal["1h", "2h", "4h", "1d", "1wk"]
BacktestDataQualityPolicy = Literal["strict_verified", "exploratory_unverified"]
PositionDirection = Literal["LONG", "SHORT"]
PositionAction = Literal["OPEN", "CLOSE"]
POSITION_OPERATIONS: dict[TransactionIntent, tuple[PositionDirection, PositionAction]] = {
    "BUY": ("LONG", "OPEN"),
    "SELL": ("LONG", "CLOSE"),
    "SELL_SHORT": ("SHORT", "OPEN"),
    "BUY_TO_COVER": ("SHORT", "CLOSE"),
}


def position_operation(intent: str | None) -> tuple[PositionDirection, PositionAction] | None:
    """Look up legacy transaction sides read from stored rows or backups."""
    if intent not in POSITION_OPERATIONS:
        return None
    return POSITION_OPERATIONS[cast(TransactionIntent, intent)]


def position_key(instrument_id: str, direction: str, currency: str) -> str:
    return f"{instrument_id}@{direction}@{currency.upper()}"
AssetType = Literal["equity", "crypto"]
QuoteFreshness = Literal[
    "live", "delayed", "eod", "historical", "cached", "stale", "unavailable",
]
QuoteType = Literal[
    "real_time", "delayed", "last_available", "previous_close",
    "end_of_day", "historical", "cached", "stale", "unavailable",
]


class Instrument(BaseModel):
    """Canonical instrument identity shared by every Tradely module.

    A ticker alone is never treated as an identity. The provider-specific
    symbol, exchange, currency and asset type are retained so quotes are always
    requested for the exact instrument the owner recorded. Catalogue metadata
    extends the original ledger identity additively.
    """

    instrument_id: str
    symbol: str
    name: str
    market: Market
    exchange: str
    currency: str
    asset_type: AssetType
    provider: str
    provider_symbol: str
    display_name: str | None = None
    base_currency: str | None = None
    quote_currency: str | None = None
    settlement_currency: str | None = None
    trading_pair: str | None = None
    provider_instrument_id: str | None = None
    supported_intervals: list[str] = Field(default_factory=list)
    status: str = "active"
    catalogue_source: str | None = None
    catalogue_updated_at: datetime | None = None
    is_catalogue: bool = False
    aliases: list[str] = Field(default_factory=list)


class WatchlistItem(BaseModel):
    """Watchlist entry.

    New entries may supply only ``instrument_id``. The legacy ``symbol``,
    ``market`` and ``exchange`` fields remain optional so existing records and
    older clients continue to work.
    """

    symbol: str = ""
    market: Market | None = None
    exchange: str | None = None
    display_name: str | None = None
    instrument_id: str | None = None


class HoldingTransaction(BaseModel):
    """Internal ledger row.

    Quantity and price remain persisted because FIFO, cost basis and realised
    P&L require them. They are derived by the backend from a monetary amount
    and a validated quote for amount-based transaction entry.
    """

    symbol: str
    market: Market
    side: Side
    quantity: Decimal = Field(gt=0)
    price: Decimal = Field(gt=0)
    trade_time: datetime
    currency: str = "INR"
    fees: Decimal = Field(default=Decimal(0), ge=0, allow_inf_nan=False)
    notes: str | None = None
    # Canonical identity supplied by instrument resolution. Optional for
    # backwards compatibility with previously recorded ledger rows.
    instrument_id: str | None = None
    name: str | None = None
    exchange: str | None = None
    asset_type: AssetType | None = None
    provider: str | None = None
    provider_symbol: str | None = None
    amount: Decimal | None = Field(default=None, ge=0)
    actual_amount: Decimal | None = Field(default=None, ge=0)
    quote_provider: str | None = None
    quote_time: datetime | None = None
    quote_type: str | None = None
    quote_status: str | None = None
    quote_currency: str | None = None
    idempotency_key: str | None = None
    fees_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    fee_fx_rate: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    fee_fx_pair: str | None = None
    fee_fx_provider: str | None = None
    fee_fx_quote_time: datetime | None = None
    fee_fx_status: str | None = None
    realised_pnl_usd: float | None = Field(default=None, allow_inf_nan=False)
    realised_fx_rate: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    realised_fx_pair: str | None = None
    realised_fx_provider: str | None = None
    realised_fx_quote_time: datetime | None = None
    realised_fx_status: str | None = None

    @property
    def intent(self) -> TransactionIntent:
        return self.side

    @field_validator("trade_time")
    @classmethod
    def make_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    @field_validator("quote_time", "fee_fx_quote_time", "realised_fx_quote_time")
    @classmethod
    def quote_time_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class AmountTransactionFields(BaseModel):
    """Amount-based transaction entry request.

    The client never supplies the accounting quantity or unit price. The
    backend resolves the instrument, acquires a valid quote and derives both.
    New clients should send ``intent``; legacy ``side`` remains accepted.
    """

    model_config = ConfigDict(extra="forbid")

    instrument_id: str = Field(min_length=3, max_length=120)
    intent: TransactionIntent = Field(validation_alias=AliasChoices("intent", "side"))
    amount: Decimal | None = Field(default=None, gt=0, allow_inf_nan=False, max_digits=24)
    fees: Decimal = Field(default=Decimal(0), ge=0, allow_inf_nan=False, max_digits=24)
    recorded_price: Decimal | None = Field(default=None, gt=0, allow_inf_nan=False, max_digits=24)
    # Currency is accepted only for compatibility and must match the canonical
    # provider metadata; it is never used to select accounting currency.
    currency: str | None = None
    notes: str | None = Field(default=None, max_length=2000)
    lifecycle_id: int | None = Field(default=None, gt=0)
    close_all: bool = False
    close_quantity: Decimal | None = Field(default=None, gt=0, allow_inf_nan=False, max_digits=24)

    @model_validator(mode="before")
    @classmethod
    def accept_position_operation(cls, data):
        if not isinstance(data, dict) or not {"direction", "action"}.intersection(data):
            return data
        fields = dict(data)
        operation = (fields.pop("direction", None), fields.pop("action", None))
        for intent, pair in POSITION_OPERATIONS.items():
            if pair == operation:
                if any(key in fields and fields[key] != intent for key in ("intent", "side")):
                    raise ValueError("Conflicting position operation")
                fields.pop("side", None)
                fields["intent"] = intent
                return fields
        raise ValueError("Specify a valid position direction and action")

    @model_validator(mode="after")
    def require_amount_for_notional(self):
        if self.amount is None and not (self.close_all or self.close_quantity is not None):
            raise ValueError("Enter a positive position notional")
        return self

    @property
    def direction(self) -> PositionDirection:
        return POSITION_OPERATIONS[self.intent][0]

    @property
    def action(self) -> PositionAction:
        return POSITION_OPERATIONS[self.intent][1]

    @property
    def side(self) -> TransactionIntent:
        return self.intent

    @field_validator("instrument_id")
    @classmethod
    def clean_instrument_id(cls, value: str) -> str:
        return value.strip()

    @field_validator("currency")
    @classmethod
    def clean_currency(cls, value: str | None) -> str | None:
        return value.strip().upper() if value and value.strip() else None


class AmountTransactionPreviewRequest(AmountTransactionFields):
    """Uncommitted preview input; it has no authorization token yet."""

    # Accepted only for compatibility with clients that share one payload
    # builder; previews do not require or consume an idempotency identity.
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=120)


class AmountTransactionRequest(AmountTransactionFields):
    """Commit input. Every mutation has a durable idempotency identity."""

    idempotency_key: str = Field(min_length=1, max_length=120)
    # Optional at schema level so committed retries can recover by key alone.
    # New, uncommitted requests are required to provide it by the route.
    preview_id: str | None = Field(default=None, min_length=1, max_length=160)

    @field_validator("idempotency_key")
    @classmethod
    def clean_idempotency_key(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("idempotency_key cannot be blank")
        return cleaned


class TradingRules(BaseModel):
    quantity_step: float
    min_quantity: float
    max_quantity: float | None = None
    min_notional: float
    fractional: bool
    source: str
    is_fallback: bool = False


class VenueAssumptions(TradingRules):
    """Explicit, instrument-bound assumptions, never inferred from display precision."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    instrument_id: str = Field(min_length=1)
    price_tick: float = Field(gt=0)
    short_allowed: bool
    quantity_step: float = Field(gt=0)
    min_quantity: float = Field(gt=0)
    max_quantity: float | None = Field(default=None, gt=0)
    min_notional: float = Field(ge=0)
    source: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_filters(self):
        if self.is_fallback or not self.source.strip():
            raise ValueError("Explicit trading constraints required")
        if not self.fractional and not float(self.quantity_step).is_integer():
            raise ValueError("Whole lots require an integer step")
        if self.max_quantity is not None and self.max_quantity < self.min_quantity:
            raise ValueError("Invalid maximum quantity")
        return self


class RuleWindow(BaseModel):
    """Caller-sourced, half-open validity window. No automatic exchange certification."""

    model_config = ConfigDict(extra="forbid")
    effective_from: datetime
    effective_until: datetime
    rules: VenueAssumptions

    @model_validator(mode="after")
    def validate_window(self):
        if (not self.effective_from.tzinfo or not self.effective_until.tzinfo
                or self.effective_from >= self.effective_until):
            raise ValueError("Expected ordered timezone-aware bounds")
        return self


class BacktestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_windows: list[RuleWindow] = Field(default_factory=list, max_length=500)
    execution_mode: Literal["normalized", "venue"] = "normalized"
    venue_rules: VenueAssumptions | None = None
    symbol: str = ""
    market: Market | None = None
    exchange: str | None = None
    instrument_id: str | None = None
    interval: BacktestInterval = "1d"
    days: int | None = Field(default=None, ge=240, le=3650)
    evaluation_start: date | None = None
    evaluation_end: date | None = None
    history_mode: Literal["configured", "available"] = "configured"
    strategy_id: str = "trend-donchian"
    variant: Literal["A", "B", "C"] = "A"
    provider: str = "auto"
    data_quality_policy: BacktestDataQualityPolicy = "strict_verified"
    initial_capital: float = Field(default=1000, gt=0)
    risk_fraction: float = Field(default=0.005, gt=0, le=0.02)
    cost_bps_per_side: float = Field(default=0, ge=0, le=500)
    commission_bps_per_side: float | None = Field(default=None, ge=0, le=500)
    slippage_bps_per_side: float = Field(default=0, ge=0, le=500)
    max_position_fraction: float = Field(default=0.95, gt=0, le=1)
    direction_mode: DirectionMode = "long_only"
    strategy_config: SerializeAsAny[BaseModel] = Field(default_factory=dict, validate_default=True)

    @field_validator("strategy_config", mode="before")
    @classmethod
    def registered_parameters(cls, value, info: ValidationInfo) -> BaseModel:
        from app.research.registry import STRATEGIES

        strategy = STRATEGIES.get(info.data.get("strategy_id", ""))
        if strategy is None:
            raise ValueError("Unknown strategy")
        if isinstance(value, strategy.parameters):
            return value
        if callable(getattr(value, "model_dump", None)):
            value = value.model_dump()
        return strategy.parameters.model_validate(value)

    @field_validator("interval", mode="before")
    @classmethod
    def normalize_timeframe(cls, value):
        from app.core.timeframes import canonical_interval

        return canonical_interval(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_cost_assumptions(self):
        if int(self.execution_mode == "venue") != int(bool(self.rule_windows)) + int(self.venue_rules is not None):
            raise ValueError("Venue mode requires explicit instrument trading assumptions")
        if self.evaluation_start and self.days is not None:
            raise ValueError("Choose an evaluation start date or a history duration")
        if self.history_mode == "available" and (self.evaluation_start or self.days is not None):
            raise ValueError("Maximum history cannot be combined with a fixed evaluation start")
        today = datetime.now(UTC).date()
        end = self.evaluation_end or today
        if end > today or (self.evaluation_start and not 0 <= (end - self.evaluation_start).days <= 3650):
            raise ValueError("Enter a valid historical evaluation range within 3650 days")
        for name in ("initial_capital", "risk_fraction", "cost_bps_per_side", "max_position_fraction", "slippage_bps_per_side"):
            if not math.isfinite(getattr(self, name)):
                raise ValueError(f"{name} must be finite")
        commission = self.cost_bps_per_side if self.commission_bps_per_side is None else self.commission_bps_per_side
        if self.commission_bps_per_side is not None and not math.isfinite(self.commission_bps_per_side):
            raise ValueError("commission_bps_per_side must be finite")
        if commission + self.slippage_bps_per_side > 500:
            raise ValueError("Combined commission and slippage cannot exceed 500 bps per side")
        if self.commission_bps_per_side is not None and self.cost_bps_per_side and (
            not math.isclose(self.cost_bps_per_side, commission + self.slippage_bps_per_side, abs_tol=1e-9)
        ):
            raise ValueError("Legacy cost total conflicts with explicit commission and slippage")
        return self
