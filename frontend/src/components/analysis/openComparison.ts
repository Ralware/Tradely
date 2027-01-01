import type { SelectedQuote } from '../../contexts/SelectedInstrumentContext';
import type { OpenComparison, OpenPeriod } from '../../types/api';

const valid = (price: number | null): price is number => price != null && Number.isFinite(price) && price> 0;
const clamp = (value: number) => Math.min(1, Math.max(0, value));

export function openComparisonGeometry(open: number | null, low: number | null, high: number | null, price: number | null) {
  const change = valid(open) && valid(price) ? price - open : null;
  const span = valid(low) && valid(high) && high> low ? high - low : null;
  const opening = span !== null && valid(open) && valid(low) ? clamp((open - low) / span) : null;
  const current = span !== null && valid(price) && valid(low) ? clamp((price - low) / span) : null;
  const direction = change === null ? 'unavailable' : change> 0 ? 'above' : change < 0 ? 'below' : 'equal';
  return {
    change, percent: change !== null && valid(open) ? change / open * 100 : null, direction, opening,
    left: opening !== null && current !== null ? Math.min(opening, current) : 0,
    width: opening !== null && current !== null ? Math.abs(opening - current) : 0,
  };
}

export function applyComparisonQuote(period: OpenPeriod, data: OpenComparison, quote: SelectedQuote | null): OpenPeriod {
  if (!quote || quote.isStale || !valid(quote.last) || !valid(period.open) || !valid(period.low) || !valid(period.high)
    || quote.instrumentId !== data.instrument_id || quote.currency !== data.currency
    || quote.source !== data.provider || quote.providerSymbol !== period.provider_symbol
    || quote.providerSession !== (period.session_policy === 'utc' ? 'market' : 'regular')) return period;
  const observed = Date.parse(quote.observationAt ?? '');
  const sourceTime = Date.parse(period.current_price_timestamp ?? '');
  const start = Date.parse(period.period_start ?? '');
  const end = Date.parse(period.period_end ?? '');
  const sessionOpen = Date.parse(data.session_open ?? '');
  const sessionClose = Date.parse(data.session_close ?? '');
  const inSession = period.session_policy === 'utc' ? observed < end
    : observed <= end && observed>= sessionOpen && observed <= sessionClose;
  if (!Number.isFinite(observed) || !(observed>= start && inSession)
    || observed> Date.now() + 5_000 || (Number.isFinite(sourceTime) && observed <= sourceTime)) return period;
  const canExtend = period.is_forming && (period.session_policy === 'utc' || data.market_status === 'open');
  return { ...period, current_price: quote.last, current_price_timestamp: quote.observationAt ?? null,
    freshness_status: quote.freshness ?? period.freshness_status,
    low: canExtend ? Math.min(period.low, quote.last) : period.low,
    high: canExtend ? Math.max(period.high, quote.last) : period.high,
    low_timestamp: canExtend && quote.last < period.low ? quote.observationAt : period.low_timestamp,
    high_timestamp: canExtend && quote.last> period.high ? quote.observationAt : period.high_timestamp,
    outside_range: !canExtend && (quote.last < period.low || quote.last> period.high),
  };
}
