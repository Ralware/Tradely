import { formatFixed, formatSignedFixed } from '../../utils/format';

export type Value = number | null | undefined;
export function available(value: Value): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

export function tone(value: Value) {
  if (!available(value) || !value) return undefined;
  return value > 0 ? 'positive' : 'negative';
}

export function display(value: Value, unit = '', signed = false) {
  if (!available(value)) return '—';
  // A nonzero observation must stay distinguishable from break-even.
  if (value && Math.abs(value) < 0.005) {
    return (signed && value > 0 ? '+' : '') + value.toExponential(2) + unit;
  }
  return (signed ? formatSignedFixed(value) : formatFixed(value)) + unit;
}

export const percent = (value: Value) => display(value, '%', true);
export const pnl = (value: Value) => display(value, '', true);
