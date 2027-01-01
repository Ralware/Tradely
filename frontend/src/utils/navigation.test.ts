import { describe, expect, it } from 'vitest';
import { instrumentIdFromLegacy, instrumentPath } from './navigation';

describe('navigation utilities', () => {
  it('builds canonical Watchlist path for crypto', () => {
    const path = instrumentPath({
      instrument_id: 'crypto:BINANCE:BTCUSDT',
      market: 'crypto',
    });
    expect(path).toBe('/?instrument=crypto%3ABINANCE%3ABTCUSDT');
  });

  it('builds canonical Watchlist path with interval and days', () => {
    const path = instrumentPath(
      { instrument_id: 'global:NASDAQ:AAPL', market: 'global' },
      { interval: '1h', days: 30 },
    );
    expect(path).toBe('/?instrument=global%3ANASDAQ%3AAAPL&interval=1h&days=30');
  });

  it('resolves legacy identifiers into canonical IDs', () => {
    expect(instrumentIdFromLegacy('reliance', 'india', 'nse')).toBe('india:NSE:RELIANCE');
    expect(instrumentIdFromLegacy('aapl', 'global', 'nasdaq')).toBe('global:NASDAQ:AAPL');
    expect(instrumentIdFromLegacy('btcusdt', 'crypto')).toBe('crypto:BINANCE:BTCUSDT');
  });
});
