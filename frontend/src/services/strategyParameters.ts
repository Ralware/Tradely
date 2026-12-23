import type { StrategyConfig } from '../types/api';

export const DEFAULT_STRATEGY: StrategyConfig = {
  sma_fast_period: 50, sma_slow_period: 200, rsi_period: 14, rsi_threshold: 50,
  adx_period: 14, min_adx: 20, atr_period: 14, initial_stop_atr: 2,
  trailing_stop_atr: 3, donchian_entry_period: 20, rvol_period: 20,
  min_rvol: 1, donchian_exit_period: 10,
};
export type NumericStrategyField = Exclude<keyof StrategyConfig, 'use_volume_filter'>;
export const STRATEGY_FIELDS: Array<{ key: NumericStrategyField; label: string; min: number; max: number; step: number; hint: string }> = [
  { key: 'sma_fast_period', label: 'Fast SMA Period', min: 2, max: 500, step: 1, hint: 'Medium term trend filter.' },
  { key: 'sma_slow_period', label: 'Slow SMA Period', min: 3, max: 1000, step: 1, hint: 'Long term trend filter.' },
  { key: 'rsi_period', label: 'RSI Period', min: 2, max: 100, step: 1, hint: 'Momentum lookback.' },
  { key: 'rsi_threshold', label: 'RSI Confirmation', min: 1, max: 99, step: 1, hint: 'Long threshold; short uses its symmetric level.' },
  { key: 'adx_period', label: 'ADX Period', min: 2, max: 100, step: 1, hint: 'Trend strength lookback.' },
  { key: 'min_adx', label: 'Minimum ADX', min: 0, max: 100, step: 0.5, hint: 'Minimum trend strength.' },
  { key: 'atr_period', label: 'ATR Period', min: 2, max: 100, step: 1, hint: 'Volatility lookback for stops.' },
  { key: 'initial_stop_atr', label: 'Initial Stop (ATR)', min: 0.01, max: 20, step: 0.01, hint: 'Entry stop distance.' },
  { key: 'trailing_stop_atr', label: 'Trailing Stop (ATR)', min: 0.01, max: 20, step: 0.01, hint: 'Close-based trailing stop distance.' },
  { key: 'donchian_entry_period', label: 'Donchian Entry', min: 2, max: 500, step: 1, hint: 'Prior bars used for breakout.' },
  { key: 'rvol_period', label: 'Relative Volume Lookback', min: 2, max: 500, step: 1, hint: 'Compared with prior average volume.' },
  { key: 'min_rvol', label: 'Minimum Relative Volume', min: 0, max: 100, step: 0.1, hint: 'Minimum current/average volume.' },
  { key: 'donchian_exit_period', label: 'Donchian Exit', min: 2, max: 500, step: 1, hint: 'Prior bars for channel exit.' },
];

export function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function validConfig(value: unknown): value is StrategyConfig {
  return record(value) && (value.use_volume_filter === undefined || typeof value.use_volume_filter === 'boolean')
    && STRATEGY_FIELDS.every(({ key, min, max, step }) => {
    const n = value[key];
    return typeof n === 'number' && Number.isFinite(n) && n >= min && n <= max
      && (step !== 1 || Number.isInteger(n));
  });
}
