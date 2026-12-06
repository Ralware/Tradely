import { describe, expect, it } from 'vitest';
import { applyComparisonQuote, openComparisonGeometry } from './PriceRangeDashboard';
import type { OpenComparison, OpenPeriod } from '../../types/api';
import type { SelectedQuote } from '../../contexts/SelectedInstrumentContext';

describe('open comparison track', () => {
  it('fills only the proportional segment to the right of the opening reference', () => {
    expect(openComparisonGeometry(95, 90, 110, 105)).toMatchObject({ direction: 'above', opening: .25,
      left: .25, width: .5, change: 10, percent: 10 / 95 * 100 });
  });
  it('fills toward the left, with zero fill for an equal or flat period', () => {
    expect(openComparisonGeometry(100, 90, 110, 95)).toMatchObject({ direction: 'below', left: .25, width: .25, percent: -5 });
    expect(openComparisonGeometry(100, 90, 110, 100)).toMatchObject({ direction: 'equal', width: 0, percent: 0 });
    expect(openComparisonGeometry(100, 100, 100, 100)).toMatchObject({ width: 0, opening: null });
    expect(openComparisonGeometry(0, 90, 110, 100)).toMatchObject({ direction: 'unavailable', percent: null });
  });
  it('extends extrema using a compatible newer trade and leaves the opening unchanged', () => {
    const identity = 'crypto:BINANCE:BTCUSDT';
    const now = Date.now() - 2000;
    const date = (offset: number) => new Date(now + offset).toISOString();
    const period = { open: 100, low: 90, high: 110, current_price: 105, current_price_timestamp: date(-1000),
      period_start: date(-10000), period_end: date(10000), provider_symbol: 'BTCUSDT', session_policy: 'utc',
      is_forming: true, adjustment_mode: 'unadjusted' } as OpenPeriod;
    const data = { instrument_id: identity, provider: 'binance', currency: 'USDT', market_status: '24/7' } as OpenComparison;
    const quote = { last: 120, source: 'binance', currency: 'USDT', providerSession: 'market', providerSymbol: 'BTCUSDT',
      instrumentId: identity, observationAt: date(0), isStale: false } as SelectedQuote;
    const high = applyComparisonQuote(period, data, quote);
    expect(high).toMatchObject({ high: 120, open: 100, current_price: 120 });
    expect(openComparisonGeometry(high.open, high.low, high.high, high.current_price).opening).toBeCloseTo(1 / 3);
    expect(applyComparisonQuote(high, data, { ...quote, last: 80, observationAt: date(500) })).toMatchObject({ low: 80, open: 100 });
    expect(applyComparisonQuote(high, data, { ...quote, currency: 'USD' })).toBe(high);
    expect(applyComparisonQuote(high, data, { ...quote, observationAt: date(-500) })).toBe(high);
    const previousPeriod = { ...period, period_end: date(-500) };
    expect(applyComparisonQuote(previousPeriod, data, { ...quote, observationAt: date(-500) })).toBe(previousPeriod);
  });
});
