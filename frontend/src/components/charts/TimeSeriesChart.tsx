import { Plus, Minus, ChevronLeft, ChevronRight } from 'lucide-react';
import { useEffect, useMemo, useRef } from 'react';
import type { PointerEvent } from 'react';
import { clamp } from '../../utils/format';
import { EmptyState } from '../common/States';
import { Button } from '../common/Button';

export interface TimeSeriesPoint {
  timestamp: string;
  value: number;
}

interface TimeSeriesChartProps {
  points: TimeSeriesPoint[];
  height?: number;
  color?: string;
  baseline?: number;
  valueFormatter?: (value: number) => string;
  ariaLabel?: string;
  benchmark?: TimeSeriesPoint[];
  intraday?: boolean;
  cursor?: EventTarget;
  range: [number, number];
  onRangeChange: (value: [number, number]) => void;
  logarithmic?: boolean;
  underwater?: boolean;
}

function shortDate(timestamp: string | number, intraday: boolean): string {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) {
    return String(timestamp);
  }
  return new Intl.DateTimeFormat(undefined, {
    month: 'short', day: 'numeric', year: '2-digit', timeZone: 'UTC',
    ...(intraday ? { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' } : {}),
  }).format(date);
}

export function TimeSeriesChart({
  points,
  height = 220,
  color = '#80afff',
  baseline,
  valueFormatter = (value) => value.toFixed(2),
  ariaLabel = 'Time series chart',
  benchmark,
  intraday = false,
  cursor,
  range,
  onRangeChange,
  logarithmic = false,
  underwater = false,
}: TimeSeriesChartProps) {
  const crosshairRef = useRef<SVGLineElement | null>(null);
  const markerRef = useRef<SVGCircleElement | null>(null);
  const tooltipRef = useRef<HTMLSpanElement | null>(null);
  const frameRef = useRef<number | null>(null);

  const geometry = useMemo(() => {
    const all = points.map(point => ({ ...point, time: Date.parse(point.timestamp) })).filter(
      point => Number.isFinite(point.time),
    );
    if (!all.length) return null;
    const first = all[0].time;
    const extent = Math.max(1, all[all.length - 1].time - first);
    const start = first + extent * range[0];
    const end = first + extent * range[1];
    let left = all.findIndex(point => point.time >= start);
    if (left < 0) left = all.length - 1;
    const firstAfter = all.findIndex(point => point.time > end);
    const valid = all.slice(Math.max(0, left - 1), firstAfter < 0 ? undefined : firstAfter + 1);
    const comparisons = new Map(benchmark?.map(p => [Date.parse(p.timestamp), p.value]));
    const comparison = benchmark ? valid.map(p => ({ ...p, value: comparisons.get(p.time) ?? NaN })) : [];
    let lo = Infinity;
    let hi = -Infinity;
    for (const point of [...valid, ...comparison]) {
      if (!Number.isFinite(point.value)) continue;
      lo = Math.min(lo, point.value);
      hi = Math.max(hi, point.value);
    }
    if (baseline !== undefined) {
      lo = Math.min(lo, baseline);
      hi = Math.max(hi, baseline);
    }
    const log = logarithmic && lo > 0;
    if (log) {
      lo = Math.log(lo);
      hi = Math.log(hi);
    }
    if (hi === lo) {
      const pad = log ? 0.01 : Math.abs(lo) * 0.01 || 1;
      if (!underwater) hi += pad;
      lo -= pad;
    }
    const padding = (hi - lo) * 0.08;
    const min = !log && lo >= 0 ? Math.max(0, lo - padding) : lo - padding;
    const max = underwater ? 0 : hi + padding;
    const span = max - min || 1;

    const x = (time: number) => (time - start) / Math.max(1, end - start) * 100;
    const y = (value: number) => (1 - ((log ? Math.log(value) : value) - min) / span) * 100;

    // Keep missing timestamps aligned across panes, but break the path at each gap.
    const line = (series: typeof valid, fill = false) => {
      const parts: string[] = [];
      series.forEach(({ time, value }, index) => {
        if (!Number.isFinite(value)) return;
        const first = !Number.isFinite(series[index - 1]?.value);
        const last = !Number.isFinite(series[index + 1]?.value);
        const pos = x(time).toFixed(4);
        if (first && fill) parts.push('M' + pos + ',0');
        parts.push((first && !fill ? 'M' : 'L') + pos + ',' + y(value).toFixed(4));
        if (last && fill) parts.push('L' + pos + ',0 Z');
      });
      return parts.join(' ');
    };

    const ticks = (underwater ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1]).map((fraction) => ({
      position: fraction * 100,
      value: log ? Math.exp(max - fraction * span) : max - fraction * span,
    }));

    return { valid, comparisons, area: underwater ? line(valid, true) : undefined, line: line(valid), comparison: line(comparison), ticks, x, y, start, end };
  }, [points, baseline, benchmark, range, logarithmic, underwater]);

  useEffect(() => {
    function draw(time?: number) {
      if (!geometry) return;
      const { valid, start, end, x, y } = geometry;
      const visible = time !== undefined && time >= start && time <= end;
      let lower = 0;
      let upper = valid.length - 1;
      if (visible) while (lower < upper) {
        const i = Math.floor((lower + upper) / 2);
        if (valid[i].time < time) lower = i + 1;
        else upper = i;
      }
      if (visible && lower > 0 && time - valid[lower - 1].time < valid[lower].time - time) lower -= 1;
      const point = visible ? valid[lower] : valid[valid.length - 1];
      const chartX = x(point.time);
      crosshairRef.current?.setAttribute('x1', String(chartX));
      crosshairRef.current?.setAttribute('x2', String(chartX));
      crosshairRef.current?.setAttribute('opacity', visible ? '1' : '0');
      markerRef.current?.setAttribute('cx', `${chartX}%`);
      const present = Number.isFinite(point.value);
      markerRef.current?.setAttribute('cy', present ? y(point.value) + '%' : '0');
      markerRef.current?.setAttribute('opacity', visible && present ? '1' : '0');
      if (tooltipRef.current) {
        const comparison = geometry.comparisons.get(point.time);
        tooltipRef.current.textContent = [
          new Date(point.time).toISOString().replace('T', ' ').replace('.000Z', ' UTC').replace(/Z$/, ' UTC'),
          (underwater ? 'Drawdown ' : 'Strategy ') + (present ? valueFormatter(point.value) : '—'),
          benchmark && 'Buy & hold ' + (Number.isFinite(comparison) ? valueFormatter(comparison!) : '—'),
        ].filter(Boolean).join(' · ');
      }
    }
    const move = (event: Event) => draw((event as CustomEvent<number | undefined>).detail);
    draw();
    const target = cursor ?? tooltipRef.current;
    target?.addEventListener('research-cursor', move);
    return () => target?.removeEventListener('research-cursor', move);
  }, [geometry, valueFormatter, underwater, cursor, benchmark]);

  useEffect(() => () => {
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
    }
  }, []);

  if (!geometry) {
    return <EmptyState title="No series data" />;
  }

  const { line, comparison, ticks, y, start, end } = geometry;
  const span = range[1] - range[0];

  function viewport(width: number, center: number) {
    const left = clamp(center - width / 2, 0, Math.max(0, 1 - width));
    onRangeChange([left, left + width]);
  }

  function handleMove(event: PointerEvent<HTMLDivElement>) {
    const element = event.currentTarget;
    const clientX = event.clientX;
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
    }
    frameRef.current = requestAnimationFrame(() => {
      const plot = element.querySelector('.plot');
      if (!plot) return;
      const rect = plot.getBoundingClientRect();
      const plotWidth = Math.max(1, rect.width);
      const fraction = clamp((clientX - rect.left) / plotWidth, 0, 1);
      (cursor ?? tooltipRef.current)?.dispatchEvent(new CustomEvent('research-cursor', { detail: start + fraction * (end - start) }));
      frameRef.current = null;
    });
  }

  function handleLeave() {
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
      frameRef.current = null;
    }
    (cursor ?? tooltipRef.current)?.dispatchEvent(new CustomEvent('research-cursor'));
  }

  return (
    <div>
      {!underwater && <div className="bt-legend">
        <span>Strategy</span>
        {benchmark && <span className="bt-benchmark">Buy &amp; hold</span>}
        {baseline !== undefined && <span className="bt-base">Initial · {valueFormatter(baseline)}</span>}
        <div className="bt-zoom">
          <Button className="icon-button" aria-label={`Zoom in ${ariaLabel}`} disabled={span <= 0.02} onClick={() => viewport(span / 2, range[0] + span / 2)}><Plus aria-hidden="true" /></Button>
          <Button className="icon-button" aria-label={`Zoom out ${ariaLabel}`} disabled={span >= 1} onClick={() => viewport(Math.min(1, span * 2), range[0] + span / 2)}><Minus aria-hidden="true" /></Button>
          <Button className="icon-button" aria-label={`Pan earlier ${ariaLabel}`} disabled={range[0] <= 0} onClick={() => viewport(span, range[0])}><ChevronLeft aria-hidden="true" /></Button>
          <Button className="icon-button" aria-label={`Pan later ${ariaLabel}`} disabled={range[1] >= 1} onClick={() => viewport(span, range[1])}><ChevronRight aria-hidden="true" /></Button>
        </div>
      </div>}
      <div className="bt-readout"><span ref={tooltipRef} /></div>
      <div
        className="series"
        style={{ height }}
        role="img"
        aria-label={ariaLabel}
        onPointerMove={handleMove}
        onPointerLeave={handleLeave}>
        <div className="plot">
          <svg
            viewBox="0 0 100 100"
            preserveAspectRatio="none">
            {ticks.map((tick) => (
              <line
                key={tick.position}
                x1="0"
                x2="100"
                y1={tick.position}
                y2={tick.position}
                stroke="var(--rule)"
                strokeWidth="1"
                vectorEffect="non-scaling-stroke" />
            ))}

            {baseline !== undefined ? (
              <line
                x1="0"
                x2="100"
                y1={y(baseline)}
                y2={y(baseline)}
                stroke="#777"
                strokeWidth="1"
                strokeDasharray="3 3"
                vectorEffect="non-scaling-stroke" />
            ) : null}

            {geometry.area && <path d={geometry.area} fill={color} fillOpacity=".15" />}
            {comparison && <path d={comparison} fill="none" stroke="var(--signal-buy)"
              strokeWidth="1.2" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />}
            <path
              d={line}
              fill="none"
              stroke={color}
              strokeWidth="1.6"
              vectorEffect="non-scaling-stroke"
              strokeLinejoin="round" />
            <line
              ref={crosshairRef}
              x1="0"
              x2="0"
              y1="0"
              y2="100"
              stroke="#777"
              strokeWidth="1"
              strokeDasharray="3 3"
              vectorEffect="non-scaling-stroke"
              opacity="0" />
          </svg>
          <svg aria-hidden="true" className="marker">
            <circle
              ref={markerRef}
              cx="0"
              cy="0"
              r="3"
              fill={color}
              opacity="0" />
          </svg>
        </div>
        <div className="ticks">
          {ticks.map((tick) => (
            <span
              key={tick.position}
              className="tick"
              style={{ top: `${tick.position}%` }}>
              {valueFormatter(tick.value)}
            </span>
          ))}
        </div>
        <div className="dates">
          <span>{shortDate(start, intraday)}</span>
          <span>{shortDate(end, intraday)}</span>
        </div>
      </div>
    </div>
  );
}
