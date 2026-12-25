import type { BacktestParameters, StrategyDefinition } from '../types/api';

export const DEFAULT_STRATEGY: BacktestParameters = {
  sma_fast_period: 50, sma_slow_period: 200, rsi_period: 14, rsi_threshold: 50,
  adx_period: 14, min_adx: 20, atr_period: 14, initial_stop_atr: 2,
  trailing_stop_atr: 3, donchian_entry_period: 20, rvol_period: 20,
  min_rvol: 1, donchian_exit_period: 10, use_volume_filter: true,
};
export const STRATEGY_FIELDS: Array<{ key: string; label: string; min: number; max: number; step: number; hint: string }> = [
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

export function validConfig(value: unknown): value is BacktestParameters {
  return record(value) && Object.values(value).every(item => typeof item === 'boolean'
    || typeof item === 'string' || (typeof item === 'number' && Number.isFinite(item)));
}

export const TREND_FALLBACK: StrategyDefinition = {
  id: 'trend-donchian', name: 'Trend + Donchian', version: '', intervals: ['1d', '4h', '1h', '2h', '1wk'],
  constraints: [['sma_fast_period', 'sma_slow_period']],
  conditional_fields: { use_volume_filter: ['rvol_period', 'min_rvol'] },
  search_space: { donchian_entry_period: [15, 20, 40] },
  parameters: { properties: Object.fromEntries([
    ['use_volume_filter', { type: 'boolean', title: 'Require relative volume confirmation', default: true }],
    ...STRATEGY_FIELDS.map(field => [field.key, { type: field.step === 1 ? 'integer' : 'number',
      title: field.label, description: field.hint, minimum: field.min, maximum: field.max, default: DEFAULT_STRATEGY[field.key] }]),
  ]) },
};

export function parameterErrors(config: BacktestParameters, strategy: StrategyDefinition | undefined) {
  const errors: Record<string, string> = {};
  for (const [key, field] of Object.entries(strategy?.parameters.properties ?? {})) {
    const value = config[key] ?? field.default;
    if (value === undefined && !strategy?.parameters.required?.includes(key)) continue;
    if (field.type === 'integer' || field.type === 'number') {
      if (typeof value !== 'number' || !Number.isFinite(value) || value < (field.minimum ?? -Infinity)
        || value > (field.maximum ?? Infinity) || value <= (field.exclusiveMinimum ?? -Infinity)
        || value >= (field.exclusiveMaximum ?? Infinity)) errors[key] = 'Enter a number within the allowed range.';
      else if (field.type === 'integer' && !Number.isInteger(value)) errors[key] = 'Enter a whole number.';
    } else if (typeof value !== field.type || (field.enum && !field.enum.includes(String(value)))) {
      errors[key] = 'Enter a valid value.';
    }
  }
  for (const [less, greater] of strategy?.constraints ?? []) {
    if (Number(config[less]) >= Number(config[greater])) {
      errors[less] = `${strategy?.parameters.properties[less].title ?? less} must be less than ${strategy?.parameters.properties[greater].title ?? greater}.`;
    }
  }
  return errors;
}
