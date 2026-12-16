import { expect, it } from 'vitest';
import { validateFinancialResponse as check } from './financialResponse';

it('rejects malformed numerical fields before caching or displaying financial records', () => {
  const bar = { timestamp: '2025-01-02T00:00:00Z', open: 2, high: 3, low: 1, close: 2, volume: null };
  const validate = (candles: unknown[]) => check('/api/market/candles', { candles }, 'GET');
  expect(() => validate([bar])).not.toThrow();
  expect(() => validate([bar, bar])).toThrow('candles[1]');
  expect(() => validate([{ ...bar, high: 1 }])).toThrow('candles[0]');
  expect(() => validate([{ ...bar, close: null }])).toThrow('close');
  expect(() => check('/api/portfolio/snapshot', { positions: [{ quantity: null }] }, 'GET')).toThrow('quantity');
  expect(() => check('/api/market/quotes', { quotes: [{ instrument_id: 'a', price: -2 }] }, 'GET')).toThrow('price');
  expect(() => check('/api/backtests/trend-breakout', {}, 'POST')).toThrow('initial_capital');
});
