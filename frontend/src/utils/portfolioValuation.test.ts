import { describe, expect, it } from 'vitest';
import type { Position } from '../types/api';
import { latestValuation, valuePositionAtPrice } from './portfolioValuation';

function position(quantity: number, side: Position['position_side'], cost_basis: number): Position {
  return {
    instrument_id: 'crypto:BINANCE:BTCUSDT', symbol: 'BTCUSDT', name: 'Bitcoin',
    market: 'crypto', exchange: 'BINANCE', currency: 'USDT', asset_type: 'crypto',
    provider: 'Binance', provider_symbol: 'BTCUSDT', position_side: side,
    direction: side, quantity, absolute_quantity: Math.abs(quantity), average_cost: 100,
    cost_basis, realised_pnl: 0, current_price: null, market_value: null,
    unrealized_pnl: null, return_pct: null, day_change: null, day_change_pct: null,
    total_bought: 0, total_sold: 0, fees_total: 0, buy_fees: 0, sell_fees: 0,
    lot_count: 1, quote: null, valuation_error: null,
  };
}

describe('valuePositionAtPrice', () => {
  it.each([
    { side: 'LONG' as const, quantity: 10, price: 110, pnl: 100 },
    { side: 'LONG' as const, quantity: 10, price: 90, pnl: -100 },
    { side: 'SHORT' as const, quantity: -10, price: 90, pnl: 100 },
    { side: 'SHORT' as const, quantity: -10, price: 110, pnl: -100 },
  ])('values $side positions from the supplied price', ({ side, quantity, price, pnl }) => {
    const result = valuePositionAtPrice(position(quantity, side, 1_000), price);
    expect(result.marketValue).toBe(price * Math.abs(quantity));
    expect(result.unrealizedPnl).toBe(pnl);
    expect(result.returnPct).toBe(pnl / 1_000 * 100);
  });
  it('revalues fractional size from unrounded ledger strings', () => {
    const ledger = { ...position(100000000, 'LONG', 10), quantity_decimal: '100000000.00000001', cost_basis_decimal: '10.000000000000001' };
    const value = valuePositionAtPrice(ledger, 0.0000001, '0.0000001000000000000001');
    expect(value.unrealizedPnl).toBe(1.0000000000000001e-14);
  });
});

it('reuses unchanged valuations and invalidates on precision or ledger changes', () => {
  const row = position(-10, 'SHORT', 1000);
  const first = latestValuation(row, 90, '90');
  expect(latestValuation(row, 90, '90')).toBe(first);
  expect(latestValuation(row, 90, '90.000000000000001')).not.toBe(first);
  const revised = { ...row, cost_basis: 980 };
  expect(latestValuation(revised, 90)).toEqual(valuePositionAtPrice(revised, 90));
});
