import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react';
import type { SelectedQuote } from '../../contexts/SelectedInstrumentContext';
import type { Market, OpenComparison, OpenPeriod, OpenPeriodName } from '../../types/api';
import { formatNumber, formatPercent, formatSignedFixed } from '../../utils/format';
import { readOpenComparison } from '../../services/openComparison';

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
    low_timestamp: canExtend && quote.last < period.low ? quote.observationAt : period.low_timestamp,
    high_timestamp: canExtend && quote.last > period.high ? quote.observationAt : period.high_timestamp,
    outside_range: !canExtend && (quote.last < period.low || quote.last > period.high),
  };
}

function periodIdentity(period: OpenPeriod): string {
  return JSON.stringify([period.provider, period.provider_symbol, period.period, period.period_start,
    period.session_policy, period.adjustment_mode, period.action_basis_revision]);
}

export function retainComparisonExtrema(previous: OpenPeriod | undefined, next: OpenPeriod): OpenPeriod {
  if (!previous || periodIdentity(previous) !== periodIdentity(next) || !next.is_forming
    || !valid(next.open) || !valid(next.low) || !valid(next.high)) return next;
  const watermark = Date.parse(next.authoritative_at ?? '');
  const retained = { ...next };
  for (const side of ['low', 'high'] as const) {
    const field = `${side}_timestamp` as const;
    const time = Date.parse(previous[field] ?? '');
    const earlier = previous[side];
    const beyond = earlier !== null && (side === 'low' ? earlier < next.low : earlier > next.high);
    if (beyond && Number.isFinite(time) && (!Number.isFinite(watermark) || watermark <= time)) {
      retained[side] = earlier;
      retained[field] = previous[field];
    }
  }
  const current = Date.parse(previous.current_price_timestamp ?? '');
  const incoming = Date.parse(next.current_price_timestamp ?? '');
  if (Number.isFinite(current) && (!Number.isFinite(incoming) || incoming < current)
    && (!Number.isFinite(watermark) || watermark <= current)) {
    retained.current_price = previous.current_price;
    retained.current_price_timestamp = previous.current_price_timestamp;
  }
  return retained;
}

function OpeningMarker({ position, label }: { position: number; label: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const [halfWidth, setHalfWidth] = useState(0);
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    const size = () => setHalfWidth(element.getBoundingClientRect().width / 2);
    const observer = new ResizeObserver(size);
    observer.observe(element);
    size();
    return () => observer.disconnect();
  }, []);
  return <>
    <span className="comparison-open-tick" data-testid="open-range-reference" aria-hidden="true"
      style={{ left: `${position * 100}%` }} />
    <span className="comparison-open-label" ref={ref}
      style={{ left: `clamp(${halfWidth}px, ${position * 100}%, calc(100% - ${halfWidth}px))` }}>{label}</span>
  </>;
}

function loadOverlays(): OpenPeriodName[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem('tradely.range-overlays') ?? '[]');
    return Array.isArray(saved) ? saved.filter((value): value is OpenPeriodName => periods.includes(value)) : [];
  } catch {
    return [];
  }
}

export function PriceRangeDashboard({ instrumentId, market, currency, digits, onLevels, quote }: {
  instrumentId: string;
  market: Market;
  currency: string;
  digits: number;
  onLevels: (levels: RangeLevel[]) => void;
  quote: SelectedQuote | null;
}) {
  const [overlays, setOverlays] = useState(loadOverlays);
  const [comparison, setComparison] = useState<OpenComparison>();
  const [unreachable, setUnreachable] = useState(false);
  const history = useRef<OpenPeriod[]>([]);
  useEffect(() => {
    let disposed = false;
    let loading = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      if (disposed || document.hidden || loading) return;
      loading = true;
      try {
        const next = await readOpenComparison(instrumentId);
        if (!disposed) {
          setComparison((previous) => !previous || Date.parse(previous.as_of) <= Date.parse(next.as_of) ? next : previous);
          setUnreachable(false);
        }
      } catch {
        if (!disposed) setUnreachable(true);
      } finally {
        loading = false;
        if (!disposed && !document.hidden) timer = setTimeout(poll, market === 'crypto' ? 2000 : 10_000);
      }
    };
    const resume = () => { clearTimeout(timer); void poll(); };
    void poll();
    document.addEventListener('visibilitychange', resume);
    return () => {
      disposed = true;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', resume);
    };
  }, [instrumentId, market]);

  const [values, setValues] = useState<OpenPeriod[]>([]);
  useLayoutEffect(() => {
    if (!comparison || comparison.instrument_id !== instrumentId) return;
    const next = periods.map((period, index) => retainComparisonExtrema(history.current[index],
      applyComparisonQuote(comparison.periods[period], comparison, quote)));
    history.current = next;
    setValues(next);
  }, [comparison, quote, instrumentId]);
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
    try { localStorage.setItem('tradely.range-overlays', JSON.stringify(next)); } catch { /* Keep the session preference. */ }
  }
  const number = (value: number | null) => value == null ? '—' : formatNumber(value, digits);
  return <section className="open-comparison panel-surface" aria-labelledby="open-comparison-title">
    <header className="comparison-heading">
      <h2 id="open-comparison-title">Open Price Comparison</h2>
      <div className="comparison-currency">
        {comparison?.market_status === 'closed' && <span>Market closed</span>}
        <span>{comparison?.currency ?? currency}</span>
      </div>
    </header>
    <div className="comparison-cards">
      {periods.map((name, index) => {
        const value = values[index];
        const geometry = openComparisonGeometry(value?.open ?? null, value?.low ?? null,
          value?.high ?? null, value?.current_price ?? null);
        const { opening, direction } = geometry;
        const unavailable = direction === 'unavailable';
        const flat = !unavailable && value.high === value.low;
        return <article key={name} className="comparison-card num"
          aria-label={titles[name]} data-direction={direction}>
          <header className="comparison-card-heading">
            <div className="comparison-price">
              <h3>{titles[name]}</h3>
              <span>{unavailable ? 'Unavailable' : `${number(value.current_price)} ${value.currency}`}</span>
            </div>
            <span className="open-comparison-change">
              {formatPercent(geometry.percent, 2, true)}
            </span>
          </header>
          <div className="comparison-plot" key={value && periodIdentity(value)}>
            <div className="comparison-endpoints">
              <span>Low {number(value?.low ?? null)}</span><span>High {number(value?.high ?? null)}</span>
            </div>
            <div className="comparison-track" data-testid={`${name}-range-track`}>
              {(direction === 'above' || direction === 'below') && opening !== null && <span
                className="comparison-fill" data-testid="open-range-fill" aria-hidden="true"
                style={{
                  '--comparison-open': `${opening * 100}%`,
                  left: `${geometry.left * 100}%`,
                  width: `${geometry.width * 100}%`,
                } as CSSProperties}
              />}
              {opening !== null && <OpeningMarker position={opening} label={`Open ${number(value.open)}`} />}
              {opening === null && <span className="comparison-open-label">Open {number(value?.open ?? null)}</span>}
            </div>
          </div>
          <footer className="comparison-card-footer">
            <span>{flat ? 'Flat range' : direction === 'above' ? 'Above open' : direction === 'below'
              ? 'Below open' : direction === 'equal' ? 'At open' : 'Awaiting observations'}
              {!unavailable && <> · {formatSignedFixed(geometry.change, digits)}</>}
              {value?.coverage_status === 'partial' && ' · Partial coverage'}
              {!unavailable && (unreachable ? ' · Stale' : ['stale', 'delayed', 'reconnecting', 'awaiting_confirmation'].includes(value.freshness_status)
                ? ` · ${value.freshness_status.replaceAll('_', ' ')}` : '')}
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
