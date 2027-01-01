import type { Instrument } from '../types/api';

export type RecentListing = Pick<Instrument, 'instrument_id' | 'symbol' | 'name' | 'market' | 'exchange'> & { currency?: string };
const recentListingsStorageName = 'tradely.recent-symbols.v1';

export function recentListings(): RecentListing[] {
  try {
    const rows: unknown = JSON.parse(localStorage.getItem(recentListingsStorageName) ?? '[]');
    return Array.isArray(rows) ? rows.filter((item: RecentListing) => item?.instrument_id && item.symbol) : [];
  } catch {
    return [];
  }
}

export function rememberSymbol(instrument: Instrument): void {
  const { instrument_id, symbol, name, market, exchange, currency } = instrument;
  try {
    localStorage.setItem(recentListingsStorageName, JSON.stringify([
      { instrument_id, symbol, name, market, exchange, currency },
      ...recentListings().filter(row => row.instrument_id !== instrument_id),
    ].slice(0, 12)));
  } catch {
    // Recents are optional when storage is unavailable.
  }
}

