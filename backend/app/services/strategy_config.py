from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrategyConfig(BaseModel):
    """The Trend + Donchian strategy's actual rule parameters."""
    model_config = ConfigDict(extra="forbid")
    sma_fast_period: int = Field(title="Fast SMA Period", default=50, ge=2, le=500)
    sma_slow_period: int = Field(title="Slow SMA Period", default=200, ge=3, le=1000)
    rsi_period: int = Field(title="RSI Period", default=14, ge=2, le=100)
    rsi_threshold: float = Field(title="RSI Confirmation", default=50, ge=1, le=99)
    adx_period: int = Field(title="ADX Period", default=14, ge=2, le=100)
    min_adx: float = Field(title="Minimum ADX", default=20, ge=0, le=100)
    atr_period: int = Field(title="ATR Period", default=14, ge=2, le=100)
    initial_stop_atr: float = Field(title="Initial Stop (ATR)", default=2.0, gt=0, le=20)
    trailing_stop_atr: float = Field(title="Trailing Stop (ATR)", default=3.0, gt=0, le=20)
    donchian_entry_period: int = Field(title="Donchian Entry", default=20, ge=2, le=500)
    rvol_period: int = Field(title="Relative Volume Lookback", default=20, ge=2, le=500)
    min_rvol: float = Field(title="Minimum Relative Volume", default=1.0, ge=0, le=100)
    use_volume_filter: bool = Field(default=True, title="Require relative volume confirmation")
    donchian_exit_period: int = Field(title="Donchian Exit", default=10, ge=2, le=500)

    @model_validator(mode="after")
    def validate_sma_order(self) -> StrategyConfig:
        if self.sma_fast_period >= self.sma_slow_period:
            raise ValueError("Fast SMA period must be less than slow SMA period")
        return self


DEFAULT_STRATEGY_CONFIG = StrategyConfig()
