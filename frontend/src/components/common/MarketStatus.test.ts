import { expect, it } from 'vitest';
import { marketState } from './MarketStatus';

it('requires live observations and distinguishes retained prices from an active feed', () => {
  const observed = { market: '24/7', freshness: 'live' };
  expect(marketState(observed)).toBe('live');
  expect(marketState({ ...observed, market: 'closed' })).toBe('closed');
  expect(marketState({ ...observed, failed: true })).toBe('disconnected');
  expect(marketState({ ...observed, pending: true })).toBe('connecting');
  expect(marketState({ ...observed, stale: true })).toBe('stale');
  expect(marketState({ freshness: 'reconnecting' })).toBe('connecting');
  expect(marketState({ market: 'open', freshness: 'delayed' })).toBe('stale');
  expect(marketState({ market: 'open', freshness: 'unavailable' })).toBe('disconnected');
  expect(marketState({ market: 'open', freshness: 'cached' })).not.toBe('live');
});