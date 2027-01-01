import { expect, it } from 'vitest';
import type { Quote } from '../types/api';
import { quoteSnapshot } from './useQuotes';

it('keeps the snapshot stable on unrelated ticks and preserves unchanged quote identities', () => {
  const prices = new Map<string, Quote>();
  const read = quoteSnapshot(['A', 'B'], id => prices.get(id));
  const empty = read();
  prices.set('C', { price: 7 } as Quote);
  expect(read()).toBe(empty);
  prices.set('A', { price: 1 } as Quote);
  const first = read();
  prices.set('B', { price: 2 } as Quote);
  expect(read()).not.toBe(first);
  expect(read().get('A')).toBe(first.get('A'));
  expect(first.has('B')).toBe(false);
  prices.delete('A');
  expect(read().has('A')).toBe(false);
});
