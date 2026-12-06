import { useEffect, useMemo, useState } from 'react';
import type { SelectedQuote } from '../../contexts/SelectedInstrumentContext';
import type { OpenComparison, OpenPeriod, OpenPeriodName } from '../../types/api';
import { formatNumber, formatPercent, formatSignedFixed } from '../../utils/format';

const titles = { daily: 'Daily', weekly: 'Weekly', monthly: 'Monthly' } as const;
const periods = Object.keys(titles) as OpenPeriodName[];
export interface RangeLevel { key: string; title: string; price: number }

const valid = (price: number | null): price is number => price != null && Number.isFinite(price) && price > 0;
const clamp = (value: number) => Math.min(1, Math.max(0, value));

export function openComparisonGeometry(open: number | null, low: number | null, high: number | null, price: number | null) {
  const change = valid(open) && valid(price) ? price - open : null;
  const span = valid(low) && valid(high) && high > low ? high - low : null;
  const opening = span !== null && valid(open) && valid(low) ? clamp((open - low) / span) : null;
  const current = span !== null && valid(price) && valid(low) ? clamp((price - low) / span) : null;
  const direction = change === null ? 'unavailable' : change > 0 ? 'above' : change < 0 ? 'below' : 'equal';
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
    : observed <= end && observed >= sessionOpen && observed <= sessionClose;
  if (!Number.isFinite(observed) || !(observed >= start && inSession)
    || observed > Date.now() + 5_000 || (Number.isFinite(sourceTime) && observed <= sourceTime)) return period;
  const canExtend = period.is_forming && (period.session_policy === 'utc' || data.market_status === 'open');
  return { ...period, current_price: quote.last, current_price_timestamp: quote.observationAt ?? null,
    freshness_status: quote.freshness ?? period.freshness_status,
    low: canExtend ? Math.min(period.low, quote.last) : period.low,
    high: canExtend ? Math.max(period.high, quote.last) : period.high,
    outside_range: !canExtend && (quote.last < period.low || quote.last > period.high),
  };
}

function loadOverlays(): OpenPeriodName[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem('tradely.range-overlays') ?? '[]');
    return Array.isArray(saved) ? saved.filter((value): value is OpenPeriodName => periods.includes(value)) : [];
  } catch {
    return [];
  }
}

export function PriceRangeDashboard({ comparison, digits, onLevels, quote }: {
  comparison?: OpenComparison;
  digits: number;
  onLevels: (levels: RangeLevel[]) => void;
  quote: SelectedQuote | null;
}) {
  const [overlays, setOverlays] = useState(loadOverlays);
  const values = useMemo(() => comparison
    ? periods.map((period) => applyComparisonQuote(comparison.periods[period], comparison, quote)) : [], [comparison, quote]);
  const daily = values[0];
  const dailyLow = daily?.low, dailyHigh = daily?.high;
  const weeklyLow = values[1]?.low, weeklyHigh = values[1]?.high;
  const monthlyLow = values[2]?.low, monthlyHigh = values[2]?.high;
  useEffect(() => {
    const extrema = { daily: [dailyLow, dailyHigh], weekly: [weeklyLow, weeklyHigh], monthly: [monthlyLow, monthlyHigh] };
    onLevels(overlays.flatMap((period) => (['low', 'high'] as const).flatMap((side, index) => {
      const price = extrema[period][index];
      return price == null ? [] : [{ key: `${period}-${side}`, title: `${titles[period]} ${side}`, price }];
    })));
  }, [onLevels, overlays, dailyLow, dailyHigh, weeklyLow, weeklyHigh, monthlyLow, monthlyHigh]);

  function toggle(period: OpenPeriodName) {
    const next = overlays.includes(period) ? overlays.filter((item) => item !== period) : [...overlays, period];
    setOverlays(next);
    localStorage.setItem('tradely.range-overlays', JSON.stringify(next));
  }
  const number = (value: number | null) => value == null ? '—' : formatNumber(value, digits);
  return <section className="open-comparison" aria-label="Open Price Comparison">
    <div className="mb-1 flex items-center justify-between gap-2">
      <h2 className="text-xs font-semibold">Open Price Comparison</h2>
      <span className="text-2xs text-terminal-muted">
        {comparison?.market_status === 'closed' ? 'Market closed' : comparison?.currency}
      </span>
    </div>
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
      {periods.map((name, index) => {
        const value = values[index];
        const geometry = openComparisonGeometry(value?.open ?? null, value?.low ?? null,
          value?.high ?? null, value?.current_price ?? null);
        const { opening, left, width, direction } = geometry;
        const label = opening === null ? 50 : Math.max(17, Math.min(83, opening * 100));
        const unavailable = direction === 'unavailable';
        const flat = !unavailable && value.high === value.low;
        return <article key={name} className="panel-surface min-w-0 rounded border border-terminal-border px-2 py-1.5"
          aria-label={titles[name]} data-direction={direction}>
          <header className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5">
            <h3 className="text-xs font-medium">{titles[name]}</h3>
            <span className="text-2xs text-terminal-muted">{unavailable ? 'Unavailable'
              : `${number(value.current_price)} ${value.currency} · ${value.freshness_status.replaceAll('_', ' ')}`}</span>
            <span className="open-comparison-change num text-xs font-semibold">
              {formatPercent(geometry.percent, 2, true)}
            </span>
          </header>
          <div className="relative mt-2 text-2xs text-terminal-muted">
            <div className="open-comparison-track relative" aria-hidden="true" data-testid={`${name}-range-track`}>
              {width > 0 && <span className="open-comparison-fill" data-testid="open-range-fill"
                style={{ left: `${left * 100}%`, width: `${width * 100}%` }} />}
              {opening !== null && <span className="open-comparison-reference" data-testid="open-range-reference"
                style={{ left: `${opening * 100}%` }} />}
            </div>
            <span className="num comparison-open-label absolute top-2 -translate-x-1/2 whitespace-nowrap" style={{ left: `${label}%` }}>
              Open {number(value?.open ?? null)}
            </span>
          </div>
          <div className="num mt-5 flex justify-between gap-1 text-2xs text-terminal-muted">
            <span>Low {number(value?.low ?? null)}</span><span>High {number(value?.high ?? null)}</span>
          </div>
          <footer className="mt-1 flex flex-wrap items-center justify-between gap-1 text-2xs text-terminal-muted">
            <span>{flat ? 'Flat range' : direction === 'above' ? 'Above open' : direction === 'below'
              ? 'Below open' : direction === 'equal' ? 'At open' : 'Awaiting observations'}
              {!unavailable && <> · <span className="num">{formatSignedFixed(geometry.change, digits)}</span></>}
              {value?.coverage_status === 'partial' && ' · Partial coverage'}
              {value?.outside_range && ' · Quote outside observed range'}
            </span>
            <button type="button" className="comparison-overlay" onClick={() => toggle(name)}
              aria-label={`Overlay ${titles[name].toLowerCase()} high and low`} aria-pressed={overlays.includes(name)}>
              Overlay
            </button>
          </footer>
        </article>;
      })}
    </div>
  </section>;
}
