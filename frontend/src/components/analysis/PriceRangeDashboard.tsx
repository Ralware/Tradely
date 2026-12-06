import { useEffect, useState } from 'react';
import { apiRequest } from '../../services/api';
import { formatNumber } from '../../utils/format';

const titles = {
  daily: 'Daily range', month_to_date: 'Month to date', trailing_month: 'Trailing month',
  trailing_52_weeks: 'Trailing 52 weeks', year_to_date: 'Year to date',
};
type Period = keyof typeof titles;
export interface RangeLevel { key: string; title: string; price: number }

interface PriceRange {
  period_start: string;
  period_end: string;
  low: number | null;
  high: number | null;
  low_timestamp: string | null;
  high_timestamp: string | null;
  range_position_percent: number | null;
  absolute_distance_from_low: number | null;
  absolute_distance_from_high: number | null;
  percent_above_low: number | null;
  percent_below_high: number | null;
  percent_move_to_low: number | null;
  percent_move_to_high: number | null;
  coverage_status: string;
  flat: boolean;
  outside_range: boolean;
}

interface PriceRangesResponse {
  instrument_id: string;
  provider: string;
  currency: string;
  current_price: number | null;
  current_price_timestamp: string | null;
  quote_freshness: string;
  adjustment_mode: string;
  ranges: Record<Period, PriceRange>;
}

function storedPeriods(): Period[] {
  try {
    const data: unknown = JSON.parse(localStorage.getItem('tradely.range-overlays') ?? '[]');
    if (Array.isArray(data)) return data.filter((value): value is Period => Object.hasOwn(titles, value));
  } catch {
    // An invalid display preference can be replaced by the next selection.
  }
  return [];
}

export function PriceRangeDashboard({ instrumentId, digits, onLevels }: {
  instrumentId: string;
  digits: number;
  onLevels: (levels: RangeLevel[]) => void;
}) {
  const [data, setData] = useState<PriceRangesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [monthly, setMonthly] = useState<Period>(() =>
    localStorage.getItem('tradely.monthly-range') === 'trailing_month' ? 'trailing_month' : 'month_to_date');
  const [yearly, setYearly] = useState<Period>(() =>
    localStorage.getItem('tradely.yearly-range') === 'year_to_date' ? 'year_to_date' : 'trailing_52_weeks');
  const [overlays, setOverlays] = useState(storedPeriods);
  const current = data?.instrument_id === instrumentId ? data : null;

  useEffect(() => {
    const controller = new AbortController();
    let pending = false;
    const poll = async () => {
      if (pending || document.hidden) return;
      pending = true;
      try {
        const response = await apiRequest<PriceRangesResponse>(
          `/api/market/price-ranges/${encodeURIComponent(instrumentId)}`,
          { signal: controller.signal, timeoutMs: 60_000 },
        );
        if (!controller.signal.aborted) {
          setData(response);
          setError(null);
        }
      } catch (caught) {
        if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : 'Data unavailable');
      } finally {
        pending = false;
      }
    };
    void poll();
    const timer = window.setInterval(poll, 10_000);
    document.addEventListener('visibilitychange', poll);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', poll);
    };
  }, [instrumentId]);

  useEffect(() => {
    onLevels(current ? overlays.flatMap((period) => {
      const range = current.ranges[period];
      return (['low', 'high'] as const).flatMap((side) => {
        const price = range[side];
        return price == null ? [] : [{ key: `${period}-${side}`, title: `${titles[period]} ${side}`, price }];
      });
    }) : []);
  }, [current, overlays, onLevels]);

  const toggle = (period: Period) => {
    const next = overlays.includes(period) ? overlays.filter((value) => value !== period) : [...overlays, period];
    setOverlays(next);
    localStorage.setItem('tradely.range-overlays', JSON.stringify(next));
  };
  const price = (value: number | null) =>
    value == null ? '—' : `${formatNumber(value, digits)} ${current?.currency ?? ''}`;
  const percent = (value: number | null) => value == null ? '—' : `${formatNumber(value, 2)}%`;

  return (
    <section className="panel-surface px-3 py-2 text-xs" aria-label="Price ranges">
      {!current && <p role="status" className="text-terminal-muted">{error ? 'Price ranges unavailable' : 'Loading price ranges…'}</p>}
      {current && (
        <>
          <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold text-terminal-text">Price ranges</h2>
            <span className="text-2xs text-terminal-muted" title={current.current_price_timestamp ?? undefined}>
              {price(current.current_price)} · {error ? 'STALE' : current.quote_freshness?.toUpperCase() || 'DATA UNAVAILABLE'}
            </span>
          </div>
          <div className="grid gap-2 md:grid-cols-3">
            {(['daily', monthly, yearly] as const).map((period, index) => {
              const range = current.ranges[period];
              const position = range.range_position_percent;
              const marker = range.flat && current.current_price === range.low ? 50 : position;
              return (
                <div key={index} className="min-w-0 rounded border border-terminal-border p-2">
                  <div className="flex items-center justify-between gap-2">
                    {index === 0 ? (
                      <h3 className="font-medium">{titles[period]}</h3>
                    ) : (
                      <select
                        aria-label={index === 1 ? 'Monthly range definition' : 'Yearly range definition'}
                        className="min-w-0 rounded bg-terminal-panel text-xs font-medium"
                        value={period}
                        onChange={(event) => {
                          const value = event.target.value as Period;
                          if (index === 1) setMonthly(value);
                          else setYearly(value);
                          localStorage.setItem(index === 1 ? 'tradely.monthly-range' : 'tradely.yearly-range', value);
                        }}
                      >
                        {(index === 1 ? ['month_to_date', 'trailing_month'] : ['trailing_52_weeks', 'year_to_date'])
                          .map((value) => <option key={value} value={value}>{titles[value as Period]}</option>)}
                      </select>
                    )}
                    <span className="text-2xs text-terminal-muted">
                      {range.coverage_status === 'partial' ? 'PARTIAL RANGE' : range.coverage_status === 'unavailable'
                        ? 'UNAVAILABLE' : range.flat ? 'FLAT' : position == null ? '' : `${percent(position)} of range`}
                    </span>
                  </div>
                  <div className="relative mx-1 my-2 h-1 rounded bg-terminal-border" aria-hidden="true">
                    {marker !== null && <span
                      className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-terminal-accent"
                      style={{ left: `${Math.max(0, Math.min(100, marker))}%` }}
                    />}
                  </div>
                  <div className="grid grid-cols-2 gap-1 num">
                    <span title={range.low_timestamp ?? undefined}>Low {price(range.low)}</span>
                    <span title={range.high_timestamp ?? undefined} className="text-right">High {price(range.high)}</span>
                    <span className="text-2xs text-terminal-muted">
                      {price(range.absolute_distance_from_low)} above low ({percent(range.percent_above_low)})
                    </span>
                    <span className="text-right text-2xs text-terminal-muted">
                      {price(range.absolute_distance_from_high)} below high ({percent(range.percent_below_high)})
                    </span>
                  </div>
                  {range.outside_range && <p className="mt-1 text-2xs text-terminal-muted">Quote outside observed range</p>}
                  <details className="mt-1 text-2xs text-terminal-muted">
                    <summary className="cursor-pointer">Period and overlay</summary>
                    <p>{range.period_start} – {range.period_end} · {current.provider} · {current.adjustment_mode.replaceAll('_', ' ')}</p>
                    <p>Move to low {percent(range.percent_move_to_low)} · Move to high {percent(range.percent_move_to_high)}</p>
                    <label className="flex items-center gap-1">
                      <input type="checkbox" checked={overlays.includes(period)} onChange={() => toggle(period)} />
                      Show {titles[period].toLowerCase()} high and low
                    </label>
                  </details>
                </div>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}
